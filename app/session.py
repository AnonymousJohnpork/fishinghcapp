"""
Driving sessions: a temporary session code, trip stats, phone alerts and the
live dashboard.

Privacy & security design
  * No accounts, no IP addresses, no usernames, no device IDs are collected or sent.
  * Each session gets a random 10-character code. It never leaves your devices:
      - the relay topic name is a one-way hash of the code (the relay can't recover it)
      - dashboard data is encrypted with AES-256-GCM using a key derived from the
        code (PBKDF2-SHA256), so the relay only ever sees ciphertext.
  * Only whitelisted, game-only fields are sent: state, load %, fuel %, speed,
    contract price/distance, trip times and earnings. Nothing else.
  * Optional push alerts (ntfy app) are short plain-text messages such as
    "Delivered +$1,250"; they contain no personal data. They can be turned off.
  * The relay server is configurable: use ntfy.sh, or self-host ntfy on your own panel.
  * The local Wi-Fi server only answers devices on your private network, only
    serves the dashboard's own files, and only returns data with the right code.
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import queue
import re
import secrets
import socket
import threading
import time
import urllib.parse
import urllib.request
import urllib.error

import net
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:  # pragma: no cover
    AESGCM = None

DEFAULT_RELAY = "https://ntfy.sh"
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O/1/I/L confusion
CODE_LEN = 10
PORT = 8765
KDF_SALT = b"hc-driver-v1"
KDF_ROUNDS = 150_000

WEB_FILES = {   # the only files the local server will ever serve
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/config.js": ("config.js", "text/javascript; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/changelog.json": ("changelog.json", "application/json"),
    "/download.html": ("download.html", "text/html; charset=utf-8"),
    "/download.js": ("download.js", "text/javascript; charset=utf-8"),
    "/downloads.json": ("downloads.json", "application/json"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                                "connect-src 'self' https:; manifest-src 'self'; base-uri 'none'; "
                                "form-action 'none'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), interest-cohort=()",
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


# ------------------------------------------------------------------ codes & crypto
def _plain(o):
    """numpy numbers / yes-no from screen readings -> plain JSON values."""
    return o.item() if hasattr(o, "item") else str(o)


def new_code():
    raw = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
    return f"{raw[:5]}-{raw[5:]}"


def norm(code):
    return "".join(c for c in code.upper() if c in ALPHABET)


def _h(label, code):
    return hashlib.sha256(f"{label}|{norm(code)}".encode()).hexdigest()[:24]


def data_topic(code):
    return "hcd-" + _h("data", code)


def push_topic(code):
    return "hcp-" + _h("push", code)


def derive_key(code):
    return hashlib.pbkdf2_hmac("sha256", norm(code).encode(), KDF_SALT, KDF_ROUNDS, 32)


def encrypt(key, obj):
    nonce = secrets.token_bytes(12)
    ct = AESGCM(key).encrypt(nonce, json.dumps(obj, separators=(",", ":"), default=_plain).encode(), b"hc1")
    return "hc1." + base64.b64encode(nonce + ct).decode()


def decrypt(key, text):  # used by tests
    raw = base64.b64decode(text.split(".", 1)[1])
    return json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], b"hc1"))


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))   # no packet is sent; just picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ------------------------------------------------------------------ sanitising
def _num(v, nd=1, lo=-1e9, hi=1e9):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v != v:  # NaN
        return None
    return round(min(hi, max(lo, v)), nd)


def _txt(v, n=120):
    return str(v)[:n] if v is not None else ""


def clean_offer(o):
    if not o:
        return None
    return {"price": _num(o.get("price"), 0, 0, 1e7), "distance": _num(o.get("distance"), 1, 0, 1e4),
            "unit": _txt(o.get("unit"), 10)}


def clean_trip(t):
    return {"end": _num(t.get("end"), 0, 0, 1e11), "minutes": _num(t.get("minutes"), 1, 0, 1e4),
            "earned": _num(t.get("earned"), 0, -1e7, 1e7), "distance": _num(t.get("distance"), 1, 0, 1e4),
            "unit": _txt(t.get("unit"), 10)}


# ------------------------------------------------------------------ relay publisher
class Publisher(threading.Thread):
    """
    Sends messages to the relay (ntfy) in the background so the app never waits on the network.
    Phone alerts always go first. ntfy.sh's free tier allows about 250 messages a day per network, so background
    data is only sent when it's really needed, and when ntfy says "too many" (HTTP 429) the app waits as long as
    ntfy asks instead of hammering it - and tells you.
    """
    ALERT, DATA = 0, 1

    def __init__(self, relay):
        super().__init__(daemon=True)
        self.relay = relay.rstrip("/")
        self.q = queue.PriorityQueue(maxsize=200)
        self.last_error = None
        self.blocked_until = 0.0            # ntfy said "too many messages": wait until then
        self.sent = 0                       # messages sent today (this network)
        self.day = time.strftime("%Y-%m-%d")
        self.last_ok = None                 # time of the last alert that reached ntfy
        self._seq = 0
        self._done = {}

    def send(self, topic, body, headers=None, kind=None, done=None):
        """done(ok, reason) is called when this one message got through or failed (for the test alert)."""
        kind = self.ALERT if kind is None else kind
        if kind == self.DATA and time.time() < self.blocked_until:
            return                           # don't queue background data while ntfy is limiting us
        self._seq += 1
        if done:
            self._done[self._seq] = done
        try:
            self.q.put_nowait((kind, self._seq, topic, body, headers or {}))
        except queue.Full:
            self._finish(self._seq, False, "too many alerts waiting")

    def _finish(self, seq, ok, reason=None):
        cb = self._done.pop(seq, None)
        if cb:
            try:
                cb(ok, reason)
            except Exception:  # noqa: BLE001
                pass

    def status(self):
        """(state, text) for the app: 'ok', 'limited', 'error' or 'idle'."""
        now = time.time()
        if now < self.blocked_until:
            mins = (self.blocked_until - now) / 60
            wait = f"{mins:.0f} min" if mins < 90 else f"{mins / 60:.1f} h"
            return "limited", f"ntfy's free daily limit was reached - phone alerts resume in about {wait}"
        if self.last_error:
            return "error", f"Can't reach ntfy: {self.last_error}"
        if self.last_ok:
            return "ok", f"Working - {self.sent} sent today"
        return "idle", "Ready"

    @staticmethod
    def _retry_after(err):
        try:
            ra = err.headers.get("Retry-After") if getattr(err, "headers", None) else None
            if ra:
                return max(30.0, min(86400.0, float(ra)))
        except (TypeError, ValueError):
            pass
        return 3600.0                        # no hint: try again in an hour

    def run(self):
        while True:
            kind, seq, topic, body, headers = self.q.get()
            if not self.relay.startswith("https://"):
                self.last_error = "relay must use https://"
                self._finish(seq, False, self.last_error)
                continue
            if time.time() < self.blocked_until and kind == self.DATA:
                continue                     # alerts are still tried: the limit may have been lifted early
            url = f"{self.relay}/{urllib.parse.quote(topic)}"
            ok = False
            for attempt in range(3):
                try:
                    h = {"Content-Type": "text/plain; charset=utf-8", "User-Agent": "hc-driver"}
                    # header values must be plain ASCII or the request fails before it's sent
                    h.update({k: str(v).encode("ascii", "replace").decode() for k, v in headers.items()})
                    req = urllib.request.Request(url, data=body.encode(), headers=h, method="POST")
                    net.urlopen(req, timeout=8).read(256)
                    self.last_error = None
                    today = time.strftime("%Y-%m-%d")
                    if today != self.day:
                        self.day, self.sent = today, 0
                    self.sent += 1
                    if kind == self.ALERT:
                        self.last_ok = time.time()
                    ok = True
                    break
                except urllib.error.HTTPError as e:
                    if e.code == 429:            # rate limited: wait as long as ntfy asks, don't retry now
                        self.blocked_until = time.time() + self._retry_after(e)
                        self.last_error = "daily limit reached (HTTP 429)"
                        break
                    self.last_error = f"HTTP {e.code}"
                    if 400 <= e.code < 500:
                        break
                    time.sleep(2 * (attempt + 1))
                except Exception as e:
                    self.last_error = net.describe(e)
                    time.sleep(2 * (attempt + 1))
            self._finish(seq, ok, None if ok else self.last_error)
            if kind == self.ALERT:
                push_log("ntfy", ok, None if ok else self.last_error)


def push_log(service, ok, reason=None):
    """One line per phone alert in push.log (in the app's data folder): time, service, result. Never the message,
    topic or bot token - just enough to see why alerts aren't arriving."""
    try:
        folder = os.environ.get("HC_DATA_DIR") or _LOG_DIR[0]
        if not folder:
            return
        path = os.path.join(folder, "push.log")
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {service}: {'sent' if ok else 'FAILED - ' + str(reason)[:120]}\n"
        if os.path.exists(path) and os.path.getsize(path) > 200_000:
            os.replace(path, path + ".old")
        with open(path, "a") as f:
            f.write(line)
    except OSError:
        pass


_LOG_DIR = [None]


class Telegram(threading.Thread):
    """
    Phone alerts through your own Telegram bot (free, no daily limit). The bot token and chat id stay on this Mac:
    messages go straight from the app to api.telegram.org, nothing passes through your website.
    """
    API = "https://api.telegram.org"
    TOKEN_RE = re.compile(r"^\d{5,16}:[A-Za-z0-9_-]{30,64}$")

    def __init__(self):
        super().__init__(daemon=True)
        self.token, self.chat = "", ""
        self.q = queue.Queue(maxsize=200)
        self.last_error = None
        self.last_ok = None
        self.blocked_until = 0.0
        self.sent = 0
        self.day = time.strftime("%Y-%m-%d")
        self.find_note = ""

    def configure(self, token, chat):
        self.token = (token or "").strip()
        self.chat = str(chat or "").strip()

    def ready(self):
        return bool(self.TOKEN_RE.match(self.token) and re.fullmatch(r"-?\d{1,20}", self.chat))

    def _call(self, method, params=None, timeout=10):
        if not self.TOKEN_RE.match(self.token):
            raise ValueError("bot token doesn't look right")
        data = json.dumps(params or {}).encode()
        req = urllib.request.Request(f"{self.API}/bot{self.token}/{method}", data=data, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "hc-driver"})
        try:
            raw = net.urlopen(req, timeout=timeout).read(200_000)
        except urllib.error.HTTPError as e:
            try:
                raw = e.read(20_000)
            except Exception:  # noqa: BLE001
                raw = b"{}"
            j = json.loads(raw or b"{}")
            j.setdefault("error_code", e.code)
            return j
        return json.loads(raw)

    def check_token(self):
        """(ok, bot username or reason)."""
        try:
            j = self._call("getMe")
        except Exception as e:  # noqa: BLE001
            return False, net.describe(e) if hasattr(net, "describe") else type(e).__name__
        if j.get("ok"):
            return True, str(j["result"].get("username", ""))
        return False, "Telegram says the token isn't valid" if j.get("error_code") in (401, 404) else \
            str(j.get("description", "unknown error"))[:80]

    @staticmethod
    def _chat_from(update, nonce=None):
        """(chat id, name, matched nonce) from any kind of update that comes from a private chat with the bot."""
        for key in ("message", "edited_message", "my_chat_member", "callback_query", "business_message"):
            m = update.get(key)
            if not isinstance(m, dict):
                continue
            if key == "callback_query":
                frm = m.get("from") or {}
                if frm.get("id") is not None:
                    return str(frm["id"]), str(frm.get("first_name") or frm.get("username") or "")[:40], False
                continue
            c = m.get("chat") or {}
            if c.get("type") == "private" and c.get("id") is not None:
                text = str(m.get("text") or "")
                hit = bool(nonce) and text.strip() == f"/start {nonce}"
                return str(c["id"]), str(c.get("first_name") or c.get("username") or "")[:40], hit
        return None

    def prepare(self):
        """Make sure the app can read the bot's messages: remove a webhook if one is set (it blocks getUpdates)."""
        try:
            info = self._call("getWebhookInfo")
            if info.get("ok") and (info.get("result") or {}).get("url"):
                self._call("deleteWebhook")
                return "removed a webhook that was blocking it"
        except Exception:  # noqa: BLE001
            pass
        return None

    def find_chat(self, nonce=None, wait=0, stop=None):
        """
        Your private chat with the bot: (chat id, your name), or (None, None). With wait > 0 it keeps listening
        (long polling) for that many seconds, so pressing Start in Telegram is picked up straight away.
        self.find_note explains what was seen when nothing matched.
        """
        self.find_note = ""
        end = time.time() + max(0, wait)
        best, seen, errors = None, 0, ""
        while True:
            left = end - time.time()
            try:
                j = self._call("getUpdates", {"limit": 100, "timeout": int(max(0, min(20, left)))},
                               timeout=max(10, min(30, left + 10)))
                if not j.get("ok") and j.get("error_code") == 409:
                    self._call("deleteWebhook")
                    continue
                if not j.get("ok"):
                    errors = f"Telegram said: {str(j.get('description', ''))[:80]}"
                for u in j.get("result", []) if j.get("ok") else []:
                    seen += 1
                    got = self._chat_from(u, nonce)
                    if got:
                        if got[2]:
                            return got[0], got[1]          # pressed Start on the app's own link: certainly you
                        best = got[:2]
            except Exception as e:  # noqa: BLE001
                errors = net.describe(e) if hasattr(net, "describe") else type(e).__name__
                time.sleep(1)
            if best:
                return best
            if time.time() >= end or (stop and stop()):
                break
        if best:
            return best
        self.find_note = errors or (f"Telegram has {seen} message(s) for the bot, none from a private chat"
                                    if seen else "Telegram has no messages for the bot yet")
        return None, None

    def send(self, title, message, priority=3, done=None):
        if not self.ready():
            if done:
                done(False, "not connected")
            return
        try:
            self.q.put_nowait((title, message, priority, done))
        except queue.Full:
            if done:
                done(False, "too many alerts waiting")

    def status(self):
        now = time.time()
        if not self.ready():
            return "idle", "Not connected - Settings > Phone notifications > Telegram"
        if now < self.blocked_until:
            return "limited", f"Telegram asked to slow down - resuming in {self.blocked_until - now:.0f} s"
        if self.last_error:
            return "error", f"Can't reach Telegram: {self.last_error}"
        if self.last_ok:
            return "ok", f"Working - {self.sent} sent today"
        return "idle", "Ready"

    def run(self):
        while True:
            title, message, priority, done = self.q.get()
            if not self.ready():
                if done:
                    done(False, "not connected")
                continue
            text = f"CH Fishing: {title}\n{message}"[:3500]
            ok, reason = False, None
            for attempt in range(4):
                wait = self.blocked_until - time.time()
                if wait > 0:
                    time.sleep(min(wait, 60))
                try:
                    j = self._call("sendMessage", {"chat_id": self.chat, "text": text,
                                                   "disable_notification": int(priority) <= 2})
                except Exception as e:  # noqa: BLE001
                    reason = self.last_error = net.describe(e)
                    time.sleep(2 * (attempt + 1))
                    continue
                if j.get("ok"):
                    self.last_error = None
                    self.last_ok = time.time()
                    today = time.strftime("%Y-%m-%d")
                    if today != self.day:
                        self.day, self.sent = today, 0
                    self.sent += 1
                    ok, reason = True, None
                    break
                code = j.get("error_code")
                if code == 429:
                    ra = (j.get("parameters") or {}).get("retry_after", 5)
                    self.blocked_until = time.time() + max(1.0, min(600.0, float(ra)))
                    self.last_error = None
                    reason = "Telegram asked to slow down"
                    continue
                desc = str(j.get("description", ""))[:100]
                reason = self.last_error = {401: "the bot token was revoked - make a new one with @BotFather",
                                            403: "you blocked the bot - unblock it in Telegram",
                                            400: "chat not found - press Connect again"}.get(code, f"error {code} {desc}".strip())
                break
            if done:
                try:
                    done(ok, reason)
                except Exception:  # noqa: BLE001
                    pass
            push_log("telegram", ok, reason)
            time.sleep(1.05)                 # Telegram: about one message a second per chat


def new_agg():
    """This session's statistics: catches, per rarity / species, kept, dropped, best fish, catches per 5 minutes."""
    return {"n": 0, "rar": {}, "sp": {}, "kept": 0, "dropped": 0, "best": None, "tl": []}


_SIZES = r"(?:Tiny|Small|Medium|Large|Huge|Giant|Massive)"
_RARS = ("Common", "Uncommon", "Rare", "Epic", "Legendary", "Mythic", "Exotic")


def parse_fish(name):
    """'Medium Common Atlantic Menhaden (0.7lb)' -> ('Common', 0.7, 'Atlantic Menhaden')."""
    name = name or ""
    m = re.search(r"\b(" + "|".join(_RARS) + r")\b", name, re.I)
    rar = m.group(1).title() if m else None
    w = re.search(r"\(\s*([\d.]+)\s*lb", name)
    try:
        lb = float(w.group(1)) if w else None
    except ValueError:
        lb = None
    sp = re.sub(r"\(.*?\)", "", name).strip()
    sp = re.sub(r"^(an?\s+)?(" + _SIZES + r"\s+)?((" + "|".join(_RARS) + r")\s+)?", "", sp, flags=re.I).strip()
    return rar, lb, (sp[:60] or None)


# ------------------------------------------------------------------ session
class Session:
    def __init__(self, data_dir, web_dir, relay=DEFAULT_RELAY, push=True, app_version="", claim=None, live=None):
        self.app_version = app_version
        self.data_dir_ = data_dir
        _LOG_DIR[0] = data_dir
        self.claim = claim                    # registry check: claim(fingerprint, owner_hash, release=False)
        self.stats_path = os.path.join(data_dir, "stats.json")
        self.csv_path = os.path.join(data_dir, "trips.csv")
        self.web_dir = web_dir
        self.push_enabled = push
        self.history = self._load()
        self.code = None
        self.key = None
        self.started = None
        self.trips, self.events, self.live = [], [], {}
        self.lock = threading.Lock()
        self.pub = Publisher(relay)
        self.pub.start()
        self.tg = Telegram()
        self.tg.start()
        self.push_service = "ntfy"           # ntfy / Telegram / Both
        self.server = None
        self._last_snapshot = 0
        # live session to your website: live(fp, owner_hash, blob) -> (ok, reason); latest snapshot only
        self.live_put = live
        self.live_status = {"ok": None, "t": 0, "reason": None}
        self._live_blob = None
        self._live_ev = threading.Event()
        if live:
            threading.Thread(target=self._live_loop, daemon=True).start()

    # ---------------------------------------------------------- persistence (local only)
    def _load(self):
        try:
            with open(self.stats_path) as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self):
        with open(self.stats_path, "w") as f:
            json.dump(self.history, f, indent=1)
        cols = ["date", "minutes", "earned", "offer_price", "distance", "unit", "profile"]
        with open(self.csv_path, "w") as f:
            f.write(",".join(cols) + "\n")
            for t in self.history:
                f.write(",".join(str(t.get(c, "")).replace(",", " ") for c in cols) + "\n")

    # ---------------------------------------------------------- lifecycle
    @property
    def active(self):
        return self.code is not None

    # ---------------------------------------------------------- permanent code (until you refresh it)
    @property
    def code_path(self):
        return os.path.join(self.data_dir_, "session_code.json")

    def _saved_code(self):
        try:
            with open(self.code_path) as f:
                d = json.load(f)
            c = norm(d.get("code", ""))
            owner = d.get("owner") or secrets.token_hex(32)
            return (f"{c[:5]}-{c[5:]}" if len(c) == CODE_LEN else None), owner
        except (OSError, ValueError, AttributeError):
            return None, secrets.token_hex(32)

    def _save_code(self, code, owner):
        try:
            with open(self.code_path, "w") as f:
                json.dump({"code": code, "owner": owner}, f)
            os.chmod(self.code_path, 0o600)
        except OSError:
            pass

    @staticmethod
    def fingerprint(code):
        return hashlib.sha256(("chcode|" + norm(code)).encode()).hexdigest()

    def _claimed(self, code, owner):
        """Pick a code nobody else is using (registry on your website). Offline: keep it, check next time."""
        if not self.claim:
            return code
        for _ in range(8):
            r = self.claim(self.fingerprint(code), hashlib.sha256(owner.encode()).hexdigest())
            if r is not False:                    # ours (True) or couldn't check (None)
                return code
            code = new_code()                     # someone else has this one: try another
        return code

    def owner_hash(self):
        return hashlib.sha256(self._saved_code()[1].encode()).hexdigest()

    def decrypt_for(self, code, text):
        try:
            return decrypt(derive_key(code), text) if (AESGCM and text) else None
        except Exception:
            return None

    def saved_code(self):
        return self._saved_code()[0]

    def encrypt_for(self, code, obj):
        return encrypt(derive_key(code), obj) if AESGCM else None

    def start(self, refresh=False):
        code, owner = self._saved_code()
        if refresh and code and self.claim:
            self.claim(self.fingerprint(code), hashlib.sha256(owner.encode()).hexdigest(), True)   # release old
        self.previous_code = code if refresh else None
        if refresh or not code:
            code = new_code()
        code = self._claimed(code, owner)
        self._save_code(code, owner)
        self.code = code
        self.key = derive_key(self.code) if AESGCM else None
        self.started = time.time()
        self.trips, self.events, self.catches = [], [], []
        self.agg = new_agg()
        self.event("Session started", "Your session is live.", tags=["green_circle"])
        return self.code

    def stop(self):
        if not self.active:
            return
        s = self.summary()
        self.event("Session ended", f"{s['trips']} trips, ${s['earned']:,.0f} in {s['minutes']:.0f} min.",
                   tags=["checkered_flag"], ended=True)
        self.code = self.key = None

    # ---------------------------------------------------------- data
    def summary(self):
        mins = (time.time() - self.started) / 60 if self.started else 0
        earned = sum(t.get("earned") or 0 for t in self.trips)
        return {"trips": len(self.trips), "earned": earned, "minutes": mins,
                "per_hour": earned / (mins / 60) if mins > 1 else 0,
                "distance": sum(t.get("distance") or 0 for t in self.trips)}

    def add_catch(self, name, kept=None):
        """A fish was caught (shown in the phone dashboard's catch list and session statistics)."""
        now = time.time()
        c = {"t": round(now), "name": _txt(name or "a fish", 60),
             "kept": None if kept is None else bool(kept)}
        rar, lb, sp = parse_fish(c["name"])
        if rar:
            c["r"] = rar
        if lb is not None:
            c["lb"] = lb
        with self.lock:
            self.catches = (getattr(self, "catches", []) + [c])[-50:]
            a = getattr(self, "agg", None) or new_agg()
            self.agg = a
            a["n"] += 1
            if rar:
                a["rar"][rar] = a["rar"].get(rar, 0) + 1
            if sp:
                a["sp"][sp] = a["sp"].get(sp, 0) + 1
                if len(a["sp"]) > 40:                       # keep the 40 most caught
                    a["sp"] = dict(sorted(a["sp"].items(), key=lambda kv: -kv[1])[:40])
            if kept is True:
                a["kept"] += 1
            elif kept is False:
                a["dropped"] += 1
            if lb is not None and (a["best"] is None or lb > a["best"]["lb"]):
                a["best"] = {"name": c["name"], "lb": lb, "t": c["t"]}
            b = int(max(0, now - (self.started or now)) // 300)     # catches per 5 minutes of the session
            if b < 288:
                a["tl"] += [0] * (b + 1 - len(a["tl"]))
                a["tl"][b] += 1
        self.snapshot()

    def add_trip(self, trip):
        with self.lock:
            self.trips.append(trip)
            self.history.append(trip)
            self._save()
        e = trip.get("earned")
        msg = (f"+${e:,.0f}" if e is not None else "Delivered") + f" in {trip['minutes']:.0f} min"
        if trip.get("distance"):
            msg += f" ({trip['distance']} {trip.get('unit', '')})"
        self.event("Delivered", msg, tags=["moneybag"])

    def update_live(self, **kw):
        allowed = {
            "state": _txt(kw.get("state"), 40), "detail": _txt(kw.get("detail"), 120),
            "load": _num(kw.get("load"), 2, 0, 1), "fuel": _num(kw.get("fuel"), 2, 0, 1),
            "speed": _num(kw.get("speed"), 0, 0, 300), "offer": clean_offer(kw.get("offer")),
            "driving": bool(kw.get("driving")),
            # fishing
            "mode": "fishing" if kw.get("mode") == "fishing" else "trucking",
            "caught": _num(kw.get("caught"), 0, 0, 1e6), "escaped": _num(kw.get("escaped"), 0, 0, 1e6),
            "dropped": _num(kw.get("dropped"), 0, 0, 1e6), "per_hour": _num(kw.get("per_hour"), 0, 0, 1e5),
            "last_fish": _txt(kw.get("last_fish"), 60), "inv_used": _num(kw.get("inv_used"), 0, 0, 1e6),
            "inv_total": _num(kw.get("inv_total"), 0, 0, 1e6), "tension": _num(kw.get("tension"), 2, 0, 2),
            "progress": _num(kw.get("progress"), 2, 0, 2),
            "mood": kw.get("mood") if kw.get("mood") in ("reel", "warn", "run") else None,
        }
        with self.lock:
            self.live = allowed
        if self.active:
            now = time.time()
            if now - getattr(self, "_last_live", 0) > 2.5:     # your website: every few seconds
                self._last_live = now
                self.snapshot(relay=self.relay_due(now))

    def event(self, title, message, tags=None, priority=3, ended=False, push=True):
        e = {"t": round(time.time()), "title": _txt(title, 40), "message": _txt(message, 140)}
        with self.lock:
            self.events = (self.events + [e])[-50:]
        if self.push_enabled and push:
            if self.code and self.push_service in ("ntfy", "Both"):
                self.pub.send(push_topic(self.code), e["message"],
                              {"Title": f"CH Fishing: {e['title']}", "Tags": ",".join(tags or []),
                               "Priority": str(priority)})
            if self.push_service in ("Telegram", "Both"):
                self.tg.send(e["title"], e["message"], priority)
        if self.code:
            self.snapshot(ended=ended, relay=self.relay_due(time.time()) or ended)

    def test_push(self, report):
        """
        Sends a test alert to the service(s) you picked and calls report(results) once every one has answered:
        results = {"ntfy": (ok, reason), "Telegram": (ok, reason)}. Works without starting fishing: ntfy uses your
        session code (or the one saved from last time).
        """
        want = {"ntfy": ["ntfy"], "Telegram": ["Telegram"], "Both": ["ntfy", "Telegram"]}.get(self.push_service, ["ntfy"])
        results, lock = {}, threading.Lock()

        def done(name):
            def cb(ok, reason):
                with lock:
                    results[name] = (bool(ok), reason)
                    if len(results) == len(want):
                        report(dict(results))
            return cb
        for name in want:
            if name == "Telegram":
                if not self.tg.ready():
                    done(name)(False, "not connected - press Connect above")
                else:
                    self.tg.send("Test", "Notifications are working.", 4, done=done(name))
            else:
                code = self.code or self.saved_code()
                if not code:
                    done(name)(False, "no session code yet - start fishing once")
                else:
                    self.pub.send(push_topic(code), "Notifications are working.",
                                  {"Title": "CH Fishing: Test", "Tags": "bell", "Priority": "4"}, done=done(name))
        return want

    def push_status(self):
        """(state, text) of the phone alerts, for the service you picked."""
        if self.push_service == "Telegram":
            return self.tg.status()
        if self.push_service == "Both":
            a, b = self.tg.status(), self.pub.status()
            bad = next((x for x in (a, b) if x[0] in ("error", "limited")), None)
            return bad or (a if a[0] == "ok" else b)
        return self.pub.status()

    def relay_due(self, now):
        """
        The encrypted backup copy on ntfy is only for when your website can't be reached: ntfy.sh's free tier allows
        about 250 messages a day, and every backup copy used to eat into the allowance your phone alerts need.
        """
        ls = getattr(self, "live_status", {}) or {}
        if self.live_put and ls.get("ok") is not False:
            return False                     # your website is getting the live session (or still connecting)
        return now - self._last_snapshot > 300

    def state(self, ended=False):
        with self.lock:
            return {"v": 1, "app": self.app_version, "started": _num(self.started, 0, 0, 1e11), "now": round(time.time()),
                    "ended": ended or not self.active, "summary": {k: _num(v, 1) for k, v in self.summary().items()},
                    "live": dict(self.live), "trips": [clean_trip(t) for t in self.trips[-30:]],
                    "events": list(self.events[-20:]), "catches": list(getattr(self, "catches", [])[-30:]),
                    "agg": json.loads(json.dumps(getattr(self, "agg", None) or new_agg())),
                    "stats_t": getattr(self, "stats_t", 0)}

    def snapshot(self, ended=False, relay=True):
        """Encrypted session state to the dashboard: to your website (every few seconds) and, less often, to the
        ntfy relay as a fallback."""
        if self.code and self.key:
            st = self.state(ended)
            st["trips"], st["events"] = st["trips"][-10:], st["events"][-10:]
            st["catches"] = st.get("catches", [])[-30:]
            blob = encrypt(self.key, st)
            if self.live_put:
                self._live_blob = (self.fingerprint(self.code), self.owner_hash(), blob)
                self._live_ev.set()
            if relay:
                self._last_snapshot = time.time()
                self.pub.send(data_topic(self.code), blob, kind=Publisher.DATA)

    def push_stats(self, obj):
        """
        Your all-time statistics, sent to your website straight after a catch (encrypted with your code) so the
        dashboard's statistics are live. Only the newest copy is kept; the dashboard fetches it only when it changed.
        """
        if not (self.code and self.key and self.live_put):
            return
        obj = dict(obj)
        obj["updated"] = round(time.time(), 1)
        blob = encrypt(self.key, obj)
        if blob and len(blob) < 120000:
            self._stats_blob = (self.fingerprint(self.code), self.owner_hash(), blob, obj["updated"])
            self._live_ev.set()

    def _live_loop(self):
        """Sends the newest snapshot (and stats) to your website, one at a time, never blocking the app."""
        while True:
            self._live_ev.wait()
            self._live_ev.clear()
            stats, self._stats_blob = getattr(self, "_stats_blob", None), None
            if stats:
                try:
                    ok, _why = self.live_put(*stats[:3], slot="stats")
                except TypeError:                 # very old website helper without slots
                    ok = False
                except Exception:  # noqa: BLE001
                    ok = False
                if ok:
                    self.stats_t = stats[3]
                    self.snapshot()               # tell the dashboard there are new stats
                time.sleep(1.0)
            item, self._live_blob = self._live_blob, None
            if not item:
                continue
            try:
                ok, why = self.live_put(*item)
            except Exception as e:  # noqa: BLE001
                ok, why = False, type(e).__name__
            self.live_status = {"ok": ok, "t": time.time(), "reason": why}
            time.sleep(1.0)

    # ---------------------------------------------------------- local Wi-Fi server
    def serve(self):
        sess = self

        class H(BaseHTTPRequestHandler):
            server_version = "hc"
            sys_version = ""

            def log_message(self, *a):          # never log requests or IP addresses
                pass

            def _deny(self, code=404):
                self.send_response(code)
                for k, v in SECURITY_HEADERS.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _private_client(self):
                try:
                    ip = ipaddress.ip_address(self.client_address[0])
                    return ip.is_private or ip.is_loopback or ip.is_link_local
                except ValueError:
                    return False

            def do_GET(self):
                if not self._private_client():
                    return self._deny(403)
                url = urllib.parse.urlsplit(self.path)
                if url.path == "/api/state":
                    q = urllib.parse.parse_qs(url.query)
                    given = norm(q.get("code", [""])[0])
                    if not sess.code or not hmac.compare_digest(given, norm(sess.code)):
                        return self._deny(404)
                    body, ctype = json.dumps(sess.state(), default=_plain).encode(), "application/json"
                elif url.path in WEB_FILES:
                    name, ctype = WEB_FILES[url.path]
                    try:
                        with open(os.path.join(sess.web_dir, name), "rb") as f:
                            body = f.read()
                    except OSError:
                        return self._deny(404)
                else:
                    return self._deny(404)
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in SECURITY_HEADERS.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_HEAD(self):
                return self._deny(405)

            do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD

        class Srv(ThreadingHTTPServer):
            def server_bind(self):                   # skip the reverse-DNS name lookup (can hang for a minute)
                import socketserver
                socketserver.TCPServer.server_bind(self)
                self.server_name, self.server_port = "localhost", self.server_address[1]

        try:
            self.server = Srv(("0.0.0.0", PORT), H)
        except OSError:
            return None
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return f"http://{lan_ip()}:{PORT}/"

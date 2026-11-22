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
import secrets
import socket
import threading
import time
import urllib.parse
import urllib.request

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
    """Sends messages to the relay in the background so driving never waits on the network."""

    def __init__(self, relay):
        super().__init__(daemon=True)
        self.relay = relay.rstrip("/")
        self.q = queue.Queue(maxsize=200)
        self.last_error = None

    def send(self, topic, body, headers=None):
        try:
            self.q.put_nowait((topic, body, headers or {}))
        except queue.Full:
            pass

    def run(self):
        while True:
            topic, body, headers = self.q.get()
            if not self.relay.startswith("https://"):
                self.last_error = "relay must use https://"
                continue
            url = f"{self.relay}/{urllib.parse.quote(topic)}"
            for attempt in range(3):
                try:
                    h = {"Content-Type": "text/plain; charset=utf-8", "User-Agent": "hc-driver"}
                    h.update(headers)
                    req = urllib.request.Request(url, data=body.encode(), headers=h, method="POST")
                    net.urlopen(req, timeout=8).read(256)
                    self.last_error = None
                    break
                except Exception as e:
                    self.last_error = type(e).__name__
                    time.sleep(2 * (attempt + 1))


# ------------------------------------------------------------------ session
class Session:
    def __init__(self, data_dir, web_dir, relay=DEFAULT_RELAY, push=True, app_version="", claim=None, live=None):
        self.app_version = app_version
        self.data_dir_ = data_dir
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
        """A fish was caught (shown in the phone dashboard's catch list)."""
        c = {"t": round(time.time()), "name": _txt(name or "a fish", 60),
             "kept": None if kept is None else bool(kept)}
        with self.lock:
            self.catches = (getattr(self, "catches", []) + [c])[-50:]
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
        }
        with self.lock:
            self.live = allowed
        if self.active:
            now = time.time()
            if now - getattr(self, "_last_live", 0) > 2.5:     # your website: every few seconds
                self._last_live = now
                self.snapshot(relay=now - self._last_snapshot > 30)   # ntfy relay: every 30 s (its daily limit)

    def event(self, title, message, tags=None, priority=3, ended=False, push=True):
        e = {"t": round(time.time()), "title": _txt(title, 40), "message": _txt(message, 140)}
        with self.lock:
            self.events = (self.events + [e])[-50:]
        if self.code and self.push_enabled and push:
            self.pub.send(push_topic(self.code), e["message"],
                          {"Title": f"CH Fishing: {e['title']}", "Tags": ",".join(tags or []),
                           "Priority": str(priority)})
        if self.code:
            self.snapshot(ended=ended)

    def state(self, ended=False):
        with self.lock:
            return {"v": 1, "app": self.app_version, "started": _num(self.started, 0, 0, 1e11), "now": round(time.time()),
                    "ended": ended or not self.active, "summary": {k: _num(v, 1) for k, v in self.summary().items()},
                    "live": dict(self.live), "trips": [clean_trip(t) for t in self.trips[-30:]],
                    "events": list(self.events[-20:]), "catches": list(getattr(self, "catches", [])[-30:])}

    def snapshot(self, ended=False, relay=True):
        """Encrypted session state to the dashboard: to your website (every few seconds) and, less often, to the
        ntfy relay as a fallback."""
        if self.code and self.key:
            st = self.state(ended)
            st["trips"], st["events"] = st["trips"][-10:], st["events"][-8:]
            st["catches"] = st.get("catches", [])[-8:]
            blob = encrypt(self.key, st)
            if self.live_put:
                self._live_blob = (self.fingerprint(self.code), self.owner_hash(), blob)
                self._live_ev.set()
            if relay:
                self._last_snapshot = time.time()
                self.pub.send(data_topic(self.code), blob)

    def _live_loop(self):
        """Sends the newest snapshot to your website (at most one at a time, never blocks the app)."""
        while True:
            self._live_ev.wait()
            self._live_ev.clear()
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

        try:
            self.server = ThreadingHTTPServer(("0.0.0.0", PORT), H)
        except OSError:
            return None
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return f"http://{lan_ip()}:{PORT}/"

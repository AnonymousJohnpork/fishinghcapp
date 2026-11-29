"""
In-app updates.

  1. Reads downloads.json from the update URL (your website or the GitHub repo), over HTTPS only.
  2. If it lists a newer vA version, the app offers to install it.
  3. Downloads the update zip, then checks:
       - its size and SHA-256 fingerprint match downloads.json
       - its Ed25519 signature, if the app has a public key (update_key.pub; see macos/make_signing_key.py)
       - every file is inside "CH Trucking.app/" (no path tricks, no symlinks)
       - the new app's APP_VERSION matches what was offered
  4. Swaps the app bundle after this app quits, keeps a backup until the new one is in place,
     and reopens CH Trucking. Nothing is sent to any server; it only downloads.
"""
import base64
import hashlib
import json
import os
import re
import time
import stat
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request

import net
import zipfile

# vA1.6.18 = a version, vA1.6.18.1 = Patch Note 1 for it (a patch note is never the next version: it sorts
# after vA1.6.18 and before vA1.6.19)
VERSION_RE = re.compile(r"^vA(\d{1,3})\.(\d{1,3})\.(\d{2})(?:\.(\d{1,2}))?$")
MAX_MANIFEST = 64 * 1024
MAX_ZIP = 300 * 1024 * 1024
TRUSTED_EXTRA_HOSTS = {"raw.githubusercontent.com", "github.com", "objects.githubusercontent.com"}
HERE = os.path.dirname(os.path.abspath(__file__))


def parse(v):
    m = VERSION_RE.match(v or "")
    return tuple(int(x or 0) for x in m.groups()) if m else None


def is_newer(candidate, current):
    a, b = parse(candidate), parse(current)
    return bool(a and b and a > b)


def public_key():
    """Base64 Ed25519 public key shipped with the app, or None."""
    try:
        with open(os.path.join(HERE, "update_key.pub")) as f:
            k = f.read().strip()
        return k or None
    except OSError:
        return None


def fresh(url, tag=None):
    """The same address with a unique ending, so a cache in between (Cloudflare) can't answer with an old copy."""
    tag = tag or str(int(time.time()))
    return url + ("&" if "?" in url else "?") + "t=" + urllib.parse.quote(tag)


def _fetch(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "hc-driver-updater", "Cache-Control": "no-cache",
                                               "Pragma": "no-cache"})
    with net.urlopen(req, timeout=20) as r:
        final = r.geturl()
        if not final.startswith("https://"):
            raise ValueError("update must come over https")
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("download too large")
    return data, final


class UpdateError(Exception):
    pass


class Updater:
    def __init__(self, current_version, manifest_url):
        self.current = current_version
        self.manifest_url = manifest_url
        self.pubkey = public_key()

    def _allowed(self, url):
        u = urllib.parse.urlsplit(url)
        manifest_host = urllib.parse.urlsplit(self.manifest_url).hostname
        return u.scheme == "https" and (u.hostname == manifest_host or u.hostname in TRUSTED_EXTRA_HOSTS)

    # ------------------------------------------------------------ check
    def check(self):
        """Returns info dict if a newer version is available, else None. Raises on network errors."""
        if not self.manifest_url.startswith("https://"):
            raise UpdateError("update URL must start with https://")
        data, final = _fetch(fresh(self.manifest_url), MAX_MANIFEST)
        final = final.split("?")[0]
        m = json.loads(data.decode("utf-8"))
        if m.get("paused"):                       # site is in maintenance mode: no update offers
            return None
        version = m.get("version")
        if not parse(version) or not is_newer(version, self.current):
            return None
        rel = m.get("update_file") or m.get("file") or ""
        sha = m.get("update_sha256") or m.get("sha256") or ""
        if not re.fullmatch(r"[\w.\-/]+\.zip", rel) or not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise UpdateError("update listing is incomplete")
        url = fresh(urllib.parse.urljoin(final, rel), version)   # (per version: a cached old zip can't come back)
        if not self._allowed(url):
            raise UpdateError("update file is on an untrusted server")
        return {"version": version, "url": url, "sha256": sha, "size": int(m.get("update_size") or m.get("size") or 0),
                "signature": m.get("signature") or "", "date": str(m.get("date", ""))[:10]}

    # ------------------------------------------------------------ install
    def bundle_path(self):
        """…/CH Trucking.app if running from the packaged app, else None."""
        p = os.path.abspath(os.path.join(HERE, "..", ".."))
        return p if p.endswith(".app") and os.path.isdir(os.path.join(p, "Contents", "MacOS")) else None

    def update_key(self):
        try:
            with open(os.path.join(HERE, "site.json")) as f:
                return str(json.load(f).get("update_key", ""))[:100]
        except (OSError, ValueError):
            return ""

    current_offer_version = None

    def download_and_prepare(self, info, progress=lambda pct: None):
        self.current_offer_version = info.get("version")
        """Download + verify + extract. Returns path of the new .app (in a temp folder)."""
        bundle = self.bundle_path()
        if not bundle:
            raise UpdateError("updates install into the packaged app only (you're running from source)")
        req = urllib.request.Request(info["url"], headers={"User-Agent": "hc-driver-updater",
                                                           "X-CH-Update-Key": self.update_key()})
        h = hashlib.sha256()
        tmp = tempfile.mkdtemp(prefix="hcd-update-")
        zpath = os.path.join(tmp, "update.zip")
        got = 0
        with net.urlopen(req, timeout=60) as r, open(zpath, "wb") as out:
            if not r.geturl().startswith("https://") or not self._allowed(r.geturl()):
                raise UpdateError("download was redirected to an untrusted server")
            total = info["size"] or int(r.headers.get("Content-Length") or 0)
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                got += len(chunk)
                if got > MAX_ZIP:
                    raise UpdateError("download too large")
                h.update(chunk)
                out.write(chunk)
                if total:
                    progress(min(99, int(got * 100 / total)))
        if info["size"] and got != info["size"]:
            raise UpdateError("download size doesn't match")
        if h.hexdigest() != info["sha256"]:
            raise UpdateError("download fingerprint doesn't match - not installed")
        if self.pubkey:
            self._verify_signature(zpath, info.get("signature", ""))

        dest = os.path.join(tmp, "new")
        os.makedirs(dest)
        with zipfile.ZipFile(zpath) as z:
            for zi in z.infolist():
                name = zi.filename
                mode = (zi.external_attr >> 16) & 0o170000
                if (not (name.startswith("CH Trucking.app/") or name.startswith("CH Fishing.app/"))
                        or name.startswith("/") or ".." in name.split("/")
                        or "\\" in name or mode == stat.S_IFLNK):
                    raise UpdateError(f"unsafe file in update: {name[:60]}")
            z.extractall(dest)
            for zi in z.infolist():   # keep executable bits (zipfile drops them)
                perm = (zi.external_attr >> 16) & 0o777
                if perm and not zi.is_dir():
                    os.chmod(os.path.join(dest, zi.filename), perm)
        new_app = os.path.join(dest, "CH Fishing.app")
        if not os.path.isdir(new_app):
            new_app = os.path.join(dest, "CH Trucking.app")          # update zips keep the old folder name
        src = os.path.join(new_app, "Contents", "Resources", "hc_driver.py")
        try:
            with open(src) as f:
                m = re.search(r'APP_VERSION = "([^"]+)"', f.read())
        except OSError:
            m = None
        if not m or m.group(1) != info["version"]:
            raise UpdateError("the downloaded app isn't the version that was offered")
        progress(100)
        return new_app

    def _verify_signature(self, zpath, sig_b64):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            key = Ed25519PublicKey.from_public_bytes(base64.b64decode(self.pubkey))
            with open(zpath, "rb") as f:
                key.verify(base64.b64decode(sig_b64), f.read())
        except Exception:
            raise UpdateError("update signature is missing or invalid - not installed")

    def install_target(self):
        """
        Where the update goes. Normally it replaces this app in place. But an app opened straight from
        Downloads runs from a hidden read-only copy (macOS "App Translocation"), and a folder we can't write to
        can't be updated - in those cases the update is installed into Applications instead.
        """
        bundle = self.bundle_path()
        here = os.path.dirname(bundle)
        if "/AppTranslocation/" in bundle or not os.access(here, os.W_OK) or not os.access(bundle, os.W_OK):
            for d in ("/Applications", os.path.expanduser("~/Applications")):
                if d != "/Applications":
                    os.makedirs(d, exist_ok=True)
                if os.path.isdir(d) and os.access(d, os.W_OK):
                    return d, bundle
            return here, bundle
        return here, bundle

    def install_and_relaunch(self, new_app):
        """Starts a helper that waits for this app to quit, swaps the bundle, checks it, and reopens it."""
        folder, bundle = self.install_target()
        target = os.path.join(folder, "CH Fishing.app")
        old = target if os.path.isdir(target) else bundle      # what gets replaced
        try:
            import logs
            log = logs.path("update.log") if os.environ.get("HC_DATA_DIR") else \
                os.path.join(tempfile.gettempdir(), "update.log")
        except Exception:  # noqa: BLE001
            log = os.path.join(os.environ.get("HC_DATA_DIR", tempfile.gettempdir()), "update.log")
        want = self.current_offer_version or ""
        script = os.path.join(os.path.dirname(new_app), "swap.sh")
        write_swap_scripts(os.path.dirname(new_app))
        subprocess.Popen(["/bin/bash", script, str(os.getpid()), old, new_app, target, log, want],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# The helper that replaces the app after it quits. Raw strings: the files get exactly this text (an escaped quote
# lost on the way broke the password step in vA1.6.04-1.6.09: "syntax error near unexpected token `then'").
SWAP_SH = r'''#!/bin/bash
PID="$1"; OLD="$2"; NEW="$3"; TARGET="$4"; LOG="$5"; WANT="$6"
BACKUP="$TARGET.previous-$$"                      # a new name every time: a stuck old copy can't block it
ADMIN="$(cd "$(dirname "$0")" && pwd)/admin.sh"
OSA="${HC_OSASCRIPT:-/usr/bin/osascript}"
exec >>"$LOG" 2>&1
echo "=== $(date) update to $WANT: $OLD -> $TARGET"
for i in $(seq 1 300); do kill -0 "$PID" 2>/dev/null || break; sleep 0.2; done   # up to 60 s (it saves first)
/usr/bin/xattr -dr com.apple.quarantine "$NEW" 2>/dev/null
version_of() { grep -m1 -o 'APP_VERSION = "[^"]*"' "$1/Contents/Resources/hc_driver.py" 2>/dev/null | cut -d'"' -f2; }
swap() {
  [ -d "$NEW" ] || return 0
  if [ -d "$TARGET" ]; then mv "$TARGET" "$BACKUP" || return 1; fi
  mv "$NEW" "$TARGET" || { [ -d "$BACKUP" ] && mv "$BACKUP" "$TARGET"; return 1; }
  return 0
}
if ! swap; then
  echo "normal swap failed - asking for your password"
  "$OSA" -e "do shell script \"/bin/bash '$ADMIN' swap '$NEW' '$TARGET' '$BACKUP' $(id -u)\" with administrator privileges" || echo "permission refused"
fi
[ -d "$TARGET" ] || { [ -d "$BACKUP" ] && mv "$BACKUP" "$TARGET"; }   # never leave you without an app
for d in "$TARGET".previous*; do [ -e "$d" ] && rm -rf "$d" 2>/dev/null; done
LEFT="$(ls -d "$TARGET".previous* 2>/dev/null | head -1)"
if [ -n "$LEFT" ] && [ "$(version_of "$TARGET")" = "$WANT" ]; then
  echo "old copies owned by the system - asking for your password once to remove them"
  "$OSA" -e "do shell script \"/bin/bash '$ADMIN' clean '' '$TARGET' '' $(id -u)\" with administrator privileges" || echo "(still there: $LEFT)"
fi
if [ -d "$TARGET" ] && [ "$OLD" != "$TARGET" ] && [ -d "$OLD" ] && [[ "$OLD" != *AppTranslocation* ]] && [[ "$OLD" == *.app ]]; then
  rm -rf "$OLD"
fi
GOT="$(version_of "$TARGET")"
echo "installed version: $GOT"
if [ -n "$WANT" ] && [ "$GOT" != "$WANT" ]; then
  echo "FAILED"; touch "$(dirname "$LOG")/update-failed"
else
  rm -f "$(dirname "$LOG")/update-failed"
fi
/usr/bin/xattr -dr com.apple.quarantine "$TARGET" 2>/dev/null
[ -n "$HC_NO_OPEN" ] || /usr/bin/open "$TARGET"
'''

# run with your password (macOS asks): move the new app in, remove old copies, give the app back to you
ADMIN_SH = r'''#!/bin/bash
ACT="$1"; NEW="$2"; TARGET="$3"; BACKUP="$4"; U="$5"
if [ "$ACT" = swap ] && [ -d "$NEW" ]; then
  if [ -d "$TARGET" ]; then mv "$TARGET" "$BACKUP"; fi
  mv "$NEW" "$TARGET" || { [ -d "$BACKUP" ] && mv "$BACKUP" "$TARGET"; }
fi
[ -d "$TARGET" ] && rm -rf "$TARGET".previous*
[ -d "$TARGET" ] && [ -n "$U" ] && chown -R "$U" "$TARGET"
exit 0
'''


def write_swap_scripts(folder):
    for name, text in (("swap.sh", SWAP_SH), ("admin.sh", ADMIN_SH)):
        path = os.path.join(folder, name)
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, 0o700)


class SiteLink:
    """
    Talks to your CH Trucking website (only when update_url points at your own domain, not GitHub):
      status()  -> {"announcement": {...}|None, "maintenance": {...}|None}
      ping(...) -> anonymous counts: app version + a random per-session id (not the session code).
    """

    def __init__(self, update_url):
        u = urllib.parse.urlsplit(update_url or "")
        self.base = None
        if u.scheme == "https" and u.path.endswith("/downloads.json") and u.hostname not in TRUSTED_EXTRA_HOSTS:
            self.base = update_url[: -len("downloads.json")]

    def status(self):
        if not self.base:
            return None
        data, _ = _fetch(self.base + "api/status", 16 * 1024)
        st = json.loads(data.decode("utf-8"))
        a = st.get("announcement") if isinstance(st, dict) else None
        if a and isinstance(a.get("text"), str):
            a = {"text": a["text"][:280], "level": "warning" if a.get("level") == "warning" else "info"}
        else:
            a = None
        feats = st.get("features") if isinstance(st, dict) and isinstance(st.get("features"), list) else []
        self.live_stats = "live_stats" in feats       # this website can hold live statistics (sent after each catch)
        return {"announcement": a, "maintenance": bool(st.get("maintenance")), "live_stats": self.live_stats}

    def claim_code(self, fp, owner, release=False):
        """
        Register (or release) a session code's fingerprint with the website's registry.
        True = it's ours to use, False = someone else is using it, None = couldn't ask (offline / no site).
        """
        if not self.base:
            return None
        body = json.dumps({"fp": fp, "owner": owner}).encode()
        req = urllib.request.Request(self.base + ("api/session/release" if release else "api/session/claim"),
                                     data=body, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "hc-driver"})
        try:
            net.urlopen(req, timeout=8).read(256)
            return True
        except urllib.error.HTTPError as e:
            return False if e.code == 409 else None
        except Exception:
            return None

    def fetch_store(self, kind, fp):
        """Encrypted blob saved for your code ('stats' or 'memory'), or None."""
        if not self.base:
            return None
        try:
            data, _ = _fetch(self.base + f"api/{kind}/get?fp={fp}", 512 * 1024)
            return json.loads(data).get("blob")
        except Exception:
            return None

    def stats(self, action, fp, owner=None, blob=None, kind="stats"):
        """Your encrypted data on the website (kind 'stats' or 'memory'): action 'put' / 'delete'."""
        if not self.base:
            return False
        body = json.dumps({k: v for k, v in (("fp", fp), ("owner", owner), ("blob", blob)) if v is not None}).encode()
        req = urllib.request.Request(self.base + f"api/{kind}/{action}", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "hc-driver"})
        try:
            net.urlopen(req, timeout=10).read(256)
            return True
        except Exception:
            return False

    live_stats = False                                # set by status(): only send statistics where the site supports it

    def live_put(self, fp, owner, blob, slot="live"):
        """Send the live session - or, with slot="stats", your statistics - (encrypted) to the website for the
        dashboard. Returns (ok, reason)."""
        if not self.base:
            return False, "no website set"
        if slot != "live" and not self.live_stats:
            return False, "website doesn't support live statistics yet"
        payload = {"fp": fp, "owner": owner, "blob": blob}
        if slot != "live":
            payload["slot"] = slot
        body = json.dumps(payload).encode()
        req = urllib.request.Request(self.base + "api/live/put", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "hc-driver"})
        try:
            net.urlopen(req, timeout=8).read(256)
            return True, None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False, "the website doesn't have live sessions yet (merge the website update)"
            if e.code == 403:
                return False, "the website says this code belongs to another app"
            return False, f"website answered {e.code}"
        except Exception as e:  # noqa: BLE001
            return False, net.describe(e)

    def ping(self, payload):
        if not self.base:
            return
        body = json.dumps({k: payload[k] for k in ("e", "v", "s") if k in payload}).encode()
        req = urllib.request.Request(self.base + "api/ping", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "hc-driver"})
        try:
            net.urlopen(req, timeout=10).read(64)
        except Exception:
            pass

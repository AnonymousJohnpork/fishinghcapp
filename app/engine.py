"""
Engine mode: the fishing side of CH Fishing running without its own windows, inside the native Mac app (vB).

The native app (Swift) shows the small panel, the on-screen statistics, the Dock icon and the menu-bar fish, and
keeps secrets in the macOS Keychain. This Python side does the fishing exactly as in the vA app and talks to the
native app over a private local socket (a file only your user can open), one JSON message per line:

  engine -> app   {"type": "state", ...}      ~10 times a second: what the panel / statistics show
                  {"type": "bar", "on", "v", "mood", "at"}   every new tension reading while reeling (up to
                                                             60x a second), so the native bar moves smoothly
                  {"type": "secret", "key", "value"}   a secret you typed in the full window -> Keychain
                  {"type": "hello", "version", "engine_version"}
  app -> engine   {"cmd": "start" | "stop" | "manual" | "show_full" | "hide_full" | "quit" | "ping" | "keychain_ok"}
                  {"cmd": "set_cfg", "key", "value"}     panel / statistics settings from the native app
                  {"cmd": "secret", "key", "value"}      secrets from the Keychain (kept in memory only)
                  {"cmd": "own_rects", "rects": [[x, y, w, h], ...]}   the native windows (never read as game text)
                  {"cmd": "hotkeys", "actions": [...]}   app hotkeys the native app registered with macOS
                  {"cmd": "hotkey", "action"}            one of them was pressed

Nothing here goes over the network.
"""
import json
import os
import stat
import time

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtNetwork import QLocalServer

SECRET_KEYS = ("telegram_token",)                 # kept in the macOS Keychain by the native app, never in config
SETTABLE = {"mini_on_roblox", "mini_pos", "mini_size", "overlay_on", "overlay_pos", "overlay_size",
            "overlay_backdrop", "over_fullscreen"}
MAX_LINE = 64 * 1024
HOTKEY_ACTIONS = ("start", "stop", "hide", "record")
_activity = None


def keep_awake():
    """Opt out of App Nap. The engine has no windows or Dock icon of its own, so macOS would otherwise slow its
    timers down while Roblox is in front: tension readings and key checks would come late and in bursts."""
    global _activity
    if _activity is not None:
        return
    try:
        from Foundation import NSProcessInfo
        user_initiated, latency_critical = 0x00FFFFFF, 0xFF00000000
        _activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            user_initiated | latency_critical, "Reading the fishing panel and your keys")
    except Exception:  # noqa: BLE001
        _activity = False


def enabled():
    return os.environ.get("HC_ENGINE") == "1"


def sock_path():
    p = os.environ.get("HC_ENGINE_SOCK")
    if p:
        return p
    base = os.environ.get("HC_DATA_DIR") or os.path.expanduser("~/Library/Application Support/CH Trucking")
    return os.path.join(base, "engine.sock")


class Bridge(QObject):
    def __init__(self, win, core):
        super().__init__()
        self.win, self.core = win, core
        self.clients, self.bufs = [], {}
        self.has_keychain = False                  # set when the native app says the Keychain holds the secrets
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)        # only your user can connect
        path = sock_path()
        QLocalServer.removeServer(path)
        if not self.server.listen(path):
            raise RuntimeError(f"engine socket: {self.server.errorString()}")
        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
        self.server.newConnection.connect(self._accept)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.publish)
        self.timer.start(100)
        self.bar_timer = QTimer(self)              # the tension bar: every new reading, as it comes
        self.bar_timer.setTimerType(Qt.PreciseTimer)
        self.bar_timer.timeout.connect(self.publish_bar)
        self.bar_timer.start(8)
        self._bar_at, self._bar_on = None, False
        self.last_seen = time.time()
        self.watch = QTimer(self)                  # the native app went away without saying quit: close too
        self.watch.timeout.connect(self._orphan_check)
        self.watch.start(5000)

    # ------------------------------------------------------------------ connection
    def _accept(self):
        while self.server.hasPendingConnections():
            c = self.server.nextPendingConnection()
            self.clients.append(c)
            self.bufs[id(c)] = b""
            c.readyRead.connect(lambda c=c: self._read(c))
            c.disconnected.connect(lambda c=c: self._drop(c))
            self.send({"type": "hello", "version": self.core.APP_VERSION, "pid": os.getpid()}, c)
            for k in SECRET_KEYS:                      # move a secret from the config file to the Keychain
                v = self.win.cfg.get(k) or ""
                if v:
                    self.send({"type": "secret", "key": k, "value": v}, c)
            self.last_seen = time.time()

    def _drop(self, c):
        if c in self.clients:
            self.clients.remove(c)
        self.bufs.pop(id(c), None)
        c.deleteLater()

    def _orphan_check(self):
        if self.clients:
            self.last_seen = time.time()
        elif time.time() - self.last_seen > 60:
            self.win.engine_quit()

    def _read(self, c):
        buf = self.bufs.get(id(c), b"") + bytes(c.readAll())
        if len(buf) > MAX_LINE * 4:
            buf = b""
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            if not line.strip() or len(line) > MAX_LINE:
                continue
            try:
                self.handle(json.loads(line.decode("utf-8")))
            except Exception as e:  # noqa: BLE001
                self.core.log(f"engine: bad message ({e})") if hasattr(self.core, "log") else None
        self.bufs[id(c)] = buf
        self.last_seen = time.time()

    def send(self, obj, only=None):
        data = (json.dumps(obj, separators=(",", ":"), default=str) + "\n").encode("utf-8")
        for c in ([only] if only else list(self.clients)):
            try:
                c.write(data)
                c.flush()
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ commands from the native app
    def handle(self, m):
        w, cmd = self.win, m.get("cmd")
        if cmd == "start":
            w.mini_start()
        elif cmd == "stop":
            w.mini_stop()
        elif cmd == "manual":
            w.toggle_manual()
        elif cmd == "show_full":
            w.engine_show_full()
        elif cmd == "hide_full":
            w.hide()
        elif cmd == "set_hidden":                   # the native panel shown / hidden (F9 does the same)
            w.hidden_mode = bool(m.get("value"))
        elif cmd == "quit":
            w.engine_quit()
        elif cmd == "set_cfg" and m.get("key") in SETTABLE:
            w.set_cfg(m["key"], m.get("value"))
        elif cmd == "secret" and m.get("key") in SECRET_KEYS:
            w.engine_secret(m["key"], str(m.get("value") or "")[:300])
        elif cmd == "own_rects":
            rects = []
            for r in (m.get("rects") or [])[:8]:
                try:
                    x, y, ww, hh = (float(v) for v in r)
                    rects.append((x, y, ww, hh))
                except (TypeError, ValueError):
                    pass
            w.native_rects = rects
        elif cmd == "keychain_ok":                  # the native app stored the secrets: drop them from config
            self.has_keychain = True
            w._secrets = {k: w.cfg.get(k, "") for k in SECRET_KEYS}
            w.save_config()
        elif cmd == "hotkeys":                      # these keys now come from the native app, not from polling
            acts = m.get("actions") or []
            w.native_hotkeys = {a for a in acts if a in HOTKEY_ACTIONS}
        elif cmd == "hotkey" and m.get("action") in HOTKEY_ACTIONS:
            d = getattr(w, "driver", None)
            if d is not None and w.cfg.get("mode") == "Fishing":
                d.hotkey_action(m["action"])
        elif cmd == "ping":
            self.send({"type": "pong", "t": time.time()})

    # ------------------------------------------------------------------ state for the native windows
    def publish_bar(self):
        """Every new tension reading while a fish is on (the fisher reads up to a few hundred times a second;
        this sends at most one per timer tick). One "off" when the fight ends."""
        if not self.clients:
            return
        f = getattr(self.win, "fisher", None)
        on = bool(f and self.win.cfg.get("mode") == "Fishing" and f.state in ("REELING", "MANUAL_REEL"))
        pn = (f.panel or {}) if f else {}
        at = pn.get("at")
        if on and at is not None and at != self._bar_at:
            self._bar_at, self._bar_on = at, True
            self.send({"type": "bar", "on": True, "v": round(min(1.0, float(pn.get("tension", 0.0) or 0.0)), 4),
                       "mood": pn.get("mood"), "at": round(float(at), 4)})
        elif not on and self._bar_on:
            self._bar_on = False
            self.send({"type": "bar", "on": False, "v": 0.0, "mood": None, "at": round(time.time(), 4)})

    def publish(self):
        if not self.clients:
            return
        try:
            self.send(self.win.engine_state())
        except Exception as e:  # noqa: BLE001
            self.send({"type": "error", "text": str(e)[:200]})

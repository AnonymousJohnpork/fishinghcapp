"""
CH Fishing: the Qt (PySide6) interface. The driving core (Driver, Sensors, Session, updater) lives in
hc_driver.py and is shared with the classic Tk window; this file is only the window.

Layout: a sidebar (Drive / Session / Tuning / Guide) and one page per section, styled to match the website.
Everything updates from a light timer (4x a second while driving, 2x otherwise); the driving thread never
touches the window.
"""
import os
import re
import secrets
import subprocess
import sys
import threading
import time

from PySide6.QtCore import Qt, QTimer, QSize, QRectF, QRect, QElapsedTimer
from PySide6.QtGui import (QIcon, QImage, QPixmap, QGuiApplication, QAction, QColor, QPainter,
                           QLinearGradient, QBrush, QPen)
from PySide6.QtWidgets import (
    QApplication, QWidget, QMainWindow, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame,
    QListWidget, QListWidgetItem, QStackedWidget, QComboBox, QCheckBox, QSlider, QProgressBar, QScrollArea,
    QMessageBox, QInputDialog, QFileDialog, QSizePolicy, QTextBrowser, QSystemTrayIcon, QMenu,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QLineEdit,
)

core = None          # hc_driver module, set by main()

C = {"bg": "#16181c", "panel": "#1f2228", "well": "#121418", "line": "#2c3038", "ink": "#eceef2",
     "dim": "#9aa1ad", "gps": "#f7b763", "blue": "#5b9cff", "red": "#e5534b", "green": "#4cc38a"}

STYLE = f"""
* {{ font-family: -apple-system, "SF Pro Text", "Helvetica Neue"; font-size: 13px; color: {C['ink']}; }}
QMainWindow, #root {{ background: {C['bg']}; }}
#sidebar {{ background: {C['well']}; border: none; outline: 0; padding-top: 4px; }}
#sidebar::item {{ padding: 10px 14px; margin: 2px 8px; border-radius: 8px; color: {C['dim']}; }}
#sidebar::item:selected {{ background: {C['panel']}; color: {C['ink']}; }}
#sidebar::item:hover {{ color: {C['ink']}; }}
QFrame#card {{ background: {C['panel']}; border: 1px solid {C['line']}; border-radius: 12px; }}
QFrame#mini {{ background: {C['panel']}; border: 1px solid {C['line']}; border-radius: 0; }}
QPushButton#ghost {{ padding: 4px 8px; min-width: 0; }}
QLabel#h1 {{ font-size: 20px; font-weight: 700; }}
QLabel#h2 {{ font-size: 15px; font-weight: 700; }}
QLabel#big {{ font-size: 34px; font-weight: 800; }}
QLabel#code {{ font-size: 30px; font-weight: 800; letter-spacing: 2px; font-family: "SF Mono", Menlo, monospace; }}
QLabel#dim, QCheckBox#dim {{ color: {C['dim']}; }}
QLabel#warn {{ color: {C['red']}; }}
QLabel#tag {{ color: {C['bg']}; background: {C['gps']}; border-radius: 8px; padding: 1px 7px; font-size: 11px; font-weight: 700; }}
QPushButton {{ background: {C['well']}; border: 1px solid {C['line']}; border-radius: 9px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {C['dim']}; }}
QPushButton:disabled {{ color: {C['dim']}; }}
QPushButton#primary {{ background: {C['gps']}; color: #1b1408; border: none; font-weight: 700; }}
QPushButton#danger {{ background: {C['red']}; color: white; border: none; font-weight: 700; }}
QComboBox, QSpinBox, QLineEdit {{ background: {C['well']}; border: 1px solid {C['line']}; border-radius: 8px; padding: 5px 10px; }}
QComboBox QAbstractItemView {{ background: {C['panel']}; selection-background-color: {C['line']}; }}
QCheckBox {{ spacing: 10px; padding: 4px 0; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1.5px solid {C['dim']}; background: {C['well']}; }}
QCheckBox::indicator:hover {{ border-color: {C['ink']}; }}
QCheckBox::indicator:checked {{ background: {C['gps']}; border: 1.5px solid {C['gps']}; }}
QFrame#brand {{ background: {C['well']}; border: none; border-right: 1px solid {C['line']}; }}
QLabel#brandname {{ font-size: 15px; font-weight: 800; }}
QFrame#statuscard {{ background: {C['panel']}; border: 1px solid {C['line']}; border-radius: 10px; }}
QFrame#tile {{ background: {C['well']}; border: 1px solid {C['line']}; border-radius: 10px; }}
QLabel#tilenum {{ font-size: 24px; font-weight: 800; }}
QLabel#tilecap {{ color: {C['dim']}; font-size: 11px; font-weight: 600; letter-spacing: 0.5px; }}
QLabel#pill {{ border-radius: 10px; padding: 2px 10px; font-size: 11px; font-weight: 800; color: #12141a; }}
QProgressBar {{ background: {C['well']}; border: none; border-radius: 5px; height: 10px; text-align: right; }}
QProgressBar#load::chunk {{ background: {C['blue']}; border-radius: 5px; }}
QProgressBar#fuel::chunk {{ background: {C['gps']}; border-radius: 5px; }}
QProgressBar#t_reel::chunk {{ background: {C['green']}; border-radius: 5px; }}
QProgressBar#t_warn::chunk {{ background: #f0913a; border-radius: 5px; }}
QProgressBar#t_run::chunk {{ background: {C['red']}; border-radius: 5px; }}
QSlider::groove:horizontal {{ background: {C['well']}; height: 6px; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {C['gps']}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {C['ink']}; width: 16px; margin: -6px 0; border-radius: 8px; }}
QScrollArea {{ border: none; background: transparent; }}
QTextBrowser {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {C['line']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {C['dim']}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QToolTip {{ background: {C['panel']}; color: {C['ink']}; border: 1px solid {C['line']}; padding: 5px; }}
#banner {{ background: {C['gps']}; }}
#banner QLabel {{ color: #1b1408; font-weight: 700; }}
#banner QPushButton {{ background: #1b1408; color: {C['gps']}; border: none; }}
"""


class Slider(QSlider):
    """Slider that ignores the scroll wheel (scrolling the page never changes a setting by accident)."""
    def wheelEvent(self, e):
        e.ignore()


class KeyButton(QPushButton):
    """Click, then press a key: rebinds an action (Settings > Keybinds)."""
    SPECIAL = {Qt.Key_Space: "Space", Qt.Key_Tab: "Tab", Qt.Key_Return: "Return", Qt.Key_Enter: "Return",
               Qt.Key_Left: "Left", Qt.Key_Right: "Right", Qt.Key_Up: "Up", Qt.Key_Down: "Down",
               Qt.Key_Backspace: "Backspace"}

    def __init__(self, name, on_pick):
        super().__init__(name)
        self.name, self.on_pick, self.listening = name, on_pick, False
        self.setMinimumWidth(110)
        self.clicked.connect(self.listen)

    def listen(self):
        self.listening = True
        self.setText("Press a key…  (Esc: cancel)")
        self.grabKeyboard()

    def keyPressEvent(self, ev):
        if not self.listening:
            return super().keyPressEvent(ev)
        k = ev.key()
        self.listening = False
        self.releaseKeyboard()
        name = None
        if k == Qt.Key_Escape:
            pass
        elif k in self.SPECIAL:
            name = self.SPECIAL[k]
        elif Qt.Key_F1 <= k <= Qt.Key_F12:
            name = f"F{k - Qt.Key_F1 + 1}"
        elif 0x20 < k < 0x7F:
            name = chr(k).upper()
        if name and self.on_pick(name) is not False:
            self.name = name
        self.setText(self.name)


class SmoothBar(QWidget):
    """
    A progress / tension bar that moves smoothly: it redraws at about 60 frames a second, reads the newest value
    straight from the fisher every frame (not just when the window refreshes), glides towards it and fades between
    colours instead of jumping. Goes back to a slow idle rate when nothing is moving.
    kind: "tension" (green / orange / red like the game, with the red line at the end), "progress" (blue),
    "fuel" (amber).
    """
    COLORS = {"reel": "#4cc38a", "warn": "#f0913a", "run": "#e5534b"}

    def __init__(self, kind="tension", height=12, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.source = None                       # callable -> (value 0..1, mood or None)
        self.target = self.shown = 0.0
        self.vel = 0.0
        self.mood = "reel"
        base = {"tension": self.COLORS["reel"], "progress": C["blue"], "fuel": C["gps"]}[kind]
        self.col = QColor(base)
        self.col_target = QColor(base)
        self._mood_since = 0.0
        self.setFixedHeight(height)
        self.setMinimumWidth(40)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.clock = QElapsedTimer()
        self.clock.start()
        self._last = 0
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._frame)
        self.timer.start(16)

    def setSource(self, fn):
        self.source = fn

    def setValue(self, v, mood=None):
        """Set the value directly (0-100 like QProgressBar, or 0..1)."""
        v = float(v)
        self.target = max(0.0, min(1.0, v / 100.0 if v > 1.0 else v))
        if mood:
            self._set_mood(mood)

    def value(self):
        return int(round(self.target * 100))

    def _set_mood(self, mood):
        mood = mood if mood in self.COLORS else "reel"
        if self.kind != "tension" or mood == self.mood:
            return
        now = self.clock.elapsed() / 1000.0
        # a calmer colour must hold for a moment before showing, so one odd frame doesn't make it flicker;
        # danger (orange / red) shows at once
        rank = {"reel": 0, "warn": 1, "run": 2}
        if rank[mood] < rank[self.mood] and now - self._mood_since < 0.25:
            return
        self.mood, self._mood_since = mood, now
        self.col_target = QColor(self.COLORS[mood])

    def _frame(self):
        t = self.clock.elapsed()
        dt = min(0.1, max(0.001, (t - self._last) / 1000.0)) if self._last else 0.016
        self._last = t
        if self.source is not None:
            try:
                v, mood = self.source()
                self.target = max(0.0, min(1.0, float(v or 0.0)))
                if mood is not None or self.kind == "tension":
                    self._set_mood(mood or "reel")
            except Exception:
                pass
        # critically damped spring towards the target: quick, no overshoot, no stepping
        self.shown, self.vel = self.spring(self.shown, self.vel, self.target, dt,
                                           30.0 if self.kind == "tension" else 16.0)
        if abs(self.shown - self.target) < 0.0005 and abs(self.vel) < 0.001:
            self.shown, self.vel = self.target, 0.0
        self.shown = max(0.0, min(1.0, self.shown))
        k = 1 - pow(0.001, dt / 0.18)            # colour fade: ~0.18 s
        c, g = self.col, self.col_target
        self.col = QColor(int(c.red() + (g.red() - c.red()) * k), int(c.green() + (g.green() - c.green()) * k),
                          int(c.blue() + (g.blue() - c.blue()) * k))
        moving = self.vel != 0.0 or self.col != self.col_target
        if self.isVisible():
            self.update()
        want = 16 if (moving or self.target > 0) and self.isVisible() else 120
        if self.timer.interval() != want:
            self.timer.setInterval(want)

    @staticmethod
    def spring(x, v, target, dt, w):
        """Critically damped spring (small steps so it stays stable even if a frame comes late)."""
        steps = max(1, int(dt / 0.004) + 1)
        h = dt / steps
        for _ in range(steps):
            a = -w * w * (x - target) - 2 * w * v
            v += a * h
            x += v * h
        return x, v

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        rad = r.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C["well"]))
        p.drawRoundedRect(r, rad, rad)
        w = r.width() * self.shown
        if w > 0.5:
            fill = QRectF(r.left(), r.top(), max(w, r.height()), r.height())
            if self.kind == "tension":
                grad = QLinearGradient(fill.topLeft(), fill.topRight())
                grad.setColorAt(0.0, QColor(self.COLORS["reel"]))
                grad.setColorAt(1.0, self.col)
                p.setBrush(QBrush(grad))
            else:
                p.setBrush(QColor(C["gps"]) if self.kind == "fuel" else self.col)
            p.setClipRect(QRectF(r.left(), r.top(), w, r.height()))
            p.drawRoundedRect(fill, rad, rad)
            p.setClipping(False)
        if self.kind == "tension":                # the game's red line (where the fish escapes)
            p.setPen(QPen(QColor(C["red"]), 2))
            x = r.right() - 3
            p.drawLine(int(x), int(r.top() + 1), int(x), int(r.bottom() - 1))
        p.end()


ENGINE = os.environ.get("HC_ENGINE") == "1"
NATIVE_VERSION = os.environ.get("CH_NATIVE_VERSION", "") if ENGINE else ""   # the native app's own vB version


def shown_version():
    """The version you see: the native app's (vB) inside it, this app's (vA) otherwise."""
    return core.version_label(NATIVE_VERSION) if NATIVE_VERSION else core.version_label(core.APP_VERSION)


def shown_label():
    return f"{core.version_label(NATIVE_VERSION)} Beta" if NATIVE_VERSION else core.APP_LABEL


class _OverlayData:
    """Engine mode: the on-screen statistics as data for the native app to draw (same placement rules)."""
    SIZES = {"Small": 12, "Medium": 14, "Large": 17}

    def __init__(self):
        self.lines, self.tension, self.mood, self.px, self.backdrop, self.rect = [], None, None, 14, False, None

    def set_content(self, lines, tension, mood, size, backdrop):
        self.lines, self.tension, self.mood = lines, tension, mood
        self.px, self.backdrop = self.SIZES.get(size, 14), backdrop

    def place(self, win, where):
        x, y, w, h = win
        ww = max(220, int(self.px * 21))
        hh = int(self.px * 1.55 * (len(self.lines) + 1.6)) + 16
        if where == "Right":
            gx, gy = x + w - ww - int(w * 0.015), y + int(h * 0.38)
        elif where == "Top":
            gx, gy = x + int(w * 0.5 - ww / 2), y + int(h * 0.11)
        else:
            gx, gy = x + int(w * 0.012), y + int(h * 0.36)
        self.rect = [gx, gy, ww, hh]

    def as_dict(self):
        return {"lines": [[t, c] for t, c in self.lines], "tension": self.tension, "mood": self.mood, "px": self.px,
                "backdrop": bool(self.backdrop), "rect": self.rect}


class StatsOverlay(QWidget):
    """
    Statistics on top of the game while fishing: clear background, white text with a dark outline so it reads on
    any scenery, a small tension bar in the game's colours. Click-through (never gets in the way of the game) and
    only shown while Roblox (or this app) is in front.
    """
    SIZES = {"Small": 12, "Medium": 14, "Large": 17}

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool |
                         Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        if hasattr(Qt, "WA_MacAlwaysShowToolWindow"):
            self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)  # don't hide when this app isn't the active one
        self.lines, self.tension, self.mood, self.backdrop, self.px = [], None, None, False, 14

    def _mac_float(self):
        """
        Keep it on screen while you play: a macOS 'tool' window normally HIDES whenever its app isn't the active one
        (= as soon as you click into Roblox). Turn that off, float above a full-screen Roblox, on every Space,
        click-through. Done on every show (cheap) in case macOS rebuilt the window.
        """
        try:
            import objc
            view = objc.objc_object(c_void_p=int(self.winId()))
            w = view.window()
            if w is None:
                return
            w.setHidesOnDeactivate_(False)
            try:
                from AppKit import NSPanel
                if w.isKindOfClass_(NSPanel):                # non-activating panel: allowed over a full-screen game
                    w.setStyleMask_(int(w.styleMask()) | (1 << 7))
                    w.setFloatingPanel_(True)
            except Exception:  # noqa: BLE001
                pass
            # CanJoinAllSpaces (1) | Stationary (16) | IgnoresCycle (64) | FullScreenAuxiliary (256)
            w.setCollectionBehavior_(1 | 16 | 64 | 256)
            w.setLevel_(101)                                 # pop-up level: above a full-screen game
            w.setIgnoresMouseEvents_(True)
            w.setHasShadow_(False)
            w.orderFrontRegardless()
        except Exception:  # noqa: BLE001
            pass

    def set_content(self, lines, tension, mood, size, backdrop):
        px = self.SIZES.get(size, 14)
        changed = (lines, tension, mood, px, backdrop) != (self.lines, self.tension, self.mood, self.px, self.backdrop)
        self.lines, self.tension, self.mood, self.px, self.backdrop = lines, tension, mood, px, backdrop
        if changed:
            self.update()

    def place(self, win, where):
        """Put it on the game window: left (below the chat), right (below the player list) or top."""
        x, y, w, h = win
        ww = max(220, int(self.px * 21))
        hh = int(self.px * 1.55 * (len(self.lines) + 1.6)) + 16
        if where == "Right":
            gx, gy = x + w - ww - int(w * 0.015), y + int(h * 0.38)
        elif where == "Top":
            gx, gy = x + int(w * 0.5 - ww / 2), y + int(h * 0.11)
        else:
            gx, gy = x + int(w * 0.012), y + int(h * 0.36)
        if self.geometry().getRect() != (gx, gy, ww, hh):
            self.setGeometry(gx, gy, ww, hh)

    def showEvent(self, e):
        super().showEvent(e)
        self._mac_float()

    def paintEvent(self, _e):
        from PySide6.QtGui import QPainterPath, QFont as _QF
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.backdrop:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 90))
            p.drawRoundedRect(self.rect(), 12, 12)
        f = _QF()
        f.setPixelSize(self.px)
        f.setBold(True)
        line_h = int(self.px * 1.55)
        y = 8 + self.px
        outline = QPen(QColor(0, 0, 0, 230), max(2.0, self.px / 4.5))
        outline.setJoinStyle(Qt.RoundJoin)
        for i, (text, color) in enumerate(self.lines):
            path = QPainterPath()
            path.addText(10, y, f, text)
            p.strokePath(path, outline)
            p.fillPath(path, QColor(color))
            y += line_h
            if i == 0 and self.tension is not None:             # tension bar under the first line
                bw, bh = self.width() - 20, max(6, self.px // 2)
                r = QRectF(10, y - self.px * 0.7, bw, bh)
                p.setPen(QPen(QColor(0, 0, 0, 200), 2))
                p.setBrush(QColor(20, 22, 26, 160))
                p.drawRoundedRect(r, bh / 2, bh / 2)
                col = {"warn": "#f0913a", "run": "#e5534b"}.get(self.mood, "#4cc38a")
                fw = max(0.0, min(1.0, self.tension)) * bw
                if fw > 1:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(col))
                    p.drawRoundedRect(QRectF(10, r.top(), fw, bh), bh / 2, bh / 2)
                y += bh + 2
        p.end()


class Combo(QComboBox):
    def wheelEvent(self, e):
        e.ignore()


def GUIDE_FISHING(guide):
    """The guide without the trucking sections."""
    out, keep = [], True
    for kind, body in guide:
        if kind == "h":
            keep = body in ("Fishing", "Safety and alerts", "Fixing problems")
        if keep and not (kind == "i" and body[0] in ("Map not found", "Police check", "Fuel")):
            out.append((kind, body))
    return out


def relayout(w):
    """Re-flow the layouts from a widget up to its page right away (text that grows must push things down)."""
    while w is not None:
        w.updateGeometry()
        lay = w.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
        if isinstance(w, QScrollArea):
            break
        w = w.parentWidget()


def json_sig(data):
    import json as _json
    return _json.dumps(data, sort_keys=True, default=str)


def card(title=None):
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(8)
    if title:
        t = QLabel(title)
        t.setObjectName("h2")
        lay.addWidget(t)
    return f, lay


def label(text="", name=None, wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def pil_to_pixmap(im):
    im = im.convert("RGB")
    data = im.tobytes("raw", "RGB")
    q = QImage(data, im.width, im.height, im.width * 3, QImage.Format_RGB888)
    return QPixmap.fromImage(q.copy())


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = core.load_json(core.CONFIG_PATH, core.DEFAULT_CONFIG)
        for k, v in core.hud.DEFAULT_ANCHORS.items():
            self.cfg["anchors"].setdefault(k, v)
        self.routes = core.load_json(core.ROUTES_PATH, core.DEFAULT_ROUTES)
        if self.cfg["last_profile"] not in self.routes:
            self.cfg["last_profile"] = next(iter(self.routes))
        self.update_url = core.fix_site_url(self.cfg.get("update_url")) or core.DEFAULT_UPDATE_URL
        self.site = core.updater.SiteLink(self.update_url)
        self.session = core.Session(core.DATA_DIR, core.WEB_DIR, relay=self.cfg["relay"],
                                    push=self.cfg["push_alerts"], app_version=core.APP_VERSION,
                                    claim=self.site.claim_code, live=self.site.live_put)
        self.session.push_service = self.cfg.get("push_service", "ntfy")
        self.session.tg.configure(self.cfg.get("telegram_token", ""), self.cfg.get("telegram_chat", ""))
        self.web_url = self.session.serve()
        self._shown_code = "unset"
        self.preview_visible = True
        self._last_prev = None
        self.sliders = {}
        self.cfg["mode"] = "Fishing"                       # the app is fishing-only now

        self.setWindowTitle(f"CH Fishing {shown_label()}")
        icon = os.path.join(core.HERE, "AppIcon.png")
        if os.path.isfile(icon):
            self.setWindowIcon(QIcon(icon))
        if self.cfg.get("always_on_top", True):
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.resize(1000, 680)
        self.hidden_mode = False
        import boats
        self.boats = boats.BoatBook(os.path.join(core.DATA_DIR, "boats.json"))
        self.recorder = boats.PathRecorder(core.key_is_down, core.KEYCODES)
        self._key_labels = []                             # (widget, text with {key}, action) - updated on rebind
        self.build()
        self.update_key_labels()
        if not ENGINE:                               # (the native app has its own menu-bar fish)
            self.build_tray()

        self.driver = core.Driver(self)
        self.driver.start()
        import fishing
        self.fish_popup = None
        import fish_memory
        self.fish_mem = fish_memory.FishMemory(os.path.join(core.DATA_DIR, "fish_memory.json"))
        self.fisher = fishing.Fisher(self, core.FishIO(self), self.fish_mem)
        self.fisher.start()
        self.modwatch = core.ModWatch(self)
        self.modwatch.start()
        self.playerwatch = core.PlayerWatch(self)
        self.playerwatch.start()
        self._mod_shown = None
        import teach
        self.teach_lib = teach.Library(os.path.join(core.DATA_DIR, "references.db"))
        self.teacher = teach.Teacher(core, self)
        self.setAcceptDrops(False)
        self._ref_sig = None

        self.upd = core.updater.Updater(core.APP_VERSION, self.update_url)
        self.site_status = None
        self.ping_sid = None
        self.upd_info = self.upd_msg = self.upd_ready = None
        self.upd_busy = False
        self.upd_pct = 0

        fail = os.path.join(core.DATA_DIR, "update-failed")
        if os.path.exists(fail):
            os.remove(fail)
            QTimer.singleShot(1500, self.update_failed_notice)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(250)
        QTimer.singleShot(2500, self.site_loop)
        if self.cfg["check_updates"]:
            if not ENGINE:                           # (the native app checks for its own updates)
                QTimer.singleShot(4000, self.check_updates)
        if self.fish_mem.health:                       # the memory check on start found and fixed something
            QTimer.singleShot(2500, lambda: self.show_toast("Memory checked", "; ".join(self.fish_mem.health)[:220]))

    def update_failed_notice(self):
        """The last update didn't install: say why (end of update.log) and offer the website download."""
        try:
            import logs
            with open(logs.path("update.log")) as fh:
                tail = "".join(fh.readlines()[-8:]).strip()
        except OSError:
            tail = "(no update.log)"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Update didn't install")
        box.setText(f"The last update couldn't replace the app, so you're still on {core.version_label(core.APP_VERSION)}.")
        box.setInformativeText("Easiest fix: download the latest version from your website, open the .dmg and drag "
                               "CH Fishing into Applications (replace the old one). Your memory and settings stay.")
        box.setDetailedText(tail)
        dl = box.addButton("Download from the website", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Ok)
        box.exec()
        if box.clickedButton() is dl:
            base = self.site.base or "https://fishing.certifiedhomies.org/"
            subprocess.Popen(["open", base])

    # ---------------------------------------------------------------- app API used by the driving core
    def profile(self):
        p = self.routes[self.cfg["last_profile"]]
        for k, v in core.DEFAULT_ROUTES["Default"].items():
            p.setdefault(k, v)
        return p

    def save_config(self):
        if ENGINE and getattr(self, "bridge", None) and getattr(self.bridge, "has_keychain", False):
            # inside the native app: secrets live in the Keychain (only once it has confirmed it holds them)
            import engine
            self._secrets = getattr(self, "_secrets", {})
            out = dict(self.cfg)
            for k in engine.SECRET_KEYS:
                v = out.pop(k, "")
                if v != getattr(self, "_secrets", {}).get(k, "") and getattr(self, "bridge", None):
                    self._secrets[k] = v
                    self.bridge.send({"type": "secret", "key": k, "value": v})      # you typed a new one
            core.save_json(core.CONFIG_PATH, out)
            return
        core.save_json(core.CONFIG_PATH, self.cfg)

    # ---------------------------------------------------------------- engine mode (inside the native app, vB)
    def engine_secret(self, key, value):
        """A secret from the macOS Keychain (memory only)."""
        self._secrets = getattr(self, "_secrets", {})
        self._secrets[key] = value
        self.cfg[key] = value
        if key == "telegram_token":
            self.session.tg.configure(value, self.cfg.get("telegram_chat", ""))
            if hasattr(self, "tg_token"):
                self.tg_token.setText(value)

    def engine_show_full(self):
        """The full window (all settings) - shown from the native app's Full button / Dock icon."""
        self.hidden_mode = False
        self.showNormal()
        self.raise_()
        self.activateWindow()
        try:
            from AppKit import NSApplication
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        except Exception:  # noqa: BLE001
            pass

    def engine_quit(self):
        self._engine_quitting = True
        self.close()

    def engine_state(self):
        """What the native panel and on-screen statistics show (sent ~10x a second)."""
        self.refresh_mini()
        f = self.fisher
        t, mood = self.bar_reading("tension") if self.cfg.get("mode") == "Fishing" else (0.0, None)
        acts = ("start", "stop", "hide", "record")
        return {"type": "state", "t": round(time.time(), 2), "mode": self.cfg.get("mode"),
                "running": bool(f.running), "manual": bool(getattr(f, "manual", False)), "state": f.state,
                "title": self.mini_title.text(), "big": self.mini_big.text(), "status": self.mini_status.text(),
                "code": self.mini_code.text(), "tension": round(float(t or 0.0), 3), "mood": mood,
                "hidden": bool(getattr(self, "hidden_mode", False)), "full_open": bool(self.isVisible()),
                "keys": {a: core.key_name(self.cfg, a) for a in acts},
                "codes": {a: core.key_code(self.cfg, a) for a in acts},     # macOS key codes (native hotkeys)
                "cfg": {k: self.cfg.get(k) for k in ("mini_on_roblox", "mini_pos", "mini_size", "over_fullscreen",
                                                     "overlay_on", "overlay_pos", "overlay_size", "overlay_backdrop")},
                "overlay": getattr(self, "_engine_overlay", None), "alert": getattr(self, "_engine_alert", None)}

    def save_routes(self):
        core.save_json(core.ROUTES_PATH, self.routes)

    # ---------------------------------------------------------------- layout
    def build(self):
        root = QWidget()
        root.setObjectName("root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(14, 8, 14, 8)
        self.banner_lbl = QLabel("")
        bl.addWidget(self.banner_lbl, 1)
        self.upd_btn = QPushButton("Update now")
        self.upd_btn.clicked.connect(self.install_update)
        bl.addWidget(self.upd_btn)
        self.later_btn = QPushButton("Later")
        self.later_btn.clicked.connect(self.banner.hide)
        bl.addWidget(self.later_btn)
        self.banner.hide()
        outer.addWidget(self.banner)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        side = QFrame()
        side.setObjectName("brand")
        side.setFixedWidth(184)
        sl_ = QVBoxLayout(side)
        sl_.setContentsMargins(0, 14, 0, 12)
        sl_.setSpacing(6)
        head = QHBoxLayout()
        head.setContentsMargins(16, 0, 12, 6)
        icon_lbl = QLabel()
        icon_path = os.path.join(core.HERE, "AppIcon.png")
        if os.path.isfile(icon_path):
            icon_lbl.setPixmap(QPixmap(icon_path).scaled(34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        head.addWidget(icon_lbl)
        names_ = QVBoxLayout()
        names_.setSpacing(0)
        names_.addWidget(label("CH Fishing", "brandname"))
        names_.addWidget(label(shown_version(), "dim"))
        head.addLayout(names_, 1)
        sl_.addLayout(head)
        self.nav = QListWidget()
        self.nav.setObjectName("sidebar")
        self.nav.setIconSize(QSize(18, 18))
        self.PAGES = ("Fishing", "Boats", "Stats", "Session", "Learn", "Settings", "Guide")
        for name in self.PAGES:
            it = QListWidgetItem(name, self.nav)
            it.setData(Qt.UserRole, name)
        sl_.addWidget(self.nav, 1)
        sc_ = QFrame()
        sc_.setObjectName("statuscard")
        scl = QVBoxLayout(sc_)
        scl.setContentsMargins(12, 10, 12, 10)
        scl.setSpacing(4)
        self.side_pill = label("STOPPED", "pill")
        self.side_pill.setAlignment(Qt.AlignCenter)
        scl.addWidget(self.side_pill)
        self.side_info = label("", "dim", wrap=True)
        scl.addWidget(self.side_info)
        wrap_ = QHBoxLayout()
        wrap_.setContentsMargins(10, 0, 10, 0)
        wrap_.addWidget(sc_)
        sl_.addLayout(wrap_)
        self.pages = QStackedWidget()
        # trucking pages are no longer shown; they're still built (hidden) so shared code keeps working
        self._hidden = QWidget()
        hidden_lay = QVBoxLayout(self._hidden)
        for build in (self.page_drive, self.page_tuning):
            build(hidden_lay)
        self._hidden.hide()
        for build in (self.page_fishing, self.page_boats, self.page_stats, self.page_session, self.page_learn,
                      self.page_settings, self.page_guide):
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            inner = QWidget()
            inner.setObjectName("root")
            lay = QVBoxLayout(inner)
            lay.setContentsMargins(18, 16, 18, 16)
            lay.setSpacing(12)
            build(lay)
            lay.addStretch(1)
            sc.setWidget(inner)
            self.pages.addWidget(sc)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(0)
        body.addWidget(side)
        body.addWidget(self.pages, 1)
        outer.addLayout(body, 1)
        # compact view shown in the top-right corner while Roblox is in front
        self.mini = self.build_mini()
        self.full_root = root
        self.views = QStackedWidget()
        self.views.addWidget(root)
        self.views.addWidget(self.mini)
        self.setCentralWidget(self.views)
        self.setStyleSheet(STYLE)
        self.compact = False
        self._full_geo = None
        self.front_timer = QTimer(self)
        self.front_timer.timeout.connect(self.check_front)
        self.front_timer.start(800)

    def build_mini(self):
        w = QFrame()
        w.setObjectName("mini")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)
        self.mini_code = label("", "dim")
        lay.addWidget(self.mini_code)
        top = QHBoxLayout()
        self.mini_title = label("", "h2")
        top.addWidget(self.mini_title, 1)
        self.mini_big = label("", "h1")
        top.addWidget(self.mini_big)
        lay.addLayout(top)
        self.mini_status = label("", "dim", wrap=True)
        lay.addWidget(self.mini_status)
        self.mini_bar = SmoothBar("tension", 8)
        self.mini_bar.setSource(self.mini_reading)
        lay.addWidget(self.mini_bar)
        row = QHBoxLayout()
        row.setSpacing(6)
        go = QPushButton("Start (F10)")
        self._key_labels.append((go, "Start ({key})", "start"))
        go.setObjectName("primary")
        go.clicked.connect(self.mini_start)
        row.addWidget(go)
        st = QPushButton("Stop (F12)")
        self._key_labels.append((st, "Stop ({key})", "stop"))
        st.setObjectName("danger")
        st.clicked.connect(self.mini_stop)
        row.addWidget(st)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(6)
        mm = QPushButton("Manual")
        mm.setObjectName("ghost")
        mm.setToolTip("Manual mode: you play, the app learns (and keeps the session going)")
        mm.clicked.connect(self.toggle_manual)
        self.mini_manual_btn = mm
        row.addWidget(mm, 1)
        ex = QPushButton("⤢  Full")
        ex.setObjectName("ghost")
        ex.setToolTip("Full window")
        ex.clicked.connect(lambda: self.set_compact(False, manual=True))
        row.addWidget(ex, 1)
        hd = QPushButton("Hide")
        hd.setObjectName("ghost")
        hd.setToolTip("Hide this window - fishing and your session keep going. F9 or the fish icon in the menu bar brings it back.")
        hd.clicked.connect(self.hide_window)
        row.addWidget(hd, 1)
        lay.addLayout(row)
        return w

    # ---------------------------------------------------------------- hide / show (fishing keeps going)
    def build_tray(self):
        """Fish icon in the menu bar: brings the window back, start/stop, quit - works while it's hidden."""
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = os.path.join(core.HERE, "AppIcon.png")
        self.tray = QSystemTrayIcon(QIcon(icon) if os.path.isfile(icon) else self.windowIcon(), self)
        self.tray.setToolTip("CH Fishing")
        m = QMenu()
        self.tray_toggle = QAction("Hide window  (F9)", m)
        self.tray_toggle.triggered.connect(self.toggle_hidden)
        m.addAction(self.tray_toggle)
        m.addSeparator()
        for text, fn in (("Start fishing  (F10)", self.mini_start), ("Stop  (F12)", self.mini_stop)):
            a = QAction(text, m)
            a.triggered.connect(fn)
            m.addAction(a)
        m.addSeparator()
        q = QAction("Quit CH Fishing", m)
        q.triggered.connect(self.close)
        m.addAction(q)
        self.tray_menu = m
        self.tray.setContextMenu(m)
        self.tray.show()

    def hide_window(self):
        self.hidden_mode = True
        self.hide()
        if getattr(self, "tray_toggle", None):
            self.tray_toggle.setText("Show window  (F9)")
        if getattr(self, "tray", None) and not self.cfg.get("_hide_tip_shown"):
            self.cfg["_hide_tip_shown"] = True
            self.save_config()
            self.tray.showMessage("CH Fishing is still running",
                                  "Fishing and your session keep going. Press F9 or click the fish in the menu bar "
                                  "to bring the window back.", QSystemTrayIcon.Information, 5000)

    def show_window(self):
        self.hidden_mode = False
        if getattr(self, "tray_toggle", None):
            self.tray_toggle.setText("Hide window  (F9)")
        self.show()
        if self.compact:
            self.place_mini()
        self.raise_()
        QTimer.singleShot(60, self.apply_fullscreen_overlay)

    def bring_back(self):
        """
        The Dock icon was clicked (or CH Fishing opened again): bring back THIS window the way you left it - out
        of the Dock minimise, un-hidden, in front. The small panel stays small (only its Full button opens the
        full window).
        """
        if getattr(self, "hidden_mode", False):
            self.show_window()
        if self.isMinimized():
            self.showNormal()
        if not self.isVisible():
            self.show()
        if self.compact:
            self.place_mini()
        self.raise_()
        self.activateWindow()
        try:
            from AppKit import NSApplication
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        except Exception:
            pass
        QTimer.singleShot(80, self.apply_fullscreen_overlay)

    def toggle_hidden(self):
        if ENGINE:                                   # F9: the native app hides / shows its panel
            self.hidden_mode = not getattr(self, "hidden_mode", False)
            if self.hidden_mode:
                self.hide()
            return
        if getattr(self, "hidden_mode", False):
            self.show_window()
        else:
            self.hide_window()

    MINI_SIZES = {"Small": (300, 150), "Medium": (340, 168), "Large": (400, 196)}
    MINI_SPOTS = ("Top right", "Top left", "Bottom right", "Bottom left")

    def place_mini(self):
        """The small panel at the corner and size chosen in Settings (top right, medium by default)."""
        w, h = self.MINI_SIZES.get(self.cfg.get("mini_size"), self.MINI_SIZES["Medium"])
        self.setMinimumSize(w, h)
        self.setMaximumSize(w, h)
        self.resize(w, h)
        self.pin_corner()

    def pin_corner(self):
        """The small panel flush in the chosen corner of the screen (under the menu bar at the top)."""
        geo = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        spot = self.cfg.get("mini_pos") if self.cfg.get("mini_pos") in self.MINI_SPOTS else "Top right"
        x = geo.x() if "left" in spot else geo.x() + geo.width() - self.width()
        y = geo.y() if spot.startswith("Top") else geo.y() + geo.height() - self.height()
        self.move(x, y)

    def set_mini_look(self, key, value):
        self.set_cfg(key, value)
        if self.compact:
            self.place_mini()

    def mini_start(self):
        if self.cfg.get("mode") == "Fishing":
            self.delayed_fish()
        else:
            self.delayed_start()

    def toggle_manual(self):
        f = self.fisher
        if getattr(f, "manual", False):
            f.stop_manual("Manual mode off")
        else:
            f.start_manual()

    def mini_stop(self):
        self._boat_test_stop = True
        if getattr(self.fisher, "manual", False):
            self.fisher.stop_manual("Stopped")
        self.fisher.stop_fishing("Stopped")
        self.driver.stop("Stopped")

    def check_front(self):
        """Shrink to the top-right corner while Roblox is the app in front; full size again when you click here."""
        self.note_own_rects()
        if ENGINE:                                   # the native app shows the panel and handles the Dock
            return
        if not self.cfg.get("mini_on_roblox", True) or getattr(self, "hidden_mode", False):
            if self.compact and not getattr(self, "hidden_mode", False):
                self.set_compact(False)
            try:
                from AppKit import NSWorkspace
                self.update_dock(str(NSWorkspace.sharedWorkspace().frontmostApplication().localizedName() or "").lower())
            except Exception:
                pass
            return
        try:
            from AppKit import NSWorkspace
            app = NSWorkspace.sharedWorkspace().frontmostApplication()
            name = str(app.localizedName() or "").lower()
            ours = int(app.processIdentifier()) == os.getpid()
        except Exception:
            return
        self.update_dock(name)
        if "roblox" in name and not self.compact and not getattr(self, "_manual_full", False):
            self.set_compact(True)
        # (it never opens the full window by itself - clicking Start / Stop / Manual on the small panel brings this
        # app to the front, and that used to switch to the full window. Only the Full button does that now.)
        if "roblox" not in name:
            self._manual_full = False           # next time Roblox comes to the front, shrink again

    def note_own_rects(self):
        """Where the app's own windows are on screen (small panel / full window, on-screen statistics): the
        fishing side never reads their text as the game's (it once read 'Stop' and 'Session code' as fish names)."""
        rects = list(getattr(self, "native_rects", []) or [])
        try:
            for w in (self, getattr(self, "overlay", None)):
                if w is not None and w.isVisible() and not w.isMinimized():
                    g = w.frameGeometry()
                    rects.append((g.x() - 4, g.y() - 4, g.width() + 8, g.height() + 8))
        except Exception:  # noqa: BLE001
            pass
        self.own_rects = rects

    def update_dock(self, front_name):
        """
        In the Dock (with its 'open' dot) while you're anywhere else. While Roblox is in front and the small panel
        or the on-screen statistics are showing, the app steps out of the Dock: only then does macOS let them stay
        on top of the game (full screen or not) while you play. Then both are put back in front, and the small
        panel is checked every 0.8 s so it can't get lost behind the game.
        """
        if QGuiApplication.platformName() != "cocoa":
            return
        ov = getattr(self, "overlay", None)
        floating = (self.compact and not getattr(self, "hidden_mode", False)) or bool(ov and ov.isVisible())
        hide = bool(self.cfg.get("over_fullscreen", True)) and "roblox" in front_name and floating
        if hide != getattr(self, "_out_of_dock", False):
            self._out_of_dock = hide
            core.set_in_dock(not hide)
            for ms in (60, 400):
                QTimer.singleShot(ms, self.refloat)
        elif hide and self.compact and not getattr(self, "hidden_mode", False):
            core.keep_in_front(self.winId())

    def refloat(self):
        """Put the small panel and the on-screen statistics back on top (after macOS rebuilt or moved them)."""
        self.apply_fullscreen_overlay()
        ov = getattr(self, "overlay", None)
        if ov is not None and ov.isVisible():
            ov._mac_float()

    def set_compact(self, on, manual=False):
        if on == self.compact:
            return
        if on:
            self._full_geo = self.geometry()
            self.compact = True
            self.full_root.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)   # don't hold the window big
            self.full_root.setMinimumSize(0, 0)
            self.views.setCurrentIndex(1)
            if self.isMinimized():                   # minimised to the Dock: the small panel goes on screen
                self.showNormal()
            self.set_frameless(True)                 # floating panel, no title bar, in the corner
            self.place_mini()
            QTimer.singleShot(80, self.refloat)      # on top of the game straight away
        else:
            self.compact = False
            self._manual_full = manual
            self.full_root.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            self.views.setCurrentIndex(0)
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
            self.set_frameless(False)
            QTimer.singleShot(80, self.apply_fullscreen_overlay)   # full window: back to a normal floating level
            if self._full_geo:
                self.setGeometry(self._full_geo)
            else:
                self.resize(820, 640)

    def set_frameless(self, on):
        if bool(self.windowFlags() & Qt.FramelessWindowHint) == on:
            return
        # the small panel is a floating TOOL panel (a macOS panel that can sit over a full-screen game and be
        # clicked without switching you away from Roblox); the full window is a normal window again
        # (Qt.Tool shares bits with Qt.Window, so the window TYPE is swapped as a whole)
        flags = (self.windowFlags() & ~Qt.WindowType_Mask & ~Qt.FramelessWindowHint) | (Qt.Tool if on else Qt.Window)
        if on:
            flags |= Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        elif not self.cfg.get("always_on_top", True):
            flags &= ~Qt.WindowStaysOnTopHint
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow, on)   # don't hide when Roblox is the active app
        self.setWindowFlags(flags)                    # Qt rebuilds the window, so show it again
        if not getattr(self, "hidden_mode", False):
            self.show()
        QTimer.singleShot(60, self.apply_fullscreen_overlay)

    def state_pill(self, f):
        """(text, colour) for the status pills."""
        if getattr(f, "manual", False):
            return ("MANUAL · YOU REEL" if f.state == "MANUAL_REEL" else "MANUAL"), C["blue"]
        if not f.running:
            return "STOPPED", C["line"]
        mood = (f.panel or {}).get("mood")
        if f.state == "REELING":
            return {"warn": ("REELING · ORANGE", "#f0913a"), "run": ("LETTING GO · RED", C["red"])}.get(
                mood, ("REELING", C["green"]))
        return {"CASTING": "CASTING", "WAITING": "WAITING", "CAUGHT": "CAUGHT!"}.get(f.state, "FISHING"), C["gps"]

    def set_pills(self, f):
        text, col = self.state_pill(f)
        ink = C["ink"] if col == C["line"] else "#12141a"
        for p in (self.fish_pill, self.side_pill):
            if p.text() != text:
                p.setText(text)
                p.setStyleSheet(f"background:{col};color:{ink};")
        code = self.session.code or self.session.saved_code()
        self.side_info.setText((f"Code {code}\n" if code else "") + f"{f.caught} caught this session")

    def refresh_mini(self):
        if self.cfg.get("mode") == "Fishing":
            f = self.fisher
            names = {"IDLE": "Fishing (stopped)", "CASTING": "Casting", "WAITING": "Waiting for a bite",
                     "REELING": "Reeling in", "CAUGHT": "Caught!",
                     "MANUAL": "Manual mode (you play)", "MANUAL_REEL": "Manual: you're reeling",
                     "WAIT_ROD": "Waiting for your rod"}
            self.mini_title.setText(names.get(f.state, f.state))
            self.mini_code.setText(self.code_text())
            self.mini_big.setText(f"{f.caught} caught")
            self.mini_status.setText(f.status)
        else:
            d = self.driver
            self.mini_title.setText("Driving" if d.running else "Manual mode")
            self.mini_big.setText(self.speed_big.text())
            self.mini_status.setText(d.status)

    def bar_reading(self, which):
        """Newest tension / progress straight from the fisher (read every frame by the smooth bars)."""
        f = getattr(self, "fisher", None)
        if not f or f.state not in ("REELING", "MANUAL_REEL"):
            return 0.0, None
        pn = f.panel or {}
        return min(1.0, float(pn.get(which, 0.0) or 0.0)), pn.get("mood")

    def mini_reading(self):
        if self.cfg.get("mode") == "Fishing":
            self.mini_bar.kind = "tension"
            return self.bar_reading("tension")
        self.mini_bar.kind = "fuel"
        d = getattr(self, "driver", None)
        return (0.0 if not d or d.fuel is None else float(d.fuel)), None

    def flag(self, text, key):
        cb = QCheckBox(text)
        cb.setChecked(bool(self.cfg.get(key)))
        if key in core.FEATURE_TIPS:
            cb.setToolTip(core.FEATURE_TIPS[key])

        def changed(v, k=key):
            self.cfg[k] = bool(v)
            self.save_config()
        cb.toggled.connect(changed)
        return cb

    def combo(self, values, current, on_change):
        c = Combo()
        c.addItems(values)
        if current in values:
            c.setCurrentText(current)
        c.currentTextChanged.connect(on_change)
        return c

    def page_fishing(self, outer):
        cols = QHBoxLayout()
        cols.setSpacing(12)
        mainw = QWidget()
        lay = QVBoxLayout(mainw)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        cols.addWidget(mainw, 1)
        cols.addWidget(self.build_watch_panel(), 0, Qt.AlignTop)
        outer.addLayout(cols)
        top, tl = card()
        row = QHBoxLayout()
        left = QVBoxLayout()
        self.fish_code = label("", "dim")
        self.fish_code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.fish_code.setToolTip("Your session code: open the website on your phone and enter it to watch live")
        left.addWidget(self.fish_code)
        self.fish_state = label("Fishing", "h1")
        self.fish_status = label("Press Start (or F10) with the fishing rod out, facing the sea.", "dim", wrap=True)
        st_row = QHBoxLayout()
        st_row.setSpacing(10)
        st_row.addWidget(self.fish_state)
        self.fish_pill = label("STOPPED", "pill")
        st_row.addWidget(self.fish_pill, 0, Qt.AlignVCenter)
        st_row.addStretch(1)
        left.addLayout(st_row)
        left.addWidget(self.fish_status)
        row.addLayout(left, 1)
        self.fish_count = label("0", "big")
        self.fish_count.setAlignment(Qt.AlignRight)
        row.addWidget(self.fish_count)
        tl.addLayout(row)
        bars = QGridLayout()
        bars.addWidget(label("Progress", "dim"), 0, 0)
        self.fish_prog = SmoothBar("progress", 12)
        self.fish_prog.setSource(lambda: self.bar_reading("progress"))
        bars.addWidget(self.fish_prog, 0, 1)
        bars.addWidget(label("Tension", "dim"), 1, 0)
        self.fish_tens = SmoothBar("tension", 12)
        self.fish_tens.setSource(lambda: self.bar_reading("tension"))
        self.fish_tens.setToolTip("100% = the red line: the fish escapes there. The app lets go well before it. "
                                  "Green = normal, orange = about to run, red = running.")
        bars.addWidget(self.fish_tens, 1, 1)
        self.fish_reel = label("", "dim")
        bars.addWidget(self.fish_reel, 0, 2, 2, 1)
        bars.setColumnStretch(1, 1)
        tl.addLayout(bars)
        btns = QHBoxLayout()
        b = QPushButton("Start in 3 s  (F10)")
        self._key_labels.append((b, "Start in 3 s  ({key})", "start"))
        b.setObjectName("primary")
        b.clicked.connect(self.delayed_fish)
        btns.addWidget(b)
        s = QPushButton("Stop  (F12)")
        self._key_labels.append((s, "Stop  ({key})", "stop"))
        s.setObjectName("danger")
        s.clicked.connect(self.mini_stop)
        btns.addWidget(s)
        mb = QPushButton("Manual mode (you play, it learns)")
        mb.setToolTip("A session runs (code, dashboard, phone alerts, stats) but you do everything - the app presses "
                      "nothing. It learns from how you cast and reel and gets smarter.")
        mb.clicked.connect(self.toggle_manual)
        self.manual_btn = mb
        btns.addWidget(mb)
        btns.addStretch(1)
        tl.addLayout(btns)
        self.fish_seen = label("", "dim")
        self.fish_seen.setToolTip("What the app sees right now. If the panel is on screen but this says "
                                  "'not on screen', send a screenshot.")
        tl.addWidget(self.fish_seen)
        self.fish_health = label("", "warn", wrap=True)
        tl.addWidget(self.fish_health)
        lay.addWidget(top)

        st, sl = card("This session")
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.tile_nums = {}
        for key, cap in (("caught", "CAUGHT"), ("escaped", "GOT AWAY"), ("dropped", "DROPPED"), ("per_hour", "PER HOUR")):
            t = QFrame()
            t.setObjectName("tile")
            tl_ = QVBoxLayout(t)
            tl_.setContentsMargins(12, 8, 12, 8)
            tl_.setSpacing(0)
            n = label("0", "tilenum")
            tl_.addWidget(n)
            tl_.addWidget(label(cap, "tilecap"))
            self.tile_nums[key] = n
            tiles.addWidget(t, 1)
        sl.addLayout(tiles)
        self.fish_stats = label("", "dim")
        self.fish_last = label("", "dim", wrap=True)
        sl.addWidget(self.fish_last)
        self.fish_learn = label("", "dim", wrap=True)
        sl.addWidget(self.fish_learn)
        lay.addWidget(st)

        kd, kl = card("Keep / drop")
        kl.addWidget(self.flag("Drop fish that aren't on my keep list", "drop_enabled"))
        kl.addWidget(label("After each catch it opens the inventory (G), points at each fish to read its name, and "
                           "drops the ones you don't want (click, E). A fish is kept if its name contains any word "
                           "below - so \"shark\" keeps every kind of shark. Names it can't read are always kept.",
                           "dim", wrap=True))
        kr = QHBoxLayout()
        self.keep_list = QListWidget()
        self.keep_list.setMaximumHeight(130)
        self.keep_list.setStyleSheet(f"QListWidget{{background:{C['well']};border:1px solid {C['line']};"
                                     f"border-radius:8px;padding:4px}} QListWidget::item{{padding:4px}}")
        self.reload_keep()
        kr.addWidget(self.keep_list, 1)
        kb = QVBoxLayout()
        for text, fn in (("Add…", self.keep_add), ("Edit…", self.keep_edit), ("Remove", self.keep_remove)):
            x = QPushButton(text)
            x.clicked.connect(fn)
            kb.addWidget(x)
        kb.addStretch(1)
        kr.addLayout(kb)
        kl.addLayout(kr)
        two = QHBoxLayout()
        for title, attr, btn_text, fn in (("Keeping", "kept_list", "Stop keeping", self.unkeep_seen),
                                         ("Not keeping (dropped)", "drop_list", "Keep this fish", self.keep_seen)):
            col = QVBoxLayout()
            col.addWidget(label(title, "h2"))
            lw = QListWidget()
            lw.setMinimumHeight(120)
            lw.setMaximumHeight(170)
            lw.setStyleSheet(self.keep_list.styleSheet())
            setattr(self, attr, lw)
            col.addWidget(lw)
            bt = QPushButton(btn_text)
            bt.clicked.connect(fn)
            col.addWidget(bt, 0, Qt.AlignLeft)
            two.addLayout(col, 1)
        kl.addLayout(two)
        kl.addWidget(label("Fish the app has caught or seen in your inventory, split by your keep list.", "dim"))
        self.seen_list = self.drop_list
        lay.addWidget(kd)

        hw, hl = card("How it fishes")
        hl.addWidget(label("1. Casts towards open sea (it aims the mouse at water, away from the boat).\n"
                           "2. Waits for a bite. No bite for a while: casts again.\n"
                           "3. When the fishing panel shows, it holds the reel button while the tension is "
                           "comfortable and lets go before the red line. \"About to run\": it eases off early. "
                           "\"It's running\": it lets go completely.\n"
                           "4. Progress full = caught: a pop-up shows, your phone gets an alert, it checks your "
                           "inventory space (G), and casts again. Nearly full: phone alert. Full: it stops.\n"
                           "Tension climbs faster when the bar is red, so it watches how fast it's rising and lets "
                           "go early enough - not just when it's already high.\n"
                           "After an escape it reels more carefully; clean catches speed it back up.", "dim", wrap=True))
        lay.addWidget(hw)

        se, sg = card("Fishing settings")
        g = QGridLayout()
        g.addWidget(label("Reel with"), 0, 0)
        rw = self.combo(["Left mouse", "Space", "E"], self.cfg.get("reel_with", "Left mouse"),
                        lambda v: self.set_cfg("reel_with", v))
        rw.setToolTip("The button the game uses to reel in")
        g.addWidget(rw, 0, 1)
        rs = self.combo(["Fast clicks", "Hold"], self.cfg.get("reel_style", "Fast clicks"),
                        lambda v: self.set_cfg("reel_style", v))
        rs.setToolTip("Fast clicks: quick clicks for fine control of the tension. Hold: holds the button down.")
        g.addWidget(rs, 0, 2)
        self.slider(g, 1, "Cast: hold for (s)", 0.1, 2.0, 0.1, lambda: self.cfg.get("cast_hold", 0.6),
                    lambda v: self.set_cfg("cast_hold", round(v, 1)))
        self.slider(g, 2, "Pause after a catch (s)", 0, 10, 0.5, lambda: self.cfg.get("fish_pause", 2.0),
                    lambda v: self.set_cfg("fish_pause", round(v, 1)))
        self.slider(g, 3, "Cast again if no bite after (s)", 10, 180, 5, lambda: self.cfg.get("fish_recast_s", 45),
                    lambda v: self.set_cfg("fish_recast_s", int(v)))
        mw = self.flag("Watch for moderation messages / activity checks: alert my phone and pause", "mod_watch")
        g.addWidget(mw, 7, 0, 1, 3)
        lc = self.flag("Learn the best cast (tries strengths and aims, keeps what gets bites fastest)", "learn_cast")
        g.addWidget(lc, 6, 0, 1, 3)
        inv = self.flag("Check inventory space after each catch (presses G twice)", "inv_check")
        g.addWidget(inv, 4, 0, 1, 3)
        self.slider(g, 5, "Phone alert when inventory is (%) full", 50, 100, 5,
                    lambda: self.cfg.get("inv_warn_pct", 85), lambda v: self.set_cfg("inv_warn_pct", int(v)))
        g.setColumnStretch(1, 1)
        sg.addLayout(g)
        tb = QPushButton("Test cast now")
        tb.clicked.connect(lambda: threading.Thread(target=self.fisher.io.cast, daemon=True).start())
        sg.addWidget(tb, 0, Qt.AlignLeft)
        lay.addWidget(se)

    # ---------------------------------------------------------------- session code / keys
    def code_text(self):
        code = self.session.code or self.session.saved_code()
        return f"Session code  {code}" if code else "Session code  - (starts with fishing)"

    def kn(self, action):
        return core.key_name(self.cfg, action)

    def update_key_labels(self):
        for w, text, action in self._key_labels:
            try:
                w.setText(text.format(key=self.kn(action)))
            except RuntimeError:
                pass

    # ---------------------------------------------------------------- "Looking out for" side panel
    def build_watch_panel(self):
        w, l = card("Looking out for")
        w.setFixedWidth(252)
        l.addWidget(label("What the app is watching for right now.", "dim", wrap=True))
        self.watch_rows = {}
        for key, title in (("panel", "Fishing panel"), ("catch", "“Caught Fish” pop-up"),
                           ("inventory", "Inventory space"), ("drop", "Fish to drop"), ("boat", "Boat storage"),
                           ("rod", "Rod durability"), ("mod", "Moderation messages"), ("water", "Overboard watch"), ("players", "Nearby players"),
                           ("web", "Phone dashboard"), ("ntfy", "Phone alerts"),
                           ("keys", "Your keys")):
            lb = QLabel("")
            lb.setWordWrap(True)
            lb.setTextFormat(Qt.RichText)
            l.addWidget(lb)
            self.watch_rows[key] = (lb, title)
        l.addWidget(label("Keeping", "h2"))
        self.watch_keep = label("", "dim", wrap=True)
        l.addWidget(self.watch_keep)
        l.addWidget(label("Not keeping", "h2"))
        self.watch_drop = label("", "dim", wrap=True)
        l.addWidget(self.watch_drop)
        return w

    def refresh_watch_panel(self):
        f, cfg = self.fisher, self.cfg
        sm = f.summary()

        def row(key, state, text):
            col = {"on": C["green"], "warn": C["gps"], "bad": C["red"]}.get(state, C["dim"])
            lb, title = self.watch_rows[key]
            lb.setText(f"<span style='color:{col}'>●</span> <b>{title}</b><br>"
                       f"<span style='color:{C['dim']}'>{text}</span>")
        pn = f.panel
        if pn.get("visible"):
            row("panel", "on", f"On screen: tension {pn['tension'] * 100:.0f}%, progress {pn['progress'] * 100:.0f}%")
        else:
            row("panel", "on" if f.running else "idle",
                "Waiting for a bite - reels the moment it shows" if f.state == "WAITING" else
                "Watching for it while fishing" if f.running else "Starts when you start fishing")
        row("catch", "on" if f.running else "idle",
            f"Double-checks each catch ({getattr(f, 'confirmed', 0)} confirmed)")
        inv = sm.get("inventory")
        if cfg.get("inv_check", True) or cfg.get("drop_enabled", True):
            pct = inv[0] / max(1, inv[1]) * 100 if inv else 0
            row("inventory", "bad" if inv and inv[0] >= inv[1] else "warn" if inv and pct >= cfg.get("inv_warn_pct", 85)
                else "on", (f"{inv[0]}/{inv[1]} units ({pct:.0f}%)" if inv else "Checked after each catch")
                + f" - alert at {cfg.get('inv_warn_pct', 85)}%")
        else:
            row("inventory", "idle", "Off")
        if cfg.get("drop_enabled", True):
            note = getattr(f, "drop_note", None)
            row("drop", "warn" if note else "on", (note[:90] if note else
                f"Anything not on your keep list ({sm.get('dropped', 0)} dropped this session)"))
        else:
            row("drop", "idle", "Off - every fish is kept")
        boat = self.boats.current()
        mode = cfg.get("boat_store", "Off")
        if mode == "Off" or not boat:
            row("boat", "idle", "Off" if mode == "Off" else "No boat chosen (Boats page)")
        else:
            bs = sm.get("boat")
            used, cap = (bs[1], bs[2]) if bs else (boat.get("used"), boat.get("capacity"))
            pct = used / max(1, cap) * 100 if used is not None and cap else 0
            ready = boat.get("reach") or boat.get("path_there")
            row("boat", "bad" if not ready or (cap and used is not None and used >= cap) else
                "warn" if pct >= cfg.get("boat_warn_pct", 85) else "on",
                f"{boat['name']}: " + (f"{used}/{cap} units ({pct:.0f}%)" if used is not None and cap else "not read yet")
                + ("" if ready else " - record the walk to its storage") + f" · {mode.lower()}")
        rod = sm.get("rod")
        hand = " · not in hand - equip it" if f.state == "WAIT_ROD" else ""
        if rod and rod[1] is not None:
            # rod = (name, uses LEFT, max uses, catches left)
            low = bool(rod[2]) and rod[1] / max(1, rod[2]) * 100 <= cfg.get("rod_warn_pct", 15)
            more = f" (~{rod[3]} catches)" if len(rod) > 3 and rod[3] is not None else ""
            row("rod", "warn" if low or hand else "on", f"{rod[0]}: {rod[1]}/{rod[2]} uses left{more}{hand}")
        else:
            row("rod", "warn" if hand else "on" if f.running else "idle",
                ("Read from the hotbar when fishing starts" + hand) if not hand else "Not in your hands - equip it")
        if cfg.get("mod_watch", True):
            al = self.modwatch.alert
            row("mod", "bad" if al and time.time() - al[0] < 120 else "on",
                f"Watching chat, pop-ups and notifications ({len(cfg.get('mod_keywords', []))} words)"
                + (" - pauses and alerts you" if cfg.get("mod_pause", True) else " - alerts you"))
        else:
            row("mod", "idle", "Off")
        ww = getattr(f, "water", None)
        if not cfg.get("water_watch", True):
            row("water", "idle", "Off")
        elif ww and ww.in_water:
            row("water", "bad", "You're in the water! Get back on your boat.")
        elif f.running or getattr(f, "manual", False):
            learned = (ww.mem.get("n", 0) if ww else 0) >= 5
            row("water", "on", "On a boat" + ("" if learned else " - learning what your boat looks like"))
        else:
            row("water", "idle", "Watches while fishing: alerts you if you fall in the water")
        pw = getattr(self, "playerwatch", None)
        if not cfg.get("player_watch", True):
            row("players", "idle", "Off")
        elif pw and pw.near.present:
            row("players", "warn", "Near you: " + ", ".join(pw.near.names()))
        elif f.running or getattr(f, "manual", False):
            row("players", "on", "Nobody nearby" + (" - pauses fishing if someone comes" if cfg.get("player_pause") else ""))
        else:
            row("players", "idle", "Watches while fishing: alerts you when someone comes near")
        pst, ptext = self.session.push_status()
        ptext = f"{self.session.push_service}: {ptext}"
        if not cfg.get("push_alerts", True):
            row("ntfy", "idle", "Off (Settings > Phone notifications)")
        else:
            row("ntfy", {"ok": "on", "limited": "bad", "error": "bad"}.get(pst, "idle" if not self.session.active else "on"),
                ptext)
        ls = self.session.live_status
        if not self.session.active:
            row("web", "idle", "Starts with fishing (or Session page > Start)")
        elif ls["ok"] is None:
            row("web", "on", "Connecting to " + (self.site.base or "your website").replace("https://", "").strip("/"))
        elif ls["ok"]:
            row("web", "on", f"Live on your website (sent {time.time() - ls['t']:.0f} s ago)")
        else:
            row("web", "bad", f"Can't reach your website: {ls['reason']}")
        row("keys", "on", f"{self.kn('start')} start/pause · {self.kn('stop')} stop · {self.kn('hide')} hide")
        words = cfg.get("keep_fish", [])
        self.watch_keep.setText(", ".join(words) if words else "Nothing - every fish is dropped")
        self.watch_drop.setText("Every other fish" + ("" if cfg.get("drop_enabled", True) else
                                                     " (dropping is off, so they're kept too)"))

    def teach_rod(self, in_hand):
        """Teach (or check) whether the fishing rod is in hand, from the hotbar right now."""
        io = getattr(self.fisher, "io", None)
        if io is None or not hasattr(io, "rod_in_hand"):
            self.rod_msg.setText("Not available.")
            return
        self.rod_msg.setText("Looking at the hotbar...")
        res = {}

        def work():
            try:
                res["st"] = io.rod_in_hand(learn=in_hand)
            except Exception as e:  # noqa: BLE001
                res["err"] = str(e)[:80]
        threading.Thread(target=work, daemon=True).start()

        def done():
            if not res:
                QTimer.singleShot(200, done)
                return
            st = res.get("st")
            eq, ne = self.fish_mem.rod_looks()
            if "err" in res:
                self.rod_msg.setText("Couldn't read the hotbar: " + res["err"])
            elif st == "none":
                self.rod_msg.setText("No fishing rod found in the hotbar.")
            elif st is None:
                self.rod_msg.setText("Couldn't tell yet (is Roblox showing the hotbar?)" if in_hand is None else
                                     "Couldn't see the rod in the hotbar - is Roblox in front?")
            elif in_hand is None:
                self.rod_msg.setText(f"Right now: {'in your hand' if st == 'yes' else 'NOT in your hand'} "
                                     f"(learned {len(eq)} in-hand and {len(ne)} not-in-hand looks).")
            else:
                self.rod_msg.setText(f"Learned. ({len(eq)} in-hand and {len(ne)} not-in-hand looks so far.)")
        QTimer.singleShot(200, done)

    def save_keep_one(self):
        items = [n.strip()[:40] for n in self.keep_one_in.text().split(",") if n.strip()][:20]
        self.cfg["keep_one_list"] = items or list(core.DEFAULT_CONFIG["keep_one_list"])
        self.save_config()

    def save_player_ignore(self):
        self.cfg["player_ignore"] = [n.strip() for n in self.player_ignore.text().split(",") if n.strip()]
        self.save_config()

    # ---------------------------------------------------------------- Boats page
    def page_boats(self, lay):
        c, cl = card("Your boats")
        cl.addWidget(label("Each boat has its own storage in its own spot. Add your boats, choose the one you're "
                           "fishing from, and teach the app the walk from where you fish to its storage (where "
                           "“View Inventory [F]” shows). It then takes your keepers there by itself.",
                           "dim", wrap=True))
        r = QHBoxLayout()
        self.boat_list = QListWidget()
        self.boat_list.setMinimumHeight(150)
        self.boat_list.setStyleSheet(f"QListWidget{{background:{C['well']};border:1px solid {C['line']};"
                                     f"border-radius:8px;padding:4px}} QListWidget::item{{padding:6px}}")
        self.boat_list.currentRowChanged.connect(lambda _: self.refresh_boats(0, force=True))
        r.addWidget(self.boat_list, 1)
        bb = QVBoxLayout()
        for text, fn in (("Add boat…", self.boat_add), ("Use this boat", self.boat_use), ("Rename…", self.boat_rename),
                         ("Delete", self.boat_delete)):
            x = QPushButton(text)
            if text == "Use this boat":
                x.setObjectName("primary")
            x.clicked.connect(fn)
            bb.addWidget(x)
        bb.addStretch(1)
        r.addLayout(bb)
        cl.addLayout(r)
        lay.addWidget(c)

        t, tl = card("Teach: where this boat's storage is")
        self.boat_title = label("", "h2")
        tl.addWidget(self.boat_title)
        self.boat_reach = QCheckBox("The storage is in reach from where I fish (no walking)")
        self.boat_reach.toggled.connect(lambda v: self.boat_set(reach=bool(v)))
        tl.addWidget(self.boat_reach)
        tl.addWidget(label("Record the walk: press Record, click into Roblox, walk from your fishing spot to the "
                           "storage until “View Inventory [F]” shows, then press the record key "
                           f"({self.kn('record')} - hold fn if your F-keys are media keys) or Stop recording. Don't "
                           "turn the camera while recording, and keep dropped fish off the path (their “Pick Up [F]” "
                           "prompt gets in the way). The walk back is the same steps in reverse, unless you record "
                           "it too.", "dim", wrap=True))
        g = QHBoxLayout()
        rt = QPushButton("Record walk to storage")
        rt.setObjectName("primary")
        rt.clicked.connect(lambda: self.boat_record("path_there"))
        g.addWidget(rt)
        rb = QPushButton("Record walk back (optional)")
        rb.clicked.connect(lambda: self.boat_record("path_back"))
        g.addWidget(rb)
        sr = QPushButton("Stop recording")
        sr.setToolTip("Same as the record key - use this if your F-keys control volume/media (or hold fn)")
        sr.clicked.connect(lambda: self.recorder.finish())
        g.addWidget(sr)
        cb = QPushButton("Clear walks")
        cb.clicked.connect(lambda: self.boat_set(path_there=None, path_back=None))
        g.addWidget(cb)
        g.addStretch(1)
        tl.addLayout(g)
        g2 = QHBoxLayout()
        tb = QPushButton("Test: take my keepers there now")
        tb.clicked.connect(self.boat_test)
        g2.addWidget(tb)
        rd = QPushButton("Read the open storage")
        rd.setToolTip("Open the boat storage in Roblox (F) first: reads its name, capacity and how full it is")
        rd.clicked.connect(self.boat_read)
        g2.addWidget(rd)
        g2.addStretch(1)
        tl.addLayout(g2)
        self.boat_info = label("", "dim", wrap=True)
        tl.addWidget(self.boat_info)
        self.boat_msg = label("", "", wrap=True)
        tl.addWidget(self.boat_msg)
        lay.addWidget(t)

        o, ol = card("When to use the boat storage")
        gg = QGridLayout()
        gg.addWidget(label("Take fish to the boat"), 0, 0)
        gg.addWidget(self.combo(["Off", "Smart (fewer trips)", "After each keeper", "When inventory is nearly full"],
                                self.cfg.get("boat_store", "Smart (fewer trips)"),
                                lambda v: self.set_cfg("boat_store", v)), 0, 1)
        gg.addWidget(label("Which fish"), 1, 0)
        gg.addWidget(self.combo(["Keepers only", "All fish"], self.cfg.get("boat_store_what", "Keepers only"),
                                lambda v: self.set_cfg("boat_store_what", v)), 1, 1)
        self.slider(gg, 2, "Phone alert when the boat storage is (%) full", 50, 100, 5,
                    lambda: self.cfg.get("boat_warn_pct", 85), lambda v: self.set_cfg("boat_warn_pct", int(v)))
        gg.setColumnStretch(1, 1)
        ol.addLayout(gg)
        ol.addWidget(label("If your inventory fills up, it always tries the boat first before stopping. When the "
                           "boat is full you get an alert and fish stay in your inventory.", "dim", wrap=True))
        lay.addWidget(o)
        self.refresh_boats(0, force=True)

    def sel_boat(self):
        it = self.boat_list.currentItem()
        return self.boats.get(it.data(Qt.UserRole)) if it else None

    def refresh_boats(self, now, force=False):
        import boats as B
        sig = (json_sig(self.boats.data), self.recorder.active, self.recorder.status)
        if not force and sig == getattr(self, "_boat_sig", None):
            return
        self._boat_sig = sig
        cur = self.boats.current()
        keep = self.sel_boat()
        keep_id = keep["id"] if keep else (cur["id"] if cur else None)
        self.boat_list.blockSignals(True)
        self.boat_list.clear()
        for b in self.boats.boats():
            walk = ("in reach" if b.get("reach") else f"walk {B.path_seconds(b['path_there'])} s"
                    if b.get("path_there") else "walk not recorded")
            space = f"{b['used']}/{b['capacity']} units" if b.get("used") is not None and b.get("capacity") else "space not read"
            w = QListWidgetItem(("⭐ " if cur and b["id"] == cur["id"] else "    ") + f"{b['name']}"
                                + (f"  ({b['kind']})" if b.get("kind") else "") + f"\n      {walk} · {space}")
            w.setData(Qt.UserRole, b["id"])
            self.boat_list.addItem(w)
            if b["id"] == keep_id:
                self.boat_list.setCurrentItem(w)
        self.boat_list.blockSignals(False)
        b = self.sel_boat()
        self.boat_reach.blockSignals(True)
        self.boat_reach.setChecked(bool(b and b.get("reach")))
        self.boat_reach.blockSignals(False)
        if not b:
            self.boat_title.setText("Add a boat first")
            self.boat_info.setText("")
        else:
            self.boat_title.setText(b["name"] + ("  (in use)" if cur and cur["id"] == b["id"] else ""))
            last = time.strftime("%b %d %H:%M", time.localtime(b["last_t"])) if b.get("last_t") else "never"
            self.boat_info.setText(
                f"Walk there: {B.path_seconds(b['path_there'])} s, {len(b['path_there'])} steps" if b.get("path_there")
                else "Walk there: not recorded") 
            self.boat_info.setText(self.boat_info.text() + (
                f" · walk back: {'recorded' if b.get('path_back') else 'reverse of the walk there'}"
                f"\nGame name: {b.get('kind') or '?'} · capacity {b.get('capacity') or '?'} units"
                f" · moves items by {b.get('move') or '? (learns on the first trip)'}"
                f" · trips {b.get('trips', 0)} · last used {last}"))
        if self.recorder.active or self.recorder.status:
            self.boat_msg.setText(self.recorder.status)

    def boat_add(self):
        name, ok = QInputDialog.getText(self, "Add boat", "Name for this boat (e.g. Motorboat 558):")
        if ok and name.strip():
            b = self.boats.add(name)
            self.refresh_boats(0, force=True)
            for i in range(self.boat_list.count()):
                if self.boat_list.item(i).data(Qt.UserRole) == b["id"]:
                    self.boat_list.setCurrentRow(i)

    def boat_use(self):
        b = self.sel_boat()
        if b:
            self.boats.use(b["id"])
            self.fisher._boat_full = False
            self.refresh_boats(0, force=True)

    def boat_rename(self):
        b = self.sel_boat()
        if b:
            name, ok = QInputDialog.getText(self, "Rename boat", "Name:", text=b["name"])
            if ok and name.strip():
                self.boats.update(b["id"], name=name.strip()[:40])
                self.refresh_boats(0, force=True)

    def boat_delete(self):
        b = self.sel_boat()
        if b and self.ask("Delete boat", f"Forget {b['name']} and its storage walk?"):
            self.boats.delete(b["id"])
            self.refresh_boats(0, force=True)

    def boat_set(self, **fields):
        b = self.sel_boat()
        if b:
            self.boats.update(b["id"], **fields)
            self.refresh_boats(0, force=True)

    def boat_record(self, which):
        b = self.sel_boat()
        if not b:
            self.boat_msg.setText("Add or select a boat first.")
            return
        if self.fisher.running:
            self.fisher.stop_fishing("Recording a boat walk")
        bid = b["id"]

        def done(path):
            if path:
                self.boats.update(bid, **{which: path, "reach": False})
                try:                                          # did it end at the storage?
                    import boats as B
                    seen = B.prompt_seen(self.fisher.io._ocr_region((0.1, 0.3, 0.9, 0.95), 1.5))
                    self.recorder.status += (" - 'View Inventory' prompt seen ✓" if seen else
                                             " - 'View Inventory' prompt NOT seen: end the walk right at the storage")
                except Exception:
                    pass
        self.recorder.start(done)
        threading.Thread(target=lambda: (time.sleep(0.3), core.focus_roblox()), daemon=True).start()
        self.boat_msg.setText(self.recorder.status)

    def boat_test(self):
        b = self.sel_boat()
        if not b:
            return
        self.boats.use(b["id"])
        self.boat_msg.setText("Switching to Roblox - going to the storage in 2 s…")

        def work():
            core.focus_roblox()
            time.sleep(2)
            f = self.fisher
            self._boat_test_stop = False
            res = f.store_on_boat(self.cfg, still_ok=lambda: not self._boat_test_stop)
            moved = res.get("moved") or []
            self._boat_test_msg = ("✓ " if res.get("ok") else "⚠ ") + (
                res.get("note") or f"Opened {res.get('kind') or 'the storage'}; moved {len(moved)} fish"
                + (f"; boat {res['boat'][0]}/{res['boat'][1]} units" if res.get("boat") else "") + ".")
            self.recorder.status = self._boat_test_msg
        threading.Thread(target=work, daemon=True).start()

    def boat_read(self):
        b = self.sel_boat()
        if not b:
            self.boat_msg.setText("Add or select a boat first.")
            return
        self.boat_msg.setText("Reading in 2 s - click into Roblox with the boat storage open…")

        def work():
            time.sleep(2)
            st = self.fisher.io.read_boat_storage()
            if not st.get("open"):
                self.recorder.status = "⚠ No boat storage window found. Open it in Roblox (F at the storage) first."
                return
            fields = {"kind": st["kind"]}
            if st.get("boat"):
                fields.update(used=st["boat"][0], capacity=st["boat"][1])
            self.boats.update(b["id"], **fields)
            self.recorder.status = (f"✓ {st['kind']} storage: " + (f"{st['boat'][0]}/{st['boat'][1]} units"
                                    if st.get("boat") else "space not readable"))
        threading.Thread(target=work, daemon=True).start()

    # ---------------------------------------------------------------- Stats page
    def page_stats(self, lay):
        c, cl = card("Rare fish and big catches")
        cl.addWidget(label("How often and when you catch the special ones: rare-or-better fish, sharks, orcas, "
                           "anglerfish, jellyfish and everything on your keep list. Counts every catch the app has "
                           "read since this was added (saved with your memory and in the database).", "dim", wrap=True))
        self.stats_head = label("", "h2", wrap=True)
        cl.addWidget(self.stats_head)
        cols = ["Group", "Caught", "Chance / catch", "Likely by (50%)", "Almost sure by (90%)", "Last one",
                "Best hours"]
        self.stats_table = self.stat_table(cols)
        cl.addWidget(self.stats_table)
        self.stats_note = label("", "dim", wrap=True)
        cl.addWidget(self.stats_note)
        lay.addWidget(c)
        ch, chl = card("Chance of each fish")
        chl.addWidget(label("How likely each fish is: the chance your next catch is that fish (recent catches count "
                            "most), and its share of everything you've ever caught.", "dim", wrap=True))
        self.chance_table = self.stat_table(["Fish", "Caught", "Chance next catch", "About 1 in", "All-time share",
                                             "Next likely", "Biggest"])
        chl.addWidget(self.chance_table)
        self.chance_note = label("", "dim", wrap=True)
        chl.addWidget(self.chance_note)
        lay.addWidget(ch)
        s2, sl = card("Which species")
        self.stats_species = label("", "", wrap=True)
        sl.addWidget(self.stats_species)
        lay.addWidget(s2)

    def stat_table(self, cols):
        tb = QTableWidget(0, len(cols))
        tb.setHorizontalHeaderLabels(cols)
        tb.verticalHeader().setVisible(False)
        tb.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tb.setSelectionMode(QAbstractItemView.NoSelection)
        tb.setFocusPolicy(Qt.NoFocus)
        tb.setShowGrid(False)
        tb.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tb.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        tb.horizontalHeader().setStretchLastSection(True)
        tb.setStyleSheet(
            f"QTableWidget{{background:{C['well']};border:1px solid {C['line']};border-radius:8px;}}"
            f"QHeaderView::section{{background:{C['well']};color:{C['dim']};border:none;padding:6px 8px;"
            f"font-weight:600;}} QTableWidget::item{{padding:4px 8px;}}")
        return tb

    def refresh_chances(self):
        ch = self.fish_mem.fish_chances()
        keep = self.cfg.get("keep_fish", [])
        rows = ch["fish"]
        tb = self.chance_table
        tb.setRowCount(len(rows))
        for r, f in enumerate(rows):
            kept = bool(self.fish_mem.keep(f["species"], keep, record=False))
            m50, n50 = f.get("min50"), f.get("n50")
            nxt = (f"~{m50:.0f} min" if m50 < 90 else f"~{m50 / 60:.1f} h") if m50 is not None else \
                (f"~{n50} catches" if n50 else "-")
            vals = (f["species"], str(f["count"]), f"{f['now'] * 100:.1f}%",
                    f"{f['one_in']:,}" if f["one_in"] else "-", f"{f['all_time'] * 100:.1f}%", nxt,
                    f"{f['best']:g} lb" if f.get("best") else "-")
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0 and kept:
                    fn = it.font()
                    fn.setBold(True)
                    it.setFont(fn)
                    it.setForeground(QColor(C["green"]))
                if c in (1, 2, 3, 4, 5, 6):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                tb.setItem(r, c, it)
        tb.resizeRowsToContents()
        tb.setFixedHeight(tb.horizontalHeader().height() + sum(tb.rowHeight(i) for i in range(tb.rowCount())) + 14)
        ro = self.fish_mem.rarity_odds()
        tiers = " · ".join(f"{t['rarity']} {t['p'] * 100:.1f}% ({t['lo'] * 100:.1f}-{t['hi'] * 100:.1f}%)"
                           for t in ro["tiers"])
        ins = getattr(getattr(self, "fisher", None), "last_insight", None)
        last = fishing.catch_note(ins) if ins else ""
        self.chance_note.setText(
            ("Chance per catch by rarity (95% range): " + tiers + ".\n" if tiers else "")
            + (f"Last catch: {last}\n" if last else "") +
            ("No catches yet." if not rows else
            f"From {ch['total']} catches" + {"low": " - still rough, it sharpens as you fish more", "medium": "",
                                              "high": ""}.get(ch["confidence"], "")
            + ". Green = on your keep list. 'Chance next catch' adds up to 100% across all fish - worked out from the "
            "rarity first, then the fish within its rarity, so rare fish get steadier numbers; 'Next likely' = 50% "
            "chance within that much fishing time at your recent pace."))
        relayout(tb)

    def refresh_stats_page(self, now):
        st = self.fish_mem.rare_stats(self.cfg.get("keep_fish", []), now)
        self.stats_head.setText(f"{st['total']} fish caught · {st['fishing_min'] / 60:.1f} h of fishing · "
                                f"{st['logged']} in the statistics")

        def ago(t):
            if not t:
                return "-"
            m = (now - t) / 60
            return "just now" if m < 1 else f"{m:.0f} min ago" if m < 90 else f"{m / 60:.1f} h ago" if m < 2880 \
                else time.strftime("%b %d", time.localtime(t))
        tb = self.stats_table
        tb.setRowCount(len(st["groups"]))
        def when(n, mins):
            if n is None:
                return "-"
            return f"{n} catches" + (f" · {mins:.0f} min" if mins is not None else "")
        for r, g in enumerate(st["groups"]):
            if g.get("p") is None:
                chance = f"< 1 in {g['rarer_than']}" if g.get("rarer_than") else "-"
            else:
                chance = f"{g['p'] * 100:.1f}%" + {"low": " (rough)", "medium": "", "high": ""}.get(g["confidence"], "")
            eta = ""
            if g.get("eta_t"):
                eta = time.strftime("  ~%H:%M", time.localtime(g["eta_t"]))
            last = ago(g["last_t"]) + ("" if g["since_n"] is None else f" ({g['since_n']} catches ago)")
            hours = ", ".join(f"{h:02d}:00" for h in g["best_hours"]) or "-"
            for c, v in enumerate((g["group"], str(g["count"]), chance, when(g.get("n50"), g.get("min50")) + eta,
                                   when(g.get("n90"), g.get("min90")), last, hours)):
                it = QTableWidgetItem(v)
                if c == 0:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                if c == 3 and g.get("p") and g["p"] >= 0.1:
                    it.setForeground(QColor(C["green"]))
                tb.setItem(r, c, it)
        tb.resizeRowsToContents()
        tb.setFixedHeight(tb.horizontalHeader().height() + sum(tb.rowHeight(i) for i in range(tb.rowCount())) + 14)
        pace = st.get("pace")
        self.stats_note.setText(
            "Chance / catch: how likely the next fish is one - recent catches and this hour of the day count most. "
            "Likely by = 50% chance by then, almost sure by = 90%" + (
                f"; minutes at your recent pace ({pace:.1f} fish a minute)" if pace else "") +
            ". Every catch is a fresh roll, so a long wait doesn't make one 'due'. 'rough' = few catches so far.")
        lines = []
        for g in st["groups"]:
            if g["species"]:
                lines.append(f"{g['group']}: " + ", ".join(
                    f"{k} ×{v}" for k, v in sorted(g["species"].items(), key=lambda kv: -kv[1])[:8]))
        self.stats_species.setText("\n".join(lines) or "Nothing special caught yet.")
        self.refresh_chances()
        relayout(self.stats_species)
        relayout(self.stats_table)

    # ---------------------------------------------------------------- Settings page
    def page_settings(self, lay):
        k, kl = card("Keybinds")
        kl.addWidget(label("Click a key, then press the new one. App keys work while you're in Roblox. Game keys "
                           "must match Roblox's controls.", "dim", wrap=True))
        g = QGridLayout()
        self.key_buttons = {}
        for i, (action, text, default, _app) in enumerate(core.KEYBINDS):
            g.addWidget(label(text), i, 0)
            kb = KeyButton(self.kn(action), lambda name, a=action: self.set_key(a, name))
            self.key_buttons[action] = kb
            g.addWidget(kb, i, 1)
            g.addWidget(label(f"default {default}", "dim"), i, 2)
        g.setColumnStretch(0, 1)
        kl.addLayout(g)
        rs = QPushButton("Reset keys to defaults")
        rs.clicked.connect(self.reset_keys)
        kl.addWidget(rs, 0, Qt.AlignLeft)
        self.key_msg = label("", "dim", wrap=True)
        kl.addWidget(self.key_msg)
        lay.addWidget(k)

        wt, wl = card("Overboard watch")
        wl.addWidget(label("Notices if you fall in the water while fishing - with any boat: it compares the area around "
                           "your character with the sea, and learns what standing on a boat looks like.", "dim",
                           wrap=True))
        wl.addWidget(self.flag("Watch for falling in the water (stops fishing and alerts you)", "water_watch"))
        wl.addWidget(self.flag("Start fishing again by itself once I'm back on a boat", "water_resume"))
        lay.addWidget(wt)

        pt, pl = card("Nearby players")
        pl.addWidget(label("Reads the name tags floating above other players. When someone shows up near you, your "
                           "phone and Mac get an alert. Your own name and the names below are ignored.", "dim",
                           wrap=True))
        pl.addWidget(self.flag("Alert me when another player is nearby", "player_watch"))
        pl.addWidget(self.flag("Pause fishing while someone is nearby", "player_pause"))
        pl.addWidget(label("Never alert about (friends, comma separated):", "dim"))
        self.player_ignore = QLineEdit(", ".join(self.cfg.get("player_ignore", [])))
        self.player_ignore.setPlaceholderText("e.g. Friend_1, OtherFriend")
        self.player_ignore.editingFinished.connect(self.save_player_ignore)
        pl.addWidget(self.player_ignore)
        lay.addWidget(pt)

        oc, ol2 = card("On-screen statistics")
        ol2.addWidget(label("While fishing, your stats show on top of the game: catches, per hour, tension, kept / dropped, "
                            "when the next keeper and shark are likely, rod and inventory. Clear background, readable "
                            "text; clicks go straight through to the game.", "dim", wrap=True))
        ol2.addWidget(self.flag("Show statistics on screen while fishing", "overlay_on"))
        ol2.addWidget(self.flag("Faint dark backdrop behind the text", "overlay_backdrop"))
        og = QGridLayout()
        og.addWidget(label("Where"), 0, 0)
        og.addWidget(self.combo(["Left", "Right", "Top"], self.cfg.get("overlay_pos", "Left"),
                                lambda v: self.set_cfg("overlay_pos", v)), 0, 1)
        og.addWidget(label("Text size"), 1, 0)
        og.addWidget(self.combo(["Small", "Medium", "Large"], self.cfg.get("overlay_size", "Medium"),
                                lambda v: self.set_cfg("overlay_size", v)), 1, 1)
        og.setColumnStretch(1, 1)
        ol2.addLayout(og)
        lay.addWidget(oc)

        rc, rl = card("Fishing rod")
        rl.addWidget(label("The app won't cast until your fishing rod is in your hands, and alerts you if it gets "
                           "unequipped while fishing. It learns what 'in hand' looks like every time you catch a fish; "
                           "the buttons below teach it faster (have Roblox showing your hotbar).", "dim", wrap=True))
        rl.addWidget(self.flag("Wait for the rod to be equipped, alert if it's unequipped", "rod_wait"))
        rl.addWidget(self.flag("Put the rod back in my hands if it's unequipped (presses only the rod's own hotbar "
                               "number, once)", "rod_equip"))
        rrow = QHBoxLayout()
        b_in = QPushButton("It's in my hand")
        b_in.clicked.connect(lambda: self.teach_rod(True))
        b_out = QPushButton("It's NOT in my hand")
        b_out.clicked.connect(lambda: self.teach_rod(False))
        b_chk = QPushButton("Check now")
        b_chk.clicked.connect(lambda: self.teach_rod(None))
        for b in (b_in, b_out, b_chk):
            rrow.addWidget(b)
        rl.addLayout(rrow)
        self.rod_msg = label("", "dim", wrap=True)
        rl.addWidget(self.rod_msg)
        lay.addWidget(rc)

        it, il = card("Items: keep one of each")
        il.addWidget(label("When the app sorts the inventory it also keeps ONE of each item below and drops the extra "
                           "copies, one at a time, always keeping one. Items only show a picture, so it groups tiles "
                           "with the same picture and learns each picture's name once by pointing at it.", "dim",
                           wrap=True))
        il.addWidget(self.flag("Keep one of each, drop duplicates", "keep_one_items"))
        il.addWidget(label("Items (comma separated):", "dim"))
        self.keep_one_in = QLineEdit(", ".join(self.cfg.get("keep_one_list", core.DEFAULT_CONFIG["keep_one_list"])))
        self.keep_one_in.editingFinished.connect(self.save_keep_one)
        il.addWidget(self.keep_one_in)
        lay.addWidget(it)

        n, nl = card("Phone notifications")
        nl.addWidget(label("Choose which alerts go to your phone (ntfy app / website). Everything still shows on the "
                           "website's session page.", "dim", wrap=True))
        on = self.cfg.get("notify") or {}
        grid = QGridLayout()
        for i, (key, text, _titles, default) in enumerate(core.NOTIFY_TYPES):
            cb = QCheckBox(text)
            cb.setChecked(bool(on.get(key, default)))
            cb.toggled.connect(lambda v, kk=key: self.set_notify(kk, v))
            grid.addWidget(cb, i // 2, i % 2)
        nl.addLayout(grid)
        srow = QHBoxLayout()
        srow.addWidget(label("Send phone alerts with:", "dim"))
        self.push_combo = self.combo(["ntfy", "Telegram", "Both"], self.cfg.get("push_service", "ntfy"),
                                     self.set_push_service)
        srow.addWidget(self.push_combo)
        srow.addStretch(1)
        nl.addLayout(srow)
        self.tg_box = QFrame()
        tl = QVBoxLayout(self.tg_box)
        tl.setContentsMargins(0, 4, 0, 4)
        tl.addWidget(label("Telegram setup (free, no daily limit):\n"
                           "1. In Telegram, open @BotFather, send /newbot and follow the steps.\n"
                           "2. Copy the token it gives you (looks like 123456789:AAF...) and paste it below.\n"
                           "3. Press Connect - Telegram opens your bot: press Start and the app picks it up.\n"
                           "The token stays on this Mac - alerts go straight from the app to Telegram.", "dim",
                           wrap=True))
        trow = QHBoxLayout()
        self.tg_token = QLineEdit(self.cfg.get("telegram_token", ""))
        self.tg_token.setEchoMode(QLineEdit.Password)
        self.tg_token.setPlaceholderText("Bot token from @BotFather")
        trow.addWidget(self.tg_token, 1)
        self.tg_btn = QPushButton("Connect")
        self.tg_btn.clicked.connect(self.connect_telegram)
        trow.addWidget(self.tg_btn)
        tg_off = QPushButton("Disconnect")
        tg_off.clicked.connect(self.disconnect_telegram)
        trow.addWidget(tg_off)
        tl.addLayout(trow)
        crow = QHBoxLayout()
        crow.addWidget(label("Chat ID (optional):", "dim"))
        self.tg_chat_in = QLineEdit(self.cfg.get("telegram_chat", ""))
        self.tg_chat_in.setPlaceholderText("Only if Connect can't find you: message @userinfobot to get it")
        crow.addWidget(self.tg_chat_in, 1)
        tl.addLayout(crow)
        self.tg_msg = label("", "dim", wrap=True)
        tl.addWidget(self.tg_msg)
        nl.addWidget(self.tg_box)
        self.tg_box.setVisible(self.cfg.get("push_service", "ntfy") != "ntfy")
        if self.session.tg.ready():
            self.tg_msg.setText("Connected - alerts go to your Telegram chat.")
        row = QHBoxLayout()
        pa = self.flag("Send phone alerts at all", "push_alerts")
        pa.toggled.connect(lambda v: setattr(self.session, "push_enabled", bool(v)))
        row.addWidget(pa)
        row.addStretch(1)
        ta = QPushButton("Send a test alert")
        ta.clicked.connect(self.test_alert)
        row.addWidget(ta)
        nl.addLayout(row)
        self.push_msg = label("", "dim", wrap=True)
        nl.addWidget(self.push_msg)
        lay.addWidget(n)

    def set_push_service(self, v):
        self.cfg["push_service"] = v
        self.session.push_service = v
        self.save_config()
        self.tg_box.setVisible(v != "ntfy")
        if self.push_combo.currentText() != v:
            self.push_combo.setCurrentText(v)

    def connect_telegram(self):
        token = self.tg_token.text().strip().replace(" ", "")
        tg = self.session.tg
        if not tg.TOKEN_RE.match(token):
            self.tg_msg.setText("That doesn't look like a bot token - copy the whole line from @BotFather "
                                "(numbers, a colon, then letters).")
            return
        manual = self.tg_chat_in.text().strip()
        if manual and not re.fullmatch(r"-?\d{3,20}", manual):
            self.tg_msg.setText("The chat ID is only numbers (from @userinfobot) - or leave it empty.")
            return
        self.tg_btn.setEnabled(False)
        self.tg_msg.setText("Checking with Telegram...")
        self._tg_run = run = object()                 # a newer Connect / Disconnect cancels this one
        nonce = secrets.token_hex(6)
        st = {"phase": "check"}

        def work():
            tg.configure(token, "")
            ok, who = tg.check_token()
            st["ok"], st["who"] = ok, who
            if not ok:
                st["phase"] = "done"
                return
            st["fixed"] = tg.prepare()
            if manual:
                st["chat"], st["name"] = manual, ""
                st["phase"] = "done"
                return
            chat, name = tg.find_chat(nonce)
            if not chat:
                st["phase"] = "listen"                # open the bot in Telegram and wait for Start
                chat, name = tg.find_chat(nonce, wait=120, stop=lambda: self._tg_run is not run)
            st["chat"], st["name"], st["note"] = chat, name, tg.find_note
            st["phase"] = "done"
        threading.Thread(target=work, daemon=True).start()

        def tick():
            if self._tg_run is not run:
                return
            ph = st["phase"]
            if ph == "check":
                QTimer.singleShot(250, tick)
                return
            if ph == "listen":
                if not st.get("opened"):
                    st["opened"] = True
                    self.cfg["telegram_token"] = token
                    self.save_config()
                    url = f"https://t.me/{st['who']}?start={nonce}"
                    try:
                        from PySide6.QtGui import QDesktopServices
                        from PySide6.QtCore import QUrl
                        QDesktopServices.openUrl(QUrl(url))
                    except Exception:
                        pass
                    st["t0"] = time.time()
                left = max(0, 120 - (time.time() - st["t0"]))
                self.tg_msg.setText(f"Token works (bot @{st['who']}). Telegram should open your bot now - press "
                                    f"Start (or send it any message). Waiting... {left:.0f} s\n"
                                    f"If Telegram didn't open: t.me/{st['who']}")
                QTimer.singleShot(500, tick)
                return
            self.tg_btn.setEnabled(True)
            if not st["ok"]:
                tg.configure(self.cfg.get("telegram_token", ""), self.cfg.get("telegram_chat", ""))
                self.tg_msg.setText(f"Couldn't connect: {st['who']}.")
                return
            self.cfg["telegram_token"] = token
            bot = st["who"]
            if not st.get("chat"):
                self.cfg["telegram_chat"] = ""
                self.save_config()
                self.tg_msg.setText(f"Didn't see you press Start in @{bot} ({st.get('note') or 'no messages'}). "
                                    "Open the bot in Telegram, send it any message (like hi), then press Connect "
                                    "again - or put your chat ID (from @userinfobot) in the box and press Connect.")
                return
            self.cfg["telegram_chat"] = st["chat"]
            self.save_config()
            tg.configure(token, st["chat"])
            if self.cfg.get("push_service", "ntfy") == "ntfy":
                self.set_push_service("Telegram")
            sent = {}
            tg.send("Connected", f"Hi {st.get('name') or 'there'} - CH Fishing alerts will arrive here.", 4,
                    done=lambda ok, why: sent.update(ok=ok, why=why))
            self.tg_msg.setText(f"Found you in @{bot} - sending you a message in Telegram...")
            t0 = time.time()

            def confirm():
                if "ok" not in sent and time.time() - t0 < 20:
                    QTimer.singleShot(250, confirm)
                    return
                if sent.get("ok"):
                    self.tg_msg.setText(f"Connected to @{bot} - check Telegram for the message. Alerts go there now.")
                else:
                    self.tg_msg.setText(f"Connected to @{bot}, but the message didn't go through: "
                                        f"{sent.get('why') or 'no answer from Telegram'}.")
            QTimer.singleShot(250, confirm)
        QTimer.singleShot(250, tick)

    def disconnect_telegram(self):
        self._tg_run = None
        self.tg_btn.setEnabled(True)
        self.cfg["telegram_token"] = self.cfg["telegram_chat"] = ""
        self.session.tg.configure("", "")
        self.tg_token.setText("")
        self.tg_chat_in.setText("")
        if self.cfg.get("push_service") == "Telegram":
            self.set_push_service("ntfy")
        self.save_config()
        self.tg_msg.setText("Disconnected. The token was removed from this Mac.")

    def test_alert(self):
        sess = self.session
        if not sess.push_enabled:
            self.push_msg.setText("Phone alerts are turned off - tick 'Send phone alerts at all'.")
            return
        res = {}
        want = sess.test_push(lambda r: res.update(r))
        self.push_msg.setText("Sending a test to " + " and ".join(want) + "...")
        started = time.time()

        def check():
            if len(res) < len(want) and time.time() - started < 25:
                QTimer.singleShot(250, check)
                return
            parts = []
            for name in want:
                if name not in res:
                    parts.append(f"{name}: no answer yet (slow connection?)")
                else:
                    ok, why = res[name]
                    parts.append(f"{name}: delivered - check your phone" if ok else f"{name}: failed - {why}")
            self.push_msg.setText("\n".join(parts))
        QTimer.singleShot(250, check)

    def set_key(self, action, name):
        keys = dict(self.cfg.get("keys") or {})
        for a, _t, _d, _ in core.KEYBINDS:
            if a != action and self.kn(a) == name:
                self.key_msg.setText(f"⚠ {name} is already used for “{_t}” - pick another key.")
                return False
        keys[action] = name
        self.set_cfg("keys", keys)
        self.key_msg.setText(f"✓ {name} saved.")
        self.update_key_labels()
        return True

    def reset_keys(self):
        self.set_cfg("keys", {})
        for a, kb in self.key_buttons.items():
            kb.name = self.kn(a)
            kb.setText(kb.name)
        self.update_key_labels()
        self.key_msg.setText("Keys reset to defaults.")

    def set_notify(self, key, on):
        n = dict(self.cfg.get("notify") or {})
        n[key] = bool(on)
        self.set_cfg("notify", n)

    def reload_keep(self):
        self.keep_list.clear()
        for w in self.cfg.get("keep_fish", []):
            self.keep_list.addItem(w)

    def save_keep(self, words):
        clean = []
        for w in words:
            w = w.strip()
            if w and w.lower() not in [c.lower() for c in clean]:
                clean.append(w[:40])
        self.set_cfg("keep_fish", clean)
        self.reload_keep()

    def keep_add(self):
        w, ok = QInputDialog.getText(self, "Keep a fish", "Name or part of a name (e.g. shark, Orca, Bluefin Tuna):")
        if ok and w.strip():
            self.save_keep(self.cfg.get("keep_fish", []) + [w])

    def keep_edit(self):
        it = self.keep_list.currentItem()
        if not it:
            return
        w, ok = QInputDialog.getText(self, "Edit", "Name or part of a name:", text=it.text())
        if ok:
            words = [w if x == it.text() else x for x in self.cfg.get("keep_fish", [])]
            self.save_keep(words)

    def keep_remove(self):
        it = self.keep_list.currentItem()
        if it:
            self.save_keep([x for x in self.cfg.get("keep_fish", []) if x != it.text()])

    def keep_seen(self):
        it = self.drop_list.currentItem()
        if it:
            self.save_keep(self.cfg.get("keep_fish", []) + [it.data(Qt.UserRole)])
            self._keep_sig = None
            self.refresh_keep_lists()

    def unkeep_seen(self):
        """Remove the keep-list words that keep this fish."""
        it = self.kept_list.currentItem()
        if not it:
            return
        sp = it.data(Qt.UserRole)
        words = self.cfg.get("keep_fish", [])
        left = [w for w in words if not self.fish_mem.keep(sp, [w], record=False)]
        gone = [w for w in words if w not in left]
        if gone and self.ask("Stop keeping", f"Remove {', '.join(repr(w) for w in gone)} from your keep list? "
                             "Other fish matching it won't be kept either."):
            self.save_keep(left)
            self._keep_sig = None
            self.refresh_keep_lists()

    def refresh_keep_lists(self):
        """Keeping / Not keeping: every species caught or seen, split by the keep list."""
        words = self.cfg.get("keep_fish", [])
        caught = self.fish_mem.data.get("fish", {})
        seen = dict(self.fish_mem.seen())
        names = sorted(set(caught) | set(seen), key=lambda k: -(caught.get(k, {}).get("n", 0) + seen.get(k, {}).get("n", 0)))
        sig = (tuple(words), tuple((k, caught.get(k, {}).get("n"), seen.get(k, {}).get("n")) for k in names))
        if sig == getattr(self, "_keep_sig", None):
            return
        self._keep_sig = sig
        for lw in (self.kept_list, self.drop_list):
            lw.clear()
        for k in names[:80]:
            c, v = caught.get(k, {}), seen.get(k, {})
            bits = [f"caught {c['n']}" if c.get("n") else "", f"best {c['best']}lb" if c.get("best") else "",
                    f"dropped {v['dropped']}" if v.get("dropped") else ""]
            w = QListWidgetItem(f"{k}   " + " · ".join(b for b in bits if b))
            w.setData(Qt.UserRole, k)
            (self.kept_list if self.fish_mem.keep(k, words, record=False) else self.drop_list).addItem(w)

    def delayed_fish(self):
        self.fisher.status = "Starting in 3 s - click into Roblox now"
        QTimer.singleShot(3000, self.fisher.start_fishing)

    def update_overlay(self, now):
        """Statistics on top of the game while fishing (Settings > On-screen statistics)."""
        cfg, f = self.cfg, self.fisher
        want = cfg.get("overlay_on", True) and cfg.get("mode") == "Fishing" and (f.running or getattr(f, "manual", False))
        if want and now - getattr(self, "_front_t", 0) > 1.0:          # only while the game (or this app) is in front
            self._front_t = now
            try:
                from AppKit import NSWorkspace
                app = NSWorkspace.sharedWorkspace().frontmostApplication()
                name = str(app.localizedName() or "") if app else ""
                self._front_ok = "roblox" in name.lower() or app.processIdentifier() == os.getpid()
            except Exception:  # noqa: BLE001
                self._front_ok = True
        want = want and getattr(self, "_front_ok", True) and core.hud.roblox_found()
        ov = getattr(self, "overlay", None)
        if not want:
            self._engine_overlay = None
            if ov and ov.isVisible():
                ov.hide()
            return
        if ENGINE:
            ov = _OverlayData()
        elif ov is None:
            ov = self.overlay = StatsOverlay()
        sm = f.summary()
        pn = f.panel if f.state in ("REELING", "MANUAL_REEL") else {}
        mins = (now - f.started) / 60 if f.started else 0
        dur = f"{int(mins // 60)}h {int(mins % 60):02d}m" if mins >= 60 else f"{int(mins)}m"
        white, dim, green, orange, red = "#ffffff", "#d7dbe2", "#7be3ad", "#ffc073", "#ff8a8a"
        lines = [(f"{sm['caught']} fish · {sm['per_hour']:.0f}/h · {dur}", white)]
        kept = (getattr(self.session, "agg", None) or {}).get("kept", 0)
        lines.append((f"Kept {kept} · Dropped {sm.get('dropped', 0)} · Away {sm['escaped']}", dim))
        # next fish (refreshed after each catch)
        if getattr(self, "_eta_n", None) != sm["caught"] or now - getattr(self, "_eta_t", 0) > 60:
            self._eta_n, self._eta_t = sm["caught"], now
            kw = cfg.get("keep_fish", [])
            nk = self.fish_mem.next_keeper(kw) if kw else None
            shark = next((g for g in self.fish_mem.rare_stats(kw)["groups"] if g["group"] == "Shark"), None)
            self._eta_lines = []

            def eta(pr):
                if not pr or pr.get("p") is None or pr.get("n50") is None:
                    return None
                m = pr.get("min50")
                return f"~{m:.0f} min" if m is not None else f"~{pr['n50']} catches"
            if eta(nk):
                self._eta_lines.append((f"Next keeper {eta(nk)} ({nk['p'] * 100:.0f}% a catch)", green))
            if shark and eta(shark):
                self._eta_lines.append((f"Next shark {eta(shark)} ({shark['p'] * 100:.1f}% a catch)", green))
        lines += self._eta_lines
        rod, inv = sm.get("rod"), sm.get("inventory")
        bits = []
        if rod and rod[1] is not None:
            bits.append(f"Rod {rod[1]}/{rod[2]}")
        if inv:
            bits.append(f"Inventory {inv[0]}/{inv[1]}")
        if bits:
            lines.append((" · ".join(bits), dim))
        if f.state == "WAIT_ROD":
            lines.append(("Equip your fishing rod", orange))
        pw = getattr(self, "playerwatch", None)
        if pw and pw.near.present:
            lines.append(("Nearby: " + ", ".join(pw.near.names())[:40], red))
        t = pn.get("tension") if pn else None
        ov.set_content(lines, t, pn.get("mood") if pn else None, cfg.get("overlay_size", "Medium"),
                       cfg.get("overlay_backdrop", False))
        ov.place(core.hud.window_bounds(), cfg.get("overlay_pos", "Left"))
        if ENGINE:
            self._engine_overlay = ov.as_dict()
            return
        if not ov.isVisible():
            ov.show()
        elif now - getattr(self, "_ov_front_t", 0) > 5:      # make sure macOS keeps it in front of the game
            self._ov_front_t = now
            ov._mac_float()

    def refresh_fishing(self, now):
        f = self.fisher
        names = {"IDLE": "Fishing (stopped)", "CASTING": "Casting", "WAITING": "Waiting for a bite",
                 "REELING": "Reeling in", "CAUGHT": "Caught!",
                     "MANUAL": "Manual mode (you play)", "MANUAL_REEL": "Manual: you're reeling",
                     "WAIT_ROD": "Waiting for your rod"}
        self.fish_state.setText(names.get(f.state, f.state))
        on = getattr(f, "manual", False)
        self.manual_btn.setText("Manual mode: ON (press to stop)" if on else "Manual mode (you play, it learns)")
        self.mini_manual_btn.setText("Manual ✓" if on else "Manual")
        self.fish_code.setText(self.code_text())
        if now - getattr(self, "_watch_t", 0) > 1:
            self._watch_t = now
            self.refresh_watch_panel()
        self.fish_status.setText(f.status)
        self.fish_count.setText(str(f.caught))
        st = f.panel if f.state in ("REELING", "MANUAL_REEL") else {"tension": 0, "progress": 0, "mood": None}
        self.fish_reel.setText(("reeling" if f.io.held else "letting go") if f.state == "REELING" else "")
        pn = f.panel
        self.fish_seen.setText("Fishing panel: " + (f"seen - tension {pn['tension'] * 100:.0f}%, progress "
                                                     f"{pn['progress'] * 100:.0f}%" if pn.get("visible") else "not on screen"))
        sm = f.summary()
        for k, n in self.tile_nums.items():
            v = sm.get(k, 0) or 0
            n.setText(f"{v:.0f}" if k == "per_hour" else str(v))
        self.set_pills(f)
        inv = sm.get("inventory")
        self.fish_learn.setText("Learned: " + self.fish_mem.summary(f.rod))
        if now - getattr(self, "_seen_t", 0) > 3 and self.pages.currentIndex() == 0:
            self._seen_t = now
            self.refresh_keep_lists()
        if False:
            self._seen_t = now
            seen = self.fish_mem.seen()[:30]
            sig = tuple((k, v["n"]) for k, v in seen)
            if sig != getattr(self, "_seen_sig", None):
                self._seen_sig = sig
                self.seen_list.clear()
                for k, v in seen:
                    w = QListWidgetItem(f"{k}  ·  seen {v['n']}, kept {v['kept']}, dropped {v['dropped']}")
                    w.setData(Qt.UserRole, k)
                    self.seen_list.addItem(w)
        rod = sm.get("rod")
        self.fish_last.setText("   ".join(x for x in (
            (f"Rod: {rod[0]} {rod[1]}/{rod[2]} uses" + (f" (~{rod[3]} catches left)" if rod[3] is not None else ""))
            if rod and rod[1] is not None else "",
            f"Last catch: {sm['last']}" if sm["last"] else "",
            f"Inventory: {inv[0]}/{inv[1]} units ({inv[0] / max(1, inv[1]) * 100:.0f}%)" if inv else "") if x))
        self.fish_health.setText("" if core.hud.roblox_found() else
                                 ("Roblox is fullscreen in another Space - switch to it." if core.hud.roblox_elsewhere()
                                  else "Roblox isn't visible on this screen."))
        if self.fish_popup:
            t, name = self.fish_popup
            self.fish_popup = None
            self.show_toast("Fish caught!", name or "Nice catch.")
        if now - getattr(self, "_stats_t", now - 60) > 300:             # every 5 minutes: everything to the database
            self._stats_t = now
            self.sync_stats()
            self.sync_memory()
        active = f.running or getattr(f, "manual", False)
        if getattr(self, "_was_fishing", False) and not active:        # stopped: save the session
            self.fish_mem.end_session(f.started or now, now, f.caught, f.escaped)
            self.sync_stats()
            self.sync_memory()
        self._was_fishing = active
        # live statistics: after every catch (or fish that got away), send fresh stats to the dashboard
        tally = (f.caught, f.escaped, self.session.code)
        if tally != getattr(self, "_stats_tally", None):
            self._stats_tally = tally
            self._stats_dirty = True
        if getattr(self, "_stats_dirty", False) and self.session.code and \
                now - getattr(self, "_stats_live_t", 0) >= 3 and not getattr(self, "_stats_busy", False):
            self._stats_dirty, self._stats_live_t, self._stats_busy = False, now, True

            def push():
                try:
                    self.session.push_stats(self.fish_mem.export(self.cfg.get("keep_fish", [])))
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    self._stats_busy = False
            threading.Thread(target=push, daemon=True).start()
        if now - getattr(self, "_fish_live_t", 0) > 1 and active:
            self._fish_live_t = now
            inv = sm.get("inventory") or (None, None)
            pn = f.panel if f.state in ("REELING", "MANUAL_REEL") else {}
            self.session.update_live(state=names.get(f.state, f.state), detail=f.status, load=None, fuel=None,
                                     speed=None, offer=None, driving=active, mode="fishing",
                                     caught=sm["caught"], escaped=sm["escaped"], dropped=sm.get("dropped", 0),
                                     per_hour=sm["per_hour"], last_fish=sm["last"], inv_used=inv[0],
                                     inv_total=inv[1], tension=pn.get("tension"), progress=pn.get("progress"),
                                     mood=pn.get("mood"))

    def show_toast(self, title, text):
        """Small pop-up near the top of the window that fades out by itself after a few seconds."""
        t = QLabel(f"<b style='font-size:16px'>{title}</b><br>{text}", self)
        t.setStyleSheet(f"background:{C['panel']};border:2px solid {C['gps']};border-radius:12px;padding:12px 16px;")
        t.setAlignment(Qt.AlignCenter)
        t.adjustSize()
        t.move(max(10, (self.width() - t.width()) // 2), 16)
        t.show()
        t.raise_()
        QTimer.singleShot(4500, t.deleteLater)

    def page_drive(self, lay):
        # status + speed
        top, tl = card()
        row = QHBoxLayout()
        left = QVBoxLayout()
        self.state_lbl = label("", "h1")
        self.status_lbl = label("", "dim", wrap=True)
        left.addWidget(self.state_lbl)
        left.addWidget(self.status_lbl)
        row.addLayout(left, 1)
        right = QVBoxLayout()
        self.speed_big = label("– / – mph", "big")
        self.speed_big.setAlignment(Qt.AlignRight)
        self.speed_big.setToolTip("Your speed / the posted speed limit (or the speed it's aiming for)")
        self.speed_sub = label("", "dim")
        self.speed_sub.setAlignment(Qt.AlignRight)
        right.addWidget(self.speed_big)
        right.addWidget(self.speed_sub)
        row.addLayout(right)
        tl.addLayout(row)
        bars = QGridLayout()
        bars.addWidget(label("Trailer load", "dim"), 0, 0)
        self.load_bar = QProgressBar()
        self.load_bar.setObjectName("load")
        self.load_bar.setRange(0, 100)
        self.load_bar.setTextVisible(False)
        bars.addWidget(self.load_bar, 0, 1)
        self.load_txt = label("–", "dim")
        bars.addWidget(self.load_txt, 0, 2)
        bars.addWidget(label("Fuel", "dim"), 1, 0)
        self.fuel_bar = QProgressBar()
        self.fuel_bar.setObjectName("fuel")
        self.fuel_bar.setRange(0, 100)
        self.fuel_bar.setTextVisible(False)
        bars.addWidget(self.fuel_bar, 1, 1)
        self.fuel_txt = label("–", "dim")
        bars.addWidget(self.fuel_txt, 1, 2)
        bars.setColumnStretch(1, 1)
        tl.addLayout(bars)
        self.seen_lbl = label("", "dim", wrap=True)
        tl.addWidget(self.seen_lbl)
        self.mem_lbl = label("", "dim", wrap=True)
        self.mem_lbl.setToolTip("Route memory: each contract's road is remembered so later runs slow down before "
                                "known bends and stops")
        tl.addWidget(self.mem_lbl)
        btns = QHBoxLayout()
        b = QPushButton("Start in 3 s  (F10)")
        b.setObjectName("primary")
        b.clicked.connect(self.delayed_start)
        btns.addWidget(b)
        s = QPushButton("Stop  (F12)")
        s.setObjectName("danger")
        s.clicked.connect(lambda: self.driver.stop("Stopped"))
        btns.addWidget(s)
        btns.addStretch(1)
        trip = self.flag("Trip mode", "trip_mode")
        trip.setToolTip("Waits for the trailer to load, drives, and logs the delivery and pay")
        btns.addWidget(trip)
        tl.addLayout(btns)
        self.upd_now1 = QPushButton("Update available - Update now")
        self.upd_now1.setObjectName("primary")
        self.upd_now1.clicked.connect(lambda: self.install_update(confirm=False))
        self.upd_now1.hide()
        tl.addWidget(self.upd_now1)
        hrow = QHBoxLayout()
        self.health = label("", "warn", wrap=True)
        hrow.addWidget(self.health, 1)
        self.health_btn = QPushButton("Find minimap")
        self.health_btn.clicked.connect(self.find_minimap_now)
        hrow.addWidget(self.health_btn)
        tl.addLayout(hrow)
        lay.addWidget(top)

        # preview + route
        mid = QHBoxLayout()
        pv, pl = card("Minimap")
        self.preview = QLabel("Preview appears while the minimap is visible")
        self.preview.setObjectName("dim")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(260, 260)
        self.preview.setStyleSheet(f"background:{C['well']};border-radius:10px;")
        pl.addWidget(self.preview)
        pl.addWidget(label("dark grey road · light grey sidewalk · pink GPS route · brown dirt · green steering", "dim", wrap=True))
        mid.addWidget(pv, 1)
        rt, rl = card("Route")
        rl.addWidget(label("Profile", "dim"))
        self.profile_box = self.combo(list(self.routes), self.cfg["last_profile"], self.on_profile)
        rl.addWidget(self.profile_box)
        pb = QHBoxLayout()
        for text, fn in (("New", self.new_route), ("Delete", self.delete_route), ("Import…", self.import_routes)):
            x = QPushButton(text)
            x.clicked.connect(fn)
            pb.addWidget(x)
        rl.addLayout(pb)
        rl.addWidget(label("Follow route colour", "dim"))
        rl.addWidget(self.combo(list(self.cfg["colors"]) + ["Both"], self.cfg["follow"],
                                lambda v: self.set_cfg("follow", v)))
        rl.addWidget(label("Traffic lights", "dim"))
        rl.addWidget(self.combo(["Obey", "Run red lights"], self.cfg["traffic_lights"],
                                lambda v: self.set_cfg("traffic_lights", v)))
        rl.addWidget(label("Speed limit", "dim"))
        lr = QHBoxLayout()
        self.limit_mode = self.combo(["Read signs", "Manual", "Off"], self.cfg.get("limit_mode", "Read signs"),
                                     self.on_limit_mode)
        self.limit_mode.setToolTip("Read signs: follows speed-limit signs and remembers each one until the next.\n"
                                   "Manual: always uses the number you set.\nOff: ignores limits and uses the "
                                   "profile's top speed.")
        lr.addWidget(self.limit_mode, 1)
        from PySide6.QtWidgets import QSpinBox

        class Spin(QSpinBox):
            def wheelEvent(self, e):
                e.ignore()
        self.manual_limit = Spin()
        self.manual_limit.setRange(5, 120)
        self.manual_limit.setSingleStep(5)
        self.manual_limit.setSuffix(" mph")
        self.manual_limit.setValue(int(self.cfg.get("manual_limit", 35)))
        self.manual_limit.valueChanged.connect(lambda v: self.set_cfg("manual_limit", int(v)))
        self.manual_limit.setEnabled(self.cfg.get("limit_mode", "Read signs") == "Manual")
        lr.addWidget(self.manual_limit)
        rl.addLayout(lr)
        road = self.flag("Stick to road", "stick_to_road")
        road.setToolTip("GPS picks the way, the road picks the line")
        rl.addWidget(road)
        rl.addStretch(1)
        mid.addWidget(rt, 1)
        lay.addLayout(mid)

        # options
        op, ol = card("Driving options")
        grid = QGridLayout()
        opts = (("Stop signs", "obey_stop_signs"), ("Railroad crossings", "obey_railroad"),
                ("Warning signs", "slow_for_warnings"), ("Watch the road (lanes, rails)", "watch_road"),
                ("Wide truck turns", "wide_turns"),
                ("Prefer grey roads", "prefer_roads"), ("Avoid trees", "avoid_trees"),
                ("Police check (look back)", "police_check"), ("Learn from driving", "learn"),
                ("Turn around / reverse", "auto_turnaround"), ("Unstick (back up)", "auto_unstick"))
        for i, (text, key) in enumerate(opts):
            grid.addWidget(self.flag(text, key), i // 2, i % 2)
        ol.addLayout(grid)
        ol.addWidget(label("Hover any option for a short explanation. Full details are in Guide.", "dim"))
        lay.addWidget(op)

    def page_session(self, lay):
        c, cl = card("Phone dashboard")
        self.code_lbl = label("No session", "code")
        cl.addWidget(self.code_lbl)
        self.code_hint = label("", "dim", wrap=True)
        cl.addWidget(self.code_hint)
        b = QHBoxLayout()
        self.sess_btn = QPushButton("Start session")
        self.sess_btn.setObjectName("primary")
        self.sess_btn.clicked.connect(self.toggle_session)
        b.addWidget(self.sess_btn)
        cp = QPushButton("Copy code")
        cp.clicked.connect(self.copy_code)
        b.addWidget(cp)
        nc = QPushButton("New code")
        nc.setToolTip("Your code stays the same until you press this")
        nc.clicked.connect(self.refresh_code)
        b.addWidget(nc)
        ta = QPushButton("Test alert")
        ta.clicked.connect(lambda: self.session.event("Test", "Notifications are working.", tags=["bell"]))
        b.addWidget(ta)
        b.addStretch(1)
        cl.addLayout(b)
        qr_row = QHBoxLayout()
        self.qr = QLabel()
        qr_row.addWidget(self.qr)
        self.url_lbl = label("", "dim", wrap=True)
        self.url_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        qr_row.addWidget(self.url_lbl, 1)
        cl.addLayout(qr_row)
        lay.addWidget(c)

        s, sl = card("Earnings")
        s.hide()                                          # trucking earnings: not used by the fishing app
        self.sess_stats = label("", "h2")
        self.today_stats = label("")
        self.last_trip = label("", "dim", wrap=True)
        self.offer_lbl = label("", "dim", wrap=True)
        for w in (self.sess_stats, self.today_stats, self.last_trip, self.offer_lbl):
            sl.addWidget(w)
        ob = QPushButton("Open trips spreadsheet")
        ob.clicked.connect(lambda: subprocess.Popen(["open", self.session.csv_path]))
        sl.addWidget(ob, 0, Qt.AlignLeft)
        if not core.hud.HAVE_OCR:
            sl.addWidget(label("Text reading unavailable: earnings use the contract price.", "warn"))
        lay.addWidget(s)

        v, vl = card("App")
        r = QHBoxLayout()
        r.addWidget(label(f"Version {shown_version()}" + (f" · fishing engine {core.version_label(core.APP_VERSION)}" if NATIVE_VERSION else "")))
        r.addWidget(label(core.RELEASE_STAGE.upper(), "tag"))
        r.addStretch(1)
        cu = QPushButton("Check for updates")
        cu.clicked.connect(lambda: self.check_updates(manual=True))
        r.addWidget(cu)
        self.upd_now2 = QPushButton("Update now")
        self.upd_now2.setObjectName("primary")
        self.upd_now2.clicked.connect(lambda: self.install_update(confirm=False))
        self.upd_now2.hide()
        r.addWidget(self.upd_now2)
        vl.addLayout(r)
        self.upd_status = label("", "dim", wrap=True)
        vl.addWidget(self.upd_status)
        top = QCheckBox("Keep this window on top")
        top.setChecked(self.cfg.get("always_on_top", True))
        top.toggled.connect(self.set_on_top)
        vl.addWidget(top)
        mn = self.flag("Shrink to a small panel while Roblox is in front", "mini_on_roblox")
        mn.setToolTip("A small status card (state, fish/speed, Start/Stop) sits in the corner while you play; "
                      "click it to get the full window back")
        vl.addWidget(mn)
        r = QHBoxLayout()
        r.addWidget(label("Small panel:"))
        r.addWidget(self.combo(list(self.MINI_SPOTS), self.cfg.get("mini_pos", "Top right"),
                               lambda v: self.set_mini_look("mini_pos", v)))
        r.addWidget(self.combo(list(self.MINI_SIZES), self.cfg.get("mini_size", "Medium"),
                               lambda v: self.set_mini_look("mini_size", v)))
        r.addStretch(1)
        vl.addLayout(r)
        fs = QCheckBox("Show over fullscreen Roblox (hides the Dock icon)")
        fs.setToolTip("The window appears on top of fullscreen Roblox and on every Space, so clicking it never "
                      "switches you away from the game")
        fs.setChecked(self.cfg.get("over_fullscreen", True))
        fs.toggled.connect(self.set_over_fullscreen)
        vl.addWidget(fs)
        lay.addWidget(v)

    def page_learn(self, lay):
        old = QWidget()                                   # trucking-only cards, kept hidden
        old_lay = QVBoxLayout(old)
        old.hide()
        r, rl = card("Teach with references")
        rl.addWidget(label("Add gameplay clips, screenshots or links to clips. The app watches them with its own "
                           "screen reading and learns bend speeds, braking, your game's road colours and lane width. "
                           "Drag files onto this window, or use the buttons. Nothing is uploaded.", "dim", wrap=True))
        b = QHBoxLayout()
        af = QPushButton("Add videos / photos…")
        af.setObjectName("primary")
        af.clicked.connect(self.add_ref_files)
        b.addWidget(af)
        al = QPushButton("Add link…")
        al.clicked.connect(self.add_ref_link)
        b.addWidget(al)
        rm = QPushButton("Remove selected")
        rm.clicked.connect(self.remove_ref)
        b.addWidget(rm)
        b.addStretch(1)
        rl.addLayout(b)
        self.ref_list = QListWidget()
        self.ref_list.setMinimumHeight(160)
        self.ref_list.setStyleSheet(f"QListWidget{{background:{C['well']};border:1px solid {C['line']};"
                                    f"border-radius:8px;padding:4px}} QListWidget::item{{padding:6px}}")
        rl.addWidget(self.ref_list)
        self.ref_status = label("", "dim", wrap=True)
        rl.addWidget(self.ref_status)
        rl.addWidget(label("Works with .mp4 / .mov clips, screenshots and photos, and links to pages with a video "
                           "(like ClipMac). YouTube and TikTok don't allow direct downloads: save the clip first.",
                           "dim", wrap=True))
        old_lay.addWidget(r)

        fm, fl = card("Fishing memory")
        fl.addWidget(label("Learns from every cast and fight (and from you when you reel by hand with the app open): "
                           "how much tension overshoots after letting go, how high it can safely go per rod, which "
                           "cast strength and aim get bites fastest, and how long bites usually take.", "dim", wrap=True))
        self.fish_mem_lbl = label("", "", wrap=True)
        fl.addWidget(self.fish_mem_lbl)
        self.fish_species = label("", "dim", wrap=True)
        fl.addWidget(self.fish_species)
        lay.addWidget(fm)

        db, dl = card("Memory on this Mac + database")
        dl.addWidget(label("Everything learned and adapted is saved on this Mac as it happens, and sent to the "
                           "database (MySQL through your website, encrypted with your session code) every 5 minutes "
                           "and when you quit. When the app opens it downloads the database copy and uses it if "
                           "it's newer.", "dim", wrap=True))
        self.db_status = label("", "", wrap=True)
        dl.addWidget(self.db_status)
        row = QHBoxLayout()
        sn = QPushButton("Send to database now")
        sn.setObjectName("primary")
        sn.clicked.connect(self.send_now)
        row.addWidget(sn)
        rt = QPushButton("Retrieve from database now")
        rt.clicked.connect(self.retrieve_now)
        row.addWidget(rt)
        row.addStretch(1)
        dl.addLayout(row)
        row2 = QHBoxLayout()
        cl = QPushButton("Clear Mac memory files")
        cl.setObjectName("danger")
        cl.clicked.connect(self.clear_mac_memory)
        row2.addWidget(cl)
        sf = QPushButton("Show files")
        sf.clicked.connect(lambda: subprocess.Popen(["open", core.DATA_DIR]))
        row2.addWidget(sf)
        row2.addStretch(1)
        dl.addLayout(row2)
        self.db_msg = label("", "dim", wrap=True)
        dl.addWidget(self.db_msg)
        self.db_buttons = (sn, rt, cl)
        lay.addWidget(db)

        m, ml = card("Route memory")
        ml.addWidget(label("Every contract you run is remembered (contract price + distance + minimap patterns). "
                           "Later runs slow down before known bends, stops and tricky spots. Stored in a small "
                           "database on this Mac, about 5-10 KB per km.", "dim", wrap=True))
        self.mem_list = QListWidget()
        self.mem_list.setMinimumHeight(140)
        self.mem_list.setStyleSheet(self.ref_list.styleSheet())
        ml.addWidget(self.mem_list)
        mb = QHBoxLayout()
        fg = QPushButton("Forget selected route")
        fg.clicked.connect(self.forget_route)
        mb.addWidget(fg)
        mb.addStretch(1)
        self.mem_size = label("", "dim")
        mb.addWidget(self.mem_size)
        ml.addLayout(mb)
        old_lay.addWidget(m)
        lay.addWidget(old)

    def slider(self, grid, row, text, lo, hi, step, get, put):
        grid.addWidget(label(text), row, 0)
        sl = Slider(Qt.Horizontal)
        k = round(1 / step) if step < 1 else 1
        sl.setRange(int(lo * k), int(hi * k))
        sl.setSingleStep(max(1, int(step * k)))
        sl.setValue(int(round(get() * k)))
        val = label(f"{get():g}", "dim")
        val.setMinimumWidth(44)

        def changed(x):
            v = x / k
            if step >= 1:
                v = round(v / step) * step
            val.setText(f"{v:g}")
            put(v)
        sl.valueChanged.connect(changed)
        grid.addWidget(sl, row, 1)
        grid.addWidget(val, row, 2)
        return sl, val, k

    def page_tuning(self, lay):
        p, pl = card("Route profile (saved per profile)")
        g = QGridLayout()
        for i, (key, (text, lo, hi, step)) in enumerate(core.PROFILE_FIELDS.items()):
            self.sliders[key] = self.slider(g, i, text, lo, hi, step, lambda k=key: self.profile()[k],
                                            lambda v, k=key: self.on_slider(k, v))
        g.setColumnStretch(1, 1)
        pl.addLayout(g)
        lay.addWidget(p)

        a, al = card("App settings")
        g2 = QGridLayout()
        rows = (("Line colour tolerance", "color_tol", 10, 150, 1, False),
                ("Fuel alert below (%)", "fuel_warn", 5, 50, 1, True),
                ("Stop driving below fuel (%)", "fuel_stop", 0, 30, 1, True),
                ("Look-back drag (points)", "look_back_px", 200, 1500, 50, False),
                ("Police check every (s)", "police_every", 3, 30, 1, False))
        for i, (text, key, lo, hi, step, pct) in enumerate(rows):
            self.slider(g2, i, text, lo, hi, step,
                        lambda k=key, p=pct: self.cfg[k] * (100 if p else 1),
                        lambda v, k=key, p=pct: self.set_cfg(k, v / 100 if p else int(v)))
        g2.addWidget(label("Gearbox"), len(rows), 0)
        gb = self.combo(["Manual", "Automatic"], self.cfg.get("gearbox", "Manual"), lambda v: self.set_cfg("gearbox", v))
        gb.setToolTip("Manual: the app shifts with R (up) and F (down) and learns each car's shift points")
        g2.addWidget(gb, len(rows), 1)
        g2.setColumnStretch(1, 1)
        al.addLayout(g2)
        br = QHBoxLayout()
        t = QPushButton("Test look-back")
        t.clicked.connect(self.test_look_back)
        br.addWidget(t)
        r = QPushButton("Reset learning")
        r.clicked.connect(self.reset_learning)
        br.addWidget(r)
        br.addStretch(1)
        al.addLayout(br)
        self.learn_lbl = label("", "dim")
        al.addWidget(self.learn_lbl)
        lay.addWidget(a)

    def page_guide(self, lay):
        g, gl = card()
        tb = QTextBrowser()
        tb.setOpenExternalLinks(False)
        html = [f"<style>h3{{color:{C['gps']};margin:14px 0 4px}} p{{margin:3px 0}} b{{color:{C['ink']}}}"
                f" span{{color:{C['dim']}}}</style>"]
        for kind, body in GUIDE_FISHING(core.GUIDE):
            if kind == "h":
                html.append(f"<h3>{body}</h3>")
            else:
                name, desc = body
                html.append(f"<p><b>{name}</b> <span>— {desc}</span></p>")
        tb.setHtml("".join(html))
        tb.setMinimumHeight(520)
        gl.addWidget(tb)
        lay.addWidget(g)

    # ---------------------------------------------------------------- references / memory
    def add_refs(self, sources):
        added = sum(1 for s in sources if self.teach_lib.add(s))
        if added:
            self.teach_lib.process_waiting(self.teacher)
        elif sources:
            QMessageBox.information(self, "CH Fishing", "Those files aren't videos or pictures the app can read.")
        self._ref_sig = None

    def add_ref_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add videos or photos", os.path.expanduser("~"),
                                                "Videos and pictures (*.mp4 *.mov *.m4v *.png *.jpg *.jpeg *.heic "
                                                "*.webp *.gif *.tiff)")
        self.add_refs(paths)

    def add_ref_link(self):
        url, ok = QInputDialog.getText(self, "Add link", "Link to a clip, video or picture:")
        if ok and url.strip():
            if not url.strip().lower().startswith(("http://", "https://")):
                QMessageBox.information(self, "CH Fishing", "That doesn't look like a link (it should start with https://).")
                return
            self.add_refs([url.strip()])

    def remove_ref(self):
        it = self.ref_list.currentItem()
        if it:
            self.teach_lib.remove(it.data(Qt.UserRole))
            self._ref_sig = None

    def forget_route(self):
        it = self.mem_list.currentItem()
        if it and self.ask("Forget route", f"Forget everything remembered about\n{it.data(Qt.UserRole)}?"):
            self.driver.memory.forget(it.data(Qt.UserRole))
            self._mem_t = 0

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        srcs = [u.toLocalFile() if u.isLocalFile() else u.toString() for u in e.mimeData().urls()]
        self.add_refs(srcs)
        self.nav.setCurrentRow(self.PAGES.index("Learn"))

    def refresh_learn(self, now):
        if now - getattr(self, "_fm_t", 0) > 2:
            self._fm_t = now
            self.fish_mem_lbl.setText(self.fish_mem.summary(self.fisher.rod))
            sp = self.fish_mem.species()[:12]
            self.fish_species.setText("Caught so far: " + ", ".join(
                f"{k} ×{v['n']}" + (f" (best {v['best']}lb)" if v.get("best") else "") for k, v in sp) if sp else "")
            self.db_status.setText(self.db_status_text(now))
        lib = self.teach_lib
        items = lib.items()
        busy = lib.busy
        sig = (tuple((i["id"], i["status"]) for i in items), busy)
        if sig != self._ref_sig:
            self._ref_sig = sig
            cur = self.ref_list.currentItem()
            keep = cur.data(Qt.UserRole) if cur else None
            self.ref_list.clear()
            for i in items:
                l = i["learned"]
                if busy and busy[0] == i["id"]:
                    st = f"working… {busy[2]} ({busy[1]}%)"
                elif i["status"] == "done":
                    bits = [f"{l.get('frames', 0)} frames"]
                    if l.get("bends"):
                        bits.append(f"{l['bends']} bend speeds")
                    if l.get("stops"):
                        bits.append(f"{l['stops']} stops")
                    if l.get("road_colour"):
                        bits.append("road colour tuned")
                    if l.get("note"):
                        bits.append(l["note"])
                    st = "learned: " + ", ".join(bits)
                else:
                    st = i["status"]
                icon = {"video": "🎬", "photo": "🖼", "link": "🔗"}.get(i["kind"], "•")
                w = QListWidgetItem(f"{icon}  {i['name']}\n      {st}")
                w.setData(Qt.UserRole, i["id"])
                self.ref_list.addItem(w)
                if i["id"] == keep:
                    self.ref_list.setCurrentItem(w)
            self.ref_status.setText(f"{len(items)} reference(s)" + (" · learning in the background" if busy else ""))
        if now - getattr(self, "_mem_t", 0) > 5:
            self._mem_t = now
            mem = self.driver.memory
            cur = self.mem_list.currentItem()
            keep = cur.data(Qt.UserRole) if cur else None
            self.mem_list.clear()
            for key, runs, updated in mem.routes():
                w = QListWidgetItem(f"{key}\n      {mem.summary(key)}")
                w.setData(Qt.UserRole, key)
                self.mem_list.addItem(w)
                if key == keep:
                    self.mem_list.setCurrentItem(w)
            self.mem_size.setText(f"{mem.size_bytes() / 1024:.0f} KB on disk")

    # ---------------------------------------------------------------- handlers
    def set_cfg(self, key, value):
        self.cfg[key] = value
        self.save_config()

    def on_limit_mode(self, mode):
        self.cfg["limit_mode"] = mode
        self.cfg["follow_posted_limits"] = mode == "Read signs"      # only read signs when they're used
        self.save_config()
        self.manual_limit.setEnabled(mode == "Manual")

    def set_on_top(self, on):
        self.set_cfg("always_on_top", bool(on))
        self.setWindowFlag(Qt.WindowStaysOnTopHint, bool(on))
        self.show()
        QTimer.singleShot(100, self.apply_fullscreen_overlay)

    def set_over_fullscreen(self, on):
        self.set_cfg("over_fullscreen", bool(on))
        self.apply_fullscreen_overlay()

    def apply_fullscreen_overlay(self):
        if QGuiApplication.platformName() != "cocoa":       # only on a real Mac screen (not the build check)
            return
        core.float_over_fullscreen(self.winId(), bool(self.cfg.get("over_fullscreen", True)),
                                   top=bool(self.compact and not getattr(self, "hidden_mode", False)))

    # ---------------------------------------------------------------- update announcement
    def announce_update(self, info):
        """A new version was found: notification + a 'what's new' announcement (not while driving)."""
        ver = info["version"]
        core.notify("CH Fishing update", f"{ver} is available. Open CH Fishing to install it.")
        if self.session.code and core.notify_allowed(self.cfg, "Update available"):
            self.session.event("Update available", f"CH Fishing {core.version_label(ver)} is available. Open the app to install it.",
                               tags=["arrow_up"], priority=3)

        def work():
            notes = []
            try:
                import json as _json
                data, _ = core.updater._fetch(self.site.base + "changelog.json", 256 * 1024) if self.site.base \
                    else (b"{}", None)
                for r in (_json.loads(data).get("app") or []):
                    if r.get("version") == ver:
                        notes = [str(r.get("title", ""))] + [str(c) for c in r.get("changes", [])][:12]
                        break
            except Exception:
                pass
            self._pending_announce = (ver, notes)
        threading.Thread(target=work, daemon=True).start()

    def show_announcement(self):
        ver, notes = self._pending_announce
        self._pending_announce = None
        box = QMessageBox(self)
        box.setWindowTitle("Update available")
        box.setIconPixmap(QPixmap(os.path.join(core.HERE, "AppIcon.png")).scaled(64, 64, Qt.KeepAspectRatio,
                                                                                  Qt.SmoothTransformation))
        box.setText(f"<b>CH Fishing {core.version_label(ver)} is available</b><br>You have {core.version_label(core.APP_VERSION)}.")
        if notes:
            title, changes = notes[0], notes[1:]
            box.setInformativeText(f"<b>{title}</b><ul>" + "".join(f"<li>{c}</li>" for c in changes) + "</ul>")
        inst = box.addButton("Install now", QMessageBox.AcceptRole)
        box.addButton("Later", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is inst:
            self.install_update(confirm=False)

    def ask(self, title, text):
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def on_profile(self, name):
        if not name or name not in self.routes:
            return
        self.cfg["last_profile"] = name
        self.save_config()
        for key, (sl, val, k) in self.sliders.items():
            sl.blockSignals(True)
            sl.setValue(int(round(self.profile()[key] * k)))
            val.setText(f"{self.profile()[key]:g}")
            sl.blockSignals(False)

    def on_slider(self, key, v):
        p = self.profile()
        p[key] = float(v)
        if p["look_max"] <= p["look_min"]:
            p["look_max"] = p["look_min"] + 2
        self.save_routes()

    def reload_profiles(self, select):
        self.profile_box.blockSignals(True)
        self.profile_box.clear()
        self.profile_box.addItems(list(self.routes))
        self.profile_box.setCurrentText(select)
        self.profile_box.blockSignals(False)
        self.on_profile(select)

    def new_route(self):
        name, ok = QInputDialog.getText(self, "New route", "Name (e.g. Jamestown → Rockdale):")
        if ok and name.strip():
            self.routes[name.strip()] = dict(self.profile())
            self.save_routes()
            self.reload_profiles(name.strip())

    def delete_route(self):
        if len(self.routes) <= 1:
            return
        name = self.cfg["last_profile"]
        if self.ask("Delete route", f"Delete route '{name}'?"):
            del self.routes[name]
            self.save_routes()
            self.reload_profiles(next(iter(self.routes)))

    def import_routes(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import routes", "", "Route JSON (*.json)")
        if not path:
            return
        try:
            new = core.load_json(path, {})
            base = core.DEFAULT_ROUTES["Default"]
            for name, vals in new.items():
                self.routes[name] = {k: float(vals.get(k, base[k])) for k in base}
            self.save_routes()
            self.reload_profiles(self.cfg["last_profile"])
            QMessageBox.information(self, "Imported", f"Imported {len(new)} route(s).")
        except Exception as e:
            QMessageBox.critical(self, "Import failed", str(e))

    def delayed_start(self):
        self.driver.status = "Starting in 3 s - click into Roblox now"
        QTimer.singleShot(3000, self.driver.start_driving)

    def find_minimap_now(self):
        if getattr(self.driver, "map_problem", None) == "no-permission":
            core.hud.request_screen_capture()
            subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"])
            return

        def work():
            with core.grabber() as sct:
                ok = self.driver.locate_minimap(sct, "manual")
            self.driver.status = "Minimap found" if ok else "Couldn't find the minimap: is Roblox visible on this screen?"
        threading.Thread(target=work, daemon=True).start()

    def test_look_back(self):
        def work():
            with core.grabber() as sct:
                d = self.driver
                d.look_t = 0
                d.maybe_look_back(sct, 0.0, time.time())
                r = getattr(d, "last_look", None)
                d.status = ("Look-back done: " + ("POLICE LIGHTS SEEN" if r and r["hit"] else "no police lights")
                            + " (check the camera came back to normal)") if r else "Look-back skipped"
        threading.Thread(target=work, daemon=True).start()

    def reset_learning(self):
        if self.ask("Reset learning", "Forget everything learned for this profile "
                    "(corner speeds, steering, braking, shift points)?"):
            self.driver.learner.reset(self.cfg["last_profile"])

    def toggle_session(self):
        if self.session.active:
            if self.ask("End session", "Pause this session? Your code stays the same: starting again uses it."):
                self.session.stop()
        else:
            threading.Thread(target=self.session.start, daemon=True).start()

    def refresh_code(self):
        if not self.ask("New session code", "Make a new session code? The old one stops working and anyone "
                        "using it on the website will need the new one. Your all-time stats move to the new code."):
            return

        def work():
            self.session.stop()
            self.session.start(refresh=True)
            old = getattr(self.session, "previous_code", None)
            self.sync_stats(now=True)                 # all-time stats and memory under the new code...
            self.sync_memory(now=True)
            if old:                                   # ...and gone from the old one
                self.site.stats("delete", self.session.fingerprint(old), self.session.owner_hash())
                self.site.stats("delete", self.session.fingerprint(old), self.session.owner_hash(), kind="memory")
        threading.Thread(target=work, daemon=True).start()

    SYNC_SETTINGS = ("keep_fish", "drop_enabled", "reel_with", "reel_style", "cast_hold", "fish_pause",
                     "fish_recast_s", "inv_check", "inv_warn_pct", "rod_warn_pct", "learn_cast", "mod_watch",
                     "mod_keywords", "mod_pause", "mini_on_roblox", "mini_pos", "mini_size", "rod_equip", "keys", "notify", "boat_store",
                     "boat_store_what", "boat_warn_pct")

    def full_snapshot(self):
        """Everything stored: fishing memory (reeling, casting, timings, catches, rods), learned driving style,
        and your fishing settings."""
        snap = self.fish_mem.snapshot()
        snap["settings"] = {k: self.cfg.get(k) for k in self.SYNC_SETTINGS}
        snap["boats"] = self.boats.snapshot()
        try:
            snap["learned"] = self.driver.learner.data
        except Exception:
            pass
        return snap

    def adopt_snapshot(self, snap, force=False):
        """Use what came from the database if it's newer than this Mac's copy (always, with force)."""
        if not self.fish_mem.adopt(snap, force=force):
            return False
        st = snap.get("settings") if isinstance(snap, dict) else None
        if isinstance(st, dict):
            for k in self.SYNC_SETTINGS:
                if k in st and st[k] is not None:
                    self.cfg[k] = st[k]
            self.save_config()
        if isinstance(snap.get("boats"), dict):
            self.boats.adopt(snap["boats"])
        if isinstance(snap.get("learned"), dict):
            try:
                self.driver.learner.data = snap["learned"]
                self.driver.learner._dirty_t = 1
                self.driver.learner.save(force=True)
            except Exception:
                pass
        return True

    # ---------------------------------------------------------------- memory: this Mac <-> database
    SYNC_STATE = "sync_state.json"

    def sync_state(self):
        if not hasattr(self, "_sync"):
            self._sync = core.load_json(os.path.join(core.DATA_DIR, self.SYNC_STATE),
                                        {"sent_hash": None, "sent_t": 0, "pulled_t": 0, "paused": False})
        return self._sync

    def save_sync_state(self):
        core.save_json(os.path.join(core.DATA_DIR, self.SYNC_STATE), self.sync_state())

    @staticmethod
    def snap_hash(snap):
        """Fingerprint of what's stored (ignores save times), to tell whether there are changes not sent yet."""
        import hashlib
        import json as _json
        s = dict(snap)
        s.pop("updated", None)
        f = dict(s.get("fishing") or {})
        f.pop("_updated", None)
        s["fishing"] = f
        return hashlib.sha256(_json.dumps(s, sort_keys=True, default=str).encode()).hexdigest()

    def unsent(self):
        """True when this Mac has changes the database doesn't have yet."""
        try:
            return self.snap_hash(self.full_snapshot()) != self.sync_state().get("sent_hash")
        except Exception:
            return True

    def mark_in_sync(self, pulled=False):
        st = self.sync_state()
        st["sent_hash"] = self.snap_hash(self.full_snapshot())
        st["paused"] = False
        st["pulled_t" if pulled else "sent_t"] = time.time()
        self.save_sync_state()

    def sync_memory(self, now=False, manual=False):
        """Send everything stored to the database (through your website, encrypted with your session code).
        Automatic sends skip when nothing changed, and are paused after the Mac's memory files were cleared (so
        an empty memory never overwrites the database) until you press Send or Retrieve."""
        code = self.session.code or self.session.saved_code()
        if not code or not getattr(self.site, "base", None):
            self._mem_err = "no session code yet" if not code else "no website set"
            return False
        st = self.sync_state()
        if not manual and st.get("paused"):
            return False

        def work():
            self.fish_mem.save()
            snap = self.full_snapshot()
            h = self.snap_hash(snap)
            if not manual and h == st.get("sent_hash"):
                self._mem_ok = True
                return True                                  # nothing new since the last send
            blob = self.session.encrypt_for(code, snap)
            ok = bool(blob) and self.site.stats("put", self.session.fingerprint(code), self.session.owner_hash(),
                                                blob, kind="memory")
            self._mem_ok = ok
            if ok:
                st.update(sent_hash=h, sent_t=time.time(), paused=False)
                self.save_sync_state()
                self._mem_err = None
            else:
                self._mem_err = "the website couldn't be reached"
            return ok
        if now:
            return work()
        threading.Thread(target=work, daemon=True).start()
        return True

    def db_status_text(self, now):
        st = self.sync_state()
        c = self.fish_mem.counts()
        try:
            kb = os.path.getsize(self.fish_mem.path) / 1024
        except OSError:
            kb = 0

        def ago(t):
            if not t:
                return "never"
            m = int((now - t) / 60)
            return "just now" if m < 1 else f"{m} min ago" if m < 60 else f"{m // 60} h ago" if m < 1440 \
                else time.strftime("%b %d", time.localtime(t))
        parts = [f"On this Mac: {c['catches']} catches, {c['species']} species ({kb:.0f} KB).",
                 f"Last sent to the database: {ago(st.get('sent_t'))}. Last retrieved: {ago(st.get('pulled_t'))}."]
        if st.get("paused"):
            parts.append("⚠ Automatic sending is paused because the Mac's memory files were cleared. "
                         "Press Retrieve to get the database copy back, or Send to replace it.")
        elif self.unsent():
            parts.append("Changes on this Mac not sent yet" + (f" ({self._mem_err})." if getattr(self, "_mem_err", None)
                                                             else " - they go with the next 5-minute send."))
        else:
            parts.append("✓ The database is up to date.")
        return "\n".join(parts)

    def run_bg(self, work, done, busy_text):
        """Run `work` off the main thread; call `done(result)` on the main thread when it finishes."""
        for b in getattr(self, "db_buttons", ()):
            b.setEnabled(False)
        self.db_msg.setText(busy_text)
        box = {}
        th = threading.Thread(target=lambda: box.setdefault("r", work()), daemon=True)
        th.start()
        poll = QTimer(self)

        def check():
            if th.is_alive():
                return
            poll.stop()
            for b in getattr(self, "db_buttons", ()):
                b.setEnabled(True)
            done(box.get("r"))
            self._fm_t = 0                                   # refresh the status line now
        poll.timeout.connect(check)
        poll.start(100)

    def send_now(self):
        def done(ok):
            self.db_msg.setText("✓ Sent everything to the database." if ok else
                                f"Couldn't send: {getattr(self, '_mem_err', None) or 'unknown error'}. "
                                "It stays saved on this Mac and will be sent later.")
        self.run_bg(lambda: self.sync_memory(now=True, manual=True), done, "Sending to the database…")

    def retrieve_now(self):
        st = self.sync_state()
        if not st.get("paused") and self.unsent():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Changes not sent yet")
            box.setText("This Mac has memory that hasn't been sent to the database yet.")
            box.setInformativeText("Retrieving replaces this Mac's memory with the database copy, so what was learned "
                                   "since the last send would be lost.\n\nSend it first, or retrieve anyway?")
            send_first = box.addButton("Send first, then retrieve", QMessageBox.AcceptRole)
            anyway = box.addButton("Retrieve anyway", QMessageBox.DestructiveRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is send_first:
                if not self.sync_memory(now=True, manual=True):
                    QMessageBox.warning(self, "Couldn't send", "Couldn't send to the database "
                                        f"({getattr(self, '_mem_err', None) or 'unknown error'}), so nothing was "
                                        "retrieved. Your memory is still on this Mac.")
                    return
            elif box.clickedButton() is not anyway:
                return
        self.run_bg(lambda: download_memory(self), self.finish_retrieve, "Downloading from the database…")

    def finish_retrieve(self, res):
        snap, err = res if res else (None, "unknown error")
        if not snap:
            self.db_msg.setText(f"Nothing retrieved: {err}.")
            return
        self.adopt_snapshot(snap, force=True)
        self.mark_in_sync(pulled=True)
        c = self.fish_mem.counts()
        self.db_msg.setText(f"✓ Retrieved from the database: {c['catches']} catches, {c['species']} species. "
                            "This Mac now uses that memory.")

    def clear_mac_memory(self):
        if not self.ask("Clear Mac memory files",
                        "Delete the memory files on this Mac? That's the fishing memory (reeling, casting, timings, "
                        "catches, rods), the learned style and the downloaded database copy.\n\nThe database copy "
                        "is NOT touched. Automatic sending pauses so the empty memory doesn't overwrite it - press "
                        "Retrieve to get it back, or Send to replace it."):
            return
        if self.fisher.running:
            self.fisher.stop_fishing("Memory cleared")
        self.fish_mem.wipe()
        try:
            self.driver.learner.data = {}
            os.remove(self.driver.learner.path)
        except (OSError, AttributeError):
            pass
        try:
            os.remove(os.path.join(core.DATA_DIR, "cache", "memory_download.hc1"))
        except OSError:
            pass
        st = self.sync_state()
        st.update(sent_hash=None, paused=True)
        self.save_sync_state()
        self._fm_t = 0
        self.db_msg.setText("Cleared the memory files on this Mac. Automatic sending is paused until you press "
                            "Retrieve or Send.")

    def sync_stats(self, now=False):
        """Upload your all-time fishing stats to the website, encrypted with your session code (only someone
        with the code can read them; the website itself can't)."""
        if not self.session.code or not getattr(self.site, "base", None):
            return

        def work():
            blob = self.session.encrypt_for(self.session.code, self.fish_mem.export(self.cfg.get("keep_fish", [])))
            if blob:
                self._stats_ok = self.site.stats("put", self.session.fingerprint(self.session.code),
                                                 self.session.owner_hash(), blob)
        if now:
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def copy_code(self):
        if self.session.code:
            QGuiApplication.clipboard().setText(self.session.code)

    # ---------------------------------------------------------------- updates / website
    def check_updates(self, manual=False):
        if self.upd_busy:
            return
        if manual:
            self.upd_status.setText("Checking for updates…")

        def work():
            try:
                info = self.upd.check()
                self.upd_info = info
                self.upd_msg = (f"Update {core.version_label(info['version'])} is available." if info
                                else f"You're up to date ({core.version_label(core.APP_VERSION)}).")
            except Exception as e:
                import net
                self.upd_msg = "Couldn't check for updates: " + net.explain(e, self.update_url)
        threading.Thread(target=work, daemon=True).start()
        if self.cfg["check_updates"] and not manual:
            QTimer.singleShot(core.UPDATE_EVERY_S * 1000, self.check_updates)   # tiny request

    def site_loop(self):
        sess = self.session

        def work():
            try:
                self.site_status = self.site.status()
            except Exception:
                pass
            if not self.cfg["anonymous_stats"]:
                return
            if not getattr(self, "_pinged_start", False):
                self._pinged_start = True
                self.site.ping({"e": "start", "v": core.APP_VERSION})
            if sess.active:
                if not self.ping_sid:
                    self.ping_sid = secrets.token_hex(16)
                self.site.ping({"e": "session", "v": core.APP_VERSION, "s": self.ping_sid})
            elif self.ping_sid:
                self.site.ping({"e": "end", "v": core.APP_VERSION, "s": self.ping_sid})
                self.ping_sid = None
        threading.Thread(target=work, daemon=True).start()
        QTimer.singleShot(5 * 60 * 1000 if sess.active else 10 * 60 * 1000, self.site_loop)

    def install_update(self, confirm=True):
        info = self.upd_info
        if not info or self.upd_busy:
            return
        if confirm and not self.ask("Install update", f"Install CH Fishing {core.version_label(info['version'])}?\n\nDriving stops, the update is "
                        "downloaded and checked, then the app restarts by itself."):
            return
        self.driver.stop("Updating", sound=None)
        self.upd_busy, self.upd_pct, self.upd_ready = True, 0, None
        self.upd_btn.setEnabled(False)
        self.later_btn.setEnabled(False)

        def progress(p):
            self.upd_pct = p

        def work():
            try:
                self.upd_ready = self.upd.download_and_prepare(info, progress)
            except Exception as e:
                self.upd_msg = f"Update failed: {e}"
                self.upd_busy = False
        threading.Thread(target=work, daemon=True).start()

    def refresh_updates(self):
        if self.upd_ready:
            path, self.upd_ready = self.upd_ready, None
            self.banner_lbl.setText("Restarting into the new version…")
            self.upd.install_and_relaunch(path)
            QTimer.singleShot(300, self.close)
            return
        if self.upd_busy:
            self.banner_lbl.setText(f"Downloading update… {self.upd_pct}%")
            self.banner.show()
            for b in (self.upd_now1, self.upd_now2):
                b.hide()
        elif self.upd_info and self.upd_msg and self.upd_msg.startswith("Update failed"):
            self.banner_lbl.setText(self.upd_msg[:90])
            self.upd_btn.setEnabled(True)
            self.later_btn.setEnabled(True)
        elif self.upd_info:
            self.upd_btn.show()
            for b in (self.upd_now1, self.upd_now2):
                b.setText(f"Update now to {core.version_label(self.upd_info['version'])}" if b is self.upd_now2
                          else f"{core.version_label(self.upd_info['version'])} is available - Update now")
                b.setVisible(not self.upd_busy)
            self.banner_lbl.setText(f"Update {core.version_label(self.upd_info['version'])} is available")
            if getattr(self, "_upd_shown", None) != self.upd_info["version"]:   # each new version shows once
                self._upd_shown = self.upd_info["version"]
                self.banner.show()
                self.announce_update(self.upd_info)
                if not self.isActiveWindow():
                    QApplication.alert(self, 0)                                 # bounce the Dock icon
        if getattr(self, "_pending_announce", None) and not self.driver.running and not self.upd_busy:
            self.show_announcement()                  # waits until you're not driving
        if self.upd_msg:
            self.upd_status.setText(self.upd_msg)
        st = self.site_status
        a = st and st.get("announcement")
        if a and not self.upd_busy and not self.upd_info:
            self.banner_lbl.setText(a["text"][:140])
            self.upd_btn.hide()
            if getattr(self, "_ann_shown", None) != a["text"]:
                self._ann_shown = a["text"]
                self.banner.show()

    # ---------------------------------------------------------------- refresh (UI thread)
    def refresh(self):
        if getattr(self, "_toggle_hide_req", False):     # F9 pressed (seen by the hotkey thread)
            self._toggle_hide_req = False
            self.toggle_hidden()
        d, sess = self.driver, self.session
        now = time.time()
        self.status_lbl.setText(d.status)
        self.state_lbl.setText(core.TRIP_LABELS.get(d.trip_state, "") if self.cfg["trip_mode"]
                               else ("Driving" if d.running else "Manual mode"))
        sn = d.sensors
        spd = sn.fresh_speed()
        mode = self.cfg.get("limit_mode", "Read signs")
        posted = sn.posted_limit if sn.posted_limit and mode == "Read signs" else None
        if mode == "Manual":
            posted = int(self.cfg.get("manual_limit", 35))
        lim = posted or (round(d.cur_target) if d.running and d.cur_target else None)
        self.speed_big.setText(f"{'–' if spd is None else spd} / {lim if lim is not None else '–'} mph")
        self.speed_big.setStyleSheet(f"color:{C['red']};" if sn.over_limit else "")
        g = sn.fresh_gear()
        kind = {"Manual": "your limit", "Off": "limit off"}.get(mode, "posted limit" if posted else "target")
        self.speed_sub.setText(f"{kind}{' · SPEEDING' if sn.over_limit else ''}"
                               f"   gear {g or '–'}{' (top)' if sn.gear_top else ''}")
        for bar, txt, v in ((self.load_bar, self.load_txt, d.level), (self.fuel_bar, self.fuel_txt, d.fuel)):
            bar.setValue(0 if v is None else int(v * 100))
            txt.setText("–" if v is None else f"{v * 100:.0f}%")
        sg, lt = sn.signs, sn.lights
        seen = [n for n, v in (("stop sign", sg.get("stop", 0) > 0.012), ("warning sign", sg.get("warning", 0) > 0.012),
                               ("red light", lt.get("red", 0) > 0), ("green light", lt.get("green", 0) > 0),
                               ("railroad", now - sn.rail_seen_t < 20)) if v]
        self.seen_lbl.setText(("Seeing: " + ", ".join(seen)) if seen else "")
        mem = d.memory
        self.mem_lbl.setText(f"Route memory: {mem.key} - {mem.summary()}" if mem.run is not None else "")
        prob = getattr(d, "map_problem", None)
        msgs = {"no-permission": "Can't see the screen: allow Screen Recording for CH Fishing in System Settings → "
                                 "Privacy & Security, then quit and reopen the app.",
                "no-roblox": "Roblox isn't visible on this screen. Bring Roblox to the front.",
                "roblox-elsewhere": "Roblox is fullscreen in another Space. Switch to Roblox: this window floats "
                                    "on top of it there and keeps reading the game (press F10 to drive).",
                "no-minimap": "Can't find the minimap. Make sure it's showing, then press Find minimap."}
        self.health.setText(msgs.get(prob, ""))
        self.health_btn.setText("Open settings" if prob == "no-permission" else "Find minimap")
        if not hasattr(self, "_perm_asked"):
            self._perm_asked = True
            if core.hud.screen_capture_allowed() is False:
                core.hud.request_screen_capture()

        page = self.pages.currentIndex()
        want = 120 if self.fisher.state in ("REELING", "MANUAL_REEL") else 250  # live numbers while reeling
        if self.timer.interval() != want:
            self.timer.setInterval(want)
        self.refresh_fishing(now)
        try:
            self.update_overlay(now)
        except Exception:  # noqa: BLE001 - the overlay must never break the window
            pass
        if self.compact:
            self.refresh_mini()
        al = self.modwatch.alert
        if al and al != self._mod_shown:
            self._mod_shown = al
            self.show_toast("⚠️  Moderation message!", "Answer it in Roblox: " + al[1][:90])
            self.banner_lbl.setText("⚠️ Moderation message on screen - automation paused. Answer it in Roblox.")
            self.upd_btn.hide()
            self.banner.show()
        self.preview_visible = False                      # no driving preview in the fishing app
        with d.lock:
            im = d.preview
        if im is not None and im is not self._last_prev and self.preview_visible:
            self._last_prev = im
            pm = pil_to_pixmap(im).scaled(300, 300, Qt.KeepAspectRatio, Qt.FastTransformation)
            self.preview.setPixmap(pm)
        if page == self.PAGES.index("Learn"):
            self.refresh_learn(now)
        if page == self.PAGES.index("Boats"):
            self.refresh_boats(now)
        if page == self.PAGES.index("Stats") and now - getattr(self, "_stats_page_t", 0) > 3:
            self._stats_page_t = now
            self.refresh_stats_page(now)
        if False and now - getattr(self, "_learn_t", 0) > 2:
            self._learn_t = now
            self.learn_lbl.setText("Learned: " + d.learner.summary(self.cfg["last_profile"]))

        if sess.code != self._shown_code:
            self._shown_code = sess.code
            self.show_code()
        s = sess.summary() if sess.active else None
        ls = sess.live_status
        site = (self.site.base or "").replace("https://", "").strip("/") or "your website"
        self.sess_stats.setText(
            "No session running" if not s else
            f"Phone dashboard: open {site} and enter the code. " + (
                "Connecting…" if ls["ok"] is None else
                f"\u2713 Live (sent {now - ls['t']:.0f} s ago)" if ls["ok"] else f"\u26a0 Not reaching {site}: {ls['reason']}"))
        today = time.strftime("%Y-%m-%d")
        tt = [t for t in sess.history if str(t.get("date", "")).startswith(today)]
        self.today_stats.setText(f"Today: {len(tt)} trips · ${sum(t.get('earned') or 0 for t in tt):,.0f}")
        if sess.history:
            t = sess.history[-1]
            e = "–" if t.get("earned") is None else f"${t['earned']:,.0f}"
            self.last_trip.setText(f"Last delivery {t['date'][11:]}: {e} in {t['minutes']:.0f} min")
        o = d.offer
        self.offer_lbl.setText(f"Contract on screen: ${o['price']:,.0f} for {o['distance']} {o['unit']}" if o else "")
        self.refresh_updates()
        pst, ptext = sess.push_status()
        if pst in ("limited", "error") and sess.active:
            self.code_hint.setText(ptext)
        visible = self.isVisible() and not self.isMinimized()
        self.timer.setInterval((350 if (d.running or self.fisher.running) else 800) if visible else 2000)

    def show_code(self):
        code = self.session.code
        if not code:
            self.code_lbl.setText("No session")
            self.sess_btn.setText("Start session")
            self.code_hint.setText("Start a session to get a code for the phone dashboard. "
                                   "Trip mode starts one automatically when the trailer loads.")
            self.qr.clear()
            self.url_lbl.setText("")
            return
        self.code_lbl.setText(code)
        self.sess_btn.setText("End session")
        self.code_hint.setText("Enter this code in the dashboard on your phone. It stays the same every time - "
                               "until you press New code. Nobody else can get the same code.")
        from session import push_topic
        url = f"{self.web_url}?code={code}" if self.web_url else None
        self.url_lbl.setText((f"On the same Wi-Fi, scan or open:\n{self.web_url}\n\n" if url else "")
                             + (f"Push alerts: ntfy app → subscribe to\n{push_topic(code)}" if self.cfg["push_alerts"]
                                else "Push alerts are off"))
        if core.qrcode and url:
            q = core.qrcode.QRCode(box_size=4, border=2)
            q.add_data(url)
            q.make(fit=True)
            img = q.make_image(fill_color="black", back_color="white")
            img = img.get_image() if hasattr(img, "get_image") else img._img
            self.qr.setPixmap(pil_to_pixmap(img))

    def closeEvent(self, ev):
        if ENGINE and not getattr(self, "_engine_quitting", False):
            ev.ignore()                              # closing the full window just hides it - the app keeps going
            self.hide()
            return
        if not getattr(self, "_sent_on_close", False):
            self._sent_on_close = True
            self.hide()
            ld = Loading(os.path.join(core.HERE, "AppIcon.png"), shown_label())
            ld.show()
            ld.set(20, "Saving on this Mac…")
            try:
                self.fisher.stop_fishing("Quit")
                self.fish_mem.save()
                self.driver.learner.save(force=True)
            except Exception:
                pass
            ld.set(50, "Sending your data to the database…")
            def send():
                self.sync_memory(now=True)
                self.sync_stats(now=True)
            th = threading.Thread(target=send, daemon=True)
            th.start()
            t0 = time.time()
            while th.is_alive() and time.time() - t0 < 10:
                QApplication.processEvents()
                time.sleep(0.05)
            ld.set(100, "Saved to the database" if getattr(self, "_mem_ok", False) else
                   "Saved on this Mac (sending is paused after clearing - press Send or Retrieve next time)"
                   if self.sync_state().get("paused") else
                   "Saved on this Mac (the database couldn't be reached - it'll be sent next time)")
            time.sleep(0.6)
            ld.close()
        self.timer.stop()
        self.fisher.stop_fishing("Quit")
        try:                                         # make sure everything learned is on disk
            self.fish_mem.save()
            self.driver.learner.save(force=True)
        except Exception:
            pass
        self.driver.stop("Quit")
        self.session.stop()
        t0 = time.time()
        while not self.session.pub.q.empty() and time.time() - t0 < 3:
            time.sleep(0.1)
        if getattr(self, "tray", None):
            self.tray.hide()
        ev.accept()
        QTimer.singleShot(0, QApplication.quit)


class Loading(QWidget):
    """Start-up screen: icon, name, what's happening, progress."""

    def __init__(self, icon_path, label_text):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(420, 300)
        box = QFrame(self)
        box.setGeometry(0, 0, 420, 300)
        box.setStyleSheet(f"QFrame{{background:{C['bg']};border:1px solid {C['line']};border-radius:18px;}}"
                          f"QLabel{{color:{C['ink']};border:none;background:transparent;}}"
                          f"QProgressBar{{background:{C['well']};border:none;border-radius:4px;height:8px;}}"
                          f"QProgressBar::chunk{{background:{C['gps']};border-radius:4px;}}")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(28, 26, 28, 22)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setAlignment(Qt.AlignCenter)
        if os.path.isfile(icon_path):
            ic.setPixmap(QPixmap(icon_path).scaled(104, 104, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lay.addWidget(ic)
        t = QLabel("CH Fishing")
        t.setAlignment(Qt.AlignCenter)
        t.setStyleSheet("font-size:22px;font-weight:800;")
        lay.addWidget(t)
        v = QLabel(label_text)
        v.setAlignment(Qt.AlignCenter)
        v.setStyleSheet(f"color:{C['dim']};font-size:12px;")
        lay.addWidget(v)
        lay.addStretch(1)
        self.step = QLabel("Starting…")
        self.step.setAlignment(Qt.AlignCenter)
        self.step.setStyleSheet(f"color:{C['dim']};font-size:12px;")
        lay.addWidget(self.step)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        lay.addWidget(self.bar)
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.move(geo.center().x() - 210, geo.center().y() - 150)

    def set(self, pct, text):
        self.bar.setValue(pct)
        self.step.setText(text)
        QApplication.processEvents()


INSTANCE_NAME = "ch-fishing-%d" % os.getuid()


def single_instance():
    """Returns a server that listens for 'come to the front' from later copies - or None if a copy is already
    running (it has just been told to come to the front, so this copy should quit)."""
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_NAME)
    if sock.waitForConnected(500):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return None
    QLocalServer.removeServer(INSTANCE_NAME)          # left over from a crash
    server = QLocalServer()
    server.listen(INSTANCE_NAME)
    return server


def running_vA():
    """pid of a running CH Fishing vA app (its hc_driver.py, not this engine's), else None.
    Found in the process list on purpose: the vA app comes to the front on ANY connection to its instance socket,
    so asking it there would pop its window up every time the native app retries."""
    try:
        out = subprocess.run(["/bin/ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True,
                             timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    mine = os.path.realpath(core.HERE)
    for line in out.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if not pid.isdigit() or int(pid) == os.getpid() or "hc_driver.py" not in cmd:
            continue
        if "CH Fishing Beta.app" in cmd or mine in cmd:   # another copy of this engine, not the vA app
            continue
        return int(pid)
    return None


def engine_instance():
    """Like single_instance(), but never sends 'show': a copy already listening is left alone."""
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_NAME)
    if sock.waitForConnected(300):
        sock.disconnectFromServer()
        return None
    QLocalServer.removeServer(INSTANCE_NAME)          # left over from a crash
    server = QLocalServer()
    server.listen(INSTANCE_NAME)
    return server


def engine_main(app):
    """Inside the native Mac app (vB): no windows of its own until asked, no Dock icon, talks over a local socket."""
    import engine
    core.set_in_dock(False)                          # the native app has the Dock icon
    pid = running_vA()
    if pid:                                          # the older CH Fishing (vA) is open: it owns the data
        sys.stderr.write(f"engine: CH Fishing (vA) is running (pid {pid}) - not starting\n")
        return 3
    server = engine_instance()
    if server is None:                               # another fishing engine (an older one) is still running
        sys.stderr.write("engine: another fishing engine is running\n")
        return 6                                     # (the native app stops it and starts again)
    engine.keep_awake()                              # no App Nap: reading the bars and the keys must stay on time
    try:
        core.load_modules()
    except ImportError as e:
        sys.stderr.write(f"engine: missing package {e.name}\n")
        return 4
    win = Window()
    win._instance_server = server
    server.newConnection.connect(lambda: (server.nextPendingConnection(), None))
    win.bridge = engine.Bridge(win, core)
    win._secrets = {}
    import signal
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        try:
            signal.signal(sig, lambda *_: QTimer.singleShot(0, win.engine_quit))
        except (ValueError, OSError):
            pass
    keep_alive = QTimer()
    keep_alive.timeout.connect(lambda: None)
    keep_alive.start(500)
    QTimer.singleShot(0, lambda: sync_down(win))     # memory from the website, as the vA app does at start
    return app.exec()


def main(core_module):
    global core
    core = core_module
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("CH Fishing")
    app.setQuitOnLastWindowClosed(False)             # the window can be hidden while fishing keeps going
    smoke = os.environ.get("CH_SMOKE") == "1"
    if ENGINE and not smoke:
        return engine_main(app)
    # one copy only: if CH Fishing is already running (e.g. you clicked it in the Dock while it was tucked away -
    # it leaves the Dock to float over fullscreen Roblox), bring that one to the front and close this one
    server = None
    if not smoke:
        server = single_instance()
        if server is None:
            return 0
    load = None
    if not smoke:
        load = Loading(os.path.join(core.HERE, "AppIcon.png"), f"{core.APP_LABEL}")
        load.show()
        load.set(5, "Starting…")
    try:
        if load:
            load.set(15, "Loading screen reading and text recognition…")
        core.load_modules()
    except ImportError as e:
        if load:
            load.close()
        QMessageBox.critical(None, "CH Fishing", f"Missing package: {e.name}.\nDelete ~/Library/Application Support/"
                             "CH Trucking/venv and open the app again to reinstall.")
        return 1
    if load:
        load.set(40, "Loading your memory from this Mac…")
    win = Window()                                   # local memory, settings, session
    if server is not None:
        win._instance_server = server
        server.newConnection.connect(lambda: (server.nextPendingConnection(), win.bring_back()))
    # Dock icon clicked while the app is open -> bring the window back (instead of nothing / a second copy)
    win._reopen = core.on_dock_click(lambda: QTimer.singleShot(0, win.bring_back))
    core.set_in_dock(True)
    if load and not smoke:
        load.set(60, "Syncing your memory from the website…")
        pulled = sync_down(win)
        c = win.fish_mem.counts()
        load.set(85, ("Memory updated from the website · " if pulled else "Memory loaded · ")
                 + f"{c['catches']} catches, {c['species']} species")
        time.sleep(0.4)
        load.set(100, "Ready")
        time.sleep(0.2)
    win.show()
    if load:
        load.close()
    import signal

    def on_signal(*_):                               # asked to quit (log out, kill, Ctrl-C): still send the data
        QTimer.singleShot(0, win.close)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        try:
            signal.signal(sig, on_signal)
        except (ValueError, OSError):
            pass
    keep_alive = QTimer()                            # lets Python notice those signals while Qt is running
    keep_alive.timeout.connect(lambda: None)
    keep_alive.start(500)
    app.aboutToQuit.connect(lambda: (not getattr(win, "_sent_on_close", False)) and win.close())
    QTimer.singleShot(300, win.apply_fullscreen_overlay)
    if smoke:                                        # automatic build check: open, render, screenshot, quit
        out = os.environ.get("CH_SMOKE_OUT", "ui-preview")

        def shoot():
            try:
                shoot_inner()
            except Exception:                               # fail the build check at once, with the reason
                import traceback
                traceback.print_exc()
                os._exit(1)

        def shoot_inner():
            srv = single_instance()                     # first copy: listens
            assert srv is not None, "first copy should start"
            calls = []
            srv.newConnection.connect(lambda: (srv.nextPendingConnection(), calls.append(1)))
            assert single_instance() is None, "a second copy must not start"
            for _ in range(20):
                app.processEvents()
                if calls:
                    break
                time.sleep(0.05)
            assert calls, "the running copy should be told to come to the front"
            win.bring_back()
            srv.close()
            b = win.boats.add("Motorboat 558")
            win.boats.update(b["id"], path_there=[[["W"], 1.2], [["W", "A"], 0.4]], kind="Motorboat", used=85,
                             capacity=250, move="click")
            win.cfg["boat_store"] = "After each keeper"
            assert win.set_key("hide", "H") and win.kn("hide") == "H", "rebinding a key"
            assert win.set_key("start", "H") is False, "a key used twice must be refused"
            assert core.key_code(win.cfg, "hide") == core.KEYCODES["H"]
            win.reset_keys()
            assert win.kn("hide") == "F9"
            assert core.notify_allowed(win.cfg, "Fish caught") and not core.notify_allowed(win.cfg, "Fish on!")
            assert core.notify_allowed(win.cfg, "Player nearby") and win.playerwatch is not None
            win.player_ignore.setText("Friend_1, Other2")
            win.save_player_ignore()
            assert win.cfg["player_ignore"] == ["Friend_1", "Other2"], "friends list saved"
            win.refresh_stats_page(time.time())
            assert win.chance_table.columnCount() == 7, "fish chance table (with next likely)"
            win.test_alert()
            assert win.push_msg.text(), "test alert reports what happened"
            win.tg_token.setText("not a token")
            win.connect_telegram()
            assert "doesn't look like" in win.tg_msg.text(), "bad Telegram token refused without going online"
            win.set_push_service("Telegram")
            assert win.session.push_service == "Telegram" and win.tg_box.isVisible() is not None
            win.disconnect_telegram()
            assert win.cfg["telegram_token"] == "" and win.session.push_service == "ntfy"
            sb = SmoothBar("tension", 12)
            sb.setValue(80, "run")
            for _ in range(40):
                sb._last = sb.clock.elapsed() - 16
                sb._frame()
            assert abs(sb.shown - 0.8) < 0.02 and sb.mood == "run", "smooth tension bar glides to the reading"
            x, _v = SmoothBar.spring(0.0, 0.0, 0.8, 0.5, 30.0)
            assert 0.0 <= x <= 0.8001, "no overshoot even after a long frame"
            win.set_notify("caught", False)
            assert not core.notify_allowed(win.cfg, "Fish caught")
            win.set_notify("caught", True)
            win.toggle_manual()
            assert win.fisher.manual and win.fisher.state == "MANUAL", "manual mode on"
            win.refresh()
            assert "ON" in win.manual_btn.text()
            win.toggle_manual()
            assert not win.fisher.manual
            win.fish_mem.caught("Large Rare Great White Shark (140.8lb)")
            win.fish_mem.caught("Medium Common Atlantic Menhaden (0.7lb)")
            win.mark_in_sync()
            assert not win.unsent(), "just marked in sync"
            win.fish_mem.caught("Large Common Test Fish (1.2lb)")
            win.fish_mem.save()
            assert win.unsent(), "new catch should show as not sent"
            win.db_status_text(time.time())
            for i in range(win.pages.count()):
                win.nav.setCurrentRow(i)
                win._fm_t = win._seen_t = win._watch_t = win._stats_page_t = 0
                win.refresh()
                for _ in range(3):
                    app.processEvents()
                win.grab().save(f"{out}-{i}.png")
            assert win.kept_list.count() >= 1 and win.drop_list.count() >= 1, "keeping / not keeping lists"
            assert "Session code" in win.fish_code.text()
            assert win.stats_table.rowCount() >= 5 and win.stats_table.item(1, 0).text() == "Shark" \
                and "Great White Shark" in win.stats_species.text(), "stats page"
            win.set_compact(True)
            win.refresh()
            app.processEvents()
            assert win.windowFlags() & Qt.FramelessWindowHint, "corner window should have no title bar"
            win.hide_window()
            app.processEvents()
            assert not win.isVisible() and win.fisher.is_alive(), "hidden window must keep fishing running"
            win._toggle_hide_req = True                   # same path as F9
            win.refresh()
            app.processEvents()
            assert win.isVisible() and win.compact, "F9 should bring the corner window back"
            # the small panel sits in the corner / at the size chosen in Settings; Start/Stop never open the full window
            win.set_mini_look("mini_size", "Large")
            assert win.width() == 400 and win.height() == 196, "panel size from Settings"
            win.set_mini_look("mini_pos", "Bottom left")
            _ag = (win.screen() or QGuiApplication.primaryScreen()).availableGeometry()
            assert win.x() == _ag.x() and win.y() + win.height() == _ag.y() + _ag.height(), "panel corner from Settings"
            win.set_mini_look("mini_pos", "Top right"); win.set_mini_look("mini_size", "Medium")
            win.mini_stop()
            assert win.compact, "Stop on the small panel keeps it small"
            assert (win.windowFlags() & Qt.WindowType_Mask) == Qt.Tool and bool(win.windowFlags() & Qt.WindowStaysOnTopHint), \
                "small panel is a floating tool panel"
            win.set_compact(False, manual=True); app.processEvents()
            assert (win.windowFlags() & Qt.WindowType_Mask) == Qt.Window, "full window is a normal window again"
            win.set_compact(True); app.processEvents()
            # Dock click while the small panel is up: same small panel comes back, never the full window
            win.showMinimized(); app.processEvents()
            win.bring_back(); app.processEvents()
            assert win.compact and not win.isMinimized() and win.isVisible(), "Dock click restores the small panel"
            assert callable(core.set_in_dock) and callable(core.on_dock_click) and callable(core.roblox_fullscreen)
            # full window minimised to the Dock, then Roblox comes in front: the small panel shows (not stuck in the Dock)
            win.set_compact(False, manual=True); app.processEvents()
            win.showMinimized(); app.processEvents()
            win.set_compact(True); app.processEvents()
            assert win.compact and not win.isMinimized() and win.isVisible(), "small panel comes out of the Dock"
            win.refloat(); win.update_dock("roblox")
            assert callable(core.keep_in_front)
            win.grab().save(f"{out}-mini.png")
            ld = Loading(os.path.join(core.HERE, "AppIcon.png"), shown_label())
            ld.set(60, "Syncing your memory from the website…")
            ld.grab().save(f"{out}-loading.png")
            # on-screen statistics: paints, places itself on the game window, and reads on a bright and a dark picture
            ov = StatsOverlay()
            ov.set_content([("38 fish · 24/h · 1h 35m", "#ffffff"), ("Kept 9 · Dropped 29 · Away 4", "#d7dbe2"),
                            ("Next keeper ~4 min (16% a catch)", "#7be3ad"), ("Next shark ~14 min (5.2% a catch)", "#7be3ad"),
                            ("Rod 77/100 · Inventory 31/40", "#d7dbe2"), ("Nearby: Xdub98", "#ff8a8a")], 0.71, "warn",
                           "Medium", False)
            ov.place((0, 0, 1440, 900), "Left")
            assert ov.width() >= 220 and ov.height() > 100, "overlay sized for its lines"
            pic = ov.grab()
            from PySide6.QtGui import QPainter as _QP
            for bg, name in (("#7fb4d9", "sky"), ("#14181d", "night")):
                canvas = QPixmap(pic.size())
                canvas.fill(QColor(bg))
                cp = _QP(canvas)
                cp.drawPixmap(0, 0, pic)
                cp.end()
                canvas.save(f"{out}-overlay-{name}.png")
            win.close()
            app.quit()
        QTimer.singleShot(2500, shoot)
    return app.exec()


def download_memory(win):
    """
    Download the database copy into a file on this Mac (cache/memory_download.hc1 - downloaded again each time),
    read it back and unlock it with your session code. Returns (snapshot or None, reason).
    """
    code = win.session.code or win.session.saved_code()
    if not code:
        return None, "no session code yet"
    if not getattr(win.site, "base", None):
        return None, "no website set"
    cache = os.path.join(core.DATA_DIR, "cache")
    os.makedirs(cache, exist_ok=True)
    path = os.path.join(cache, "memory_download.hc1")
    blob = win.site.fetch_store("memory", win.session.fingerprint(code))
    if not blob:
        return None, "the database has no memory for this session code yet (or the website couldn't be reached)"
    with open(path + ".part", "w") as fh:
        fh.write(blob)
    os.replace(path + ".part", path)                    # 1. downloaded data -> file on this Mac
    with open(path) as fh:                               # 2. read it back and unlock it with your code
        snap = win.session.decrypt_for(code, fh.read())
    if not isinstance(snap, dict):
        return None, "the downloaded copy couldn't be unlocked with this session code"
    return snap, None


def sync_down(win, timeout=8.0):
    """At start-up: download the database copy and use it if it's newer than this Mac's. Never blocks long."""
    result = {}
    t = threading.Thread(target=lambda: result.setdefault("r", download_memory(win)), daemon=True)
    t.start()
    t0 = time.time()
    while t.is_alive() and time.time() - t0 < timeout:
        QApplication.processEvents()
        time.sleep(0.05)
    snap = (result.get("r") or (None, None))[0]
    ok = win.adopt_snapshot(snap) if snap else False     # 3. use it (main thread: settings + memory)
    if ok:
        win.mark_in_sync(pulled=True)
    return ok

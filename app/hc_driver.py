#!/usr/bin/env python3
"""
CH Trucking - GPS-line follower for Roblox driving games (macOS).

How it works:
  * You set a GPS route in-game as usual (any contract, any route).
  * The app watches the minimap, finds the GPS route line, and steers the
    vehicle so the line stays straight ahead of your player arrow.
  * Because it follows whatever line the game draws, it adapts to new or
    re-routed paths automatically - nothing is pre-programmed per route.
  * Route profiles store per-route tuning (speed cap, steering, look-ahead).

Hotkeys (on Mac laptops you may need to hold fn):
  F1 / F2 / F3 = hover the fuel bar / wallet+bank money / trailer icon to re-locate it
  F4  = read the contract offer on screen now
  F5  = sample road colour (hover over a plain road on the minimap)
  F6  = set player-arrow position (hover over your arrow on the minimap)
  F7  = sample GPS line colour (hover over the route line)
  F8  = minimap top-left corner      F9 = minimap bottom-right corner
  F10 = start / pause                F12 = emergency stop
  Fail-safe: move the mouse into the top-left corner of the screen to stop.
"""
import json
import math
import os
import subprocess
import threading
import time
try:                                   # classic window (fallback); the main interface is Qt (ui_qt.py)
    import tkinter as tk
    from tkinter import ttk, messagebox, simpledialog
except ImportError:
    tk = ttk = messagebox = simpledialog = None

import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # our own modules only (run with python -I)

# Heavy libraries are imported after the window is on screen (see load_modules), so the
# app appears instantly instead of showing an empty window while numpy/Vision load.
np = mss = Quartz = Image = ImageTk = hud = Session = qrcode = updater = learn = route_memory = None


def load_modules():
    global np, mss, Quartz, Image, ImageTk, hud, Session, qrcode, updater
    import numpy as _np
    import mss as _mss
    import Quartz as _Quartz
    from PIL import Image as _Image
    try:
        from PIL import ImageTk as _ImageTk        # only the classic window needs it
    except ImportError:
        _ImageTk = None
    import hud as _hud
    import updater as _updater
    from session import Session as _Session
    try:
        import qrcode as _qrcode
    except ImportError:
        _qrcode = None
    np, mss, Quartz, Image, ImageTk = _np, _mss, _Quartz, _Image, _ImageTk
    hud, Session, qrcode, updater = _hud, _Session, _qrcode, _updater
    global learn, route_memory
    import learn as _learn
    import route_memory as _route_memory
    learn, route_memory = _learn, _route_memory

APP_VERSION = "vA1.6.18.7"
RELEASE_STAGE = "Alpha"          # shown next to the version; APP_VERSION itself stays plain for update checks
APP_LABEL = f"{APP_VERSION} {RELEASE_STAGE}"


def version_label(v):
    """'vA1.6.18.2' -> 'vA1.6.18.2 (Patch Note #2)'; a normal version stays as it is."""
    import re
    m = re.match(r"^(vA\d+\.\d+\.\d{2})\.(\d+)$", v or "")
    return f"{v} (Patch Note #{m.group(2)})" if m else (v or "")
UPDATE_EVERY_S = 180             # check the website for a new version every 3 minutes (downloads.json is ~300 bytes)

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("HC_DATA_DIR", HERE)
os.makedirs(DATA_DIR, exist_ok=True)
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
# website files: bundled next to the app, or ../web in the GitHub repo
WEB_DIR = next((d for d in (os.path.join(HERE, "web"), os.path.join(HERE, "..", "web"))
                if os.path.isfile(os.path.join(d, "index.html"))), os.path.join(HERE, "web"))
ROUTES_PATH = os.path.join(DATA_DIR, "routes.json")
# Website address built into the app at packaging time (macos/site.json -> site.json next to this file)
try:
    with open(os.path.join(HERE, "site.json")) as _f:
        SITE_DEFAULTS = json.load(_f)
except (OSError, ValueError):
    SITE_DEFAULTS = {}
SITE_URL = "https://fishing.certifiedhomies.org/downloads.json"


def fix_site_url(url):
    """The website moved from trucking.certifiedhomies.org to fishing.certifiedhomies.org."""
    return url.replace("trucking.certifiedhomies.org", "fishing.certifiedhomies.org") if url else url


DEFAULT_UPDATE_URL = fix_site_url(SITE_DEFAULTS.get("update_url") or SITE_URL)

# macOS virtual key codes, by name (for the rebindable keys in Settings)
KEYCODES = {"A": 0, "S": 1, "D": 2, "F": 3, "H": 4, "G": 5, "Z": 6, "X": 7, "C": 8, "V": 9, "B": 11, "Q": 12,
            "W": 13, "E": 14, "R": 15, "Y": 16, "T": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
            "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "O": 31, "U": 32, "[": 33, "I": 34,
            "P": 35, "Return": 36, "L": 37, "J": 38, "'": 39, "K": 40, ";": 41, "\\": 42, ",": 43, "/": 44,
            "N": 45, "M": 46, ".": 47, "Tab": 48, "Space": 49, "`": 50, "Backspace": 51, "Esc": 53,
            "F1": 122, "F2": 120, "F3": 99, "F4": 118, "F5": 96, "F6": 97, "F7": 98, "F8": 100, "F9": 101,
            "F10": 109, "F11": 103, "F12": 111, "Left": 123, "Right": 124, "Down": 125, "Up": 126}

# what each rebindable key does: (key in cfg["keys"], label, default, app hotkey (True) or game key (False))
KEYBINDS = [("start", "Start / pause fishing", "F10", True),
            ("stop", "Emergency stop", "F12", True),
            ("hide", "Hide / show the window", "F9", True),
            ("record", "Stop recording a boat path", "F8", True),
            ("inventory", "Game: open / close inventory", "G", False),
            ("drop", "Game: drop the selected item", "E", False),
            ("interact", "Game: interact (View Inventory on a boat)", "F", False),
            ("transfer", "Game: transfer the selected item (boat storage)", "T", False)]

# phone notifications you can turn on/off in Settings: (key, label, event titles, on by default)
NOTIFY_TYPES = [("caught", "Fish caught", ("Fish caught",), True),
                ("keeper", "Keeper caught (a fish on your keep list)", ("Keeper caught!",), True),
                ("fish_on", "Fish on the line (bite)", ("Fish on!",), False),
                ("escaped", "Fish got away", ("Fish escaped",), False),
                ("dropped", "Fish dropped", ("Dropped",), False),
                ("drop_problem", "Problems dropping fish", ("Couldn't drop", "Drop check"), True),
                ("inv_nearly", "Inventory nearly full", ("Inventory nearly full",), True),
                ("inv_full", "Inventory full (fishing stops)", ("Inventory full",), True),
                ("stored", "Fish moved to the boat storage", ("Stored on boat",), True),
                ("boat_nearly", "Boat storage nearly full", ("Boat storage nearly full",), True),
                ("boat_full", "Boat storage full", ("Boat storage full",), True),
                ("boat_problem", "Problems with the boat storage", ("Boat storage problem",), True),
                ("rod_low", "Rod wearing out", ("Rod wearing out",), True),
                ("rod_broken", "Rod broken", ("Rod broken",), True),
                ("reel_problem", "Reeling isn't working", ("Reeling isn't working",), True),
                ("moderation", "Moderation messages / activity checks", ("Moderation check!", "Moderation!"), True),
                ("overboard", "Fell in the water / back on the boat", ("Overboard!", "Back on the boat"), True),
                ("player_near", "Player nearby", ("Player nearby",), True),
                ("rod_hand", "Fishing rod unequipped / not in hand", ("Rod unequipped", "Equip your rod"), True),
                ("update", "New app version", ("Update available",), True)]


def key_code(cfg, action):
    """macOS key code for a rebindable action (Settings > Keybinds)."""
    default = next((d for k, _, d, _ in KEYBINDS if k == action), None)
    name = (cfg.get("keys") or {}).get(action) or default
    return KEYCODES.get(name, KEYCODES.get(default))


def key_name(cfg, action):
    default = next((d for k, _, d, _ in KEYBINDS if k == action), "")
    name = (cfg.get("keys") or {}).get(action) or default
    return name if name in KEYCODES else default


def notify_allowed(cfg, title):
    """Is this phone notification turned on in Settings?"""
    on = cfg.get("notify") or {}
    for k, _, titles, default in NOTIFY_TYPES:
        if title in titles:
            return bool(on.get(k, default))
    return True


K_W, K_A, K_S, K_D = 13, 0, 1, 2
K_SHIFT_UP, K_SHIFT_DOWN = 15, 3          # R = shift up, F = shift down (towards N / R)
K_HAZARDS = 11                             # B = hazard lights
HOTKEYS = {"F1": 122, "F2": 120, "F3": 99, "F4": 118, "F5": 96, "F6": 97, "F7": 98, "F8": 100, "F9": 101, "F10": 109, "F12": 111}

TICK_HZ = 30

DEFAULT_CONFIG = {
    "player_frac": [0.5, 0.5],        # player arrow position inside minimap (fractions)
    "colors": {
        "Orange (contract GPS)": [247, 183, 99],
        "Purple (my waypoint)": [160, 90, 220],   # sample yours with F7
    },
    "follow": "Orange (contract GPS)",  # or a colour name above, or "Both"
    "color_tol": 50,                  # colour distance tolerance
    "stick_to_road": True,            # use GPS for direction, steer by the real road
    "road_color": [109, 109, 108],    # flat grey road on the minimap
    "road_tol": 14,
    "trip_mode": True,                # wait for load, take over, log deliveries
    "auto_read_contract": True,       # read price/distance from the contract window
    "fuel_warn": 0.20,                # notify below this
    "fuel_stop": 0.08,                # stop driving below this
    "anchors": {},                    # HUD positions, from window bottom (defaults filled in at start)
    "obey_stop_signs": True,
    "slow_for_warnings": True,
    "traffic_lights": "Obey",         # or "Run red lights"
    "obey_railroad": True,            # stop while crossing lights flash
    "follow_posted_limits": True,     # read SPEED LIMIT signs + react to the red speedometer
    "avoid_trees": True,              # nudge away from trees next to the path
    "prefer_roads": True,
    "watch_road": True,
    "mode": "Fishing",                # Fishing or Trucking
    "reel_with": "Left mouse",        # Left mouse / Space / E - held to reel in
    "reel_style": "Fast clicks",      # Fast clicks (fine control) or Hold
    "cast_hold": 0.6,                 # seconds to hold when casting (when not learning the cast)
    "learn_cast": True,               # try cast strengths/aims and keep the ones that get bites fastest
    "fish_pause": 2.0,                # seconds after a catch before casting again
    "fish_recast_s": 45,              # no bite after this many seconds: cast again
    "inv_check": True,                # after each catch: open inventory (G), read the units, close it
    "inv_warn_pct": 85,               # phone alert when inventory is this full
    "rod_warn_pct": 15,               # phone alert when the rod has this % of uses left
    "drop_enabled": True,             # drop fish that aren't on the keep list (inventory: click fish, E)
    "keep_fish": ["shark", "orca", "jellyfish", "anglerfish"],   # keep a fish if its name contains one of these
    "mod_watch": True,                # alert at once when a moderation message / activity check appears
    "mod_pause": True,                # and pause fishing/driving so you can answer it yourself
    "mod_keywords": ["moderat", "admin", "staff", "activity check", "afk check", "are you there", "are you afk",
                     "macro", "kicked", "banned", "you have been warned", "respond"],
    "over_fullscreen": True,          # show the window on top of fullscreen Roblox (all Spaces)
    "mini_on_roblox": True,           # shrink to a small card in the top-right corner while Roblox is in front
    "keys": {},                       # rebound keys (Settings > Keybinds); missing = the default in KEYBINDS
    "water_watch": True,              # notice falling in the water (stops fishing, alerts you)
    "water_resume": False,            # start fishing again by itself once you're back on a boat
    "player_watch": True,             # alert when another player's name tag shows up near you
    "player_pause": False,            # and pause fishing while they're around
    "player_ignore": [],              # friends: never alert about these names
    "player_cooldown_min": 5,         # don't alert about the same player again for this many minutes
    "overlay_on": True,               # statistics on top of the game while fishing
    "overlay_pos": "Left",            # Left / Right / Top
    "overlay_size": "Medium",         # Small / Medium / Large
    "overlay_backdrop": False,        # a faint dark backdrop behind the text (off = clear)
    "rod_equip": True,                # rod unequipped: put it back in your hands (its own hotbar slot only)
    "rod_wait": True,                 # don't cast until the fishing rod is in your hands; alert if it's unequipped
    "keep_one_items": True,           # keep ONE of each item below, drop extra copies
    "keep_one_list": ["Box of Batteries", "PVC Pipe", "Tape", "Fertilizer"],
    "notify": {},                     # phone notifications on/off (Settings > Notifications)
    "boat_store": "Smart (fewer trips)",  # Off / Smart (fewer trips) / After each keeper / When inventory is nearly full
    "boat_store_what": "Keepers only",  # Keepers only / All fish
    "boat_warn_pct": 85,              # phone alert when the boat storage is this full
    "limit_mode": "Read signs",       # Read signs (remembered until the next sign) / Manual / Off (top speed)
    "manual_limit": 35,
    "gearbox": "Manual",              # Manual: the app shifts with R (up) / F (down). Automatic: game shifts
    "police_check": True,             # glance back every few seconds for police lights; pull over + phone alert
    "look_back_px": 700,              # how far to drag the camera (right mouse) to look behind
    "police_every": 5,                # seconds between glances
    "wide_turns": True,               # truck technique: swing wide, turn in late on sharp turns
    "learn": True,                    # learn corner speeds, steering, braking and shift points             # prefer grey roads; avoid brown dirt paths (slow down if unavoidable)
    "auto_turnaround": True,          # reverse/turn around when the route is behind
    "auto_unstick": True,             # back up and retry if stuck
    "last_profile": "Default",
    "relay": "https://ntfy.sh",       # or your self-hosted ntfy (must be https://)
    "push_alerts": True,              # short plain-text alerts to the ntfy phone app
    "push_service": "ntfy",           # ntfy / Telegram / Both
    "telegram_token": "",             # your own Telegram bot's token (stays on this Mac)
    "telegram_chat": "",              # your chat with the bot (found by pressing Connect)
    "check_updates": True,            # look for a new version at start and every 6 hours
    "anonymous_stats": True,          # tell your website "an app is running vA…": counts only, no personal data
    # "update_url": set this only to override the website address built into the app (site.json)
}
BEHIND_ANGLE = 100
TRIP_LABELS = {"IDLE": "Waiting for a contract", "LOADING": "Loading", "HANDOVER": "Loaded - waiting to take over",
               "DRIVING": "Driving", "PAUSED": "Paused", "WAIT_UNLOAD": "At destination",
               "UNLOADING": "Unloading"}  # route further round than this = behind the truck

PROFILE_FIELDS = {
    # key: (label, min, max, step)
    "max_throttle": ("Throttle cap % (if speed can't be read)", 10, 100, 5),
    "turn_slow":    ("Slow down in turns (%)", 0, 100, 5),
    "steer_gain":   ("Steering strength", 0.2, 3.0, 0.1),
    "steer_damp":   ("Steering damping", 0.0, 2.0, 0.1),
    "look_min":     ("Look-ahead min (% of map)", 2, 40, 1),
    "look_max":     ("Look-ahead max (% of map)", 5, 50, 1),
    "brake_angle":  ("Brake if turn sharper than (deg)", 30, 120, 5),
    "lost_time":    ("Stop if line lost for (s)", 0.5, 10, 0.5),
    "lane":         ("Lane: 0 = road centre, 0.5 = keep right", -0.8, 0.8, 0.05),
    "speed_limit":  ("Top speed (MPH, when no limit is known)", 10, 120, 5),
    "curve_mph":    ("Speed in sharp curves (MPH)", 10, 50, 5),
    "dirt_mph":     ("Speed on dirt paths (MPH)", 5, 40, 5),
}

DEFAULT_ROUTES = {
    "Default":       {"max_throttle": 60, "turn_slow": 50, "steer_gain": 1.0, "steer_damp": 0.4,
                      "look_min": 8, "look_max": 22, "brake_angle": 75, "lost_time": 2.5},
    "Highway":       {"max_throttle": 80, "turn_slow": 40, "steer_gain": 0.8, "steer_damp": 0.6,
                      "look_min": 12, "look_max": 30, "brake_angle": 80, "lost_time": 3.0},
    "Town (slow)":   {"max_throttle": 40, "turn_slow": 60, "steer_gain": 1.3, "steer_damp": 0.3,
                      "look_min": 6, "look_max": 16, "brake_angle": 60, "lost_time": 2.0},
    "Mountain":      {"max_throttle": 45, "turn_slow": 70, "steer_gain": 1.4, "steer_damp": 0.4,
                      "look_min": 6, "look_max": 18, "brake_angle": 55, "lost_time": 2.0},
}
_SPEEDS = {"Default": (35, 20), "Highway": (55, 30), "Town (slow)": (25, 15), "Mountain": (35, 20)}
for _n, _p in DEFAULT_ROUTES.items():
    _p["lane"] = 0.45                       # traffic drives on the right
    _p["speed_limit"], _p["curve_mph"] = _SPEEDS[_n]
    _p["dirt_mph"] = 20


# ---------------------------------------------------------------- persistence
def grabber():
    """Screen capture. mss renamed mss.mss() to mss.MSS() (the old name will be removed): use whichever exists."""
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def load_json(path, default):
    """Read a settings file. A damaged one (or one holding the wrong kind of data) is kept as <name>.bad and the
    defaults are used, instead of crashing the app."""
    try:
        with open(path) as f:
            data = json.load(f)
        if isinstance(default, dict):
            if not isinstance(data, dict):
                raise ValueError("not an object")
            merged = dict(default)
            merged.update(data)
            return merged
        return data
    except OSError:
        return json.loads(json.dumps(default))
    except ValueError:
        try:
            os.replace(path, path + ".bad")
        except OSError:
            pass
        return json.loads(json.dumps(default))


def save_json(path, data):
    """Write all-or-nothing: a crash or sleep mid-write can't leave a half-written settings file."""
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    if os.path.basename(path) == "config.json":
        try:
            os.chmod(tmp, 0o600)             # holds your Telegram bot token: readable only by you
        except OSError:
            pass
    os.replace(tmp, path)


# ---------------------------------------------------------------- input / OS
def key_is_down(code):
    return bool(Quartz.CGEventSourceKeyState(Quartz.kCGEventSourceStateHIDSystemState, code))


def mouse_pos():
    loc = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return int(loc.x), int(loc.y)


def drag_camera(x, y, dx, steps=8):
    """Right-mouse drag at (x, y) by dx points: rotates the Roblox camera. Puts the cursor back afterwards."""
    old = mouse_pos()
    Quartz.CGWarpMouseCursorPosition((x, y))
    post = lambda t, px, d=0: (lambda ev: (Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventDeltaX, d),
                                           Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)))(
        Quartz.CGEventCreateMouseEvent(None, t, (px, y), Quartz.kCGMouseButtonRight))
    post(Quartz.kCGEventRightMouseDown, x)
    time.sleep(0.02)
    for i in range(1, steps + 1):
        post(Quartz.kCGEventRightMouseDragged, x + dx * i / steps, int(dx / steps))
        time.sleep(0.012)
    post(Quartz.kCGEventRightMouseUp, x + dx)
    Quartz.CGWarpMouseCursorPosition(old)


def _nswindow(win_id):
    import objc
    return objc.objc_object(c_void_p=int(win_id)).window()


def float_over_fullscreen(win_id, on=True, top=False):
    """
    Let the app's window show on every Space, incl. on top of a full-screen Roblox, and never hide when you click
    into Roblox. top=True (the small panel): status-window level, stays put across Spaces, brought to the front
    without taking focus from the game. (Whether the app is in the Dock is decided separately - see set_in_dock.)
    """
    try:
        w = _nswindow(win_id)
        if w is None:
            return False
        w.setHidesOnDeactivate_(False)
        if top:
            try:
                from AppKit import NSPanel
                if w.isKindOfClass_(NSPanel):
                    # a non-activating floating panel: macOS lets it sit over another app's full-screen Space,
                    # and clicking its buttons doesn't switch you away from Roblox
                    w.setStyleMask_(int(w.styleMask()) | (1 << 7))      # NSWindowStyleMaskNonactivatingPanel
                    w.setFloatingPanel_(True)
                    w.setBecomesKeyOnlyIfNeeded_(True)
                    w.setWorksWhenModal_(True)
            except Exception:  # noqa: BLE001
                pass
        # CanJoinAllSpaces (1) | Stationary (16) | IgnoresCycle (64) | FullScreenAuxiliary (256)
        w.setCollectionBehavior_(((1 | 16 | 64 | 256) if top else (1 | 256)) if on else 0)
        w.setLevel_((101 if top else 3) if on else 0)            # 101 = pop-up level: above a full-screen game
        if on and top:
            w.orderFrontRegardless()
        return True
    except Exception:
        return False


def keep_in_front(win_id):
    """The small panel went missing behind / off the game's Space (macOS can do that when you click Roblox):
    put it back in front without stealing focus. Returns True if it had to."""
    try:
        w = _nswindow(win_id)
        if w is None:
            return False
        if w.isMiniaturized():
            w.deminiaturize_(None)                     # minimised into the Dock: the panel belongs on screen
        elif w.isVisible() and w.isOnActiveSpace() and int(w.level()) >= 101:
            return False
        float_over_fullscreen(win_id, True, top=True)
        return True
    except Exception:
        return False


def set_in_dock(on):
    """
    In the Dock (normal app: icon + the white 'open' dot, clicking it brings the window back) or not (accessory
    app: macOS only lets accessory apps show windows on top of ANOTHER app's full-screen Space). The app is only
    taken out of the Dock while Roblox is full screen and in front - when the Dock is hidden anyway.
    """
    try:
        from AppKit import NSApplication
        app = NSApplication.sharedApplication()
        want = 0 if on else 1                          # 0 regular, 1 accessory
        if int(app.activationPolicy()) != want:
            app.setActivationPolicy_(want)
        return True
    except Exception:
        return False


def roblox_fullscreen():
    """Is the Roblox window covering a whole screen (full screen), menu bar included?"""
    try:
        if not hud.roblox_found():
            return False
        x, y, w, h = hud.window_bounds()
        from AppKit import NSScreen
        for sc in NSScreen.screens():
            f = sc.frame()
            if abs(w - f.size.width) <= 2 and h >= f.size.height - 2:
                return True
        return False
    except Exception:
        return False


def on_dock_click(callback):
    """
    Call `callback` (on the main thread) when the Dock icon is clicked while the app is already open - macOS sends
    the 'reopen' Apple Event. Returns the handler object (keep a reference) or None.
    """
    try:
        import objc
        from Foundation import NSObject, NSAppleEventManager

        class _Reopen(NSObject):
            def handleReopen_withReply_(self, event, reply):
                try:
                    callback()
                except Exception:  # noqa: BLE001
                    pass
        h = _Reopen.alloc().init()
        four = lambda s: int.from_bytes(s.encode(), "big")
        NSAppleEventManager.sharedAppleEventManager().setEventHandler_andSelector_forEventClass_andEventID_(
            h, objc.selector(_Reopen.handleReopen_withReply_, signature=b"v@:@@"), four("aevt"), four("rapp"))
        return h
    except Exception:
        return None


def mouse_button(down, x=None, y=None):
    """Left mouse button down/up (at x, y screen points, or where the cursor is)."""
    if x is None:
        x, y = mouse_pos()
    t = Quartz.kCGEventLeftMouseDown if down else Quartz.kCGEventLeftMouseUp
    ev = Quartz.CGEventCreateMouseEvent(None, t, (x, y), Quartz.kCGMouseButtonLeft)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)


def mouse_move(x, y):
    ev = Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventMouseMoved, (x, y), Quartz.kCGMouseButtonLeft)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)


def mouse_click(x, y, double=False):
    mouse_move(x, y)
    time.sleep(0.04)
    for n in ((1, 2) if double else (1,)):
        for t in (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
            ev = Quartz.CGEventCreateMouseEvent(None, t, (x, y), Quartz.kCGMouseButtonLeft)
            Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventClickState, n)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
            time.sleep(0.03)


def mouse_drag(x0, y0, x1, y1, steps=18, hold=0.12):
    """Press on (x0, y0), move smoothly to (x1, y1) with the button held, let go - like dragging an item."""
    mouse_move(x0, y0)
    time.sleep(0.05)
    mouse_button(True, x0, y0)
    time.sleep(hold)                                   # the game needs a moment to pick the item up
    for i in range(1, steps + 1):
        x, y = x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps
        ev = Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventLeftMouseDragged, (x, y), Quartz.kCGMouseButtonLeft)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        time.sleep(0.018)
    time.sleep(hold)
    mouse_button(False, x1, y1)


def roblox_in_front():
    try:
        from AppKit import NSWorkspace
        return "roblox" in str(NSWorkspace.sharedWorkspace().frontmostApplication().localizedName() or "").lower()
    except Exception:
        return True                                # can't tell: don't steal focus


def focus_roblox():
    """Bring Roblox to the front so the keys the app presses go to the game (not to this window)."""
    try:
        from AppKit import NSWorkspace
        for a in NSWorkspace.sharedWorkspace().runningApplications():
            if "roblox" in str(a.localizedName() or "").lower():
                a.activateWithOptions_(2)              # NSApplicationActivateIgnoringOtherApps
                time.sleep(0.25)
                return True
    except Exception:
        pass
    return False


class FishIO:
    """Screen reading + inputs for the fishing loop (fishing.Fisher)."""
    KEYS = {"Space": 49, "E": 14}

    def __init__(self, app):
        self.app = app
        self.keys = Keys()
        self.sct = None
        self.held = False

    def _sct(self):
        if self.sct is None:
            self.sct = grabber()
        return self.sct

    def grab_panel(self):
        import fishing
        if not hud.roblox_found():
            return None
        win = hud.window_bounds()
        return hud.grab_pts(self._sct(), hud.frame_region(win, fishing.PANEL_FRAME), 1.0)

    def _aim(self, aim="middle"):
        """Screen point over open water (or the upper middle of the game), nudged left/right/further out."""
        import fishing
        win = hud.window_bounds()
        img = hud.grab_pts(self._sct(), list(win), 0.25)
        x, y = fishing.water_point(img) or (0.5, 0.35)
        dx, dy = {"left": (-0.12, 0), "right": (0.12, 0), "far": (0, -0.06)}.get(aim, (0, 0))
        x, y = min(0.85, max(0.12, x + dx)), min(0.55, max(0.18, y + dy))
        return win[0] + win[2] * x, win[1] + win[3] * y

    def mouse_down(self):
        try:
            return bool(Quartz.CGEventSourceButtonState(Quartz.kCGEventSourceStateHIDSystemState,
                                                        Quartz.kCGMouseButtonLeft))
        except Exception:
            return False

    def cursor_aim(self):
        """Where you're aiming a cast, compared with the open water: middle / left / right / far."""
        try:
            x, y = mouse_pos()
            wx, wy = self._aim("middle")
            win = hud.window_bounds()
            dx, dy = (x - wx) / max(1, win[2]), (y - wy) / max(1, win[3])
            if dy < -0.04:
                return "far"
            return "left" if dx < -0.06 else "right" if dx > 0.06 else "middle"
        except Exception:
            return "middle"

    def water_reading(self, save_debug=False):
        """What the overboard watch compares (water.features) from a small capture of the Roblox window."""
        import water
        try:
            win = hud.window_bounds()
            img = hud.grab_pts(self._sct(), hud.frame_region(win, (0, 0, 1, 1)), 0.35)
            if save_debug:
                from PIL import Image
                Image.fromarray(img).save(os.path.join(DATA_DIR, "debug-water.png"))
            return water.features(img)
        except Exception:
            return None

    def reel_down(self):
        """Are you holding the reel button right now (mouse, or the key set in 'Reel with')?"""
        how = self.app.cfg.get("reel_with", "Left mouse")
        if how in self.KEYS:
            return bool(key_is_down(self.KEYS[how]))
        return self.mouse_down()

    def log_fight(self, landed, stats, lesson):
        """One line per fight in logs/fights.log: what happened and what it learned."""
        try:
            import logs
            with open(logs.path("fights.log"), "a") as fh:
                fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + ("CAUGHT " if landed else "ESCAPED ")
                         + json.dumps(stats, default=lambda o: o.item() if hasattr(o, "item") else str(o))
                         + (f" -> {lesson}" if lesson else "") + "\n")
        except Exception:  # noqa: BLE001 - a log line must never stop fishing
            pass

    HOTBAR_ROD = (0.30, 0.85, 0.70, 0.99)

    def hotbar_look(self):
        """(text lines, picture) of the hotbar strip - one capture for the rod's name, uses left and whether it's
        in your hands."""
        if not hud.HAVE_OCR or not hud.roblox_found():
            return None, None
        win = hud.window_bounds()
        img = hud.grab_pts(self._sct(), hud.frame_region(win, self.HOTBAR_ROD), 2.0)
        lines = hud.ocr_lines(img, upscale=1)
        reg = hud.frame_region(win, self.HOTBAR_ROD)                 # boxes -> screen points
        sx, sy = reg[2] / max(1, img.shape[1]), reg[3] / max(1, img.shape[0])
        lines = [(t, (reg[0] + b[0] * sx, reg[1] + b[1] * sy, reg[0] + b[2] * sx, reg[1] + b[3] * sy)) for t, b in lines]
        self._last_hotbar = (lines, img, reg)
        return lines, img

    def _in_hotbar(self, b):
        """Is this screen box in the hotbar strip at the bottom (never clicked)?"""
        try:
            win = hud.window_bounds()
            return (b[1] + b[3]) / 2 >= win[1] + win[3] * self.HOTBAR_AREA[1]
        except Exception:
            return False

    def equip_rod(self):
        """
        The rod is in the hotbar but not in your hands: press ITS slot number once (the '1' next to '910/1000') and
        check. Never presses any other slot, never presses when the slot can't be read, and never twice (pressing
        the rod's number again would put it away). True if the rod is in hand afterwards.
        """
        import fishing
        lines, _img = self.hotbar_look()
        if lines is None:
            return False
        if fishing.rod_in_hand_text(lines, getattr(self, "_rod_max", None)) == "yes":
            return True
        slot = fishing.rod_slot(lines, getattr(self, "_rod_max", None))
        if slot is None:
            self._inv_log("rod: slot number not readable - not equipping")
            return False
        focus_roblox()
        self._key(KEYCODES[str(slot)])
        time.sleep(0.6)
        st = self.rod_in_hand()
        self._inv_log(f"rod: pressed {slot} to equip ->", st)
        return st == "yes"

    def read_rod_state(self):
        """(rod name, uses left, max uses) from the hotbar: the rod's name and the '80/100' in its slot."""
        import fishing
        lines, _img = self.hotbar_look()
        if lines is None:
            return None
        name, cur, mx, _b = fishing.parse_uses(lines, getattr(self, "_rod_max", None))
        if cur is None:
            return (name, None, None) if name else None
        if name:
            self._rod_max = mx                           # the label was there: this is the rod's own maximum
        elif getattr(self, "_rod_max", None) and mx != self._rod_max:
            return None                                  # only another item's '20/20' was readable
        return name, cur, mx

    def rod_in_hand(self, learn=None, reuse=False):
        """
        Is the fishing rod in your hands? 'yes' / 'no' / 'none' (no rod in the hotbar) / None (can't tell).
        learn=True/False: remember this look as 'in hand' / 'not in hand'. reuse: use the hotbar picture just taken.
        """
        import fishing
        mem = getattr(self.app, "fish_mem", None)
        last = getattr(self, "_last_hotbar", None)
        if reuse and last:
            lines, img, reg = last
        else:
            lines, img = self.hotbar_look()
            if lines is None:
                return None
            reg = self._last_hotbar[2]
        by_text = fishing.rod_in_hand_text(lines, getattr(self, "_rod_max", None))
        if learn is None and by_text in ("yes", "no", "none"):
            return by_text                                 # the name above the slot says it (most reliable)
        rod = next((b for t, b in lines if "rod" in (t or "").lower()), None)
        if rod is None:
            return by_text if by_text else ("none" if len(lines) >= 2 else None)
        sx, sy = img.shape[1] / max(1, reg[2]), img.shape[0] / max(1, reg[3])
        box = ((rod[0] - reg[0]) * sx, (rod[1] - reg[1]) * sy, (rod[2] - reg[0]) * sx, (rod[3] - reg[1]) * sy)
        vec = fishing.rod_look_vec(img, box)
        if mem is None or vec is None:
            return None
        if learn is not None:
            mem.add_rod_look(bool(learn), vec)
            return "yes" if learn else "no"
        eq, ne = mem.rod_looks()
        return fishing.rod_in_hand_from(vec, eq, ne)

    def read_rod(self):
        """Name of the tool in hand, from the label above the hotbar (e.g. 'Old Fishing Rod')."""
        if not hud.HAVE_OCR or not hud.roblox_found():
            return None
        win = hud.window_bounds()
        img = hud.grab_pts(self._sct(), hud.frame_region(win, (0.35, 0.86, 0.65, 0.95)), 2.0)
        for t, _ in hud.ocr_lines(img, upscale=1):
            if "rod" in t.lower():
                return t.strip()[:40]
        return None

    def start_reeling(self):
        """Put the cursor over the game (open water) so reel clicks go to Roblox, not to another window."""
        try:
            self.point = self._aim()
            mouse_move(*self.point)
        except Exception:
            self.point = None

    def reel(self, hold):
        if hold == self.held:
            return
        self.held = hold
        how = self.app.cfg.get("reel_with", "Left mouse")
        if how in self.KEYS:
            self.keys.set(self.KEYS[how], hold)
        else:
            pt = getattr(self, "point", None)
            if pt:
                mouse_button(hold, *pt)
            else:
                mouse_button(hold)

    def cast(self, hold=None, aim="middle"):
        """Point at the sea and cast (hold the button for `hold` seconds)."""
        self.reel(False)
        x, y = self._aim(aim)
        self.point = (x, y)
        mouse_move(x, y)
        time.sleep(0.15)
        mouse_button(True, x, y)
        time.sleep(float(hold if hold is not None else self.app.cfg.get("cast_hold", 0.6)))
        mouse_button(False, x, y)

    def read_catch(self):
        """Fish name from the 'Caught Fish - You landed a ...' notification (left side), if text reading works."""
        if not hud.HAVE_OCR:
            return None
        win = hud.window_bounds()
        img = hud.grab_pts(self._sct(), hud.frame_region(win, (0.0, 0.55, 0.22, 0.95)), 2.0)
        import re
        text = " ".join(t for t, _ in hud.ocr_lines(img, upscale=1, fast=False))
        m = re.search(r"landed an? (.+?\(\s*[\d.]+\s*lb\))", text, re.I)
        return m.group(1).strip() if m else None

    def add_catch(self, name, kept=None):
        self.app.session.add_catch(name, kept)

    def catch_popup(self, name):
        self.app.fish_popup = (time.time(), name)        # shown by the window
        beep("Glass")

    def event(self, title, msg, quiet=False, priority=None):
        if priority is None:
            priority = 2 if quiet else 3
        self.app.session.event(title, msg, tags=["fish"], priority=priority,
                               push=notify_allowed(self.app.cfg, title))

    def ensure_session(self):
        if not self.app.session.active:
            self.app.session.start()

    def code(self, action):
        return key_code(self.app.cfg, action)

    def _key(self, code):
        if not roblox_in_front():                  # a game key pressed while another app is in front goes nowhere
            focus_roblox()                         # (the inventory "didn't open" in inventory.log)
        self.keys.set(code, True)
        time.sleep(0.05)
        self.keys.set(code, False)

    def _ocr_region(self, frac, scale=2.0, fast=False):
        """OCR a window-fraction region. Returns [(text, (x0, y0, x1, y1) in screen points)]."""
        win = hud.window_bounds()
        reg = hud.frame_region(win, frac)
        img = hud.grab_pts(self._sct(), reg, scale)
        sx, sy = reg[2] / max(1, img.shape[1]), reg[3] / max(1, img.shape[0])
        out = [(t, (reg[0] + b[0] * sx, reg[1] + b[1] * sy, reg[0] + b[2] * sx, reg[1] + b[3] * sy))
               for t, b in hud.ocr_lines(img, upscale=1, fast=fast)]
        own = getattr(self.app, "own_rects", None) or []           # the app's own panel / statistics on top of the
        if own:                                                    # game: their text is never the game's
            out = [(t, b) for t, b in out if not any(x <= (b[0] + b[2]) / 2 <= x + w and y <= (b[1] + b[3]) / 2 <= y + h
                                                     for x, y, w, h in own)]
        return out

    def _inv_log(self, *parts):
        """Step-by-step log of the inventory sorting (logs/inventory.log, kept small)."""
        try:
            import logs
            with open(logs.path("inventory.log"), "a") as fh:
                fh.write(time.strftime("%H:%M:%S ") + " ".join(str(p) for p in parts) + "\n")
        except OSError:
            pass

    def _inv_scan(self):
        """Text in the inventory window (the grid only: the hotbar shows the same items, and clicking a hotbar slot
        would equip that item)."""
        return [(t, b) for t, b in self._ocr_region(self.INV_AREA, 1.5) if not self._in_hotbar(b)]

    INV_AREA = (0.15, 0.12, 0.95, 0.86)
    HOTBAR_AREA = (0.18, 0.82, 0.82, 1.0)

    def _read_tip(self, hx, hy, static, mem, weight=None):
        """Name from the pop-up at the mouse. Reads only the small spot where the name showed last time (learned),
        and the bigger area around the mouse if it isn't there."""
        import fishing
        win = hud.window_bounds()
        fx, fy = (hx - win[0]) / win[2], (hy - win[1]) / win[3]
        t = mem.data["timing"] if mem else {}
        wait = mem.timing("tip") if mem else 0.25
        regions = []
        if t.get("tip_dx") is not None:
            cx, cy = fx + t["tip_dx"], fy + t["tip_dy"]
            regions.append((max(0, cx - 0.14), max(0, cy - 0.035), min(1, cx + 0.14), min(1, cy + 0.035)))
        regions.append((max(0.0, fx - 0.10), max(0.0, fy - 0.24), min(1.0, fx + 0.34), min(1.0, fy + 0.10)))
        time.sleep(wait)
        for n, reg in enumerate(regions):
            for attempt in range(2):
                tip = self._ocr_region(reg, 2.0)
                name, box = fishing.pick_tip_name(tip, static, (hx, hy), with_box=True)
                if name and weight and not fishing.tip_matches_weight(tip, static, name, box, weight):
                    name = None                              # a pop-up from another fish (still fading): read again
                    time.sleep(0.12)
                if name:
                    if mem:
                        with mem.lock:                               # where the name shows, next to the mouse
                            t["tip_dx"] = round(((box[0] + box[2]) / 2 - win[0]) / win[2] - fx, 4)
                            t["tip_dy"] = round(((box[1] + box[3]) / 2 - win[1]) / win[3] - fy, 4)
                        mem.learn_timing("tip", wait if n == 0 and attempt == 0 else wait + 0.1, ok=n == 0 and
                                         attempt == 0)
                    return name
                time.sleep(0.1)
        if mem:
            mem.learn_timing("tip", wait, ok=False)
        return None

    def manage_inventory(self, decide=None, weight=None, name=None, keep_one=None):
        """
        Open the inventory (G) and:
          - read 'NN units used / MM units'
          - if `decide` is given: go through EVERY fish (items with a weight like '3.3lb') in the inventory grid AND
            the hotbar. Fish it already knows (by their weight label - the one just caught is known from the
            'You landed ...' notification) are judged at once; only unknown ones are pointed at to read the name.
            Fish decide(name) says to drop: click + E, then check it's really gone.
            Unreadable names are always kept.
          - if `keep_one` (a list like ['Box of Batteries', 'PVC Pipe', 'Tape', 'Fertilizer']) is given: keep ONE of each
            and drop the extra copies (one at a time, checking after each drop that one is still there).
        Then close it (G). Every step goes to inventory.log.
        Returns {"units", "dropped": [names], "kept": [names], "failed": [names], "note": text or None,
                 "items": {item: count}, "items_dropped": [names], "items_note": text or None}.
        """
        import re
        import fishing
        out = {"units": None, "dropped": [], "kept": [], "failed": [], "note": None, "items": {}, "items_dropped": [],
               "items_note": None}
        if not hud.HAVE_OCR:
            out["note"] = "Text recognition isn't available on this Mac"
            return out
        mem = getattr(self.app, "fish_mem", None)
        if mem and weight and name:
            mem.set_inv_name(fishing.weight_of(weight), name, source="catch")   # the fish just caught
        t_start = time.time()
        self._ui_cooldown()                    # the game ignores G for a moment after another window closed
        if self._inv_open_now():               # left open by an earlier pass: use it, don't press G (that closes it)
            self._inv_log("inventory: already open")
        else:
            self._key(self.code("inventory"))                               # G = open inventory
        t0 = time.time()
        used = []
        try:
            lines = []
            first_wait = mem.timing("inv_open") if mem else 0.4
            time.sleep(max(0.05, first_wait * 0.8))
            pressed_again = False
            while time.time() - t0 < 4.0:                                   # poll until it's open
                lines = self._ocr_region(self.INV_AREA, 1.5)
                if any(re.search(r"units?\s*used", t, re.I) for t, _ in lines):
                    break
                if not pressed_again and time.time() - t0 > 1.5 and \
                        (self._prompt_on() if self._storage_in_reach() else time.time() - t0 > 2.5) and \
                        not self._inv_open_now():                           # (slow to open is not swallowed)
                    # G was swallowed ('View Inventory' showing again = no window open): one more press
                    pressed_again = True
                    self._key(self.code("inventory"))
                    self._inv_log("inventory: didn't open - pressed G once more")
                time.sleep(0.06)
            opened = time.time() - t0
            used = [(b[0], b, int(m.group(1))) for t, b in lines
                    for m in [re.search(r"(\d+)\s*units?\s*used", t, re.I)] if m]
            if mem:
                mem.learn_timing("inv_open", opened, ok=bool(used))
            if used:
                x, ub, n = min(used)
                totals = [(abs(b[0] - ub[0]) + abs(b[1] - ub[3]), int(m.group(1))) for t, b in lines
                          for m in [re.search(r"/\s*(\d+)\s*units?", t, re.I)] if m]
                out["units"] = (n, min(totals)[1]) if totals else None
            if decide is None and not keep_one:
                return out
            if not used:
                out["note"] = "The inventory didn't open (no 'units used' seen) - nothing dropped"
                self._inv_log("drop: inventory not seen; text:", [t for t, _ in lines][:20])
                return out
            # only the inventory GRID is ever clicked: clicking a hotbar slot EQUIPS that item (a fish in your hand
            # instead of the rod). The hotbar shows the same items as the grid, so nothing is missed.
            lines = [(t, b) for t, b in lines if not self._in_hotbar(b)]
            static = list(lines)                                            # labels before any hovering
            if keep_one:
                self._keep_one_each(keep_one, lines, out)
                lines = self._inv_scan()
                static = list(lines)
            if decide is None:
                return out

            def judge(nm, first):
                try:
                    return decide(nm, first)
                except TypeError:
                    return decide(nm)
            # 1) judge every fish first (nothing is clicked while reading names), 2) drop all the unwanted ones in
            # ONE go: click each (they're added to the selection), one press of E, one check. Fish to keep are
            # never clicked; nothing is dropped if anything else was already selected.
            kept_w, plan = set(), []
            hovered = 0
            items = fishing.find_fish_items(lines)
            self._inv_log("drop pass:", len(items), "fish:", [t for t, _ in items])
            for t_, b in items:
                w = fishing.weight_of(t_)
                h = max(6, b[3] - b[1])
                hx, hy = (b[0] + b[2]) / 2 - h * 0.6, b[3] + h * 1.2               # into the item's picture
                # A name remembered by weight label is enough to KEEP a fish. To DROP one, the name must be certain:
                # read fresh from its pop-up - or straight from the catch notification (last 2 min) when no other fish
                # in the inventory has the same weight label. Two fish can share a label like '0.7lb'.
                same_w = sum(1 for x, _ in items if fishing.weight_of(x) == w)
                nm, age, src = mem.inv_entry(w) if mem else (None, None, None)
                if nm and same_w > 1:
                    nm = None                                              # ambiguous: read this one's own name
                first = nm is None
                if nm and judge(nm, False) is False and not (src == "catch" and age is not None and age < 120):
                    first = True                                           # about to drop on an old memory: check it
                if first:                                                   # point at it, read the name
                    mouse_move(hx, hy)
                    hovered += 1
                    nm = self._read_tip(hx, hy, static, mem, weight=w)
                    if nm and mem and not mem.is_fish_name(nm):             # 'Search', 'Stop ()', 'Fish caught!'...
                        self._inv_log(f"item {t_}: read {nm!r} - not a fish name, reading again")
                        time.sleep(0.15)
                        nm = self._read_tip(hx, hy, static, mem, weight=w)
                        if nm and not mem.is_fish_name(nm):
                            nm = None                                      # unreadable = kept, never dropped
                    if nm and mem and same_w == 1:
                        mem.set_inv_name(w, nm)
                verdict = judge(nm, first) if nm else None
                self._inv_log(f"item {t_}: {nm!r} ({'read' if first else 'known'}) keep={verdict}")
                if verdict is False:
                    plan.append((t_, b, w, hx, hy, nm))
                else:
                    if w not in kept_w:                                    # kept - or unreadable: never dropped
                        kept_w.add(w)
                        out["kept"].append(nm or "?")
            if plan:
                self._drop_plan(plan, items, out, mem)
            if not out["kept"] and not out["dropped"] and not out["failed"]:
                out["note"] = ("No fish found in the inventory or hotbar (looked for weights like '3.3lb'). "
                               "Screenshot saved as debug-inventory.png in the app's folder.")
                try:
                    from PIL import Image
                    win = hud.window_bounds()
                    Image.fromarray(hud.grab_pts(self._sct(), hud.frame_region(win, (0, 0, 1, 1)), 1.0)
                                    ).save(os.path.join(DATA_DIR, "debug-inventory.png"))
                except Exception:
                    pass
            self._inv_log(f"pass done in {time.time() - t_start:.1f}s: {len(out['kept'])} kept, "
                          f"{len(out['dropped'])} dropped, {hovered} read")
            return out
        finally:
            time.sleep(0.05)
            self._close_inventory(seen_open=bool(used))

    def _inv_open_now(self):
        """Is the inventory window open right now ('NN units used' showing)?"""
        import re
        return any(re.search(r"units?\s*used", t, re.I) for t, _ in self._ocr_region(self.INV_AREA, 1.5))

    def _close_inventory(self, seen_open=False):
        """G opens AND closes the inventory, so G is pressed only while it's really open - then checked. (It used to
        press G at the end no matter what: when the window never opened, that press opened it and left it open.)"""
        for attempt in range(2):
            if not (seen_open and attempt == 0) and not self._inv_open_now():
                if attempt:
                    self._inv_log("inventory: closed")
                break
            self._key(self.code("inventory"))                              # G = close inventory
            t0 = time.time()
            while time.time() - t0 < 1.0 and self._inv_open_now():
                time.sleep(0.12)
        else:
            if self._inv_open_now():
                self._inv_log("inventory: still open after closing twice")
        self._ui_closed_t = time.time()

    PROMPT_AREA = (0.1, 0.3, 0.9, 0.95)

    def _prompt_on(self):
        """Is 'View Inventory [F]' on screen? (It only shows while no game window is open and the game is ready
        for the next one.)"""
        import boats
        return boats.prompt_seen(self._ocr_region(self.PROMPT_AREA, 1.5)) is not None

    def _storage_in_reach(self):
        book = getattr(self.app, "boats", None)
        boat = book.current() if book else None
        return bool(boat and boat.get("reach"))

    def _wait_prompt(self, limit=6.0, still_ok=lambda: True):
        """Wait (looking only) until 'View Inventory [F]' shows. True if it did."""
        t0 = time.time()
        while time.time() - t0 < limit and still_ok():
            if self._prompt_on():
                return True
            time.sleep(0.1)
        return False

    def _ui_cooldown(self):
        """
        Before opening a window: when the boat storage is in reach, wait until 'View Inventory [F]' shows - the
        game is ready for the next window only then (right after the inventory or storage closed it ignores keys).
        Otherwise wait out the learned delay after the last window closed.
        """
        if self._storage_in_reach():
            miss = getattr(self, "_prompt_miss", 0)      # not showing from where you stand: don't wait every time
            ok = self._wait_prompt(5.0 if miss < 2 else 0.8)
            self._prompt_miss = 0 if ok else miss + 1
            self._inv_log("ui: 'View Inventory' " + ("showing - ready" if ok else "not seen - going ahead"))
            if ok:
                return
        mem = getattr(self.app, "fish_mem", None)
        gap = mem.timing("ui_gap") if mem else 0.5
        left = getattr(self, "_ui_closed_t", 0) + gap - time.time()
        if left > 0:
            time.sleep(min(left, 2.0))

    @staticmethod
    def _selected(lines):
        """The 'N selected' count under the inventory (None if it can't be read)."""
        import re
        for t, _ in lines:
            m = re.search(r"(\d+)\s*selected", t or "", re.I)
            if m:
                return int(m.group(1))
        return None

    def _drop_plan(self, plan, items, out, mem):
        """
        Drop the fish in `plan` [(text, box, weight, x, y, name)]. Fast path: click them all, press E once, check
        once. Anything still there is tried one at a time. Checks before pressing E that ONLY these fish are
        selected, and afterwards that every fish you keep is still there (alerts if not).
        """
        import fishing
        from collections import Counter
        keep_count = Counter(fishing.weight_of(x) for x, _ in items) - Counter(p[2] for p in plan)
        pre = self._selected(self._ocr_region(self.INV_AREA, 1.5))
        if pre:                                                     # something else is already selected
            out["note"] = "Something was already selected in your inventory - nothing dropped (to be safe)"
            out["failed"] += [p[5] for p in plan]
            self._inv_log("drop:", out["note"])
            return

        def click(x, y):
            mouse_move(x, y)
            time.sleep(0.02)
            mouse_button(True, x, y)
            time.sleep(0.03)
            mouse_button(False, x, y)

        def gone(after, p):
            return not any(fishing.weight_of(x) == p[2] and abs(bb[0] - p[1][0]) < 10 and abs(bb[1] - p[1][1]) < 10
                           for x, bb in fishing.find_fish_items(after))

        left = list(plan)
        if len(left) > 1 and pre == 0:
            for p in left:
                click(p[3], p[4])
                time.sleep(0.05)
            n = self._selected(self._ocr_region(self.INV_AREA, 1.5))
            if n is not None and n <= len(left):                    # only fish to drop are selected
                self._key(self.code("drop"))                        # E = drop selected (all at once)
                after, t0 = [], time.time()
                while time.time() - t0 < 0.9:
                    time.sleep(0.12)
                    after = self._inv_scan()
                    if all(gone(after, p) for p in left):
                        break
                done = [p for p in left if gone(after, p)]
                left = [p for p in left if p not in done]
                for p in done:
                    out["dropped"].append(p[5])
                    if mem:
                        mem.forget_inv_name(p[2])
                self._inv_log(f"drop: {len(done)} dropped in one go, {len(left)} left")
                if left and self._selected(after):                  # something stayed selected: un-select it
                    for p in left:
                        click(p[3], p[4])
                    time.sleep(0.05)
        for p in left:                                              # one at a time (positions re-read each time)
            now = self._inv_scan()
            here = [(x, bb) for x, bb in fishing.find_fish_items(now) if fishing.weight_of(x) == p[2]]
            if not here:
                out["dropped"].append(p[5])
                continue
            x_, bb = min(here, key=lambda q: abs(q[1][0] - p[1][0]) + abs(q[1][1] - p[1][1]))
            h = max(6, bb[3] - bb[1])
            hx, hy = (bb[0] + bb[2]) / 2 - h * 0.6, bb[3] + h * 1.2
            if len(here) > 1 and (abs(bb[0] - p[1][0]) > 10 or abs(bb[1] - p[1][1]) > 10):
                out["failed"].append(p[5])                          # moved and another has the same label: unsure
                continue
            click(hx, hy)
            time.sleep(0.06)
            n = self._selected(self._ocr_region(self.INV_AREA, 1.5))
            if n is not None and n != 1:
                click(hx, hy)                                       # not just this fish: un-select, don't drop
                out["failed"].append(p[5])
                self._inv_log(f"drop: {n} selected instead of 1 - skipped {p[5]!r}")
                continue
            self._key(self.code("drop"))
            time.sleep(0.2)
            after = self._inv_scan()
            if not any(fishing.weight_of(x) == p[2] and abs(b2[0] - bb[0]) < 10 and abs(b2[1] - bb[1]) < 10
                       for x, b2 in fishing.find_fish_items(after)):
                out["dropped"].append(p[5])
                if mem:
                    mem.forget_inv_name(p[2])
            else:
                out["failed"].append(p[5])
        final = Counter(fishing.weight_of(x) for x, _ in fishing.find_fish_items(self._inv_scan()))
        lost = [w for w, c in keep_count.items() if c > 0 and final.get(w, 0) < c]
        if lost:                                                    # should never happen - but say so if it does
            out["note"] = f"A fish you keep may have gone missing ({', '.join(w + 'lb' for w in lost)}) - check your inventory"
            self._inv_log("drop: KEEPER MISSING", lost)
        self._inv_log("drop:", len(out["dropped"]), "dropped,", len(out["failed"]), "failed")

    def _keep_one_each(self, names, lines, out):
        """
        Keep ONE of each item on the list (Box of Batteries, PVC Pipe, Tape, Fertilizer...) and drop extra copies.
        Items show only a picture (no name), so: find the tiles of the inventory GRID (the hotbar shows the same
        items, it isn't counted), group tiles with the same picture, learn each picture's name once by pointing at
        it (remembered after that), and for listed items drop the extra copies one at a time - checking after each
        drop that one copy is still there. A picture whose name can't be read is never touched.
        """
        import re
        import fishing
        mem = getattr(self.app, "fish_mem", None)
        win = hud.window_bounds()
        reg = hud.frame_region(win, self.INV_AREA)
        hot_names = {fishing._nm(n): n for n in names}
        static = list(lines)
        last_n = {}
        for _round in range(10):
            hdr = next((b for t, b in lines if (t or "").strip().upper().startswith("INVENTORY")), None)
            units = next((b for t, b in lines if re.search(r"units?\s*used", t or "", re.I)), None)
            if not hdr:
                self._inv_log("items: no INVENTORY header seen")
                return
            img = hud.grab_pts(self._sct(), reg, 1.0)
            sx, sy = img.shape[1] / max(1, reg[2]), img.shape[0] / max(1, reg[3])
            px = lambda b: ((b[0] - reg[0]) * sx, (b[1] - reg[1]) * sy, (b[2] - reg[0]) * sx, (b[3] - reg[1]) * sy)
            bar = fishing.inv_header_bar(img, px(hdr))
            if not bar:
                self._inv_log("items: header bar not found")
                return
            tiles = fishing.inventory_tiles(img, bar, bottom=px(units)[1] if units else None)
            fish = [px(b) for _t, b in fishing.find_fish_items(lines)]
            tiles = [(b, v) for b, v in tiles if not any(b[0] <= (f[0] + f[2]) / 2 <= b[2] and b[1] <= (f[1] + f[3]) / 2 <= b[3]
                                                         for f in fish)]                  # fish tiles: not items
            groups = []
            for b, v in tiles:
                g = next((g for g in groups if fishing.same_icon(g["v"], v)), None)
                if g:
                    g["tiles"].append(b)
                else:
                    groups.append({"v": v, "tiles": [b]})
            to_screen = lambda b: (reg[0] + (b[0] + b[2]) / 2 / sx, reg[1] + (b[1] + b[3]) / 2 / sy)
            target = None
            out["items"] = {}
            for g in groups:
                nm = mem.item_name(g["v"]) if mem else None
                if nm is None and (len(g["tiles"]) > 1 or _round == 0):
                    cx, cy = to_screen(g["tiles"][0])
                    mouse_move(cx, cy)
                    nm = self._read_tip(cx, cy, static, mem)
                    if nm and mem:
                        mem.set_item_name(g["v"], nm)
                g["name"] = nm
                hit = fishing.find_named_items([(nm or "", (0, 0, 1, 1))], names) if nm else {}
                g["item"] = next(iter(hit), None)
                if g["item"]:
                    out["items"][g["item"]] = out["items"].get(g["item"], 0) + len(g["tiles"])
                if g["item"] and len(g["tiles"]) > 1 and target is None:
                    target = g
            if target is None:
                break
            item = target["item"]
            if last_n.get(item) is not None and len(target["tiles"]) >= last_n[item]:
                if out["items_dropped"] and out["items_dropped"][-1] == item:
                    out["items_dropped"].pop()                              # it didn't actually go
                self._inv_log(f"items: dropping an extra {item} didn't work - stopped")
                break
            last_n[item] = len(target["tiles"])
            # keep the BEST copy (most uses / biggest amount shown on the tile: 20/20 over 8/20), drop the worst
            vals = [fishing.tile_value(lines, (reg[0] + b[0] / sx, reg[1] + b[1] / sy, reg[0] + b[2] / sx,
                                                reg[1] + b[3] / sy)) for b in target["tiles"]]
            worst = min(range(len(vals)), key=lambda k: (vals[k] if vals[k] is not None else 1e9, -k))
            cx, cy = to_screen(target["tiles"][worst])
            mouse_move(cx, cy)
            time.sleep(0.03)
            mouse_button(True, cx, cy)
            time.sleep(0.04)
            mouse_button(False, cx, cy)
            time.sleep(0.08)
            self._key(self.code("drop"))
            time.sleep(0.3)
            out["items_dropped"].append(item)
            self._inv_log(f"items: dropped an extra {item} ({len(target['tiles']) - 1} left)")
            mouse_move(reg[0] + reg[2] * 0.02, reg[1] + reg[3] * 0.98)    # move away so no pop-up covers the grid
            lines = self._inv_scan()
        self._inv_log("items:", out["items"], "dropped:", out["items_dropped"])

    # ---------------------------------------------------------------- boat storage
    STORE_AREA = (0.08, 0.08, 0.96, 0.92)

    def _storage(self):
        import boats
        import fishing
        lines = self._ocr_region(self.STORE_AREA, 2.0)
        st = boats.parse_storage(lines, fishing.find_fish_items)
        st["lines"] = lines
        return st

    def store_on_boat(self, decide, still_ok=lambda: True):
        """
        Take fish to the chosen boat's storage:
          1. bring Roblox to the front; walk there (recorded walk, unless the storage is in reach)
          2. look for 'View Inventory [F]' - press F ONLY then (if 'Pick Up ... [F]' or another prompt is in the
             way, step a little and look again: F would pick up a dropped fish instead)
          3. in the storage window, drag each fish `decide(name)` says to move from YOUR INVENTORY into the boat's
             side (what you do by hand; it falls back to click / double-click and remembers what works)
          4. read both 'units used', close the window (its X), walk back and turn to face the sea again.
        Returns {"ok", "moved": [names], "failed": [names], "yours", "boat", "kind", "boat_name", "note"}.
        """
        import boats
        import fishing
        out = {"ok": False, "moved": [], "failed": [], "yours": None, "boat": None, "kind": None, "boat_name": None,
               "note": None}
        book = getattr(self.app, "boats", None)
        boat = book.current() if book else None
        if not boat:
            out["note"] = "No boat chosen (Boats page)"
            return out
        out["boat_name"] = boat["name"]
        if not hud.HAVE_OCR:
            out["note"] = "Text recognition isn't available on this Mac"
            return out
        there = boat.get("path_there")
        if not boat.get("reach") and not there:
            out["note"] = f"No walk to the storage recorded for {boat['name']} (Boats page > Record walk)"
            return out
        self.reel(False)
        focus_roblox()
        mem = getattr(self.app, "fish_mem", None)
        self._inv_log(f"boat: storing on {boat['name']}")
        walked = False
        f_pressed = False
        try:
            if not boat.get("reach"):
                walked = True
                if not boats.walk(there, self.keys, KEYCODES, still_ok):
                    out["note"] = "Stopped while walking to the storage"
                    return out
                time.sleep(0.3)
            seen, blocker = None, None
            # 'View Inventory [F]' only comes back a moment after the inventory closed: WAIT for it (looking only -
            # F is never pressed before it shows, and in reach you're never moved)
            t0 = time.time()
            limit = 6.0 if boat.get("reach") else 2.5
            while time.time() - t0 < limit and still_ok():
                lines = self._ocr_region((0.1, 0.3, 0.9, 0.95), 1.5)
                seen = boats.prompt_seen(lines)
                if seen:
                    break
                time.sleep(0.12)
            if seen and mem:
                since = time.time() - getattr(self, "_ui_closed_t", time.time())
                if 0 < since < 8:
                    mem.learn_timing("ui_gap", min(1.5, since), ok=True)
            self._inv_log(f"boat: prompt after {time.time() - t0:.1f}s" if seen else "boat: prompt not seen yet")
            nudges = [] if seen or boat.get("reach") else ([], [["W"], 0.12], [["S"], 0.24], [["W"], 0.12], [["A"], 0.12], [["D"], 0.24],
                                      [["A"], 0.12])
            for nudge in nudges:
                if not still_ok():
                    out["note"] = "Stopped"
                    return out
                if nudge:
                    boats.walk([nudge], self.keys, KEYCODES, still_ok)
                    time.sleep(0.25)
                lines = self._ocr_region((0.1, 0.3, 0.9, 0.95), 1.5)
                seen = boats.prompt_seen(lines)
                blocker = None if seen else boats.other_prompt(lines)
                if seen:
                    break
            self._inv_log("boat: 'View Inventory' prompt", "seen" if seen else f"NOT seen (in the way: {blocker})")
            if not seen:
                out["note"] = (f"'View Inventory' didn't show at the {boat['name']} storage"
                               + (f" ('{blocker}' was in the way)" if blocker else "")
                               + " - re-record the walk so it ends right at the storage")
                return out
            self._key(self.code("interact"))                                       # F = View Inventory
            f_pressed = True
            st, t0 = None, time.time()
            f_again = False
            while time.time() - t0 < 4.0:
                time.sleep(0.12)
                st = self._storage()
                if st["open"]:
                    break
                if not f_again and time.time() - t0 > 1.5 and self._prompt_on():
                    f_again = True                         # F was swallowed (prompt still up, nothing open): again
                    self._key(self.code("interact"))
                    self._inv_log("boat: storage didn't open - pressed F once more (prompt still showing)")
            if f_again and (not st or not st["open"]):         # the 2nd press may open it late: give it a moment
                t1 = time.time()
                while time.time() - t1 < 1.5 and not st["open"]:
                    time.sleep(0.15)
                    st = self._storage()
            if not st or not st["open"]:
                out["note"] = f"The {boat['name']} storage didn't open after pressing {key_name(self.app.cfg, 'interact')}"
                self._inv_log("boat:", out["note"])
                return out
            out.update(kind=st["kind"], yours=st["yours"], boat=st["boat"])
            book.update(boat["id"], kind=st["kind"], prompt=list(seen))
            static = st.get("lines") or self._ocr_region(self.STORE_AREA, 2.0)     # labels before any hovering
            win = hud.window_bounds()
            rest = (st["split"] - 60, win[1] + win[3] * 0.80)                      # empty spot: mouse out of the way
            # click the fish, then T (transfer) - what you do by hand; drag / click / double-click are fallbacks
            method = boat.get("move")
            order = ("click_t", "drag", "click", "double")
            tries = [method] + [m for m in order if m != method] if method in order else list(order)
            checked = []
            # fast path: read which fish go (names), click them all, ONE press of T, one check. Fish that stay are
            # never clicked; skipped if anything is already selected. Whatever didn't move goes one at a time below.
            plan, mine0 = [], list(st["your_fish"])
            if method in (None, "click_t") and st.get("your_sel") == 0 and len(mine0) > 1:
                for t_, b in mine0:
                    h = max(6, b[3] - b[1])
                    hx, hy = (b[0] + b[2]) / 2 - h * 0.6, b[3] + h * 1.2
                    w = fishing.weight_of(t_)
                    same_w = sum(1 for x, _ in mine0 if fishing.weight_of(x) == w)
                    name = mem.inv_name(w) if mem and same_w == 1 else None
                    if not name:
                        mouse_move(hx, hy)
                        name = self._read_tip(hx, hy, static, mem, weight=w)
                        if name and mem and not mem.is_fish_name(name):
                            name = None
                        if name and mem and same_w == 1:
                            mem.set_inv_name(w, name)
                    if decide(name):
                        plan.append((t_, b, w, hx, hy, name))
                    else:
                        self._inv_log(f"boat: {t_} {name!r} stays with you")
            if len(plan) > 1:
                for p in plan:
                    mouse_click(p[3], p[4])
                    time.sleep(0.05)
                mouse_move(*rest)
                st = self._storage()
                if st["open"] and st.get("your_sel") is not None and st["your_sel"] <= len(plan):
                    self._key(self.code("transfer"))                               # T = all of them at once
                    t0 = time.time()
                    while time.time() - t0 < 1.2:
                        time.sleep(0.15)
                        st = self._storage()
                        if not st["open"] or not any(fishing.weight_of(x) == p[2] and abs(bb[0] - p[1][0]) < 10
                                                     and abs(bb[1] - p[1][1]) < 10
                                                     for p in plan for x, bb in st["your_fish"]):
                            break
                    left = [p for p in plan if any(fishing.weight_of(x) == p[2] for x, _ in st["your_fish"])]
                    for p in plan:
                        if p not in left:
                            out["moved"].append(p[5] or p[0])
                            if mem:
                                mem.forget_inv_name(p[2])
                    if len(left) < len(plan):
                        method = "click_t"
                        tries = ["click_t"] + [m for m in tries if m != "click_t"]
                    self._inv_log(f"boat: {len(plan) - len(left)} moved in one go (click + T), {len(left)} left")
                    if not left:
                        mine_left = [x for x, _ in st["your_fish"]]
                        checked = [bb for _x, bb in st["your_fish"]]                # only fish that stay are left
                        self._inv_log("boat: staying with you:", mine_left)
                elif st["open"] and st.get("your_sel"):
                    for p in plan:                                                 # un-select, go one at a time
                        mouse_click(p[3], p[4])
                    mouse_move(*rest)
                    time.sleep(0.1)
                    st = self._storage()
            for _ in range(25):
                if not still_ok():
                    break
                if st["boat"] and st["boat"][1] and st["boat"][0] >= st["boat"][1]:
                    break                                                          # boat full
                mine = [(t, b) for t, b in st["your_fish"]
                        if not any(abs(b[0] - c[0]) < 12 and abs(b[1] - c[1]) < 12 for c in checked)]
                if not mine:
                    break
                t_, b = mine[0]
                h = max(6, b[3] - b[1])
                hx, hy = (b[0] + b[2]) / 2 - h * 0.6, b[3] + h * 1.2
                w = fishing.weight_of(t_)
                same_w = sum(1 for x, _ in st["your_fish"] if fishing.weight_of(x) == w)
                name = mem.inv_name(w) if mem and same_w == 1 else None    # known by its (unique) weight: no pointing
                if not name:
                    mouse_move(hx, hy)
                    name = self._read_tip(hx, hy, static, mem, weight=w)
                    if name and mem and not mem.is_fish_name(name):
                        name = None
                    if name and mem and same_w == 1:
                        mem.set_inv_name(w, name)
                if not decide(name):
                    checked.append(b)
                    self._inv_log(f"boat: {t_} {name!r} stays with you")
                    continue
                moved, used = False, None
                for how in tries:
                    if how == "click_t":
                        mouse_click(hx, hy)                                        # select it ('1 selected')
                        time.sleep(0.2)
                        self._key(self.code("transfer"))                           # T = transfer to the boat
                    elif how == "drag":
                        tx = st["split"] + (win[0] + win[2] * self.STORE_AREA[2] - st["split"]) * 0.45
                        mouse_drag(hx, hy, tx, hy + h * 6)                         # into the boat's side
                    elif how == "click":
                        mouse_click(hx, hy)
                    else:
                        mouse_click(hx, hy, double=True)
                    mouse_move(*rest)
                    for wait in ((0.35, 0.5, 0.6) if how == "click_t" else (0.35,)):   # the game takes a moment
                        time.sleep(wait)
                        st = self._storage()
                        if not st["open"] or not any(
                                fishing.weight_of(x) == w and abs(bb[0] - b[0]) < 10 and abs(bb[1] - b[1]) < 10
                                for x, bb in st["your_fish"]):
                            break
                    if not st["open"]:
                        break
                    if not any(fishing.weight_of(x) == w and abs(bb[0] - b[0]) < 10 and abs(bb[1] - b[1]) < 10
                               for x, bb in st["your_fish"]):
                        moved, used = True, how
                        break
                    if how == "click_t" and st.get("your_sel"):
                        mouse_click(hx, hy)                                        # un-select before the next way
                        mouse_move(*rest)
                        time.sleep(0.2)
                self._inv_log(f"boat: {t_} {name!r} " + (f"moved ({used})" if moved else "did NOT move"))
                if moved:
                    out["moved"].append(name or t_)
                    method = used
                    tries = [used] + [m for m in tries if m != used]
                    if mem:
                        mem.forget_inv_name(w)                                     # not in your inventory now
                else:
                    out["failed"].append(name or t_)
                    checked.append(b)
                if not st["open"]:
                    out["note"] = "The storage window closed while moving fish"
                    break
            if st and st["open"]:
                out.update(yours=st["yours"] or out["yours"], boat=st["boat"] or out["boat"])
            if not out["moved"] and not out["failed"] and not out["note"] and not st.get("your_fish") \
                    and out["yours"] is None:
                out["note"] = "Couldn't read your fish in the storage window - nothing moved"
            b_used, b_tot = out["boat"] or (None, None)
            book.update(boat["id"], move=method or boat.get("move"), used=b_used,
                        capacity=b_tot or boat.get("capacity"), last_t=time.time(), trips=boat.get("trips", 0) + 1)
            self._close_storage()
            out["ok"] = not out["note"]
            return out
        finally:
            if f_pressed:                                  # never walk away from an open storage window
                try:
                    if not self._close_storage():
                        self._inv_log("boat: storage still open - couldn't close it")
                except Exception as e:  # noqa: BLE001
                    self._inv_log(f"boat: closing failed ({e})")
            if walked:
                back = boat.get("path_back") or boats.reverse_path(there)
                boats.walk(back, self.keys, KEYCODES, lambda: True)
                tap = boats.face_tap(back)
                if tap:
                    boats.walk(tap, self.keys, KEYCODES, lambda: True)
                time.sleep(0.2)
            self._inv_log("boat: done", {k: v for k, v in out.items() if k != "kind"})

    def _close_storage(self):
        """Close the boat storage window with its X (right end of the Search bar); the interact key as a last try."""
        import boats
        import fishing
        for attempt in range(3):
            lines = self._ocr_region(self.STORE_AREA, 2.0)
            st = boats.parse_storage(lines, fishing.find_fish_items)
            if not st["open"]:
                self._ui_closed_t = time.time()
                return True
            spot = boats.close_spot(lines, st) if attempt < 2 else None
            if spot:
                mouse_click(*spot)
                self._inv_log("boat: closing with the X at", [round(v) for v in spot])
            else:
                # F opens the storage as well: a window that just closed (screen a moment behind) would open
                # again and stay open. Press it only if it's still open after a second look and no prompt shows.
                time.sleep(0.6)
                if not self._storage()["open"] or self._prompt_on():
                    self._ui_closed_t = time.time()
                    return True
                self._key(self.code("interact"))
                self._inv_log("boat: closing with", key_name(self.app.cfg, "interact"))
            t0 = time.time()
            while time.time() - t0 < 1.2:
                time.sleep(0.1)
                if not self._storage()["open"]:
                    self._ui_closed_t = time.time()
                    return True
        return False

    def read_boat_storage(self):
        """Read the boat storage window that's open right now (you opened it with F). Returns parse_storage()."""
        return self._storage() if hud.HAVE_OCR else {"open": False}

    def check_inventory(self):
        """Press G, read 'NN units used / MM units' from the inventory window, press G again. (used, total)."""
        if not hud.HAVE_OCR:
            return None
        import re
        win = hud.window_bounds()
        self._ui_cooldown()
        self._key(self.code("inventory"))                                          # G = open inventory
        try:
            for _ in range(4):                                                     # give the window time to open
                time.sleep(0.35)
                img = hud.grab_pts(self._sct(), hud.frame_region(win, (0.15, 0.15, 0.95, 0.85)), 1.0)
                lines = hud.ocr_lines(img, upscale=1, fast=False)
                # your inventory is the left window (a boat's inventory may show on the right)
                used = [(b[0], b, int(m.group(1))) for t, b in lines
                        for m in [re.search(r"(\d+)\s*units?\s*used", t, re.I)] if m]
                if not used:
                    continue
                x, ub, n = min(used)
                totals = [(abs(b[0] - ub[0]) + abs(b[1] - ub[3]), int(m.group(1))) for t, b in lines
                          for m in [re.search(r"/\s*(\d+)\s*units?", t, re.I)] if m]
                if totals:
                    return n, min(totals)[1]
            return None
        finally:
            time.sleep(0.1)
            self._close_inventory()


class ModWatch(threading.Thread):
    """
    While the app is fishing or driving, reads the game's notifications, pop-ups and chat every few seconds for
    moderation messages (activity checks, staff/admin messages, warnings). When one shows up it alerts you at once
    (phone + Mac) and pauses the automation so YOU can answer it. It never answers for you.
    """
    REGIONS = ((0.0, 0.40, 0.22, 0.97),        # notification stack (bottom left)
               (0.22, 0.15, 0.78, 0.80),       # pop-ups in the middle
               (0.0, 0.04, 0.36, 0.42))        # chat (top left)

    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.seen = {}
        self.alert = None                      # (time, text) of the last moderation message

    def busy(self):
        d, f = getattr(self.app, "driver", None), getattr(self.app, "fisher", None)
        return bool((d and (d.running or d.maneuver)) or (f and f.running))

    def run(self):
        import re
        import modcards
        with grabber() as sct:
            while True:
                time.sleep(2.5)
                cfg = self.app.cfg
                if not cfg.get("mod_watch", True) or not hud.HAVE_OCR or not self.busy() or not hud.roblox_found():
                    continue
                try:
                    win = hud.window_bounds()
                    words = [w.lower() for w in cfg.get("mod_keywords", []) if w.strip()]
                    thumbs = getattr(self, "_thumbs", {})
                    self._thumbs = thumbs
                    for frac in self.REGIONS:
                        img = hud.grab_pts(sct, hud.frame_region(win, frac), 1.0)
                        if img is None:
                            continue
                        # nothing new on screen here since the last read: skip the text recognition (a message
                        # popping up always changes the picture; a full read still happens every 20 s)
                        th = img[::6, ::6].mean(axis=2)
                        old = thumbs.get(frac)
                        if old is not None and old[0].shape == th.shape and float(np.abs(th - old[0]).mean()) < 1.5 \
                                and time.time() - old[1] < 20:
                            continue
                        thumbs[frac] = (th, time.time())
                        lines = hud.ocr_lines(img, upscale=1, fast=True)
                        self.own = modcards.own_name(lines) or getattr(self, "own", None)
                        mods = modcards.moderation(lines) if frac == self.REGIONS[0] else []
                        for card in mods:                      # a 'Moderation!' card in the notification stack
                            key = ("card", (card["who"] or card["text"][:40]).lower(), card["action"])
                            if time.time() - self.seen.get(key, 0) > 1800:     # the card stays up a while: once
                                self.seen[key] = time.time()
                                self.raise_card(card)
                        boxes = [c["box"] for c in mods]
                        text = " ".join(t for t, b in lines          # the rest, for the keyword watch
                                        if not any(bx[0] - 4 <= b[0] and b[1] >= bx[1] - 4 and b[3] <= bx[3] + 4
                                                   for bx in boxes))
                        low = text.lower()
                        hit = next((w for w in words if w in low), None)
                        if hit:
                            key = re.sub(r"\W+", "", low)[:200]
                            if time.time() - self.seen.get(key, 0) > 120:
                                self.seen[key] = time.time()
                                self.raise_alert(hit, text)
                            break
                except Exception:
                    pass

    def raise_card(self, card):
        """A 'Moderation!' notification card: staff are active in this server (e.g. someone was just banned)."""
        import modcards
        what = modcards.describe(card)
        mine = bool(card.get("who") and getattr(self, "own", None) and card["who"].lower() == self.own.lower())
        self.cards = (getattr(self, "cards", []) + [(time.time(), what)])[-20:]
        self.alert = (time.time(), "Moderation! " + what)
        cfg = self.app.cfg
        if cfg.get("mod_pause", True):
            why = "Paused: a Moderation! message showed up - staff are active in this server"
            f, d = getattr(self.app, "fisher", None), getattr(self.app, "driver", None)
            if f and f.running:
                f.stop_fishing(why)
            if d and d.running:
                d.stop(why)
        msg = (f"It's about YOU: {what}." if mine else
               f"{what}. Staff are active in this server right now.") + \
            (" Fishing is paused." if cfg.get("mod_pause", True) else "")
        try:
            if not self.app.session.active:
                self.app.session.start()
            self.app.session.event("Moderation!", msg, tags=["rotating_light"], priority=5,
                                   push=notify_allowed(cfg, "Moderation!"))
        except Exception:
            pass
        notify("CH Fishing: Moderation!", msg[:180])
        for _ in range(3):
            beep("Sosumi")
            time.sleep(0.4)

    def raise_alert(self, word, text):
        snippet = text.strip()[:160]
        self.alert = (time.time(), snippet)
        cfg = self.app.cfg
        if cfg.get("mod_pause", True):
            f, d = getattr(self.app, "fisher", None), getattr(self.app, "driver", None)
            if f and f.running:
                f.stop_fishing("Paused: moderation message on screen - answer it in Roblox")
            if d and d.running:
                d.stop("Paused: moderation message on screen - answer it in Roblox")
        try:
            if not self.app.session.active:
                self.app.session.start()
            self.app.session.event("Moderation check!", f"A moderation message is on your screen: \"{snippet}\" "
                                   "- answer it in Roblox now.", tags=["rotating_light"], priority=5, push=notify_allowed(self.app.cfg, "Moderation check!"))
        except Exception:
            pass
        notify("CH Fishing: moderation message", snippet)
        for _ in range(3):
            beep("Sosumi")
            time.sleep(0.4)


class PlayerWatch(threading.Thread):
    """
    While fishing (auto or manual), looks for other players' name tags in the 3D part of the screen every few
    seconds and alerts you (phone + Mac) when someone shows up nearby. Optionally pauses fishing while they're there.
    """

    def __init__(self, app):
        super().__init__(daemon=True)
        import players
        self.P = players
        self.app = app
        self.near = players.Nearby()
        self.me = ""
        self.roster = []
        self.roster_t = 0
        self.last = None                       # (time, [names]) of the last alert
        self.paused_for = set()

    def busy(self):
        f = getattr(self.app, "fisher", None)
        return bool(f and (f.running or getattr(f, "manual", False)))

    def run(self):
        P = self.P
        with grabber() as sct:
            while True:
                time.sleep(3.0)
                cfg = self.app.cfg
                if not cfg.get("player_watch", True) or not hud.HAVE_OCR or not self.busy() or not hud.roblox_found():
                    if self.near.present:
                        self.near.reset()
                    continue
                try:
                    win = hud.window_bounds()
                    if not self.me:
                        img = hud.grab_pts(sct, hud.frame_region(win, P.TOP_INFO), 1.0)
                        self.me = P.own_name(" ".join(t for t, _ in hud.ocr_lines(img, upscale=2, fast=True)))
                    if time.time() - self.roster_t > 30:
                        img = hud.grab_pts(sct, hud.frame_region(win, P.PLAYER_LIST), 1.0)
                        self.roster = P.roster_from_lines(hud.ocr_lines(img, upscale=2, fast=True), self.me)
                        self.roster_t = time.time()
                    shots = [hud.grab_pts(sct, hud.frame_region(win, frac), 1.0) for frac in P.WORLD]
                    # cheap check first: if the picture hasn't changed (camera still, nobody moving), reuse the
                    # last reading instead of running text recognition again (big CPU saver while fishing)
                    thumb = np.concatenate([a[::8, ::8].mean(axis=2).ravel() for a in shots])
                    prev = getattr(self, "_thumb", None)
                    changed = prev is None or prev.shape != thumb.shape or float(np.abs(thumb - prev).mean()) > 2.5
                    if not changed and time.time() - getattr(self, "_ocr_t", 0) < 15:
                        sights = getattr(self, "_sights", [])
                    else:
                        self._thumb, self._ocr_t = thumb, time.time()
                        lines = []
                        for a, frac in zip(shots, P.WORLD):
                            ox, oy = int(frac[0] * 10000), int(frac[1] * 10000)   # keep the areas apart
                            lines += [(t, (b[0] + ox, b[1] + oy, b[2] + ox, b[3] + oy), P.tag_colour(a, b) >= 0.22)
                                      for t, b in hud.ocr_lines(a, upscale=2, fast=True)]
                        ignore = [n for n in cfg.get("player_ignore", []) if n.strip()]
                        book = getattr(self.app, "boats", None)
                        if book:
                            ignore += [b.get("name", "") for b in book.boats()]
                        ign = {n.lower() for n in ignore}
                        sights = [x for x in P.sightings_from_lines(lines, self.roster, self.me, ignore)
                                  if x[0].lower() not in ign]
                        self._sights = sights
                    self.near.cooldown = max(0, float(cfg.get("player_cooldown_min", 5))) * 60
                    arrived, left = self.near.update(sights)
                    self.win_h = win[3]
                    if arrived:
                        self.raise_alert(arrived)
                    if left or (self.paused_for and not self.near.present):
                        self.all_clear(left)
                except Exception:
                    pass

    def raise_alert(self, names):
        cfg = self.app.cfg
        self.last = (time.time(), names)
        who = ", ".join(f"{n} ({self.near.closeness(n, getattr(self, 'win_h', 0))})" for n in names)
        f = getattr(self.app, "fisher", None)
        paused = False
        if cfg.get("player_pause", False) and f and f.running:
            f.stop_fishing(f"Paused: player nearby ({who})")
            self.paused_for.update(names)
            paused = True
        try:
            if not self.app.session.active:
                self.app.session.start()
            self.app.session.event("Player nearby", f"{who} {'is' if len(names) == 1 else 'are'} near you"
                                   + (" - fishing paused." if paused else "."), tags=["eyes"], priority=4,
                                   push=notify_allowed(cfg, "Player nearby"))
        except Exception:
            pass
        notify("CH Fishing: player nearby", who)
        beep("Ping")

    def all_clear(self, left):
        if self.paused_for and not self.near.present:
            self.paused_for.clear()
            try:
                self.app.session.event("Players gone", "Nobody near you any more - press Start to fish again.",
                                       tags=["white_check_mark"], priority=3, push=False)
            except Exception:
                pass


def notify(title, text):
    """macOS notification (shows even when the app is behind the game)."""
    t = text.replace('"', "'")[:200]
    subprocess.Popen(["osascript", "-e", f'display notification "{t}" with title "{title}"'],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def beep(sound="Glass"):
    subprocess.Popen(["afplay", f"/System/Library/Sounds/{sound}.aiff"])


class Keys:
    """Sends key down/up only when the state changes."""

    def __init__(self):
        self.held = {}

    def set(self, code, down):
        if self.held.get(code, False) != down:
            ev = Quartz.CGEventCreateKeyboardEvent(None, code, down)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
            self.held[code] = down

    def release_all(self):
        for code in list(self.held):
            self.set(code, False)


class Pulse:
    """
    Smooth key modulation. Each press lasts at least `min_on` and each release at least `min_off`,
    spread evenly over `period`. This gives steady, even inputs instead of rapid flicker.
    """

    def __init__(self, min_on=0.09, min_off=0.07, period=0.30):
        self.min_on, self.min_off, self.period = min_on, min_off, period
        self.on, self.t = False, 0.0

    def step(self, duty, now):
        duty = max(0.0, min(1.0, duty))
        if duty < 0.04:
            want = False
        elif duty > 0.96:
            want = True
        else:
            on_time = max(self.min_on, duty * self.period)
            off_time = max(self.min_off, (1 - duty) * self.period)
            want = (now - self.t < on_time) if self.on else (now - self.t >= off_time)
        if want != self.on:
            if self.on and now - self.t < self.min_on:      # never cut a press short
                return True
            self.on, self.t = want, now
        return self.on

    def reset(self):
        self.on, self.t = False, 0.0


class PWM:
    """Turns a 0..1 value into on/off ticks with that duty cycle."""

    def __init__(self):
        self.acc = 0.0

    def step(self, duty):
        duty = max(0.0, min(1.0, duty))
        self.acc += duty
        if self.acc >= 1.0:
            self.acc -= 1.0
            return True
        return False


# ---------------------------------------------------------------- vision
def line_mask(img, color, tol):
    diff = img.astype(np.int32) - np.array(color, dtype=np.int32)
    return (diff * diff).sum(axis=2) < tol * tol


def road_mask(img, cfg):
    m = line_mask(img, cfg["road_color"], cfg["road_tol"])
    e = m.copy()  # erode: roads are flat colour, textured terrain is not
    e[1:] &= m[:-1]; e[:-1] &= m[1:]; e[:, 1:] &= m[:, :-1]; e[:, :-1] &= m[:, 1:]
    return e


def route_mask(img, cfg):
    names = list(cfg["colors"]) if cfg["follow"] == "Both" else [cfg["follow"]]
    mask = np.zeros(img.shape[:2], bool)
    for n in names:
        if n in cfg["colors"]:
            mask |= line_mask(img, cfg["colors"][n], cfg["color_tol"])
    return mask


def find_target(mask, player_frac, look_min, look_max, prev_angle, road=None, lane=0.0, dirt=None, info=None):
    """
    Return (angle_deg, target_xy, n_pixels). angle 0 = straight up (forward),
    positive = to the right. None if no route line in the look-ahead ring.
    look_min/look_max are fractions of the minimap's smaller side.
    """
    h, w = mask.shape
    px, py = player_frac[0] * w, player_frac[1] * h
    ys, xs = np.nonzero(mask)
    if xs.size == 0:
        return None, None, 0
    dx, dy = xs - px, ys - py
    dist = np.hypot(dx, dy)
    side = min(w, h)
    ring = (dist >= look_min * side) & (dist <= look_max * side)
    if not ring.any():
        return None, None, int(xs.size)
    ang = np.degrees(np.arctan2(dx[ring], -dy[ring]))
    rx, ry = xs[ring], ys[ring]

    # Histogram of directions, biased toward last heading and straight ahead,
    # so at junctions / overlapping lines we keep following the same branch.
    bins = np.arange(-180, 185, 5)
    hist, _ = np.histogram(ang, bins=bins)
    centers = (bins[:-1] + bins[1:]) / 2
    ref = prev_angle if prev_angle is not None else 0.0
    weight = np.exp(-((centers - ref) / 45.0) ** 2) * 0.8 + np.exp(-(centers / 90.0) ** 2) * 0.2
    score = np.convolve(hist * weight, [0.25, 0.5, 0.25], mode="same")
    peak = centers[int(np.argmax(score))]
    sel = np.abs(ang - peak) <= 12
    a = float(np.mean(ang[sel]))
    tx, ty = float(np.mean(rx[sel])), float(np.mean(ry[sel]))

    on_dirt = False
    if dirt is not None:
        # what's under the GPS line ahead? (the line covers the path, so look at its edges)
        r_mid = (look_min + look_max) / 2 * side
        dyx = np.nonzero(dirt)
        dx2, dy2 = dyx[1] - px, dyx[0] - py
        d2 = np.hypot(dx2, dy2)
        near = (d2 >= look_min * side) & (d2 <= look_max * side)
        if near.any():
            ang2 = np.degrees(np.arctan2(dx2[near], -dy2[near]))
            dirt_n = int((np.abs(ang2 - a) < 14).sum())
        else:
            dirt_n = 0
        road_n = 0
        if road is not None:
            ry2, rx2 = np.nonzero(road)
            rd = np.hypot(rx2 - px, ry2 - py)
            rn = (rd >= look_min * side) & (rd <= look_max * side)
            if rn.any():
                road_n = int((np.abs(np.degrees(np.arctan2(rx2[rn] - px, -(ry2[rn] - py))) - a) < 14).sum())
        on_dirt = dirt_n >= 3 and dirt_n > road_n
    if road is not None:
        # on dirt: accept a grey road up to 60 deg away from the GPS direction (prefer paved roads)
        snapped = snap_to_road(road | (mask if not on_dirt else np.zeros_like(mask)), px, py,
                               look_min * side, look_max * side, a, lane, max_off=60 if on_dirt else 30)
        if snapped is not None:
            # GPS decides the direction; the road only fine-tunes it (stops it veering into lots/side roads)
            a = snapped if on_dirt else a + max(-20.0, min(20.0, snapped - a))
            on_dirt = False
            r = (look_min + look_max) / 2 * side
            tx, ty = px + r * math.sin(math.radians(a)), py - r * math.cos(math.radians(a))
    if info is not None:
        info["surface"] = "dirt" if on_dirt else "road"
    return a, (tx, ty), int(xs.size)


def snap_to_road(road, px, py, r_min, r_max, gps_angle, lane, max_off=30):
    """
    The GPS line can be imprecise, so use it only to choose WHICH road to take,
    then aim at the middle (or right lane) of that road in the look-ahead ring.
    Returns the corrected angle, or None to keep the raw GPS angle.
    """
    ys, xs = np.nonzero(road)
    if xs.size == 0:
        return None
    dx, dy = xs - px, ys - py
    dist = np.hypot(dx, dy)
    ring = (dist >= (r_min + r_max) / 2) & (dist <= r_max)   # outer half: truer road direction
    if ring.sum() < 3:
        return None
    ang = np.degrees(np.arctan2(dx[ring], -dy[ring]))
    bw = 4
    edges = np.arange(-180, 180 + bw, bw)
    hist, _ = np.histogram(ang, bins=edges)
    occ = hist > 0
    occ = occ | np.roll(occ, 1) | np.roll(occ, -1)   # close 1-bin gaps
    # contiguous runs of occupied bins = separate roads crossing the ring
    runs, start = [], None
    for i, o in enumerate(list(occ) + [False]):
        if o and start is None:
            start = i
        elif not o and start is not None:
            runs.append((edges[start], edges[i]))
            start = None
    best, best_d = None, 1e9
    for lo, hi in runs:
        if max_off > 30:                  # swapping off a dirt path: judge by the road's centre line
            d = abs((lo + hi) / 2 - gps_angle)
        else:
            d = 0 if lo <= gps_angle <= hi else min(abs(gps_angle - lo), abs(gps_angle - hi))
        if d < best_d:
            best, best_d = (lo, hi), d
    if best is None or best_d > max_off:
        return None                       # no road near the GPS direction
    lo, hi = best
    width = hi - lo
    if width > 80:
        return None                       # open area (lot, junction, wide yard): trust GPS
    center = (lo + hi) / 2
    # aim `lane` x half-road-width to the side of the centre line
    offset = math.degrees(math.atan(lane * math.tan(math.radians(width / 2))))
    return float(center + offset)


def road_ends_ahead(road, player_frac, look):
    """True when the road straight ahead stops within the look-ahead (dead end, cut-off, T-junction)."""
    h, w = road.shape
    px, py = player_frac[0] * w, player_frac[1] * h
    ys, xs = np.nonzero(road)
    if xs.size == 0:
        return False
    d = np.hypot(xs - px, ys - py)
    a = np.abs(np.degrees(np.arctan2(xs - px, -(ys - py))))
    ahead = a < 12
    near = (ahead & (d > look * h * 0.3) & (d < look * h * 0.6)).sum()
    far = (ahead & (d > look * h * 0.9) & (d < min(look * 1.3, 0.45) * h)).sum()
    return near >= 3 and far == 0


def tree_nudge(trees, player_frac, angle, look):
    """
    Degrees to add to the steering angle to keep trees out of the truck's path.
    Looks along the planned direction; a tree within the truck's half-width
    (plus clearance) pushes the aim away from it, up to 8 degrees.
    """
    ys, xs = np.nonzero(trees)
    if xs.size == 0:
        return 0.0
    h, w = trees.shape
    side = min(h, w)
    px, py = player_frac[0] * w, player_frac[1] * h
    a = math.radians(angle)
    fx, fy = math.sin(a), -math.cos(a)                 # forward unit vector (screen coords)
    dx, dy = xs - px, ys - py
    fwd = dx * fx + dy * fy                            # distance ahead
    lat = dx * (-fy) + dy * fx                         # + = right of path
    corridor = 0.045 * side
    near = (fwd > 0.02 * side) & (fwd < look * side) & (np.abs(lat) < corridor)
    if not near.any():
        return 0.0
    push = np.sum(-np.sign(lat[near]) * (corridor - np.abs(lat[near])) / (fwd[near] / side + 0.05))
    return float(max(-8.0, min(8.0, push * 0.05)))


# ---------------------------------------------------------------- sensors
class Sensors(threading.Thread):
    """
    Reads the speedometer, gear, road signs and lights.
    Low-CPU design: only while driving does it look for signs/lights (5x a second, on a small
    half-size capture of the roadside); the speedometer is only read again when its digits
    change; when idle it checks once a second; when Roblox isn't open it sleeps.
    """

    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.speed, self.speed_t = None, 0
        self.signs, self.signs_t = {"stop": 0.0, "warning": 0.0}, 0
        self.lights = {"red": 0.0, "green": 0.0, "yellow": 0.0, "rail_pair": False}
        self.gear, self.gear_t = None, 0
        self.over_limit = False
        self.posted_limit, self.posted_t = None, 0
        self.rail_seen_t = 0
        self.road, self.road_t = {"lane": 0.0, "conf": 0, "hazard_l": 0.0, "hazard_r": 0.0,
                                  "stop_line": 0.0, "cones": 0.0}, 0
        self.gear_top = self.gear_lowest = False
        self.stop_seen_t = 0
        self._sign_t = self._roadside_t = 0
        self._limit_votes = []
        self.red_seen_t = 0          # last time a lit red lamp was seen ahead
        self._speed_sig = None
        self._gear_t = self._text_t = 0

    def run(self):
        with grabber() as sct:
            while True:
                t0 = time.time()
                try:
                    period = self.step(sct)
                except Exception:
                    period = 1.0
                time.sleep(max(0.05, period - (time.time() - t0)))

    def active(self):
        d = getattr(self.app, "driver", None)
        return bool(d and (d.running or d.maneuver or
                           (self.app.cfg["trip_mode"] and d.trip_state in ("HANDOVER", "DRIVING", "UNLOADING"))))

    def step(self, sct):
        if not hud.roblox_found():
            return 2.0                                   # Roblox not open: nothing to read
        if self.app.cfg.get("mode") == "Fishing" and not self.active():
            return 1.0                                   # fishing app: driving sensors stay off
        a = self.app.cfg["anchors"]
        win = hud.window_bounds()
        now = time.time()
        active = self.active()
        d = self.app.driver

        # Speedometer: tiny capture; text recognition only when the digits actually change
        sp = hud.grab(sct, hud.resolve(a["speed"], win))
        sig = sp[::3, ::3, 0].tobytes()
        if sig != self._speed_sig or now - self.speed_t > 5:
            self._speed_sig = sig
            v = hud.read_speed_fast(sp)          # shape matching (~1 ms); text recognition only if unsure
            if v is not None:
                self.speed = v
        self.speed_t = now
        self.over_limit = hud.speeding_img(sp)
        if not active:
            return 1.0                                   # idle: once a second

        # Gear strip (scrolls; current gear in the middle): 5x a second, any number of gears
        if now - self._gear_t > 0.2:
            self._gear_t = now
            gs = hud.read_gear_strip(hud.grab_pts(sct, hud.resolve(a["gear"], win), 1.0))
            self.gear_top, self.gear_lowest = bool(gs["top"]), bool(gs["lowest"])
            if gs["gear"] is not None:
                self.gear, self.gear_t = gs["gear"], now

        # Road ahead in the game view (lane lines, guardrails/concrete): whole window at half size
        if self.app.cfg.get("watch_road", True):
            view = hud.grab_pts(sct, hud.frame_region(win, hud.ROAD_BAND), 0.5)   # just the road ahead
            self.road, self.road_t = hud.road_view(view, (hud.ROAD_BAND[1], hud.ROAD_BAND[3])), now

        if now - self._roadside_t < 0.2:                   # road view 10x a second, signs/lights 5x
            return 0.1
        self._roadside_t = now
        # Roadside only: signs + lights
        zone = hud.grab_pts(sct, hud.frame_region(win, hud.SIGN_FRAME), 1.0)   # 1 px per point
        self.signs, self.signs_t = hud.detect_signs(zone, hud.SIGN_FRAME), now
        if self.signs.get("stop", 0) > 0.008:
            self.stop_seen_t = now
        # Speed limit signs: find white signs, read the number from a sharp full-resolution crop (1x a second)
        if self.app.cfg["follow_posted_limits"] and now - self._sign_t > 1.0:
            self._sign_t = now
            reg = hud.frame_region(win, hud.SIGN_FRAME)
            sx, sy = reg[2] / max(1, zone.shape[1]), reg[3] / max(1, zone.shape[0])
            for x0, y0, x1, y1 in hud.find_limit_signs(zone, hud.SIGN_FRAME)[:2]:
                pad = 2
                crop_reg = [int(reg[0] + (x0 - pad) * sx), int(reg[1] + (y0 - pad) * sy),
                            int((x1 - x0 + 2 * pad) * sx), int((y1 - y0 + 2 * pad) * sy)]
                n = hud.read_limit_sign(hud.grab(sct, crop_reg))
                if n:
                    self._limit_votes = [v for v in self._limit_votes if now - v[1] < 8] + [(n, now)]
                    same = sum(1 for v in self._limit_votes if v[0] == n)
                    if same >= 2 or self.posted_limit is None or now - self.posted_t > 60:
                        self.posted_limit, self.posted_t = n, now
                    break
        self.lights = hud.detect_lights(zone, hud.SIGN_FRAME)
        if self.lights["red"] > 0:
            self.red_seen_t = now
        if self.lights["rail_pair"]:
            self.rail_seen_t = now
        if self.app.cfg["follow_posted_limits"] and now - self._text_t > 2.5:   # sign text every 2.5 s
            self._text_t = now
            txt = hud.read_road_text(zone, hud.SIGN_FRAME)
            if txt["speed_limit"]:
                self.posted_limit, self.posted_t = txt["speed_limit"], now
            if txt["railroad"]:
                self.rail_seen_t = now
        return 0.1

    def fresh_gear(self):
        return self.gear if time.time() - self.gear_t < 2 else None

    def fresh_speed(self):
        return self.speed if time.time() - self.speed_t < 2.5 else None


# ---------------------------------------------------------------- driver
class Driver(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True)
        self.app = app
        self.keys = Keys()
        self.running = False
        self.status = "Idle"
        self.preview = None
        self.angle = None
        self._hot_prev = {}
        self.lock = threading.Lock()
        # trip mode
        self.trip_state = "IDLE"
        self.trip = None
        self.level = self.fuel = None
        self.offer, self.offer_t = None, 0
        self.full_since = self.empty_since = self.hands_off = None
        self.unload_since = self.wait_since = 0
        self.brake_until = 0
        self.last_scan = self.last_live = 0
        self.fuel_warned = self.stuck_sent = False
        self.far_angle = None
        self.stop_phase, self.stop_t, self.stop_cooldown = None, 0, 0
        self.warn_until = 0
        self.light_phase, self.light_t = None, 0
        self.learned_limit, self.learned_t = None, 0
        self.maneuver = None
        self.unstick_tries, self.stuck_since = 0, None
        self.last_u = 0.0
        self.sensors = Sensors(app)
        self.sensors.start()
        self.learner = learn.Learner(os.path.join(DATA_DIR, "learned.json"))
        self.memory = route_memory.RouteMemory(os.path.join(DATA_DIR, "route_memory.json"))
        self.shift_t = 0
        self.spd_hist = []                 # (time, mph) for acceleration
        self.look_t = 0
        self.police_hits = []
        self.pullover = None               # time the pull-over started
        self.cur_target = None
        self.block_sent = 0
        self._user_keys = {}

    def region(self, name):
        return hud.resolve(self.app.cfg["anchors"][name], hud.window_bounds())

    def locate_minimap(self, sct, why=""):
        """Find the minimap on screen and remember where it is. Returns True if found."""
        self._last_locate = time.time()
        win = hud.window_bounds()
        mm = hud.find_minimap(sct, win)
        if not mm:
            return False
        old = self.region("minimap")
        if max(abs(a - b) for a, b in zip(mm, old)) > 2:
            self.app.cfg["anchors"]["minimap"] = hud.to_spec("left", mm[0], mm[1], mm[2], mm[3], win)
            self.app.save_config()
            self.status = f"Minimap found{(' (' + why + ')') if why else ''}"
        return True

    def map_health(self, sct, img):
        """Why the map can't be read right now (None = fine). Also re-finds the minimap when it's lost."""
        now = time.time()
        if not hud.roblox_found():
            return "roblox-elsewhere" if hud.roblox_elsewhere() else "no-roblox"
        if hud.looks_blank(img):
            return "no-permission"
        lost = getattr(self, "route_px", 0) == 0 and getattr(self, "road_px", 0) < 15
        if lost:
            self._lost_since = getattr(self, "_lost_since", None) or now
            if now - self._lost_since > 4 and now - getattr(self, "_last_locate", 0) > 10:
                if not self.locate_minimap(sct, "map moved"):
                    return "no-minimap"
        else:
            self._lost_since = None
        return None

    # -- control
    def start_driving(self):
        cfg = self.app.cfg
        self.running = True
        self._want_locate = True                      # find the minimap again when driving starts
        self.stop_phase = self.light_phase = self.maneuver = None
        self.unstick_tries, self.stuck_since = 0, None
        self.prev_err = 0.0
        self.angle = None
        self.lost_since = None
        self.steer_pwm, self.gas_pwm = PWM(), PWM()
        self.steer_pulse = Pulse(0.07, 0.05, 0.25)        # short taps for small corrections
        self.gas_pulse = Pulse(0.10, 0.08, 0.35)
        self.brake_pulse = Pulse(0.12, 0.10, 0.45)
        self.ang_f, self.u, self.target_s, self.braking = None, 0.0, None, False
        self.pullover, self.police_hits, self.look_t = None, [], time.time()
        if not cfg["trip_mode"] and self.memory.run is None:          # free driving: remember this route too
            self.memory.begin(route_memory.RouteMemory.key_for(None, cfg["last_profile"]))
        self.status = "Driving"
        beep("Tink")

    def tap(self, code):
        """Short key press (gear shifts)."""
        self.keys.set(code, True)
        time.sleep(0.06)
        self.keys.set(code, False)

    def stop(self, reason="Stopped", sound="auto"):
        was = self.running
        self.running = False
        self.maneuver = None
        self.keys.release_all()
        self.status = reason
        if not self.app.cfg["trip_mode"] and self.memory.run is not None:
            self.memory.finish(ok="arrived" in reason or "ended" in reason)   # only complete routes teach
        if was and sound:
            beep(("Basso" if reason != "Paused" else "Pop") if sound == "auto" else sound)

    # -- hotkeys
    def pressed(self, name, code=None):
        down = key_is_down(HOTKEYS[name] if code is None else code)
        fired = down and not self._hot_prev.get(name, False)
        self._hot_prev[name] = down
        return fired

    def fishing_hotkeys(self, cfg):
        """Fishing mode: the keys set in Settings > Keybinds (default F10 start/pause, F12 stop, F9 hide,
        F8 stop recording a boat path). Keys the native app (vB) has registered with macOS come from there instead
        (every press, even a quick tap) - they're skipped here so one press never counts twice."""
        native = getattr(self.app, "native_hotkeys", None) or ()
        for action in ("stop", "start", "hide", "record"):
            if action in native:
                self._hot_prev.pop("act_" + action, None)
                continue
            if self.pressed("act_" + action, key_code(cfg, action)):
                self.hotkey_action(action)

    def hotkey_action(self, action):
        """What an app hotkey does (Settings > Keybinds), from polling or from the native app."""
        cfg = self.app.cfg
        fisher = getattr(self.app, "fisher", None)
        if action == "stop" and fisher:
            self.app._boat_test_stop = True               # also stops a boat-storage test walk
            fisher.stop_fishing(f"Emergency stop ({key_name(cfg, 'stop')})")
            rec = getattr(self.app, "recorder", None)
            if rec and rec.active:
                rec.cancel()
        elif action == "start" and fisher:
            fisher.toggle()
        elif action == "hide":
            self.app._toggle_hide_req = True          # hide / show the window (fishing keeps going)
        elif action == "record":
            rec = getattr(self.app, "recorder", None)
            if rec and rec.active:
                rec.finish()

    def handle_hotkeys(self, sct):
        cfg = self.app.cfg
        x, y = mouse_pos()
        if cfg.get("mode") == "Fishing":
            fisher = getattr(self.app, "fisher", None)
            if fisher and fisher.running and x <= 2 and y <= 2:
                fisher.stop_fishing("Fail-safe: mouse in corner")
            self.fishing_hotkeys(cfg)
            return
        if self.running and x <= 2 and y <= 2:
            self.stop("Fail-safe: mouse in corner")
        fisher = getattr(self.app, "fisher", None)
        if fisher and fisher.running and x <= 2 and y <= 2:
            fisher.stop_fishing("Fail-safe: mouse in corner")
        if self.pressed("F12"):
            self.stop("Emergency stop (F12)")
            if getattr(self.app, "fisher", None):
                self.app.fisher.stop_fishing("Emergency stop (F12)")
        if self.pressed("F10"):
            fisher = getattr(self.app, "fisher", None)
            if cfg.get("mode") == "Fishing" and fisher:
                fisher.toggle()
            elif self.running:
                self.stop("Paused")
            else:
                self.start_driving()
        if self.pressed("F8"):
            self.app.corner1 = (x, y)
            self.status = f"Top-left set at {x},{y}. Now hover bottom-right and press F9"
        if cfg.get("mode") == "Fishing" and self.pressed("F9"):
            self.app._toggle_hide_req = True          # hide / show the window (fishing keeps going)
        elif cfg.get("mode") != "Fishing" and self.pressed("F9"):
            c1 = getattr(self.app, "corner1", None)
            if c1 and x > c1[0] + 10 and y > c1[1] + 10:
                cfg["anchors"]["minimap"] = hud.to_spec("left", c1[0], c1[1], x - c1[0], y - c1[1],
                                                        hud.window_bounds())
                self.app.save_config()
                self.status = "Minimap area saved"
            else:
                self.status = "Press F8 on the top-left corner first"
        if self.pressed("F7"):
            shot = np.array(sct.grab({"left": x - 1, "top": y - 1, "width": 3, "height": 3}))
            rgb = [int(v) for v in shot[:, :, :3][:, :, ::-1].reshape(-1, 3).mean(axis=0)]
            name = cfg["follow"] if cfg["follow"] in cfg["colors"] else "Purple (my waypoint)"
            cfg["colors"][name] = rgb
            self.app.save_config()
            self.status = f"{name} colour set to RGB{tuple(rgb)}"
        if self.pressed("F5"):
            shot = np.array(sct.grab({"left": x - 1, "top": y - 1, "width": 3, "height": 3}))
            cfg["road_color"] = [int(v) for v in shot[:, :, :3][:, :, ::-1].reshape(-1, 3).mean(axis=0)]
            self.app.save_config()
            self.status = f"Road colour set to RGB{tuple(cfg['road_color'])}"
        for key, name, anchor, (w, h) in (("F1", "fuel", "center", (90, 33)), ("F2", "money", "left", (85, 65)),
                                          ("F3", "trailer", "center", (70, 34))):
            if self.pressed(key):
                cfg["anchors"][name] = hud.to_spec(anchor, x - w // 2, y - h // 2, w, h, hud.window_bounds())
                self.app.save_config()
                self.status = f"{name.capitalize()} display located at {x},{y}"
        if self.pressed("F4"):
            offer = hud.scan_for_offer(sct, self.region("money"), hud.window_bounds()) if hud.HAVE_OCR else None
            if offer:
                self.offer, self.offer_t = offer, time.time()
                self.status = f"Contract: ${offer['price']:,.0f} for {offer['distance']} {offer['unit']}"
            else:
                self.status = "No contract offer found on screen" if hud.HAVE_OCR else "Text reading unavailable"
        if self.pressed("F6"):
            mm = self.region("minimap")
            if mm[0] <= x <= mm[0] + mm[2] and mm[1] <= y <= mm[1] + mm[3]:
                cfg["player_frac"] = [(x - mm[0]) / mm[2], (y - mm[1]) / mm[3]]
                self.app.save_config()
                self.status = "Player arrow position saved"
            else:
                self.status = "Hover over your arrow inside the minimap, then F6"

    # -- main loop
    def run(self):
        with grabber() as sct:
            while True:
                t0 = time.time()
                try:
                    self.handle_hotkeys(sct)
                    if self.app.cfg.get("mode") == "Fishing" and not self.running:
                        time.sleep(0.03)               # fishing mode: only hotkeys here (fishing has its own loop);
                                                       # often enough that a quick tap isn't missed
                        continue
                    self.tick(sct)
                except Exception as e:  # keep the thread alive, never leave keys held
                    self.stop(f"Error: {e}")
                # 20x a second while driving; 5x a second otherwise (hotkeys still feel instant)
                busy = self.running or self.maneuver or self.trip_state == "HANDOVER"
                time.sleep(max(0.0, (1.0 / TICK_HZ if busy else 0.2) - (time.time() - t0)))

    def tick(self, sct):
        cfg = self.app.cfg
        if not self.running and not hud.roblox_found():
            self.status = self.status if self.status != "Idle" else "Waiting for Roblox…"
            self.map_problem = "roblox-elsewhere" if hud.roblox_elsewhere() else "no-roblox"
            return
        if getattr(self, "_want_locate", True) and hud.roblox_found():
            self._want_locate = False
            self.locate_minimap(sct, "auto")
        mm = self.region("minimap")
        img = hud.grab(sct, mm, step=max(1, round(hud.screen_scale(sct) * mm[2] / 150)))   # ~150 px wide
        mask = route_mask(img, cfg)
        p = self.app.profile()
        road = road_mask(img, cfg) if cfg["stick_to_road"] else None
        dirt = hud.dirt_mask(img) if cfg["prefer_roads"] else None
        info = {}
        angle, target, npx = find_target(mask, cfg["player_frac"], p["look_min"] / 100,
                                         p["look_max"] / 100, self.angle,
                                         road=road, lane=p.get("lane", 0.3), dirt=dirt, info=info)
        self.surface = info.get("surface", "road")
        self.route_px = npx
        self.road_px = int(road.sum()) if road is not None else int(hud.road_mask(img, cfg).sum())
        self.map_problem = self.map_health(sct, img)
        if angle is not None and cfg["avoid_trees"] and abs(angle) < BEHIND_ANGLE:
            angle += tree_nudge(hud.tree_mask(img), cfg["player_frac"], angle, p["look_max"] / 100)
        far_min = min(p["look_max"] / 100, 0.40)
        self.far_angle = find_target(mask, cfg["player_frac"], far_min, min(far_min * 1.8, 0.49),
                                     self.angle, road=road, lane=0.0)[0]
        now = time.time()
        if self.app.preview_visible and now - getattr(self, "_prev_t", 0) > 0.25:   # 4 fps, only if you can see it
            self._prev_t = now
            self.make_preview(img, mask, target, cfg["player_frac"], road)
        self.road_ends = road is not None and road_ends_ahead(road, cfg["player_frac"], p["look_max"] / 100)
        spd = self.sensors.fresh_speed()
        if spd is not None:
            self.spd_hist = [h for h in self.spd_hist if now - h[0] < 1.5] + [(now, spd)]
        if self.running:
            self.drive(angle, p, now)
            if cfg["police_check"] and not self.maneuver and self.running:
                self.maybe_look_back(sct, angle, now)
        elif cfg["learn"] and not self.maneuver and hud.roblox_found():
            self.watch_manual(angle, spd, now)
        self.learner.save()
        if self.memory.run is not None:
            sn = self.sensors
            fresh = now - sn.signs_t < 1.0
            if fresh and sn.signs.get("stop", 0) > 0.02:
                self.memory.event("stop")
            if fresh and sn.signs.get("warning", 0) > 0.02:
                self.memory.event("warn")
            if fresh and sn.lights.get("red", 0) > 0.006:
                self.memory.event("red")
            if now - sn.rail_seen_t < 3:
                self.memory.event("rail")
            if now - sn.road_t < 0.6 and sn.road.get("cones", 0) > 0.004:
                self.memory.event("cones")
            if angle is None:
                self.memory.event("lost")
            elif abs(angle) > 28 and spd and spd > 8:
                self.memory.event("struggle")
            a = self.accel()
            if a is not None and a < -9:
                self.memory.event("brake")
            curve = None if angle is None else max(angle, self.far_angle or 0.0, key=abs)
            self.memory.record(spd, curve, route_memory.signature(road, mask), now)
        self.trip_step(sct, angle, now)

    def watch_manual(self, angle, spd, now):
        """You're driving: learn corner speeds, steering, braking and your shift points."""
        down = {k: key_is_down(k) for k in (K_A, K_D, K_W, K_S, K_SHIFT_UP, K_SHIFT_DOWN)}
        name = self.app.cfg["last_profile"]
        if angle is not None:
            curve = max(angle, self.far_angle or 0.0, key=abs)
            steer = 1 if down[K_D] else (-1 if down[K_A] else 0)
            self.learner.observe_manual(name, curve, spd, steer, down[K_S], down[K_W], now)
        g = self.sensors.fresh_gear()
        if down[K_SHIFT_UP] and not self._user_keys.get(K_SHIFT_UP) and g and g.isdigit() and spd:
            self.learner.learn_shift(self.vehicle_key(), int(g), spd)
        self._user_keys = down

    def vehicle_key(self):
        """Shift points are remembered per car; cars are told apart by their gear count (when known)."""
        return f"{self.app.cfg['last_profile']}:{getattr(self, 'top_gear', None) or '?'}"

    def accel(self):
        """mph per second over the last second (None if not enough readings)."""
        h = self.spd_hist
        if len(h) < 3 or h[-1][0] - h[0][0] < 0.6:
            return None
        return (h[-1][1] - h[0][1]) / (h[-1][0] - h[0][0])

    def shift(self, target, speed, gas_on, now):
        """Manual gearbox: shift up / down by speed, learned shift points and engine pull."""
        sn = self.sensors
        g = sn.fresh_gear()
        if self.app.cfg.get("gearbox") != "Manual" or speed is None or g is None or now - self.shift_t < 0.9:
            return
        if sn.gear_top and g.isdigit():
            self.top_gear = int(g)
        if g in ("R", "N"):
            if target > 0:
                self.shift_t = now
                self.tap(K_SHIFT_UP)              # out of reverse / neutral, towards 1st
            return
        g = int(g)
        vk = self.vehicle_key()
        up = self.learner.shift_speed(vk, g)
        prev_up = self.learner.shift_speed(vk, g - 1) if g > 1 else 0
        a = self.accel()
        # "pulling" = W held continuously for over a second because we're well below the target speed
        pulling = (gas_on and self._gas_since and now - self._gas_since > 1.2 and target - speed > 4)
        if not sn.gear_top and gas_on and (speed >= up or (pulling and speed > 8 and a is not None and a < 0.8)):
            if speed < up and speed >= prev_up + 3:
                self.learner.learn_shift(vk, g, speed, rate=0.5)   # engine ran out of pull: shift point found
            self.shift_t = now
            self.tap(K_SHIFT_UP)
            return
        # Shift DOWN only when not accelerating (coasting / braking / stopping): never while W is held, so
        # it doesn't drop into a gear whose top speed is below where we are
        if g > 1 and not gas_on and (a is None or a <= 0.5):
            if (target <= 0 and speed < 5) or speed < 3 or speed < prev_up * 0.55:
                self.shift_t = now
                self.tap(K_SHIFT_DOWN)

    def maybe_look_back(self, sct, angle, now):
        """Every few seconds on a straight bit: glance behind for police lights (red + blue flashing)."""
        cfg = self.app.cfg
        if (self.pullover or now - self.look_t < cfg["police_every"] or angle is None or abs(angle) > 10
                or abs(self.far_angle or 0) > 15 or self.stop_phase or self.light_phase):
            return
        self.look_t = now
        win = hud.window_bounds()
        if not win:
            return
        cx, cy = win[0] + win[2] / 2, win[1] + win[3] * 0.45
        self.keys.set(K_A, False)
        self.keys.set(K_D, False)
        dx = cfg["look_back_px"]
        frames = []
        try:
            drag_camera(cx, cy, dx)
            time.sleep(0.18)
            for _ in range(2):
                frames.append(hud.grab_pts(sct, hud.frame_region(win, (0.05, 0.06, 0.85, 0.75)), 0.25))
                time.sleep(0.12)
        finally:
            drag_camera(cx, cy, -dx)
        reds, blues = zip(*(hud.police_lights(f) for f in frames))
        hit = max(blues) > 0.0008 and (max(reds) > 0.0008 or abs(blues[0] - blues[1]) > 0.0005)
        self.last_look = {"t": now, "red": max(reds), "blue": max(blues), "hit": hit}
        if hit:
            self.police_hits = [t for t in self.police_hits if now - t < 15] + [now]
            if len(self.police_hits) >= 2:
                self.start_pullover(now)

    def start_pullover(self, now):
        self.pullover = now
        self.status = "Police lights behind - pulling over"
        beep("Sosumi")
        self.app.session.event("Traffic stop", "Police lights behind your truck. CH Trucking is pulling over to "
                               "the right and stopping. Take over in Roblox.", tags=["rotating_light"], priority=5)

    def drive(self, angle, p, now):
        trip = self.app.cfg["trip_mode"]
        if self.maneuver:
            self.run_maneuver(angle, now)
            return
        if angle is None:
            self.keys.set(K_W, False)
            self.keys.set(K_A, False)
            self.keys.set(K_D, False)
            self.lost_since = self.lost_since or now
            lost_for = now - self.lost_since
            self.status = f"Route line not visible ({lost_for:.1f}s)"
            moving = (self.sensors.fresh_speed() or 1) > 0
            self.keys.set(K_S, lost_for > 0.6 and moving)  # brake if it lasts (not at 0: S = reverse)
            if lost_for > p["lost_time"]:
                if trip:
                    self.stop("Route line ended - holding still", sound=None)
                    self.brake_until = now + 2
                    self.trip_state, self.wait_since, self.stuck_sent = "WAIT_UNLOAD", now, False
                else:
                    self.stop("Stopped: line lost (arrived, or off route)")
            return
        self.lost_since = None
        if abs(angle) > BEHIND_ANGLE:
            self.keys.set(K_W, False)
            if self.app.cfg["auto_turnaround"]:
                self.begin_maneuver("turnaround", 1 if angle > 0 else -1, now)
            elif trip:
                self.stop("Route is behind you - turn the truck along the route and let go", sound="Pop")
                self.trip_state, self.hands_off = "HANDOVER", None
            else:
                self.stop("Route is behind you - drive onto the route facing the right way, then F10")
            return
        self.angle = angle

        # Steering: filtered heading -> speed-aware PD + look-ahead -> rate-limited -> even key pulses
        dt = max(0.02, min(0.2, now - getattr(self, "_last_drive_t", now - 0.05)))
        self._last_drive_t = now
        # Game view: keep inside our lane (yellow line left, white edge right) and away from rails/concrete
        rv = self.sensors.road if now - self.sensors.road_t < 0.6 else None
        self.hazard_side = 0
        self.lane_seen = rv["lane"] if rv and rv["conf"] >= 3 else None
        if rv and rv["conf"] >= 3 and getattr(self, "surface", "road") == "road" and not self.pullover:
            if abs(angle) < 15:                                   # straight-ish: the lane lines decide the fine aim
                angle += max(-9.0, min(9.0, rv["lane"] * 80))
            elif abs(angle) < 35:                                 # in bends too, a bit gentler
                angle += max(-5.0, min(5.0, rv["lane"] * 45))
            hl, hr = rv["hazard_l"], rv["hazard_r"]
            if max(hl, hr) > 0.05 and abs(hl - hr) > 0.04:
                self.hazard_side = 1 if hr > hl else -1           # barrier on that side: ease away, slow down
                angle -= self.hazard_side * min(5.0, abs(hr - hl) * 40)
        # Truck technique for sharp turns: swing a little wide first, turn in late, then turn tight
        far = self.far_angle or 0.0
        self.turn_phase = None
        cfg0 = self.app.cfg
        if cfg0.get("wide_turns") and abs(far) > 35 and not self.pullover:
            if abs(angle) < 22:
                self.turn_phase = "setup"
                angle = angle * 0.5 - (4.0 if far > 0 else -4.0)
            else:
                self.turn_phase = "turn"
        if self.pullover:                                         # ease over to the right while stopping
            angle += 10.0
        self.ang_f = angle if self.ang_f is None else self.ang_f + (angle - self.ang_f) * min(1.0, dt / 0.08)
        err = self.ang_f / 45.0
        derr = (err - self.prev_err) / dt
        self.prev_err = err
        spd_now = self.sensors.fresh_speed() or 20
        gain = p["steer_gain"] / (1.0 + spd_now / 45.0)          # gentler at speed
        if self.app.cfg.get("learn"):
            gain *= self.learner.steer_scale(self.app.cfg["last_profile"])
        ff = 0.25 * (self.far_angle or 0.0) / 45.0                # ease into bends early
        if self.turn_phase == "setup":
            ff = 0.0                                              # truck: don't cut the corner
        elif self.turn_phase == "turn":
            gain *= 1.25
        u_cmd = max(-1.0, min(1.0, gain * err + p["steer_damp"] * 0.08 * derr + ff * gain))
        max_step = 4.0 * dt                                       # full lock in ~0.25 s: quick but not jerky
        self.u += max(-max_step, min(max_step, u_cmd - self.u))
        u = self.u
        dead = 0.035 if (self.keys.held.get(K_A) or self.keys.held.get(K_D)) else 0.07   # hysteresis
        mag = abs(u) if abs(u) > dead else 0.0
        side = K_D if u > 0 else K_A
        other = K_A if side == K_D else K_D
        if self.keys.held.get(other):                             # changing direction: let go first
            self.keys.set(other, False)
            self.steer_pulse.reset()
        if mag >= 0.55:                                           # real turn: hold the key
            on = True
            self.steer_pulse.on, self.steer_pulse.t = True, now
        else:                                                     # slight bend / correction: taps
            on = self.steer_pulse.step(mag * 1.6, now)
        self.keys.set(side, on and mag > 0)
        self.steer_held = mag >= 0.55

        cfg = self.app.cfg
        speed = self.sensors.fresh_speed()
        signs = self.sensors.signs if time.time() - self.sensors.signs_t < 1.0 else {}
        curve = max(abs(angle), abs(self.far_angle or 0))   # look further ahead for bends
        note = ""

        sn = self.sensors
        # Target speed. Speed limit mode: read signs (kept until a new sign is read), manual, or off (top speed)
        target = p["speed_limit"]
        mode = cfg.get("limit_mode", "Read signs")
        if mode == "Manual":
            target = float(cfg.get("manual_limit", 35))
        elif mode == "Read signs":
            if sn.posted_limit:                            # remembered until a new limit sign is read
                target = sn.posted_limit - 2
            red = bool(sn.over_limit and speed)
            if red and not getattr(self, "_was_red", False):
                # speedometer just turned red: we're over a limit we haven't read. Note it ONCE (not every
                # tick, which used to keep lowering it until the truck stopped)
                self.learned_limit, self.learned_t = max(15, speed - 5), now
            self._was_red = red
            if self.learned_limit and (sn.posted_t > self.learned_t or now - self.learned_t > 60):
                self.learned_limit = None                  # a new sign was read, or it's been a minute
            if self.learned_limit:
                target = min(target, self.learned_limit)
        if curve > 5:                                     # slight bends slow a little, sharp ones a lot
            k = (min((curve - 5) / 55, 1.0) ** 1.3) * (p["turn_slow"] / 100 + 0.5)
            target -= (p["speed_limit"] - p["curve_mph"]) * min(k, 1.0)
        if self.app.cfg.get("learn") and curve >= 5:
            target = min(target, self.learner.corner_speed(self.app.cfg["last_profile"], curve, target))
        if self.turn_phase:
            target = min(target, p["curve_mph"])
            note = "wide turn"
        mcap, mnote = self.memory.advice(speed, p["curve_mph"], target)
        if mcap is not None and mcap < target:
            target, note = max(8.0, mcap), mnote
        if getattr(self, "steer_held", False):
            target = min(target, p["curve_mph"] + 8)
        if getattr(self, "road_ends", False) and abs(self.far_angle or 0) < 25:
            target = min(target, max(12, p["curve_mph"] - 5))
            note = "road ends ahead - slowing"
        rv = self.sensors.road if now - self.sensors.road_t < 0.6 else {}
        if rv.get("cones", 0) > 0.004:
            target = min(target, 10)
            note = "cones / checkpoint ahead - slowing"
            if rv["cones"] > 0.03:
                target = 0
                note = "road blocked / checkpoint - stopped"
                if now - self.block_sent > 60 and (speed or 0) <= 1:
                    self.block_sent = now
                    self.app.session.event("Road blocked", "Cones or a checkpoint are blocking the road. "
                                           "CH Trucking stopped - take a look.", tags=["construction"], priority=4)
        if getattr(self, "hazard_side", 0):
            target = min(target, max(p["curve_mph"], target * 0.85))
            note = "barrier close - easing away"
        if cfg["slow_for_warnings"] and signs.get("warning", 0) > 0.015:
            self.warn_until = now + 5
        if now < self.warn_until:
            target = min(target, p["curve_mph"] + 5)
            note = "warning sign - slowing"
        if getattr(self, "surface", "road") == "dirt":
            target = min(target, p.get("dirt_mph", 20))
            note = "dirt path - slowing"

        # Stop signs: come to a full stop, wait, then go. Stop lines on the road start the stop early.
        if cfg["obey_stop_signs"]:
            trigger = 0.035 - min(speed or 20, 40) / 40 * 0.015   # react earlier when faster
            if cfg.get("learn"):
                trigger /= self.learner.brake_lead(cfg["last_profile"])
            stop_line = rv.get("stop_line", 0)
            if stop_line and now > self.stop_cooldown and self.stop_phase is None:
                if now - sn.stop_seen_t < 5 and stop_line >= 0.38:
                    self.stop_phase, self.stop_t = "braking", now   # stop sign + line close: stop now
                else:
                    target = min(target, 15)
                    note = "stop line ahead - ready to stop"
            elif now - sn.stop_seen_t < 3 and self.stop_phase is None and now > self.stop_cooldown:
                target = min(target, max(12, (speed or 20) * 0.7))    # stop sign spotted: start slowing
            if self.stop_phase is None and now > self.stop_cooldown and signs.get("stop", 0) > trigger:
                self.stop_phase, self.stop_t = "braking", now
            if self.stop_phase == "braking":
                target, note = 0, "stop sign - stopping"
                if (speed is not None and speed <= 1) or (speed is None and now - self.stop_t > 3):
                    self.stop_phase, self.stop_t = "waiting", now
            elif self.stop_phase == "waiting":
                target, note = 0, "stop sign - waiting"
                if now - self.stop_t > 2.5:
                    self.stop_phase, self.stop_cooldown = None, now + 12

        # Traffic lights and railroad crossings
        lights = sn.lights if time.time() - sn.signs_t < 1.0 else {}
        rail = cfg["obey_railroad"] and (lights.get("rail_pair") or now - sn.rail_seen_t < 20)
        obey_lights = cfg["traffic_lights"] == "Obey"
        if now - sn.rail_seen_t < 20:
            target = min(target, p["curve_mph"] + 5)        # slow approaching a crossing
        red_near = lights.get("red", 0) > 0.006
        if self.light_phase is None and red_near and (rail or obey_lights):
            self.light_phase, self.light_t = ("rail" if rail else "red"), now
        if self.light_phase:
            hold = 4.0 if self.light_phase == "rail" else 2.0     # flashing lamps blink on/off
            clear = (now - sn.red_seen_t > hold) or (self.light_phase == "red" and lights.get("green", 0) > 0.004)
            if clear:
                self.light_phase = None
            else:
                target = 0
                note = "railroad lights flashing - waiting" if self.light_phase == "rail" else "red light - waiting"

        if self.pullover:
            target, note = 0, "police behind - pulling over"
            if speed is not None and speed <= 0:
                self.keys.release_all()
                self.tap(K_HAZARDS)
                self.stop("Pulled over - police behind you. Take over in Roblox.", sound=None)
                return

        # Never let the brake key engage reverse: release it once stopped
        gear = sn.fresh_gear()
        if (gear in ("R", "N") and not self.maneuver and cfg.get("gearbox") != "Manual"
                and now - getattr(self, "_fix_gear_t", 0) > 0.8):
            self._fix_gear_t = now
            self.keys.set(K_S, False)
            self.tap(K_SHIFT_UP)

        self.cur_target = target
        steer_brake = abs(angle) > p["brake_angle"]
        # Target speed ramps smoothly (stops still happen in time)
        if self.target_s is None:
            self.target_s = float(speed or 0)
        up, down = 5.0 * dt, (16.0 if target <= 0 else 8.0) * dt
        self.target_s += max(-down, min(up, target - self.target_s))
        tgt = 0.0 if target <= 0 and self.target_s < 3 else self.target_s
        if speed is not None:
            err = tgt - speed
            if target <= 0 and speed <= 0:
                gas_on, brake = False, False         # stopped: never hold S at 0 (that's reverse)
            else:
                if target <= 0 and speed > 0:        # stopping: brake until stopped, no gas at all
                    self.braking = True
                elif self.braking and err > -1.5:    # hysteresis: no gas/brake flapping
                    self.braking = False
                elif not self.braking and err < -4:
                    self.braking = True
                if self.braking:
                    self.gas_pulse.reset()
                    bduty = 1.0 if target <= 0 and speed > 8 else min(1.0, 0.35 + (-err) * 0.06)
                    gas_on, brake = False, self.brake_pulse.step(bduty, now)
                else:
                    # throttle = learned cruise level + correction: holds speed steadily, eases in
                    rate = 0.04 if err > 0 else 0.10                  # learn "too much" faster than "too little"
                    self.gas_bias = max(0.1, min(0.85, getattr(self, "gas_bias", 0.3) + rate * err * dt))
                    gduty = max(0.0, min(1.0, self.gas_bias + err * 0.07))
                    if target - speed > 4:                            # well below target: hold W
                        gduty = 1.0
                    if speed >= target - 0.5:                         # at the limit: no gas, coast down
                        gduty = 0.0
                    gas_on, brake = self.gas_pulse.step(gduty, now), False
            spd_txt = f"{speed} / {target:.0f} mph"
        else:   # speedometer not readable: throttle-only fallback
            sharp = min(curve / 60.0, 1.0)
            gas = (p["max_throttle"] / 100) * (1 - (p["turn_slow"] / 100) * sharp)
            if target <= 0:
                gas_on, brake = False, True
            else:
                gas_on, brake = self.gas_pwm.step(gas), False
            spd_txt = f"gas {gas * 100:.0f}%"
        if steer_brake and (speed is None or speed > 8):
            brake, gas_on = self.brake_pulse.step(0.6, now), False   # firm, even braking for sharp turns
        self.keys.set(K_S, brake)
        self.keys.set(K_W, gas_on and not brake)
        w_on = gas_on and not brake
        self._gas_since = (getattr(self, "_gas_since", None) or now) if w_on else None
        self.shift(target, speed, w_on, now)
        if cfg.get("learn"):
            self.learner.observe_auto(cfg["last_profile"], curve if angle >= 0 else -curve, speed, abs(u), angle,
                                      getattr(self, "lane_seen", None), now)
        self.last_u = u

        # Stuck: pressing gas but not moving (hit a tree/wall) -> back up and retry
        if cfg["auto_unstick"] and speed is not None and target > 0:
            if gas_on and speed <= 1:
                self.stuck_since = self.stuck_since or now
                if now - self.stuck_since > 4:
                    self.stuck_since = None
                    self.unstick_tries += 1
                    self.memory.event("stuck")
                    if self.unstick_tries > 3:
                        self.stop("Stuck - gave up after 3 tries", sound="Basso")
                        self.app.session.event("Stuck", "The truck is stuck and needs help.", tags=["warning"], priority=5)
                        return
                    self.begin_maneuver("unstick", 1 if self.last_u >= 0 else -1, now)
                    return
            elif speed > 5:
                self.stuck_since = None
                self.unstick_tries = 0
        self.status = f"Driving | {spd_txt} | heading {angle:+.0f}°" + (f" | {note}" if note else "")

    # -- reversing manoeuvres -------------------------------------------
    def begin_maneuver(self, kind, side, now):
        """kind: 'turnaround' (route is behind) or 'unstick'. side: +1 turn right, -1 left."""
        self.maneuver = {"kind": kind, "side": side, "phase": "to_reverse", "t": now,
                         "tries": 0, "shift_t": 0, "presses": 0}
        self.keys.release_all()

    def _shift_until(self, m, want_reverse, now):
        """Press F (down) or R (up) until the gear display shows what we want."""
        gear = self.sensors.fresh_gear()
        speed = self.sensors.fresh_speed()
        self.keys.set(K_W, False)
        if speed and speed > 1:                      # stop before changing direction
            self.keys.set(K_S, not want_reverse)
            return False
        self.keys.set(K_S, False)
        done = (gear == "R") if want_reverse else (gear is not None and gear.isdigit())
        if done or (gear is None and m["presses"] >= 2) or now - m["t"] > 5:
            return True
        if now - m["shift_t"] > 0.45:
            self.tap(K_SHIFT_DOWN if want_reverse else K_SHIFT_UP)
            m["shift_t"], m["presses"] = now, m["presses"] + 1
        return False

    def run_maneuver(self, angle, now):
        m = self.maneuver
        k = self.keys
        speed = self.sensors.fresh_speed()
        if m["phase"] == "to_reverse":
            self.status = "Shifting into reverse (F)…"
            if self._shift_until(m, True, now):
                m.update(phase="reverse", t=now)
        elif m["phase"] == "reverse":
            # reversing with the wheels turned the OTHER way swings the nose toward `side`
            k.set(K_A if m["side"] > 0 else K_D, True)
            k.set(K_D if m["side"] > 0 else K_A, False)
            moving = speed is None or speed > 0 or now - m["t"] < 1.5
            k.set(K_W, moving)
            k.set(K_S, not moving)                   # some vehicles reverse on S instead
            dur = 2.0 if m["kind"] == "unstick" else 3.0
            self.status = f"Reversing ({m['kind']})…"
            if now - m["t"] > dur:
                k.release_all()
                m.update(phase="to_forward", t=now, presses=0)
        elif m["phase"] == "to_forward":
            self.status = "Shifting back to drive (R)…"
            if self._shift_until(m, False, now):
                m.update(phase="forward", t=now)
        elif m["phase"] == "forward":
            if m["kind"] == "unstick" or (angle is not None and abs(angle) < 40):
                self.maneuver = None                 # back to normal driving
                self.status = "Back on route"
                return
            k.set(K_D if m["side"] > 0 else K_A, True)    # full lock toward the route
            k.set(K_A if m["side"] > 0 else K_D, False)
            k.set(K_W, self.gas_pwm.step(0.45))
            self.status = "Turning around…"
            if now - m["t"] > 4:
                m["tries"] += 1
                if m["tries"] >= 4:
                    self.stop("Couldn't turn around - please help", sound="Basso")
                    self.app.session.event("Stuck", "Couldn't turn the truck around.", tags=["warning"], priority=5)
                    return
                k.release_all()
                m.update(phase="to_reverse", t=now, presses=0)

    # -- trip mode -------------------------------------------------------
    def trip_step(self, sct, angle, now):
        cfg, sess = self.app.cfg, self.app.session
        if now - getattr(self, "_hud_t", 0) > 0.25:      # trailer + fuel: 4x a second is plenty
            self._hud_t = now
            self.level = hud.trailer_level(hud.grab(sct, self.region("trailer")))
            self.fuel = hud.fuel_level(hud.grab(sct, self.region("fuel")))
        level, fuel = self.level, self.fuel

        if fuel is not None:
            if fuel < cfg["fuel_warn"] and not self.fuel_warned:
                self.fuel_warned = True
                beep("Sosumi")
                sess.event("Fuel low", f"Fuel at {fuel * 100:.0f}%.", tags=["fuelpump"], priority=4)
            elif fuel > cfg["fuel_warn"] + 0.05:
                self.fuel_warned = False
            if self.running and fuel < cfg["fuel_stop"]:
                self.stop("Stopped: fuel almost empty - please refuel", sound="Basso")
                self.brake_until = now + 2
                sess.event("Stopped - fuel", f"Fuel at {fuel * 100:.0f}%. Truck stopped, please refuel.",
                           tags=["warning"], priority=5)

        if not self.running:   # hold the brake briefly after stopping, but never at 0 mph (S = reverse)
            spd = self.sensors.fresh_speed()
            self.keys.set(K_S, now < self.brake_until and (spd is None or spd > 0))

        if cfg["trip_mode"]:
            self.trip_logic(sct, angle, level, now)

        if now - self.last_live > 1.0:
            self.last_live = now
            label = TRIP_LABELS.get(self.trip_state) if cfg["trip_mode"] else ("Driving" if self.running else "Idle")
            sess.update_live(state=label, detail=self.status, load=level, fuel=fuel,
                             speed=self.sensors.fresh_speed(),
                             offer=self.offer, driving=self.running)

    def trip_logic(self, sct, angle, level, now):
        sess, cfg = self.app.session, self.app.cfg
        st = self.trip_state
        full = level is not None and level >= 0.9
        empty = level is not None and level <= 0.05
        draining = level is not None and level < 0.85

        if st == "IDLE":
            if cfg["auto_read_contract"] and hud.HAVE_OCR and now - self.last_scan > 6:
                self.last_scan = now
                offer = hud.scan_for_offer(sct, self.region("money"), hud.window_bounds())
                if offer and offer != self.offer:
                    self.offer, self.offer_t = offer, now
                    sess.event("Contract offer", f"${offer['price']:,.0f} for {offer['distance']} {offer['unit']}",
                               tags=["clipboard"], priority=2)
            if level is not None and 0.05 < level < 0.9:
                self.trip_state = "LOADING"
            elif full:
                self.loaded(sct, now)
            elif not self.running:
                self.status = "Trip mode: waiting for the trailer to load"
        elif st == "LOADING":
            if full:
                self.full_since = self.full_since or now
                if now - self.full_since > 1.0:
                    self.loaded(sct, now)
            else:
                self.full_since = None
                if empty:
                    self.trip_state = "IDLE"
            self.status = f"Loading… {level * 100:.0f}%" if level is not None else "Loading…"
        elif st == "HANDOVER":
            user_keys = any(key_is_down(k) for k in (K_W, K_A, K_S, K_D))
            behind = angle is not None and abs(angle) > BEHIND_ANGLE
            if behind and cfg["auto_turnaround"] and not user_keys:
                self.hands_off = self.hands_off or now
                if now - self.hands_off > 2.0:
                    self.start_driving()
                    self.begin_maneuver("turnaround", 1 if angle > 0 else -1, now)
                    self.trip_state = "DRIVING"
                else:
                    self.status = "Route is behind - turning around in a moment (press any key to cancel)"
            elif angle is not None and abs(angle) < 40 and not user_keys:
                self.hands_off = self.hands_off or now
                left = 1.5 - (now - self.hands_off)
                self.status = f"Taking over in {max(left, 0):.1f}s…"
                if left <= 0:
                    self.start_driving()
                    self.trip_state = "DRIVING"
            else:
                self.hands_off = None
                self.status = "Loaded ✓ Drive onto the road facing along the route, then let go - I'll take over"
            if draining:
                self.unloading(now)
        elif st == "DRIVING":
            if not self.running:
                self.trip_state = "PAUSED"
            elif draining:
                self.stop("Unloading - holding still", sound=None)
                self.brake_until = now + 2
                self.unloading(now)
        elif st == "PAUSED":
            if self.running:
                self.trip_state = "DRIVING"
            elif draining:
                self.unloading(now)
        elif st == "WAIT_UNLOAD":
            if self.running:
                self.trip_state = "DRIVING"
            elif draining:
                self.unloading(now)
            else:
                self.status = "Route ended. Park in the unload spot if needed - I'll log it when the trailer is empty"
                if now - self.wait_since > 60 and not self.stuck_sent:
                    self.stuck_sent = True
                    sess.event("Waiting at stop", "Route ended but unloading hasn't started. Park in the unload spot.",
                               tags=["warning"], priority=4)
        elif st == "UNLOADING":
            if self.running:
                self.stop("Unloading - holding still", sound=None)
            if empty:
                self.empty_since = self.empty_since or now
                if now - self.empty_since > 3.0:
                    self.delivered(sct, now)
                    return
            else:
                self.empty_since = None
            if level is not None and level >= 0.95 and now - self.unload_since > 5:
                self.trip_state = "WAIT_UNLOAD"   # false alarm
            self.status = f"Unloading… {level * 100:.0f}% left" if level is not None else "Unloading…"

    def loaded(self, sct, now):
        sess = self.app.session
        if not sess.active:
            sess.start()
        self.full_since, self.hands_off = None, None
        offer = self.offer if self.offer and now - self.offer_t < 900 else None
        self.trip = {"start": now, "offer": offer, "profile": self.app.cfg["last_profile"],
                     "money_before": hud.read_money(sct, self.region("money"))}
        self.trip_state = "HANDOVER"
        self.memory.begin(route_memory.RouteMemory.key_for(offer, self.app.cfg["last_profile"]))
        beep("Hero")
        extra = f" - ${offer['price']:,.0f}, {offer['distance']} {offer['unit']}" if offer else ""
        sess.event("Loaded", f"Trailer loaded{extra}. Pull onto the route and let go to start.", tags=["truck"])

    def unloading(self, now):
        self.trip_state, self.unload_since, self.empty_since = "UNLOADING", now, None
        self.app.session.event("Unloading", "Arrived - unloading the trailer.", tags=["package"], priority=2)

    def delivered(self, sct, now):
        t = self.trip or {"start": self.unload_since, "offer": None, "profile": self.app.cfg["last_profile"],
                          "money_before": None}
        after = hud.read_money(sct, self.region("money"))
        before = t.get("money_before")
        offer = t.get("offer") or {}
        earned = (after - before) if (after is not None and before is not None) else offer.get("price")
        rec = {
            "date": time.strftime("%Y-%m-%d %H:%M"),
            "start": t["start"], "end": now,
            "minutes": round((now - t["start"]) / 60, 1),
            "earned": earned,
            "offer_price": offer.get("price"),
            "distance": offer.get("distance"), "unit": offer.get("unit", ""),
            "profile": t.get("profile"),
        }
        self.app.session.add_trip(rec)
        self.memory.finish(ok=True)
        self.trip, self.offer = None, None
        self.trip_state = "IDLE"
        self.status = "Delivered ✓ " + (f"+${earned:,.0f}" if earned is not None else "")
        beep("Glass")

    def make_preview(self, img, mask, target, pf, road=None):
        view = (img * 0.8).astype(np.uint8)
        z = img.astype(np.int16)
        sidewalk = (np.abs(z - np.array([164, 164, 168])).max(2) < 16)   # light grey = sidewalk (not driven on)
        view[sidewalk] = [196, 196, 200]
        if self.app.cfg.get("prefer_roads"):
            view[hud.dirt_mask(img)] = [150, 95, 40]
        if road is not None:
            view[road] = [58, 58, 62]                                     # dark grey = road it drives on
        view[mask] = [255, 60, 220]
        im = Image.fromarray(view)
        h, w = mask.shape
        from PIL import ImageDraw
        d = ImageDraw.Draw(im)
        px, py = pf[0] * w, pf[1] * h
        d.ellipse([px - 3, py - 3, px + 3, py + 3], outline=(255, 255, 0))
        if target:
            d.line([px, py, target[0], target[1]], fill=(0, 255, 0), width=2)
        with self.lock:
            self.preview = im


# ---------------------------------------------------------------- GUI
class Tip:
    """Small hover tooltip."""

    def __init__(self, widget, text):
        self.w, self.text, self.top = widget, text, None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)

    def show(self, _e=None):
        if self.top:
            return
        x, y = self.w.winfo_rootx() + 12, self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.top = tk.Toplevel(self.w)
        self.top.wm_overrideredirect(True)
        self.top.wm_geometry(f"+{x}+{y}")
        tk.Label(self.top, text=self.text, background="#ffffe0", foreground="#222", relief="solid", borderwidth=1,
                 wraplength=300, justify="left", padx=6, pady=3).pack()

    def hide(self, _e=None):
        if self.top:
            self.top.destroy()
            self.top = None


FEATURE_TIPS = {
    "obey_stop_signs": "Stops fully at stop signs and stop lines, waits, then goes",
    "obey_railroad": "Waits while railroad crossing lights flash",
    "slow_for_warnings": "Slows down for yellow warning and curve signs",
    "follow_posted_limits": "Reads speed-limit signs and stays under them",
    "avoid_trees": "Steers slightly around trees next to the route",
    "auto_turnaround": "Turns around (with reverse) when the route is behind you",
    "auto_unstick": "Backs up and tries again if it hits something",
    "prefer_roads": "Takes grey roads over brown dirt paths",
    "watch_road": "Reads the lane lines in the game view to stay in your lane, and eases away from rails/concrete",
    "wide_turns": "Truck-style sharp turns: swings a little wide, turns in late, then turns tight",
    "police_check": "Every few seconds on straight road, glances back for police lights. If seen: pulls over, "
                    "stops and alerts your phone",
    "learn": "Learns corner speeds, steering, braking and shift points from you and from itself",
}

GUIDE = [
    ("h", "Fishing"),
    ("i", ("Start", "Stand on your boat or the shore with the fishing rod out, facing the sea. Press Start (or F10 in the game). F12 stops.")),
    ("i", ("Corner window", "While Roblox is in front the app shrinks to a small window with no title bar, pinned to the very top-right of the screen. Hide tucks it away completely - fishing and your session keep going. F9 (or the fish icon in the menu bar) brings it back.")),
    ("i", ("Casting", "It aims the mouse at open water and casts. No bite after a while (Fishing settings): it casts again.")),
    ("i", ("Reeling", "It reads the tension bar's colours. Normal ('Reel it in!', green-led): fast clicks, easing off past about 50-60% and letting go before ~70% - never past 74%. Orange ('It's about to run. Get ready!'): reels slowly and carefully. Red ('Ease off, it's running!'): no clicks at all, however low the tension gets, until the bar is green again and at 40% or lower - then it reels gently. It never lets the tension sink to 0 or reach the red line.")),
    ("i", ("Overboard watch", "While fishing it checks about once a second whether you're still on a boat - any boat: it compares the area around your character with the sea, and learns what standing on your boat looks like while you reel. Fell in: it stops fishing (and any walk to the boat storage), alerts your phone and saves debug-water.png in the app's folder. Back on a boat: it tells you, and can start fishing again by itself (Settings > Overboard watch).")),
    ("i", ("Nearby players", "While fishing (auto or manual) it reads the name tags floating above other players every few seconds - only in the 3D part of the screen, not the chat or player list - and checks them against the player list. A player has to be seen twice in a row before you're alerted (phone + Mac), and the same player won't alert you again for 5 minutes. Your own name and any friends you list are ignored. You can also have it pause fishing while someone is around (Settings > Nearby players).")),
    ("i", ("Telegram alerts", "Free phone alerts with no daily limit, through your own Telegram bot. In Telegram open @BotFather, send /newbot, copy the token into Settings > Phone notifications and press Connect; then open your bot, press Start and press Connect again. You can send alerts to Telegram, ntfy or both. The token stays on this Mac (config.json, readable only by you) and alerts go straight to Telegram, not through your website.")),
    ("i", ("On-screen statistics", "While fishing, your stats float on top of the game: catches, per hour, a tension bar in the game's colours, kept / dropped / got away, when the next keeper and the next shark are likely, rod uses and inventory space - and a red line when a player is nearby. Clear background with outlined text so it reads on any scenery; clicks go straight through to the game. Only shown while Roblox is in front. Settings > On-screen statistics: where, text size, an optional faint backdrop.")),
    ("i", ("Fishing rod in hand", "The app won't cast until your fishing rod is in your hands. If it gets put away, the app presses the rod's OWN hotbar number once to take it out again (never any other slot, never twice - Settings > Fishing rod); if that doesn't work it alerts you (phone + Mac), waits and carries on once it's back. Nothing else in the hotbar is ever clicked or equipped. It learns what 'in hand' looks like from your hotbar every time you catch a fish; Settings > Fishing rod has buttons to teach it straight away. Rod durability is read from the rod's own slot, a number that doesn't make sense is re-read before it counts (no false 'Rod broken'), and uses per catch is worked out over the whole stretch since the last repair.")),
    ("i", ("Items: keep one of each", "When it sorts the inventory it also keeps ONE Box of Batteries, PVC Pipe, Tape and Fertilizer (change the list in Settings) and drops extra copies. Items only show a picture, so it groups tiles with the same picture, learns each picture's name once by pointing at it, and drops extras one at a time - checking one copy is always left. The hotbar shows the same items as the inventory, so it isn't counted twice.")),
    ("i", ("Smarter dropping and storage", "A fish on your keep list is never dropped by a guess: a remembered name can keep a fish, but to drop one the app reads that fish's own name (or uses the catch notification when no other fish has the same weight label), and checks the name pop-up belongs to that fish. Keep-list words also match rarity words like 'Rare' or 'Legendary'. Boat storage 'Smart' mode learns how much space a catch takes and goes when you're about 2 catches from full, past your warning level, or with several keepers waiting - never a walk with nothing to store.")),
    ("i", ("Memory check", "Every time the app starts it checks its learned memory: bad values are fixed, a damaged record is kept aside and the last good backup (taken every 30 minutes) is used, and a damaged database file is moved aside instead of crashing the app. You see a short note when it fixed something. Memory downloaded from your website is checked the same way.")),
    ("i", ("Manual mode", "Press 'Manual mode' (or 'Manual' in the corner window): a session runs - your code, the phone dashboard, alerts, stats - but YOU do everything; the app presses nothing. It watches how you cast (how long you hold, where you aim, how fast you get a bite) and how you reel (where you ease off, let go and press again), and learns from it: your catches move the reeling towards your style, your escapes make it more careful. Press it again to stop.")),
    ("i", ("Big fish", "Sharks, orcas and other big fish pull much harder: the tension shoots up faster. The app notices this from the first clicks and fights them more carefully - quicker, shorter clicks, easing off and letting go earlier, looking further ahead. It also predicts the tension from its own clicks, because the screen always shows it a split second late. Big-fish escapes make it extra careful with big fish next time.")),
    ("i", ("Learning", "Every fight teaches it, per rod: hitting or nearing the red line makes it let go earlier and look further ahead; a slack line makes it reel again sooner; clean catches make it a little bolder; close calls a little safer. When you fish by hand with the app open, it records your fight and moves towards how you fish when you land it. fights.log in the app's folder lists every fight and what it learned.")),
    ("i", ("Caught", "Progress bar full = fish caught: a pop-up shows in the app, your phone gets an alert with the fish's name, then it casts a new line towards the sea.")),
    ("i", ("Tension", "Tension climbs faster as the bar gets redder. The app reads the bar 45 times a second, works out how fast it's rising, and lets go early enough to stay clear of the red line.")),
    ("i", ("Phone alerts", "Every catch sends a phone alert (a session starts by itself when you start fishing).")),
    ("i", ("Inventory", "After each catch it opens the inventory (G), reads 'units used', and closes it. Nearly full: phone alert. Full: it stops fishing and tells you.")),
    ("i", ("Dropping fish", "Fish not on your keep list are dropped: it finds the fish by its weight label (like 3.3lb) in the inventory AND the hotbar, points at it to read the name, clicks it and presses E, then checks it's gone. Every step is written to inventory.log in the app's folder (Learn > Show files).")),
    ("i", ("Boat storage", "Boats page: add your boats and choose the one you fish from. Teach it where the storage is: press Record walk to storage, walk from your fishing spot to where 'View Inventory [F]' shows, press F8 - or tick 'The storage is in reach from where I fish' if 'View Inventory [F]' shows without moving. After a keeper (or when your inventory is nearly full) it walks there (or stays put when in reach), presses F, clicks each fish to keep in YOUR INVENTORY and presses T to transfer it to the boat, reads how full both are, closes the window with its X and walks back. Alerts when the boat storage is nearly full or full.")),
    ("i", ("Looking out for", "The panel on the right of the Fishing page shows everything the app is watching: the fishing panel, the Caught Fish pop-up, inventory and boat space, fish to drop, rod uses and moderation messages.")),
    ("i", ("Settings", "Change any key (start, stop, hide, the game's inventory / drop / interact keys) and choose which phone notifications you get.")),
    ("i", ("Memory + database", "Everything learned is saved on this Mac and sent to the database every 5 minutes and when you quit. Learn page: Send to database now, Retrieve from database now (warns if this Mac has changes not sent yet), and Clear Mac memory files (the database copy stays).")),
    ("i", ("Keep / drop", "Only want certain fish? Fishing page > Keep / drop: list the names to keep (shark, orca, jellyfish, anglerfish...). After each catch it opens the inventory (G), points at each fish to read its name from the pop-up, and drops the others (click the fish, E). Unreadable names are kept. Fish it has seen are listed so you can keep them with one click.")),
    ("i", ("Escapes", "If a fish gets away it reels more carefully; clean catches speed it back up.")),
    ("i", ("Fishing memory", "It remembers, per fishing rod, how far the tension overshoots after letting go and how high it can safely reel; which cast strength and aim get bites fastest; and how long bites usually take (so it knows when to cast again). Reeling by hand with the app open teaches it your style too. See it on the Learn page.")),
    ("i", ("Reel button", "Fishing settings: Left mouse (default), Space or E, whichever the game uses to reel.")),
    ("i", ("Fast clicks", "By default it reels with quick clicks (about 7 a second) and adjusts how long each is held, keeping the tension rising just slightly while the bar is green/yellow. Orange (about to run): it barely reels. Red (running): it stops.")),
    ("h", "Getting started (trucking)"),
    ("i", ("1. Open Roblox", "Join Harrison County and get in your truck. Keep the minimap showing.")),
    ("i", ("2. Pick a route", "Set the GPS in game (purple waypoints work too). The pink line in the preview is the route it follows.")),
    ("i", ("3. Drive", "Press F10 (or Start) to drive, F10 again to pause. F12 is the emergency stop.")),
    ("i", ("Trip mode", "Turn on Trip mode: it waits for the trailer to load, drives, and logs the delivery and pay.")),
    ("h", "Driving"),
    ("i", ("Speed", "The big number shows your speed / the posted limit, e.g. 30 / 60 mph. It holds W to speed up and eases off near the limit.")),
    ("i", ("Bends", "Slows a little for slight bends and a lot for sharp ones. Taps A/D for small corrections, holds for real turns.")),
    ("i", ("Lanes", "Watch the road reads the yellow centre line and white edge line to keep you in the right lane.")),
    ("i", ("Rails and concrete", "Eases away from guardrails and barriers close to the truck.")),
    ("i", ("Wide truck turns", "On sharp turns it swings out a little, waits, then turns tight, like a real truck with a trailer.")),
    ("i", ("Gears", "Manual gearbox: shifts up with R and down with F, works with any number of gears, and goes back to 1st when stopping. R and N are at the far left of the gear strip.")),
    ("i", ("Stops", "Brakes early for stop signs and stop lines, red lights and flashing railroad lights.")),
    ("i", ("Checkpoints and road changes", "Slows for cones, stops (and alerts your phone) if the road is blocked, and slows when the road ahead ends or turns.")),
    ("i", ("Dirt", "Prefers grey roads and slows down on brown dirt paths.")),
    ("h", "Safety and alerts"),
    ("i", ("Police check", "Every 5 s on straight road it glances back (right-mouse camera drag). If it sees red and blue lights twice, it pulls over to the right, stops, puts the hazards on and sends a phone alert. Use Test look-back in Tuning to set the drag distance.")),
    ("i", ("Moderation! messages", "The game's notifications (bottom left) are read while you fish. A 'Moderation!' card - like 'ReversedDuk has been banned indefinitely for \"Rule 4 (Exploitative Game Actions)\"' - means staff are active in your server: your phone gets who, what and why, the Mac beeps, and fishing pauses (Settings > Moderation). Player Joined / Left / Died and Caught Fish cards are ignored. The app never answers anything for you.")),
    ("i", ("Phone dashboard", "The Session page shows your code (it stays the same until you press New code). Open the website on your phone with it for live fishing stats and alerts: catches, keepers, inventory space, moderation messages.")),
    ("i", ("Fuel", "Alerts when fuel is low and stops before it runs out.")),
    ("h", "Learning"),
    ("i", ("From you", "Drive yourself with the app open: it learns how fast you take bends, how hard you steer, how early you brake, and where you shift.")),
    ("i", ("From itself", "Slows down for bends it struggled with and speeds back up on clean ones. A few bends are enough.")),
    ("i", ("Reset", "Tuning -> Reset learning forgets it for the current profile.")),
    ("h", "Route memory"),
    ("i", ("What it does", "Every contract you run is remembered. From the second run it slows down before known bends, stops, railroad crossings and tricky spots, and drives known straights with confidence.")),
    ("i", ("How it knows where it is", "The contract's price and distance, the distance driven, and tiny minimap patterns it matches along the way.")),
    ("i", ("Where it's kept", "A small database on your Mac (about 5-10 KB per km). See and forget routes on the Learn page.")),
    ("h", "Teach with references"),
    ("i", ("Clips, photos, links", "Learn page: add gameplay clips, screenshots or links to clips (or drag them onto the window). It learns bend speeds, braking, your game's road colours and lane width from them.")),
    ("i", ("Privacy", "Files are read on your Mac. Links are downloaded once, read, then deleted. Nothing is uploaded.")),
    ("h", "Preview colours"),
    ("i", ("Dark grey", "road it drives on")), ("i", ("Light grey", "sidewalk (never treated as road)")), ("i", ("Pink", "GPS route")), ("i", ("Brown", "dirt")), ("i", ("Green", "where it's steering")),
    ("h", "Fixing problems"),
    ("i", ("Map not found", "Press Find minimap, or hover the minimap corners and press F8 / F9.")),
    ("i", ("Can't see the screen", "Allow Screen Recording for CH Fishing in System Settings -> Privacy & Security, then reopen the app.")),
    ("i", ("Keys don't work", "Allow Accessibility for CH Fishing in the same place.")),
    ("i", ("Updates", "The app checks your site every few minutes. A new version shows an announcement with what's new and an Install now button (it waits until you're not driving).")),
    ("i", ("Fullscreen Roblox", "Works with Roblox fullscreen: the window floats on top of the game on every Space (Session page option), so clicking it doesn't switch you away. Or just press F10 while in the game.")),
]


class App:
    def __init__(self, root):
        self.cfg = load_json(CONFIG_PATH, DEFAULT_CONFIG)
        for k, v in hud.DEFAULT_ANCHORS.items():
            self.cfg["anchors"].setdefault(k, v)
        self.routes = load_json(ROUTES_PATH, DEFAULT_ROUTES)
        if self.cfg["last_profile"] not in self.routes:
            self.cfg["last_profile"] = next(iter(self.routes))
        self.session = Session(DATA_DIR, WEB_DIR, relay=self.cfg["relay"], push=self.cfg["push_alerts"],
                               app_version=APP_VERSION)
        self.web_url = self.session.serve()
        self._shown_code = "unset"

        self.root = root
        self.preview_visible = True
        self._last_prev = None
        self.root.title(f"CH Trucking {APP_LABEL}")
        try:
            self._icon = tk.PhotoImage(file=os.path.join(HERE, "AppIcon.png"))
            self.root.iconphoto(True, self._icon)
        except (tk.TclError, OSError):
            pass
        self.root.attributes("-topmost", True)
        self.vars = {}
        self.build_ui()
        self.driver = Driver(self)
        self.driver.start()
        self.root.after(100, self.refresh)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        # updates
        self.update_url = fix_site_url(self.cfg.get("update_url")) or DEFAULT_UPDATE_URL
        self.upd = updater.Updater(APP_VERSION, self.update_url)
        self.site = updater.SiteLink(self.update_url)
        self.site_status = None
        self.ping_sid = None
        self.root.after(2500, self.site_loop)
        self.upd_info = self.upd_msg = self.upd_ready = None
        self.upd_busy = False
        self.upd_pct = 0
        if self.cfg["check_updates"]:
            self.root.after(4000, self.check_updates)

    def profile(self):
        p = self.routes[self.cfg["last_profile"]]
        for k, v in DEFAULT_ROUTES["Default"].items():
            p.setdefault(k, v)
        return p

    def save_config(self):
        save_json(CONFIG_PATH, self.cfg)

    def save_routes(self):
        save_json(ROUTES_PATH, self.routes)

    # ------------------------------------------------------------ layout
    def build_ui(self):
        self.upd_bar = tk.Frame(self.root, bg="#f7b763", padx=10, pady=6)
        self.upd_bar.grid(row=0, column=0, sticky="we")
        self.upd_lbl = tk.Label(self.upd_bar, text="", bg="#f7b763", fg="#1b1408", font=("Helvetica", 13, "bold"))
        self.upd_lbl.pack(side="left")
        self.upd_later = ttk.Button(self.upd_bar, text="Later", command=lambda: self.upd_bar.grid_remove())
        self.upd_later.pack(side="right")
        self.upd_btn = ttk.Button(self.upd_bar, text="Install update", command=self.install_update)
        self.upd_btn.pack(side="right", padx=4)
        self.upd_bar.grid_remove()
        nb = ttk.Notebook(self.root, padding=6)
        nb.grid(row=1, column=0, sticky="nsew")
        self.nb = nb
        drive, sess, tune, guide = (ttk.Frame(nb, padding=8) for _ in range(4))
        nb.add(drive, text="Drive")
        nb.add(sess, text="Session & stats")
        nb.add(tune, text="Tuning")
        nb.add(guide, text="Guide")
        self.build_drive(drive)
        self.build_session(sess)
        self.build_tuning(tune)
        self.build_guide(guide)

    def build_drive(self, f):
        self.state_lbl = ttk.Label(f, text="", font=("Helvetica", 15, "bold"))
        self.state_lbl.grid(row=0, column=0, columnspan=2, sticky="w")
        self.status = ttk.Label(f, text="", wraplength=380)
        self.status.grid(row=1, column=0, columnspan=2, sticky="w")
        srow = ttk.Frame(f)
        srow.grid(row=2, column=0, columnspan=2, sticky="w", pady=(2, 2))
        self.speed_big = ttk.Label(srow, text="– / – mph", font=("Helvetica", 18, "bold"))
        self.speed_big.pack(side="left")
        Tip(self.speed_big, "Your speed / the posted speed limit (or the speed it's aiming for)")
        self.gauges = ttk.Label(srow, text="Load –   Fuel –", foreground="#666")
        self.gauges.pack(side="left", padx=10)
        hrow = ttk.Frame(f)
        hrow.grid(row=12, column=0, columnspan=2, sticky="we")
        self.health = tk.Label(hrow, text="", fg="#b33", wraplength=360, justify="left", anchor="w")
        self.health.pack(side="left", fill="x", expand=True)
        self.health_btn = ttk.Button(hrow, text="Find minimap", command=self.find_minimap_now)
        self.health_btn.pack(side="right")

        btns = ttk.Frame(f)
        btns.grid(row=3, column=0, columnspan=2, pady=4, sticky="w")
        ttk.Button(btns, text="Start in 3s (F10)", command=self.delayed_start).pack(side="left")
        ttk.Button(btns, text="STOP (F12)", command=lambda: self.driver.stop("Stopped")).pack(side="left")

        self.trip_var = tk.BooleanVar(value=self.cfg["trip_mode"])
        ttk.Checkbutton(f, text="Trip mode: wait for load, take over, log the delivery",
                        variable=self.trip_var, command=self.on_trip).grid(row=4, column=0, columnspan=2, sticky="w")

        ttk.Label(f, text="Route profile").grid(row=5, column=0, sticky="w")
        self.combo = ttk.Combobox(f, state="readonly", values=list(self.routes), width=22)
        self.combo.set(self.cfg["last_profile"])
        self.combo.grid(row=5, column=1, sticky="we")
        self.combo.bind("<<ComboboxSelected>>", self.on_profile)
        bar = ttk.Frame(f)
        bar.grid(row=6, column=0, columnspan=2, pady=2, sticky="w")
        ttk.Button(bar, text="New route", command=self.new_route).pack(side="left")
        ttk.Button(bar, text="Delete", command=self.delete_route).pack(side="left")
        ttk.Button(bar, text="Import routes…", command=self.import_routes).pack(side="left")

        ttk.Label(f, text="Follow route colour").grid(row=7, column=0, sticky="w")
        self.follow = ttk.Combobox(f, state="readonly", width=22, values=list(self.cfg["colors"]) + ["Both"])
        self.follow.set(self.cfg["follow"])
        self.follow.grid(row=7, column=1, sticky="we")
        self.follow.bind("<<ComboboxSelected>>", self.on_follow)
        self.road = tk.BooleanVar(value=self.cfg["stick_to_road"])
        ttk.Checkbutton(f, text="Stick to road (GPS picks the way, road picks the line)",
                        variable=self.road, command=self.on_road).grid(row=8, column=0, columnspan=2, sticky="w")
        ttk.Label(f, text="Traffic lights").grid(row=9, column=0, sticky="w")
        tl = ttk.Combobox(f, state="readonly", width=22, values=["Obey", "Run red lights"])
        tl.set(self.cfg["traffic_lights"])
        tl.grid(row=9, column=1, sticky="we")

        def tl_changed(_e=None):
            self.cfg["traffic_lights"] = tl.get()
            self.save_config()
        tl.bind("<<ComboboxSelected>>", tl_changed)
        opts = ttk.Frame(f)
        opts.grid(row=10, column=0, columnspan=2, sticky="w")
        for i, (text, key) in enumerate((
                ("Stop signs", "obey_stop_signs"), ("Railroad crossings", "obey_railroad"),
                ("Warning signs", "slow_for_warnings"), ("Posted speed limits", "follow_posted_limits"),
                ("Avoid trees", "avoid_trees"), ("Turn around / reverse", "auto_turnaround"),
                ("Unstick (back up)", "auto_unstick"), ("Prefer grey roads, avoid dirt", "prefer_roads"),
                ("Watch the road (lanes, rails)", "watch_road"), ("Wide truck turns", "wide_turns"),
                ("Police check (look back)", "police_check"), ("Learn from driving", "learn"))):
            self.flag(opts, i // 2, text, key, col=i % 2)

        self.canvas = tk.Label(f, text="Minimap preview", width=40, height=12, relief="sunken")
        self.canvas.grid(row=11, column=0, columnspan=2, pady=6)
        tk.Label(f, text="Preview: dark grey = road   light grey = sidewalk   pink = GPS route   brown = dirt   green = steering",
                 fg="#777", font=("Helvetica", 10)).grid(row=13, column=0, columnspan=2)

    def find_minimap_now(self):
        problem = getattr(self.driver, "map_problem", None)
        if problem == "no-permission":
            hud.request_screen_capture()
            subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"])
            return

        def work():
            with grabber() as sct:
                ok = self.driver.locate_minimap(sct, "manual")
            self.driver.status = "Minimap found" if ok else "Couldn't find the minimap: is Roblox visible on this screen?"
        threading.Thread(target=work, daemon=True).start()

    def flag(self, f, row, text, key, col=None):
        v = tk.BooleanVar(value=self.cfg[key])

        def changed():
            self.cfg[key] = bool(v.get())
            self.save_config()
        cb = ttk.Checkbutton(f, text=text, variable=v, command=changed)
        if key in FEATURE_TIPS:
            Tip(cb, FEATURE_TIPS[key])
        if col is None:
            cb.grid(row=row, column=0, columnspan=2, sticky="w")
        else:
            cb.grid(row=row, column=col, sticky="w", padx=(0, 12))

    def build_session(self, f):
        self.code_lbl = ttk.Label(f, text="No session", font=("Helvetica", 30, "bold"))
        self.code_lbl.grid(row=0, column=0, columnspan=2, sticky="w")
        self.code_hint = ttk.Label(f, text="Start a session to get a code for the phone dashboard.", wraplength=380)
        self.code_hint.grid(row=1, column=0, columnspan=2, sticky="w")
        b = ttk.Frame(f)
        b.grid(row=2, column=0, columnspan=2, sticky="w", pady=4)
        self.sess_btn = ttk.Button(b, text="Start session", command=self.toggle_session)
        self.sess_btn.pack(side="left")
        ttk.Button(b, text="Copy code", command=self.copy_code).pack(side="left")
        ttk.Button(b, text="Test alert", command=lambda: self.session.event(
            "Test", "Notifications are working.", tags=["bell"])).pack(side="left")

        self.qr = tk.Label(f)
        self.qr.grid(row=3, column=0, rowspan=2, sticky="nw", pady=4)
        self.url_lbl = ttk.Label(f, text="", wraplength=200, justify="left")
        self.url_lbl.grid(row=3, column=1, sticky="nw", padx=8, pady=4)

        ttk.Separator(f).grid(row=5, column=0, columnspan=2, sticky="we", pady=6)
        self.sess_stats = ttk.Label(f, text="", font=("Helvetica", 14, "bold"))
        self.sess_stats.grid(row=6, column=0, columnspan=2, sticky="w")
        self.today_stats = ttk.Label(f, text="")
        self.today_stats.grid(row=7, column=0, columnspan=2, sticky="w")
        self.last_trip = ttk.Label(f, text="", wraplength=380)
        self.last_trip.grid(row=8, column=0, columnspan=2, sticky="w")
        self.offer_lbl = ttk.Label(f, text="", wraplength=380)
        self.offer_lbl.grid(row=9, column=0, columnspan=2, sticky="w", pady=(4, 0))
        b2 = ttk.Frame(f)
        b2.grid(row=10, column=0, columnspan=2, sticky="w", pady=6)
        ttk.Button(b2, text="Open trips spreadsheet",
                   command=lambda: subprocess.Popen(["open", self.session.csv_path])).pack(side="left")
        if not hud.HAVE_OCR:
            ttk.Label(f, text="Text reading unavailable: earnings use the contract price.",
                      foreground="#b55").grid(row=11, column=0, columnspan=2, sticky="w")
        vrow = ttk.Frame(f)
        vrow.grid(row=12, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(vrow, text=f"App version {APP_LABEL}", foreground="#777").pack(side="left")
        ttk.Button(vrow, text="Check for updates", command=lambda: self.check_updates(manual=True)).pack(side="left", padx=8)
        self.upd_status = ttk.Label(f, text="", foreground="#777", wraplength=380)
        self.upd_status.grid(row=13, column=0, columnspan=2, sticky="w")

    def build_tuning(self, f):
        row = 0
        for key, (label, lo, hi, step) in PROFILE_FIELDS.items():
            ttk.Label(f, text=label).grid(row=row, column=0, sticky="w")
            v = tk.DoubleVar(value=self.profile()[key])
            tk.Scale(f, from_=lo, to=hi, resolution=step, orient="horizontal", variable=v, length=200,
                     command=lambda _v, k=key: self.on_slider(k)).grid(row=row, column=1)
            self.vars[key] = v
            row += 1
        self.cfg_scale(f, row, "Line colour tolerance", "color_tol", 10, 150, 1); row += 1
        self.cfg_scale(f, row, "Fuel alert below (%)", "fuel_warn", 5, 50, 1, pct=True); row += 1
        self.cfg_scale(f, row, "Stop driving below fuel (%)", "fuel_stop", 0, 30, 1, pct=True); row += 1
        ttk.Label(f, text="Gearbox").grid(row=row, column=0, sticky="w")
        gb = ttk.Combobox(f, state="readonly", width=12, values=["Manual", "Automatic"])
        gb.set(self.cfg.get("gearbox", "Manual"))
        gb.grid(row=row, column=1, sticky="w")
        Tip(gb, "Manual: the app shifts with R (up) and F (down) and learns each car's shift points")

        def gb_changed(_e=None):
            self.cfg["gearbox"] = gb.get()
            self.save_config()
        gb.bind("<<ComboboxSelected>>", gb_changed)
        row += 1
        self.cfg_scale(f, row, "Look-back drag (points)", "look_back_px", 200, 1500, 50); row += 1
        self.cfg_scale(f, row, "Police check every (s)", "police_every", 3, 30, 1); row += 1
        brow = ttk.Frame(f)
        brow.grid(row=row, column=0, columnspan=2, sticky="w", pady=(4, 0)); row += 1
        ttk.Button(brow, text="Test look-back", command=self.test_look_back).pack(side="left")
        ttk.Button(brow, text="Reset learning", command=self.reset_learning).pack(side="left", padx=6)
        self.learn_lbl = ttk.Label(f, text="", foreground="#777")
        self.learn_lbl.grid(row=row, column=0, columnspan=2, sticky="w"); row += 1
        ttk.Label(f, text="Profile sliders are saved per route profile.", foreground="#777").grid(
            row=row, column=0, columnspan=2, sticky="w", pady=4)

    def cfg_scale(self, f, row, label, key, lo, hi, step, pct=False):
        ttk.Label(f, text=label).grid(row=row, column=0, sticky="w")
        v = tk.DoubleVar(value=self.cfg[key] * (100 if pct else 1))

        def changed(_v):
            self.cfg[key] = v.get() / 100 if pct else int(v.get())
            self.save_config()
        tk.Scale(f, from_=lo, to=hi, resolution=step, orient="horizontal", variable=v, length=200,
                 command=changed).grid(row=row, column=1)

    def build_guide(self, f):
        txt = tk.Text(f, width=56, height=30, wrap="word", relief="flat", padx=6, pady=4,
                      font=("Helvetica", 12), background=self.root.cget("background"))
        sb = ttk.Scrollbar(f, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        f.rowconfigure(0, weight=1)
        f.columnconfigure(0, weight=1)
        txt.tag_configure("h", font=("Helvetica", 14, "bold"), spacing1=8, spacing3=2)
        txt.tag_configure("b", font=("Helvetica", 12, "bold"))
        for kind, body in GUIDE:
            if kind == "h":
                txt.insert("end", body + "\n", "h")
            else:
                name, desc = body
                txt.insert("end", "• " + name + ": ", "b")
                txt.insert("end", desc + "\n")
        txt.configure(state="disabled")

    def test_look_back(self):
        def work():
            with grabber() as sct:
                d = self.driver
                d.look_t = 0
                d.maybe_look_back(sct, 0.0, time.time())
                r = getattr(d, "last_look", None)
                d.status = ("Look-back done: " + ("POLICE LIGHTS SEEN" if r and r["hit"] else "no police lights")
                            + " (check the camera came back to normal)") if r else "Look-back skipped"
        threading.Thread(target=work, daemon=True).start()

    def reset_learning(self):
        if messagebox.askyesno("CH Trucking", "Forget everything learned for this profile "
                               "(corner speeds, steering, braking, shift points)?"):
            self.driver.learner.reset(self.cfg["last_profile"])

    # ------------------------------------------------------------ handlers
    def on_trip(self):
        self.cfg["trip_mode"] = bool(self.trip_var.get())
        self.save_config()

    def on_profile(self, _e=None):
        self.cfg["last_profile"] = self.combo.get()
        self.save_config()
        for k, v in self.vars.items():
            v.set(self.profile()[k])

    def on_slider(self, key):
        self.profile()[key] = float(self.vars[key].get())
        p = self.profile()
        if p["look_max"] <= p["look_min"]:
            p["look_max"] = p["look_min"] + 2
            self.vars["look_max"].set(p["look_max"])
        self.save_routes()

    def on_road(self):
        self.cfg["stick_to_road"] = bool(self.road.get())
        self.save_config()

    def on_follow(self, _e=None):
        self.cfg["follow"] = self.follow.get()
        self.save_config()

    def toggle_session(self):
        if self.session.active:
            if messagebox.askyesno("End session", "End this session? The code will stop working."):
                self.session.stop()
        else:
            self.session.start()

    def copy_code(self):
        if self.session.code:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.session.code)

    def new_route(self):
        name = simpledialog.askstring("New route", "Name (e.g. Jamestown → Rockdale):", parent=self.root)
        if name:
            self.routes[name] = dict(self.profile())
            self.save_routes()
            self.combo["values"] = list(self.routes)
            self.combo.set(name)
            self.on_profile()

    def delete_route(self):
        if len(self.routes) <= 1:
            return
        name = self.cfg["last_profile"]
        if messagebox.askyesno("Delete", f"Delete route '{name}'?"):
            del self.routes[name]
            self.save_routes()
            self.combo["values"] = list(self.routes)
            self.combo.set(next(iter(self.routes)))
            self.on_profile()

    def import_routes(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(filetypes=[("Route JSON", "*.json")])
        if not path:
            return
        try:
            new = load_json(path, {})
            base = DEFAULT_ROUTES["Default"]
            for name, vals in new.items():
                self.routes[name] = {k: float(vals.get(k, base[k])) for k in base}
            self.save_routes()
            self.combo["values"] = list(self.routes)
            messagebox.showinfo("Imported", f"Imported {len(new)} route(s).")
        except Exception as e:
            messagebox.showerror("Import failed", str(e))

    def delayed_start(self):
        self.driver.status = "Starting in 3s - click into Roblox now"
        self.root.after(3000, self.driver.start_driving)

    # ------------------------------------------------------------ updates
    def check_updates(self, manual=False):
        """Runs in the background; results are picked up by refresh() on the UI thread."""
        if self.upd_busy:
            return
        if manual:
            self.upd_status.config(text="Checking for updates…")

        def work():
            try:
                info = self.upd.check()
                self.upd_info = info
                self.upd_msg = (f"Update {info['version']} is available." if info
                                else f"You're up to date ({APP_VERSION}).")
            except Exception as e:
                import net
                self.upd_msg = f"Couldn't check for updates ({net.describe(e)})."
        threading.Thread(target=work, daemon=True).start()
        if self.cfg["check_updates"] and not manual:
            self.root.after(UPDATE_EVERY_S * 1000, self.check_updates)   # tiny request: a few hundred bytes

    def site_loop(self):
        """Every 10 min (background): website announcement + anonymous 'app running' ping."""
        sess = self.session

        def work():
            try:
                self.site_status = self.site.status()
            except Exception:
                pass
            if not self.cfg["anonymous_stats"]:
                return
            import secrets
            if not getattr(self, "_pinged_start", False):
                self._pinged_start = True
                self.site.ping({"e": "start", "v": APP_VERSION})
            if sess.active:
                if not self.ping_sid:
                    self.ping_sid = secrets.token_hex(16)     # random; unrelated to the session code
                self.site.ping({"e": "session", "v": APP_VERSION, "s": self.ping_sid})
            elif self.ping_sid:
                self.site.ping({"e": "end", "v": APP_VERSION, "s": self.ping_sid})
                self.ping_sid = None
        threading.Thread(target=work, daemon=True).start()
        self.root.after(10 * 60 * 1000 if not self.session.active else 5 * 60 * 1000, self.site_loop)

    def install_update(self):
        info = self.upd_info
        if not info or self.upd_busy:
            return
        if not messagebox.askyesno("Install update", f"Install CH Trucking {info['version']}?\n\n"
                                   "Driving stops, the update is downloaded and checked, then the app "
                                   "restarts by itself."):
            return
        self.driver.stop("Updating", sound=None)
        self.upd_busy, self.upd_pct, self.upd_ready = True, 0, None
        self.upd_btn.state(["disabled"])
        self.upd_later.state(["disabled"])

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
            self.upd_lbl.config(text="Restarting into the new version…")
            self.upd.install_and_relaunch(path)
            self.root.after(300, self.quit)
            return
        if self.upd_busy:
            self.upd_lbl.config(text=f"Downloading update… {self.upd_pct}%")
        elif self.upd_info and self.upd_msg and self.upd_msg.startswith("Update failed"):
            self.upd_lbl.config(text=self.upd_msg[:80])
            self.upd_btn.state(["!disabled"])
            self.upd_later.state(["!disabled"])
        elif self.upd_info:
            if not self.upd_btn.winfo_ismapped():
                self.upd_btn.pack(side="right", padx=4, before=self.upd_later)
            self.upd_lbl.config(text=f"Update {self.upd_info['version']} is available")
            if getattr(self, "_upd_shown", None) != self.upd_info["version"]:
                self._upd_shown = self.upd_info["version"]
                self.upd_bar.grid()
        if self.upd_msg:
            self.upd_status.config(text=self.upd_msg)
        st = self.site_status
        a = st and st.get("announcement")
        if a and not self.upd_busy and not self.upd_info:
            self.upd_lbl.config(text=a["text"][:120])
            self.upd_btn.pack_forget()
            if not getattr(self, "_ann_shown", None) == a["text"]:
                self._ann_shown = a["text"]
                self.upd_bar.grid()

    # ------------------------------------------------------------ refresh
    def refresh(self):
        d, sess = self.driver, self.session
        self.status.config(text=d.status)
        label = TRIP_LABELS.get(d.trip_state, "") if self.cfg["trip_mode"] else ("Driving" if d.running else "Manual mode")
        self.state_lbl.config(text=label)
        pct = lambda v: "–" if v is None else f"{v * 100:.0f}%"
        sn = d.sensors
        spd = sn.fresh_speed()
        sg, lt = sn.signs, sn.lights
        seen = [n for n, v in (("stop sign", sg.get("stop", 0) > 0.012), ("warning sign", sg.get("warning", 0) > 0.012),
                               ("red light", lt.get("red", 0) > 0), ("green light", lt.get("green", 0) > 0),
                               ("railroad", time.time() - sn.rail_seen_t < 20)) if v]
        limit = f"limit {sn.posted_limit}" if sn.posted_limit else ""
        prob = getattr(d, "map_problem", None)
        msgs = {"no-permission": "Can't see the screen: allow Screen Recording for CH Trucking in System Settings → "
                                 "Privacy & Security, then quit and reopen the app.",
                "no-roblox": "Roblox isn't visible on this screen. Bring Roblox to the front (a fullscreen Roblox in "
                             "another Space can't be seen while you're on this one).",
                "no-minimap": "Can't find the minimap. Make sure it's showing in Roblox, then press Find minimap "
                              "(or mark its corners with F8 / F9)."}
        self.health.config(text=msgs.get(prob, ""))
        self.health_btn.config(text="Open settings" if prob == "no-permission" else "Find minimap")
        if not hasattr(self, "_perm_asked"):
            self._perm_asked = True
            if hud.screen_capture_allowed() is False:
                hud.request_screen_capture()
        posted = sn.posted_limit if sn.posted_limit else None
        lim = posted or (round(d.cur_target) if d.running and d.cur_target else None)
        speed_txt = f"{'–' if spd is None else spd} / {lim if lim is not None else '–'} mph"
        self.speed_big.config(text=speed_txt, foreground="#c33" if sn.over_limit else "")
        self.gauges.config(text=f"{'posted limit' if posted else 'target'}{' - SPEEDING' if sn.over_limit else ''}   "
                                f"gear {sn.fresh_gear() or '–'}{' (top)' if sn.gear_top else ''}   "
                                f"Load {pct(d.level)}   Fuel {pct(d.fuel)}"
                                + (f"\nSeeing: {', '.join(seen)}" if seen else ""))

        if self.nb.index("current") == 2 and time.time() - getattr(self, "_learn_lbl_t", 0) > 2:
            self._learn_lbl_t = time.time()
            self.learn_lbl.config(text="Learned: " + d.learner.summary(self.cfg["last_profile"]))
        try:   # draw the minimap preview only when the Drive tab is showing and the window isn't minimised
            self.preview_visible = self.nb.index("current") == 0 and self.root.state() != "iconic"
        except tk.TclError:
            self.preview_visible = False
        with d.lock:
            im = d.preview
        if im is not None and im is not self._last_prev and self.preview_visible:
            self._last_prev = im
            im = im.copy()
            im.thumbnail((300, 300))
            self._tkimg = ImageTk.PhotoImage(im)
            self.canvas.config(image=self._tkimg, width=im.width, height=im.height, text="")

        if sess.code != self._shown_code:
            self._shown_code = sess.code
            self.show_code()
        s = sess.summary() if sess.active else None
        self.sess_stats.config(text=(f"This session: {s['trips']} trips · ${s['earned']:,.0f} · "
                                     f"${s['per_hour']:,.0f}/hr") if s else "")
        today = time.strftime("%Y-%m-%d")
        tt = [t for t in sess.history if str(t.get("date", "")).startswith(today)]
        self.today_stats.config(text=f"Today: {len(tt)} trips · ${sum(t.get('earned') or 0 for t in tt):,.0f}")
        if sess.history:
            t = sess.history[-1]
            e = "–" if t.get("earned") is None else f"${t['earned']:,.0f}"
            self.last_trip.config(text=f"Last delivery {t['date'][11:]}: {e} in {t['minutes']:.0f} min")
        o = d.offer
        self.offer_lbl.config(text=f"Contract on screen: ${o['price']:,.0f} for {o['distance']} {o['unit']}" if o else "")
        self.refresh_updates()
        if sess.pub.last_error and sess.active:
            self.code_hint.config(text=f"Can't reach the notification service: {sess.pub.last_error[:60]}")
        self.root.after(250 if self.driver.running else 500, self.refresh)

    def show_code(self):
        code = self.session.code
        if not code:
            self.code_lbl.config(text="No session")
            self.sess_btn.config(text="Start session")
            self.code_hint.config(text="Start a session to get a code for the phone dashboard. "
                                       "Trip mode starts one automatically when the trailer loads.")
            self.qr.config(image="", text="")
            self.url_lbl.config(text="")
            return
        self.code_lbl.config(text=code)
        self.sess_btn.config(text="End session")
        self.code_hint.config(text="Enter this code in the dashboard on your phone. It works until you end the session.")
        from session import push_topic
        url = f"{self.web_url}?code={code}" if self.web_url else None
        txt = (f"On the same Wi-Fi, scan or open:\n{self.web_url}\n\n" if url else "") + \
              (f"Push alerts: ntfy app → subscribe to\n{push_topic(code)}" if self.cfg["push_alerts"]
               else "Push alerts are off (config.json)")
        self.url_lbl.config(text=txt)
        if qrcode and url:
            q = qrcode.QRCode(box_size=4, border=2)
            q.add_data(url)
            q.make(fit=True)
            img = q.make_image(fill_color="black", back_color="white")
            img = img.get_image() if hasattr(img, "get_image") else img._img
            self._qrimg = ImageTk.PhotoImage(img.convert("RGB"))
            self.qr.config(image=self._qrimg)

    def quit(self):
        self.driver.stop("Quit")
        self.session.stop()
        t0 = time.time()  # let the "session ended" message go out
        while not self.session.pub.q.empty() and time.time() - t0 < 3:
            time.sleep(0.1)
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    try:
        import logs                                 # everything in one logs folder; crashes go to logs/crash.log
        logs.move_old_logs()
        native = os.environ.get("CH_NATIVE_VERSION") if os.environ.get("HC_ENGINE") == "1" else None
        logs.install_crash_log(f"{native} Beta (engine {APP_VERSION})" if native else APP_LABEL)
    except Exception:  # noqa: BLE001
        pass
    try:
        os.nice(5)          # run below the game's priority: Roblox always gets the CPU first
    except OSError:
        pass
    if os.environ.get("CH_UI") != "classic":
        try:
            import PySide6  # noqa: F401  (new interface available?)
            have_qt = True
        except ImportError:
            have_qt = False
        if have_qt:
            try:
                import ui_qt
                return ui_qt.main(sys.modules[__name__])
            except Exception:                       # never leave you without a window: use the classic one
                import traceback
                traceback.print_exc()
                if os.environ.get("CH_SMOKE") == "1":
                    raise
                if os.environ.get("HC_ENGINE") == "1":      # inside the native app: no classic window
                    return 5
                print("New interface failed to start - opening the classic window instead")
    if os.environ.get("HC_ENGINE") == "1":          # inside the native app: never the classic (vA) window
        sys.stderr.write("engine: the Qt package (PySide6) is missing\n")
        return 5
    root = tk.Tk()
    root.title(f"CH Trucking {APP_LABEL}")
    if tk.TkVersion < 8.6:
        messagebox.showerror("CH Trucking", "This Python uses an old Tk (%.1f) that shows a blank window on "
                             "current macOS.\n\nInstall Python from python.org, then open CH Trucking again." % tk.TkVersion)
        return
    splash = ttk.Frame(root, padding=40)
    splash.grid()
    ttk.Label(splash, text="CH Trucking", font=("Helvetica", 22, "bold")).grid()
    ttk.Label(splash, text=f"{APP_LABEL} · starting…").grid(pady=(6, 12))
    bar = ttk.Progressbar(splash, mode="indeterminate", length=220)
    bar.grid()
    bar.start(12)
    root.update()
    try:
        load_modules()
    except ImportError as e:
        messagebox.showerror("CH Trucking", f"Missing package: {e.name}.\nDelete ~/Library/Application Support/"
                             "CH Trucking/venv and open the app again to reinstall.")
        return
    splash.destroy()
    App(root).run()


if __name__ == "__main__":
    sys.exit(main() or 0)

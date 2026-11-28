"""
Boats and their storage.

Each boat has its own storage and its own spot on the boat. The app remembers, per boat:
  - the walk from where you fish to the storage (recorded once: you walk there while it records your keys),
    and optionally the walk back (otherwise it walks the same steps in reverse)
  - or that the storage is in reach from where you fish (no walking)
  - what the game calls it (MOTORBOAT INVENTORY -> "Motorboat"), its capacity and how full it was last time
  - where the "View Inventory [F]" prompt shows and how items move across (click / double-click / drag)

Saved in boats.json on this Mac and sent to the database with the rest of the memory.
"""
import json
import os
import re
import threading
import time
import uuid

MOVE_KEYS = ("W", "A", "S", "D", "Space", "Up", "Down", "Left", "Right")
OPPOSITE = {"W": "S", "S": "W", "A": "D", "D": "A", "Up": "Down", "Down": "Up", "Left": "Right", "Right": "Left"}


class BoatBook:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        try:
            with open(path) as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        if not isinstance(self.data, dict):
            self.data = {}
        if not isinstance(self.data.get("boats"), list):
            self.data["boats"] = []
        # drop damaged boat entries (each needs a name)
        self.data["boats"] = [b for b in self.data["boats"] if isinstance(b, dict) and isinstance(b.get("name"), str)]
        self.data.setdefault("current", None)

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.data, f, indent=1)
            os.replace(tmp, self.path)

    def boats(self):
        return list(self.data["boats"])

    def get(self, bid):
        return next((b for b in self.data["boats"] if b["id"] == bid), None)

    def current(self):
        return self.get(self.data.get("current")) if self.data.get("current") else None

    def add(self, name):
        b = {"id": uuid.uuid4().hex[:10], "name": (name or "My boat").strip()[:40], "kind": None,
             "capacity": None, "used": None, "reach": False, "path_there": None, "path_back": None,
             "prompt": None, "move": None, "last_t": 0, "trips": 0}
        with self.lock:
            self.data["boats"].append(b)
            if not self.data.get("current"):
                self.data["current"] = b["id"]
        self.save()
        return b

    def update(self, bid, **fields):
        with self.lock:
            b = self.get(bid)
            if b:
                b.update(fields)
        self.save()
        return b

    def delete(self, bid):
        with self.lock:
            self.data["boats"] = [b for b in self.data["boats"] if b["id"] != bid]
            if self.data.get("current") == bid:
                self.data["current"] = self.data["boats"][0]["id"] if self.data["boats"] else None
        self.save()

    def use(self, bid):
        with self.lock:
            self.data["current"] = bid if self.get(bid) else None
        self.save()

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.data))

    def adopt(self, data):
        if isinstance(data, dict) and isinstance(data.get("boats"), list):
            with self.lock:
                self.data = json.loads(json.dumps(data))
                self.data.setdefault("current", None)
            self.save()


# ---------------------------------------------------------------- walking to the storage
def path_seconds(path):
    return round(sum(d for _, d in path or []), 1)


def reverse_path(path):
    """The walk back: the same steps in reverse order with opposite directions (W<->S, A<->D)."""
    return [[[OPPOSITE.get(k, k) for k in keys], d] for keys, d in reversed(path or [])]


class PathRecorder:
    """
    Records the walk to the boat storage: which movement keys you hold and for how long. Starts after a short
    countdown (so you can click into Roblox) and stops when you press the record key (F8) - or after 60 s.
    """

    def __init__(self, key_is_down, keycodes):
        self.key_is_down = key_is_down
        self.codes = {k: keycodes[k] for k in MOVE_KEYS if k in keycodes}
        self.active = False
        self.path = None
        self.status = ""
        self.on_done = None
        self._stop = self._cancel = False

    def start(self, on_done, countdown=3.0, limit=60.0):
        if self.active:
            return
        self.active, self.path, self.on_done = True, None, on_done
        self._stop = self._cancel = False
        threading.Thread(target=self._run, args=(countdown, limit), daemon=True).start()

    def finish(self):
        self._stop = True

    def cancel(self):
        self._cancel = self._stop = True

    def _run(self, countdown, limit):
        t_end = time.time() + countdown
        while time.time() < t_end and not self._stop:
            self.status = f"Recording starts in {t_end - time.time():.0f} s - click into Roblox"
            time.sleep(0.1)
        segs, cur, t0 = [], None, time.time()
        start = time.time()
        while not self._stop and time.time() - start < limit:
            self.status = f"Recording… walk to the storage, then press the record key ({time.time() - start:.0f} s)"
            down = tuple(sorted(k for k, c in self.codes.items() if self.key_is_down(c)))
            if down != cur:
                now = time.time()
                if cur is not None:
                    segs.append([list(cur), round(now - t0, 3)])
                cur, t0 = down, now
            time.sleep(1 / 60)
        if cur is not None:
            segs.append([list(cur), round(time.time() - t0, 3)])
        while segs and not segs[0][0]:          # standing still before / after doesn't count
            segs.pop(0)
        while segs and not segs[-1][0]:
            segs.pop()
        self.path = None if self._cancel or not segs else segs
        self.active = False
        self.status = ("Recording cancelled" if self._cancel else
                       f"Recorded {len(segs)} steps, {path_seconds(segs)} s" if segs else "Nothing was recorded")
        if self.on_done:
            self.on_done(self.path)


def walk(path, keys, keycodes, still_ok=lambda: True):
    """Walk a recorded path by holding the same keys for the same times. Stops early if still_ok() turns False."""
    held = set()
    try:
        for names, dur in path or []:
            if not still_ok():
                return False
            want = {keycodes[k] for k in names if k in keycodes}
            for c in held - want:
                keys.set(c, False)
            for c in want - held:
                keys.set(c, True)
            held = want
            time.sleep(max(0.0, dur))
        return True
    finally:
        for c in held:
            keys.set(c, False)


# ---------------------------------------------------------------- reading the storage window
def parse_storage(lines, find_fish):
    """
    The boat storage window ("View Inventory [F]"): YOUR INVENTORY on the left, e.g. MOTORBOAT INVENTORY on the
    right, each with 'NN units used / MM units'. From text recognition lines [(text, box)] returns
    {"open", "kind", "split", "yours": (used, total), "boat": (used, total), "your_fish", "boat_fish"}.
    """
    out = {"open": False, "kind": None, "split": None, "yours": None, "boat": None, "your_fish": [], "boat_fish": [],
           "your_sel": None, "boat_sel": None}
    heads = [(m.group(1).strip(), b) for t, b in lines for m in [re.match(r"^\s*(.+?)\s+inventory\s*$", t or "", re.I)]
             if m]
    # 'View Inventory [F]' (the prompt, still on screen for a moment after pressing F) is NOT the window: the window
    # has YOUR INVENTORY and/or 'units used' next to the boat's own header
    boat = [(k, b) for k, b in heads if not re.search(r"\byour\b", k, re.I)
            and not re.match(r"^\W*(view|open|press|the)\b", k, re.I)]
    yours_head = any(re.search(r"\byour\b", k, re.I) for k, _ in heads)
    any_used = any(re.search(r"\d+\s*units?\s*used", t or "", re.I) for t, _ in lines)
    if not boat or not (yours_head or any_used):
        return out
    kind, bb = min(boat, key=lambda q: q[1][1])
    out.update(open=True, kind=kind.title()[:30], split=bb[0] - 4)
    used = [(b, int(m.group(1))) for t, b in lines for m in [re.search(r"(\d+)\s*units?\s*used", t or "", re.I)] if m]
    tots = [(b, int(m.group(1))) for t, b in lines for m in [re.search(r"/\s*(\d+)\s*units?", t or "", re.I)] if m]
    for b, n in used:
        side = "boat" if b[0] >= out["split"] else "yours"
        near = [(abs(tb[0] - b[0]) + abs(tb[1] - b[3]), tn) for tb, tn in tots
                if (tb[0] >= out["split"]) == (side == "boat")]
        out[side] = (n, min(near)[1] if near else None)
    for t, b in lines:                                  # '1 selected' under each side: a click picked the fish
        m = re.search(r"(\d+)\s*selected", t or "", re.I)
        if m:
            out["boat_sel" if b[0] >= out["split"] else "your_sel"] = int(m.group(1))
    bottom = max((b[3] for b, _ in used), default=None)    # nothing below 'units used' (the hotbar) is clicked
    for t, b in find_fish(lines):
        if bottom is not None and b[1] > bottom + 30:
            continue
        (out["boat_fish"] if b[0] >= out["split"] else out["your_fish"]).append((t, b))
    return out


def close_spot(lines, st):
    """
    Where the storage window's X (close) button is: the right end of the 'Search' bar above the boat's side
    (the X itself is often too small for text recognition). From the boat side's right edge (its 'N selected' /
    'units' text is right-aligned there) and the Search bar's height. Returns (x, y) or None.
    """
    if not st or not st.get("open") or st.get("split") is None:
        return None
    sp = st["split"]
    xs = [(b[1], b) for t, b in lines if (t or "").strip() in ("X", "x", "\u00d7", "\u2715") and b[0] >= sp]
    search = [b for t, b in lines if re.match(r"^\s*search\b", t or "", re.I) and b[0] >= sp - 20]
    if xs:
        b = min(xs)[1]                                  # the top one
        return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    if not search:
        return None
    s = min(search, key=lambda q: q[1])
    right = [b[2] for t, b in lines if b[0] >= sp and re.search(r"selected|units|inventory", t or "", re.I)]
    if not right:
        return None
    h = max(6, s[3] - s[1])
    return (max(right) - h * 0.3, (s[1] + s[3]) / 2)


def prompt_seen(lines):
    """The 'View Inventory [F]' prompt that shows next to a boat's storage. Returns its box or None."""
    for t, b in lines:
        if re.search(r"view\s*inv", t or "", re.I):
            return b
    return None


def other_prompt(lines):
    """Another F prompt in the way - 'Pick Up White Shark [F]' (a dropped fish on the deck), 'Drive', 'Sit'...
    Pressing F then would do THAT, so the app steps a little instead. Returns the text or None."""
    for t, _ in lines:
        if re.search(r"\b(pick\s*up|drive|sit|enter|board|anchor|open|take)\b", t or "", re.I) and \
                not re.search(r"view\s*inv", t or "", re.I):
            return t.strip()[:40]
    return None


def face_tap(path_back):
    """After walking back, a tiny tap of the opposite key of the last step turns you round to face the way you
    stood when fishing (towards the sea), without really moving."""
    if not path_back:
        return None
    last = [k for k in path_back[-1][0] if k in OPPOSITE and k not in ("Up", "Down", "Left", "Right")]
    return [[[OPPOSITE[k] for k in last], 0.06]] if last else None

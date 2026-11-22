"""
CH Fishing: automatic fishing for Harrison County.

The game's fishing panel (bottom centre of the screen, while a fish is on the line):
    title       "Reel it in!" / "It's about to run. Get ready!" / "Ease off, it's running!" / "Landed it!"
    PROGRESS    blue bar - full = fish caught
    TENSION     green->red bar with a thin red line near the end - reaching the red line = the fish escapes

The bars are read from their colours (no text recognition needed), 30 times a second:
    tension  = how far the tension fill reaches towards the red line (1.0 = at the red line)
    progress = how full the progress bar is (1.0 = caught)
    mood     = "reel"  (bright green fill: normal)
               "warn"  (olive fill: "It's about to run. Get ready!")
               "run"   (dark/red fill: "Ease off, it's running!")

Reeling: hold the reel button while the tension is comfortable, let go before it gets near the red line,
let go early when the fish is about to run, and let go completely while it runs. When the bar is full the
catch pop-up shows; the app then casts a new line towards the sea.
"""
import re
import threading
import time

import numpy as np

PANEL_FRAME = (0.25, 0.55, 0.75, 0.97)      # where the fishing panel lives in the window (fractions)


def _runs(mask):
    """[(start, end)] of True runs in a 1-D bool array (end exclusive)."""
    if not mask.any():
        return []
    d = np.diff(np.concatenate(([0], mask.astype(np.int8), [0])))
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def read_panel(img, cache=None):
    """
    img = the PANEL_FRAME part of the window, any resolution.
    Returns {"visible", "tension", "progress", "mood"} (tension/progress 0..1+).
    `cache` (a dict) remembers where the bars start so partly-empty bars are still measured right.
    """
    out = {"visible": False, "tension": 0.0, "progress": 0.0, "mood": None}
    if img is None or img.size == 0:
        return out
    z = img.astype(np.int16)
    r, g, b = z[..., 0], z[..., 1], z[..., 2]
    H, W = r.shape
    # 1. the red line: a thin, tall, vivid red vertical mark
    # deep red (day), salmon red (night lighting), dark red (panel dimmed while the fish runs)
    red = (r > 70) & (r - g > 45) & (r * 10 > g * 18) & (r * 10 > b * 14)
    cols = red.sum(axis=0)
    best = None
    for x0, x1 in _runs(cols >= max(4, H * 0.035)):
        if x1 - x0 <= max(4, W * 0.012):
            ys = np.nonzero(red[:, x0:x1].any(axis=1))[0]
            if ys.size and (best is None or ys.size > best[2]):
                best = (int((x0 + x1) / 2), int(ys.mean()), int(ys.size))
    cache = cache if cache is not None else {}
    if best is None:
        # When the red fill reaches the red line they merge into one wide red block and the line can't be told
        # apart. Then use where the line was a moment ago (same screen size) - the checks below still make sure
        # the panel really is there (empty/blue progress bar above), so a closed panel isn't mistaken for one.
        m = cache.get("marker")
        if not m or m[3] != (H, W):
            return out
        mx, ty, mh = m[:3]
        row = z[ty, max(0, mx - int(mh * 2)):mx]
        reds = ((row[:, 0] > 70) & (row[:, 0] - row[:, 1] > 40)).mean() if row.size else 0
        if reds < 0.6:
            return out
        out["merged"] = True
    else:
        mx, ty, mh = best
    z_row = z[ty]
    lit = z_row.max(axis=1) > 50                   # anything brighter than the dark empty track
    # the bar just left of the red line is either dark empty track or coloured fill - never scenery
    seg = z_row[max(0, mx - int(mh * 3)):mx - 1]
    dark = (seg.max(axis=1) < 52).mean() if seg.size else 0
    filled = lit[max(0, mx - int(mh * 3)):mx - 1].mean() if seg.size else 0
    vivid = ((seg.max(axis=1) > 60) & (seg.max(axis=1) - seg.min(axis=1) > 40)).mean() if seg.size else 0
    if dark < 0.6 and filled < 0.95 and dark + vivid < 0.9:   # (vivid fill right up to near the line + track)
        return out
    # and the PROGRESS bar sits right above (about 2 marker-heights up): dark track and/or blue fill
    ok = False
    for k in np.arange(1.3, 2.45, 0.1):              # the gap differs a little between screens / UI scales
        py = ty - int(round(mh * k))
        if py < 0:
            break
        pseg = z[max(0, py - 1):py + 2, max(0, mx - int(mh * 6)):mx]
        if pseg.size == 0:
            continue
        pdark = (pseg.max(axis=2) < 52).mean()
        pblue = ((pseg[..., 2] > 170) & (pseg[..., 2] - pseg[..., 0] > 70)).mean()
        if pdark + pblue >= 0.8:
            ok = True
            break
    if not ok:
        return out
    # progress bar: the longest blue run a little above the tension row; it starts where both bars start
    best_blue = None
    for py in range(max(0, ty - int(mh * 3.2)), max(1, ty - int(mh * 1.2))):
        rr = z[py, max(0, mx - int(mh * 15)):mx + int(mh * 0.8)]
        blue = (rr[:, 2] > 170) & (rr[:, 0] < 130) & (rr[:, 1] > 100) & (rr[:, 2] - rr[:, 0] > 70)
        runs = _runs(blue)
        if runs:
            s0, e0 = max(runs, key=lambda t: t[1] - t[0])
            off = max(0, mx - int(mh * 15))
            if best_blue is None or e0 - s0 > best_blue[1] - best_blue[0]:
                best_blue = (s0 + off, e0 + off, py)
    start = best_blue[0] if best_blue else None
    if start is None:
        # No blue yet. Walk left from the red line over the empty track (same dark colour all the way). Where
        # it ends there's either coloured tension fill (walk over it too) or the panel's edge (bar is empty).
        # Never count the scenery behind the panel as fill.
        lo = max(0, mx - int(mh * 14))
        track = z_row[max(lo, mx - 4)].astype(int)
        x = mx - 3
        while x > lo and np.abs(z_row[x].astype(int) - track).max() < 10:
            x -= 1
        px = z_row[x].astype(int)
        colourful = px.max() > 50 and px.max() - px.min() > 22
        if x > lo and colourful:
            while x > lo:
                q = z_row[x - 1].astype(int)
                if q.max() > 50 and q.max() - q.min() > 22:
                    x -= 1
                else:
                    break
            start = x
        elif x > lo:
            start = x + 1                            # empty bar: it starts right here
            lit = lit.copy()
            lit[start:mx] = False
    if start is None:
        start = cache.get("start")
    elif cache.get("start") is not None and abs(start - cache["start"]) <= max(3, W * 0.01):
        start = min(start, cache["start"])
    if start is None or mx - start < mh * 4:
        out["visible"] = True                       # panel is there, bars empty
        return out
    cache["start"] = start
    if not out.get("merged"):
        cache["marker"] = (mx, ty, mh, (H, W))
    span = mx - start                               # bar start -> red line
    track = span / 0.965                            # the red line sits ~96.5% along the bar
    x = start
    while x < mx - 1 and (lit[x] or lit[min(mx - 2, x + 1)] or lit[min(mx - 2, x + 2)]):
        x += 1
    fill_end = x
    out["tension"] = max(0.0, (fill_end - start) / span)
    if out.get("merged"):
        out["tension"] = max(out["tension"], 0.97)  # the fill is touching the red line
    # overall colour of the fill: share of red vs green (the bar turns redder as it gets touchier)
    if fill_end - start >= 6:
        e = z[max(0, ty - 1):ty + 2, start:fill_end].reshape(-1, 3).astype(float).mean(axis=0)
        out["hue"] = float(e[0] / max(1.0, e[0] + e[1]))
    else:
        out["hue"] = None
    if best_blue:
        out["progress"] = max(0.0, min(1.05, (best_blue[1] - start) / track))
    # mood from the colour at the start of the tension fill
    px = z[ty, min(start + 3, mx - 2)]
    pr, pg, pb = int(px[0]), int(px[1]), int(px[2])
    if fill_end - start < 4:
        out["mood"] = "reel"
    elif max(pr, pg, pb) < 130:                    # dark brown start: "Ease off, it's running!"
        out["mood"] = "run"
    elif pg > 175 and pr < 150:
        out["mood"] = "reel"
    elif pg > 115 and pb < 60 and pg >= pr - 20:
        out["mood"] = "warn"
    else:
        out["mood"] = "reel"
    out["visible"] = True
    return out


class Reeler:
    """
    Decides, frame by frame, whether to hold the reel button.
    Tension speeds up as the bar gets redder, so it doesn't just look at where the tension IS, but where it
    WILL BE a moment from now (speed x reaction time, longer when the bar is red), and lets go early enough.
    Learns safer limits after an escape.
    """

    LAG = 0.22                                     # s: screen capture + key press + game reaction

    def __init__(self, limit_hi=0.78, limit_lo=0.60):
        self.hi, self.lo = limit_hi, limit_lo
        self.holding = False
        self.hist = []                             # (time, tension)
        self.speed = 0.0                           # tension per second (smoothed)
        self.peak_speed = 0.0

    def reset(self):
        self.holding, self.hist, self.speed, self.hues, self.red = False, [], 0.0, [], 0.0
        self.backing, self.release_at, self.resume_at = False, self.hi, self.lo
        self.duty = 0.7
        self.overshoots, self._rel, self.peak = [], None, 0.0

    RELEASE_MAX = 0.74                             # never keep reeling past this (the red end of the bar)
    RESUME_MAX = 0.55                              # only reel again once it's back down here

    def step(self, st, now=None):
        """
        Two modes:
          reeling   - fast clicks, aiming for the tension to creep up slowly on green/yellow
          backing off - NO clicks at all, entered when the tension reaches the red end (~72-74%, earlier if it's
                      climbing fast or the game says it's about to run / running). It stays backed off until the
                      tension has dropped to a safe level (<= 55%) and stopped rising - then reels again.
        """
        import time as _t
        now = _t.time() if now is None else now
        t, mood = st["tension"], st["mood"]
        hue = st.get("hue")
        red = 0.0
        if hue is not None and mood == "reel":
            self.hues = (getattr(self, "hues", []) + [hue])[-120:]
            base = sorted(self.hues)[len(self.hues) // 4]          # a typical calm reading
            red = max(0.0, min(1.0, (hue - base) * 5))
        self.red = red
        self.hist = [h for h in self.hist if now - h[0] < 0.3] + [(now, t)]
        if len(self.hist) >= 3 and self.hist[-1][0] - self.hist[0][0] > 0.05:
            v = (self.hist[-1][1] - self.hist[0][1]) / (self.hist[-1][0] - self.hist[0][0])
            self.speed = self.speed * 0.5 + v * 0.5
        if self.holding:
            self.peak_speed = max(self.peak_speed * 0.98, self.speed)
        # where the tension will be by the time a "let go" takes effect (longer look-ahead when red)
        ahead = t + max(0.0, self.speed) * self.LAG * (1.0 + 1.5 * red)
        release = max(0.50, min(self.hi, self.RELEASE_MAX) - 0.08 * red - getattr(self, "overshoot", 0.0))
        resume = min(self.lo, self.RESUME_MAX)
        self.release_at, self.resume_at = release, resume
        was = self.holding
        backing = getattr(self, "backing", False)
        if not backing:
            if (t >= release or ahead >= release or mood == "run" or
                    (mood == "warn" and t >= 0.35)):
                backing = True
        elif t <= resume and self.speed <= 0.05 and mood != "run" and not (mood == "warn" and t >= 0.35):
            backing = False                        # safe again: reel
        self.backing = backing
        self.holding = not backing
        # learn the overshoot: how far tension keeps climbing after a real "let go"
        if was and not self.holding:
            self._rel = [t, t]
        elif getattr(self, "_rel", None):
            if self.holding:
                self._rel = None
            elif t > self._rel[1]:
                self._rel[1] = t
            elif self.speed < 0:                   # it's falling now: the peak is known
                self.overshoots = getattr(self, "overshoots", []) + [self._rel[1] - self._rel[0]]
                self._rel = None
        self.peak = max(getattr(self, "peak", 0.0), t)
        # fast clicks: how much of the time to have the button down (0..1).
        # Aim for the tension creeping up: more while it falls or sits still, less as it gets near the release
        # point. Backing off: nothing.
        if backing:
            self.duty = 0.0
        else:
            if t < 0.40:
                v_goal = 0.12
            elif t < release - 0.10:
                v_goal = 0.04
            else:
                v_goal = -0.05
            self.duty = getattr(self, "duty", 0.7) + 0.5 * (v_goal - self.speed)
            self.duty = max(0.0, min(1.0, self.duty))
            if mood == "warn":
                self.duty = min(self.duty, 0.15)
        return self.holding

    def press(self, now, period=0.30):
        """Fast clicks: is the button down at this moment? Duty under ~12% = no press at all (a click always
        adds some tension), so backing off really means no reeling."""
        d = getattr(self, "duty", 0.0)
        if not self.holding or d < 0.12:
            return False
        if d >= 0.95:
            return True
        return (now % period) < max(0.06, d * period)

    def escaped(self):
        """A fish got away: be more careful next time (down to sensible minimums)."""
        self.hi = max(0.55, self.hi - 0.05)
        self.lo = max(0.38, self.lo - 0.05)

    def landed(self):
        """Clean catch: creep back towards the faster limits."""
        self.hi = min(0.78, self.hi + 0.01)
        self.lo = min(0.62, self.lo + 0.01)


def water_point(img):
    """A spot of open sea in the window image (x, y fractions), away from the boat and the HUD, or None."""
    H, W = img.shape[:2]
    y0, y1 = int(H * 0.22), int(H * 0.50)
    x0, x1 = int(W * 0.12), int(W * 0.82)
    z = img[y0:y1, x0:x1].astype(np.int16)
    r, g, b = z[..., 0], z[..., 1], z[..., 2]
    water = (b > r + 8) & (b > 50) & (b < 200) & ((z.max(2) - z.min(2)) < 90)
    if water.mean() < 0.15:
        return None
    # pick the column band with the most water, middle-ish height
    colw = water.mean(axis=0)
    k = max(1, len(colw) // 12)
    sm = np.convolve(colw, np.ones(k) / k, mode="same")
    cx = int(np.argmax(sm * (1 - 0.4 * np.abs(np.linspace(-1, 1, len(sm))))))
    ys = np.nonzero(water[:, cx])[0]
    cy = int(np.median(ys)) if ys.size else (y1 - y0) // 2
    return (x0 + cx) / W, (y0 + cy) / H


# '3.3lb' as Mac text recognition reads it: '3.3lb', '3.31b', '3.316', '3.31Ь', '0.7 lbs', '1,2 LB' ...
# (lazy digits so the misread 'l' isn't swallowed into the number: '3.31b' -> 3.3)
_WEIGHT = re.compile(r"^\s*(\d+?(?:[.,]\d+?)?)\s*[lI1|!\u0456\u0406]\s*[bB8\u042c\u044c6\u0432]s?\.?\s*$", re.I)
_SKIP = re.compile(r"\brod\b|units?\b|selected|additionals?|inventory|hotbar|backpack|^\W*\d+\W*$", re.I)


def find_fish_items(lines):
    """
    Fish in the inventory or the hotbar, from text recognition lines [(text, box)]: every item with a weight label
    like '3.3lb' (fish are the only items that show one). Returns [(weight_text, box)], top row first.
    A caught fish often lands in the HOTBAR (bottom of the screen), not the inventory grid - both are searched.
    """
    out = []
    for t, b in lines:
        m = _WEIGHT.match(t or "")
        if m and t.strip()[-1:] in "6" and not re.search(r"[.,]", m.group(1)):
            continue                                    # '116' is more likely a stack count than '1 lb'
        if m:
            if not any(abs(b[0] - c[0]) < 8 and abs(b[1] - c[1]) < 8 for _, c in out):
                out.append((t.strip(), b))
    return sorted(out, key=lambda q: (round(q[1][1] / 20), q[1][0]))


def weight_of(text):
    """'3.31b' (a read '3.3lb') -> '3.3'; '(3.3lb)' -> '3.3'."""
    m = _WEIGHT.match(text or "")
    if not m:
        m = re.search(r"(\d+(?:[.,]\d+)?)", text or "")
    return m.group(1).replace(",", ".") if m else None


def pick_tip_name(tip_lines, static_lines, cursor, with_box=False):
    """
    The fish's name from the pop-up that shows when the mouse is over it. Ignores text that was on screen before
    hovering (labels like 'Master Fishing Rod', 'units used', section titles), weights, numbers and ALL-CAPS headers,
    then takes the top line of the pop-up nearest the mouse.
    """
    def static(t, b):
        return any(t.strip().lower() == s.strip().lower() and abs(b[1] - sb[1]) < 15 for s, sb in static_lines)
    cand = []
    for t, b in tip_lines:
        t2 = (t or "").strip()
        if len(re.findall(r"[A-Za-z]", t2)) < 3 or _WEIGHT.match(t2) or re.search(r"\d\s*[lI1][bB8]\b", t2):
            continue
        if _SKIP.search(t2) or (t2.isupper() and len(t2) > 3) or static(t2, b):
            continue
        cand.append((t2, b))
    if not cand:
        return (None, None) if with_box else None
    cx, cy = cursor

    def dist(b):
        dx = 0 if b[0] <= cx <= b[2] else min(abs(b[0] - cx), abs(b[2] - cx))
        dy = 0 if b[1] <= cy <= b[3] else min(abs(b[1] - cy), abs(b[3] - cy))
        return (dx * dx + dy * dy) ** 0.5
    near = min(cand, key=lambda q: dist(q[1]))
    h = max(8, near[1][3] - near[1][1])
    group = [q for q in cand if abs(q[1][1] - near[1][1]) < h * 5 and abs(q[1][0] - near[1][0]) < h * 12]
    top = min(group, key=lambda q: q[1][1])
    return (top[0], top[1]) if with_box else top[0]


class Fisher(threading.Thread):
    """
    The fishing loop. States: IDLE -> CASTING -> WAITING (line out) -> REELING (panel up) -> CAUGHT -> CASTING ...
    Uses the app's input helpers (mouse/keys) through `io` so it can be tested without a Mac.
    """

    def __init__(self, app, io, memory=None):
        super().__init__(daemon=True)
        self.app, self.io, self.memory = app, io, memory
        self.rod = None
        self.cast_choice = (None, None)
        self.running = False
        self.state = "IDLE"
        self.status = "Idle"
        self.reel = Reeler()
        self.cache = {}
        self.panel = {"visible": False, "tension": 0.0, "progress": 0.0, "mood": None}
        self.caught = self.escaped = 0
        self.started = None
        self.last_fish = None
        self.cast_t = 0
        self.max_progress = 0.0
        self.lock = threading.Lock()

    # ---------------------------------------------------------------- control
    def start_fishing(self):
        self.running, self.state, self.started = True, "CASTING", self.started or time.time()
        self._boat_full = False                     # check the boat again (you may have emptied it)
        self._run_t = time.time()
        self.status = "Fishing"
        self.io.ensure_session()                    # phone alerts need a session: start one if needed
        try:
            st = self.io.read_rod_state() if hasattr(self.io, "read_rod_state") else None
            if st:
                self.rod = st[0] or self.rod
                if self.memory and st[1] is not None:
                    c, m, per, left = self.memory.rod_uses(self.rod, st[1], st[2])
                    self.rod_state = (self.rod, c, m, left)
            else:
                self.rod = self.io.read_rod() or self.rod
        except Exception:
            pass

    def stop_fishing(self, why="Stopped"):
        if self.running and self.memory and getattr(self, "_run_t", None):
            self.memory.add_time(time.time() - self._run_t)
            self.memory.save()
        self.running = False
        self.io.reel(False)
        self.state, self.status = "IDLE", why

    def toggle(self):
        self.stop_fishing("Paused") if self.running else self.start_fishing()

    # ---------------------------------------------------------------- loop
    def run(self):
        while True:
            t0 = time.time()
            try:
                self.tick(t0)
            except Exception as e:                  # never leave the button held
                self.stop_fishing(f"Error: {e}")
            busy = self.running and self.state == "REELING"
            if self.running:
                idle = 1 / 45 if busy else 0.15           # 45x a second while reeling, ~7x while waiting
            else:
                idle = 0.05 if self.panel.get("visible") else 0.6   # watching you reel by hand
            time.sleep(max(0.0, idle - (time.time() - t0)))

    def tick(self, now):
        cfg = self.app.cfg
        if not self.running:
            # still watch so the Fishing page can show whether the panel is seen - and while YOU reel by hand,
            # learn the tension where you let go and press again
            fast = self.panel.get("visible")
            if now - getattr(self, "_peek_t", 0) > (0.06 if fast else 1.2):
                self._peek_t = now
                self.panel = read_panel(self.io.grab_panel(), self.cache)
                if self.panel.get("visible") and self.memory and self.panel.get("mood") in ("reel", None):
                    down = self.io.mouse_down()
                    prev = getattr(self, "_hand", None)
                    if prev is not None and down != prev and self.panel["tension"] > 0.05:
                        self.memory.learn_manual("press" if down else "release", self.panel["tension"])
                    self._hand = down
                else:
                    self._hand = None
            return
        img = self.io.grab_panel()
        st = read_panel(img, self.cache)
        self.panel = st
        if img is None:
            self.status = "Can't see Roblox (is it on this screen, and is Screen Recording allowed?)"
        self._vis_n = (getattr(self, "_vis_n", 0) + 1) if st["visible"] else 0
        if st["visible"] and (self.state == "REELING" or self._vis_n >= 3):   # 3 frames in a row: really there
            if self.state != "REELING":
                if self.state == "WAITING" and self.memory:
                    self.memory.cast_result(*self.cast_choice, now - self.cast_t, True)   # that cast got a bite
                self.state, self.max_progress = "REELING", 0.0
                self.fight_t = now
                self._dead_t, self._reaimed, self._dead_warned = None, False, False
                self.reel.reset()
                if self.memory:
                    self.reel.hi, self.reel.lo, self.reel.overshoot = self.memory.limits(self.rod)
                self.io.start_reeling()                 # cursor into the game so clicks land there
                print(time.strftime("%H:%M:%S"), "fishing: panel seen - reeling", flush=True)
                self.io.event("Fish on!", "A fish is on the line - reeling it in.", quiet=True)
            self.max_progress = max(self.max_progress, st["progress"])
            # is the game reacting at all? Reeling should move the bars within a couple of seconds
            moved = st["progress"] > 0.01 or st["tension"] > 0.02
            if moved:
                self._dead_t = None
            else:
                self._dead_t = getattr(self, "_dead_t", None) or now
                dead = now - self._dead_t
                if dead > 3 and not getattr(self, "_reaimed", False):
                    self._reaimed = True
                    self.io.start_reeling()             # cursor back over the game and try again
                if dead > 7 and not getattr(self, "_dead_warned", False):
                    self._dead_warned = True
                    self.io.event("Reeling isn't working", "The fishing panel is up but the bars don't move. "
                                  "Click into Roblox, or change 'Reel with' in Fishing settings.", priority=4)
            hold = self.reel.step(st, now)
            if cfg.get("reel_style", "Fast clicks") == "Fast clicks":
                hold = self.reel.press(now)            # ~3 presses a second; none at all while backing off
            self.io.reel(hold)
            if getattr(self, "_dead_warned", False):
                self.status = "The bars aren't moving - is Roblox focused? Try another 'Reel with' button."
                return
            self.status = (f"Reeling - progress {st['progress'] * 100:.0f}%, tension {st['tension'] * 100:.0f}%"
                           + ({"warn": " (about to run: letting go)", "run": " (it's running: letting go)"}.get(
                               st["mood"]) or (f" (letting go until {self.reel.resume_at * 100:.0f}%)"
                                               if getattr(self.reel, "backing", False) else "")))
            self._gone_t = None
            return
        if st["visible"]:
            return
        # panel not visible
        if self.state == "REELING":
            self._gone_t = getattr(self, "_gone_t", None) or now
            if now - self._gone_t < 0.6:            # brief flicker: keep waiting
                return
            self.io.reel(False)
            print(time.strftime("%H:%M:%S"), f"fishing: panel gone, best progress {self.max_progress:.2f}", flush=True)
            # double-check with the game's own "Caught Fish - You landed a ..." notification
            name = self.io.read_catch()
            if name is None and self.max_progress >= 0.75:
                time.sleep(0.8)                     # the notification can take a moment
                name = self.io.read_catch()
            landed = self.max_progress >= 0.9 or name is not None
            if self.memory:
                self.memory.add_result(landed)
                if getattr(self, "_run_t", None):          # time spent fishing (lifetime)
                    self.memory.add_time(now - self._run_t)
                    self._run_t = now
                for ov in self.reel.overshoots:
                    self.memory.learn_overshoot(self.rod, ov)
                self.memory.fight_done(self.rod, landed, now - getattr(self, "fight_t", now), self.reel.peak)
            if landed:
                self.caught += 1
                self.reel.landed()
                self.last_fish = name                # "Large Uncommon Weakfish (3.3lb)" or None (couldn't read)
                self.confirmed = getattr(self, "confirmed", 0) + (1 if name else 0)
                if self.memory:
                    self.memory.caught(name)
                self.state, self.status = "CAUGHT", "Caught " + (name or "a fish") + "!"
                self.io.catch_popup(name)
                try:
                    keep = self.memory.keep(name, cfg.get("keep_fish", []), record=False) if (self.memory and name) else None
                    self.io.add_catch(name, keep)
                except Exception:
                    pass
                self.io.event("Fish caught", f"You landed {name or 'a fish'}. Total this session: {self.caught}.",
                              priority=4)
                self._check_inv = cfg.get("inv_check", True) or cfg.get("drop_enabled", True)
            else:
                self.escaped += 1
                self.reel.escaped()
                self.state, self.status = "CAUGHT", "The fish got away - casting again"
                self.io.event("Fish escaped", f"A fish got away (tension too high). Escapes: {self.escaped}.",
                              quiet=True)
            self._after_t = now
            return
        if self.state == "CAUGHT":
            if getattr(self, "_check_inv", False) and now - self._after_t > 0.35:
                self._check_inv = False
                self.check_inventory(cfg)
                if not self.running:
                    return
                self.check_rod(cfg)
                if not self.running:
                    return
            if now - self._after_t > cfg.get("fish_pause", 2.0):
                self.state = "CASTING"
            return
        if self.state == "CASTING":
            hold, aim = (self.memory.choose_cast(cfg.get("cast_hold", 0.6), cfg.get("learn_cast", True)) if self.memory
                         else (cfg.get("cast_hold", 0.6), "middle"))
            self.cast_choice = (hold, aim)
            self.status = f"Casting towards the sea ({hold}s, {aim})"
            self.io.cast(hold, aim)
            self.cast_t, self.state = now, "WAITING"
            return
        if self.state == "WAITING":
            waited = now - self.cast_t
            self.status = f"Line out - waiting for a bite ({waited:.0f}s)"
            limit = self.memory.recast_after(cfg.get("fish_recast_s", 45)) if self.memory \
                else cfg.get("fish_recast_s", 45)
            if waited > limit:                          # nothing biting: reel in and cast again
                if self.memory:
                    self.memory.cast_result(*self.cast_choice, waited, False)
                self.status = "No bite - casting again"
                self.state = "CASTING"

    def check_rod(self, cfg):
        """Read the rod's uses left from the hotbar (e.g. '80/100'), learn uses per catch, warn when it's low."""
        if not self.memory or not hasattr(self.io, "read_rod_state"):
            return
        st = self.io.read_rod_state()
        if not st or st[1] is None:
            return
        name, cur, mx = st
        self.rod = name or self.rod
        cur, mx, per, left = self.memory.rod_uses(self.rod, cur, mx)
        self.rod_state = (self.rod, cur, mx, left)
        pct = cur / max(1, mx) * 100
        if cur <= 0:
            self.io.event("Rod broken", f"{self.rod} has no uses left. Fishing stopped - repair or swap it.",
                          priority=5)
            self.stop_fishing(f"{self.rod} is worn out (0/{mx}) - stopped")
        elif pct <= cfg.get("rod_warn_pct", 15) and getattr(self, "_rod_warned", None) != cur // 5:
            self._rod_warned = cur // 5
            self.io.event("Rod wearing out", f"{self.rod}: {cur}/{mx} uses left"
                          + (f" (about {left} more catches)" if left is not None else "") + ".", priority=4)

    def check_inventory(self, cfg):
        """
        Open the inventory (G): drop fish that aren't on the keep list (click the fish, E), read the units used,
        close it (G). Alerts when a keeper is caught, when space is nearly full, and stops when it's full.
        """
        drop = cfg.get("drop_enabled", True) and self.memory is not None
        keep_words = cfg.get("keep_fish", [])
        kept_new = bool(self.memory and self.last_fish and self.memory.keep(self.last_fish, keep_words, record=False))
        if kept_new:
            sp = self.memory.species_of(self.last_fish)
            self.io.event("Keeper caught!", f"{sp} is on your keep list - kept it.", priority=4)
            # (still sort the rest: other fish in the inventory may need dropping - known ones cost nothing)
        self.status = "Sorting the inventory" if drop else "Checking inventory space"
        if hasattr(self.io, "manage_inventory"):
            m = re.search(r"\(\s*([\d.,]+)\s*lb", self.last_fish or "", re.I)
            weight = m.group(1).replace(",", ".") if m else None
            # every fish is checked each time; ones it already knows (the new one: from the catch notification)
            # are judged at once without pointing at them
            res = self.io.manage_inventory(
                (lambda n, record=True: self.memory.keep(n, keep_words, record=record)) if drop else None,
                weight=weight, name=self.last_fish)
            got = res.get("units")
            for n in res.get("dropped", []):
                self.dropped = getattr(self, "dropped", 0) + 1
                self.io.event("Dropped", f"Dropped {self.memory.species_of(n) or n} (not on your keep list).",
                              quiet=True)
            for n in res.get("failed", []):
                self.io.event("Couldn't drop", f"Tried to drop {self.memory.species_of(n) or n} but it's still "
                              "there. Details: inventory.log in the app's folder.", priority=3)
            if drop and res.get("note"):
                self.drop_note = res["note"]
                self.io.event("Drop check", res["note"], quiet=True)
        else:
            got = self.io.check_inventory()
        if not got:
            return
        used, total = got
        self.inventory = (used, total)
        pct = used / max(1, total) * 100
        warn = cfg.get("inv_warn_pct", 85)
        mode = cfg.get("boat_store", "Off")
        if hasattr(self.io, "store_on_boat") and mode != "Off" and not getattr(self, "_boat_full", False) and (
                (mode == "After each keeper" and kept_new) or used >= total or
                (mode.startswith("When inventory") and pct >= warn)):
            res = self.store_on_boat(cfg)
            if res and res.get("yours") and res["yours"][1]:
                used, total = res["yours"]
                self.inventory = (used, total)
                pct = used / max(1, total) * 100
            if not self.running:
                return
        if used >= total:
            self.io.event("Inventory full", f"Inventory is full ({used}/{total} units). Fishing stopped - "
                          "sell or store your fish.", priority=5)
            self.stop_fishing(f"Inventory full ({used}/{total} units) - stopped")
        elif pct >= warn and getattr(self, "_inv_warned", None) != used:
            self._inv_warned = used
            self.io.event("Inventory nearly full", f"Inventory {used}/{total} units ({pct:.0f}%). Make room soon.",
                          priority=4)

    def store_on_boat(self, cfg, still_ok=None):
        """Walk to the chosen boat's storage and move the fish there (keepers only, or all fish)."""
        keep_words = cfg.get("keep_fish", [])
        everything = cfg.get("boat_store_what", "Keepers only") == "All fish"
        self.status = "Taking fish to the boat storage"

        def decide(name):
            if everything:
                return True
            return bool(self.memory and name and self.memory.keep(name, keep_words, record=False))
        try:
            res = self.io.store_on_boat(decide, still_ok=still_ok or (lambda: self.running))
        except Exception as e:  # noqa: BLE001
            res = {"note": f"error: {e}"}
        boat = res.get("boat")
        name = res.get("boat_name") or "boat"
        if boat and boat[1]:
            self.boat_space = (name, boat[0], boat[1])
        moved = res.get("moved") or []
        if moved:
            self.stored = getattr(self, "stored", 0) + len(moved)
            names = ", ".join(self.memory.species_of(n) or n for n in moved) if self.memory else ", ".join(moved)
            self.io.event("Stored on boat", f"Moved {names} to the {name} storage"
                          + (f" ({boat[0]}/{boat[1]} units)." if boat and boat[1] else "."), quiet=True)
        if res.get("failed"):
            self.io.event("Boat storage problem", f"Couldn't move {len(res['failed'])} fish into the {name} storage. "
                          "Details: inventory.log in the app's folder.")
        if res.get("note"):
            self.boat_note = res["note"]
            self.io.event("Boat storage problem", res["note"])
        if boat and boat[1]:
            bp = boat[0] / max(1, boat[1]) * 100
            if boat[0] >= boat[1]:
                self._boat_full = True
                self.io.event("Boat storage full", f"The {name} storage is full ({boat[0]}/{boat[1]} units). "
                              "Fish stay in your inventory now.", priority=5)
            elif bp >= cfg.get("boat_warn_pct", 85) and getattr(self, "_boat_warned", None) != boat[0]:
                self._boat_warned = boat[0]
                self.io.event("Boat storage nearly full", f"The {name} storage is {boat[0]}/{boat[1]} units "
                              f"({bp:.0f}%).", priority=4)
        return res

    def summary(self):
        mins = max(1e-6, (time.time() - self.started) / 60) if self.started else 0
        rate = self.caught / (mins / 60) if mins else 0
        return {"caught": self.caught, "escaped": self.escaped, "per_hour": rate, "last": self.last_fish,
                "dropped": getattr(self, "dropped", 0), "rod": getattr(self, "rod_state", None),
                "inventory": getattr(self, "inventory", None), "boat": getattr(self, "boat_space", None),
                "stored": getattr(self, "stored", 0)}

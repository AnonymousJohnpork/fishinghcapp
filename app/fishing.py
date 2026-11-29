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


def _hue(rgb):
    """Hue in degrees (0-360) of an RGB colour."""
    r, g, b = (float(c) for c in rgb[:3])
    mx, mn = max(r, g, b), min(r, g, b)
    if mx - mn < 1e-6:
        return 0.0
    if mx == r:
        h = ((g - b) / (mx - mn)) % 6
    elif mx == g:
        h = (b - r) / (mx - mn) + 2
    else:
        h = (r - g) / (mx - mn) + 4
    return h * 60.0


def read_panel(img, cache=None):
    """Reads the fishing panel; the reading carries the time it was taken ("at"), so a display can tell how fresh
    it is and glide between readings instead of jumping."""
    out = _read_panel_fast(img, cache)
    out["at"] = time.time()
    return out


def _read_panel_fast(img, cache=None):
    """
    Reads the fishing panel (tension, progress, colour mood).
    Fast path: once the panel has been found, only a small window around the bars is read (the panel doesn't move),
    with the full picture as the fallback. A dim picture (dark lighting, display dimmed) is first brought up to
    normal brightness, so the bars and colours read the same as in daylight.
    """
    cache = cache if cache is not None else {}
    if img is None or img.size == 0:
        return _read_panel(img, cache)
    H, W = img.shape[:2]
    roi = cache.get("roi")
    if roi and roi[4] == (H, W):
        x0, y0, x1, y1 = roi[:4]
        sub = cache.setdefault("roi_cache", {})
        out = _read_panel(_bright(img[y0:y1, x0:x1]), sub, ref=(H, W))
        if out["visible"] and out["tension"] > 0 or out.get("merged"):
            return out
        cache.pop("roi", None)                       # moved / closed: look at the whole picture again
    out = _read_panel(_bright(img), cache)
    m, st = cache.get("marker"), cache.get("start")
    if out["visible"] and m and st is not None and m[3] == (H, W):
        mx, ty, mh = m[:3]
        cache["roi"] = (max(0, st - mh), max(0, ty - int(3.5 * mh)), min(W, mx + mh), min(H, ty + mh), (H, W))
        cache["roi_cache"] = {}
    return out


def _bright(img):
    top = float(img[::3, ::3].max())
    if 60 < top < 205:                               # dim but not black: stretch to normal levels
        return np.clip(img.astype(np.float32) * (235.0 / top), 0, 255).astype(np.uint8)
    return img


def _read_panel(img, cache=None, ref=None):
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
    RH, RW = ref or (H, W)                           # size of the whole picture (for size-relative limits)
    # 1. the red line: a thin, tall, vivid red vertical mark
    # deep red (day), salmon red (night lighting), dark red (panel dimmed while the fish runs)
    red = (r > 70) & (r - g > 45) & (r * 10 > g * 18) & (r * 10 > b * 14)
    cols = red.sum(axis=0)
    best = None
    for x0, x1 in _runs(cols >= max(4, RH * 0.035)):
        if x1 - x0 <= max(4, RW * 0.012):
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
    for py in range(max(0, ty - int(mh * 3.2)), max(1, ty - int(mh * 1.2)), max(1, mh // 12)):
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
    elif cache.get("start") is not None and abs(start - cache["start"]) <= max(3, RW * 0.01):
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
    # mood from the colours of the tension fill. The game re-colours the WHOLE gradient as the fish gets ready to
    # run, so the left end of the fill tells the mood whatever the tension is:
    #   calm   : starts green (hue ~113), as bright as the right end
    #   warn   : starts olive (hue ~89), ~75% as bright as the right end  ("It's about to run. Get ready!")
    #   run    : starts dark brown (hue ~37), ~50% as bright              ("Ease off, it's running!")
    # Comparing the left end with the right end of the same bar keeps it right in day and night lighting.
    # (Measured on the screens of 2026-11-22; "warmth" - the share of orange/red in the fill - is kept as a backup.)
    warm = None
    if fill_end - start >= 12:
        row = z[max(0, ty - 1):ty + 2, start + 2:fill_end - 2].mean(axis=0)
        R, G = row[:, 0], row[:, 1]
        warm = float(((R > 140) & (G < R * 0.78)).mean())
    out["warmth"] = warm
    heat = None
    n = fill_end - start
    if n >= 4:
        a0, a1 = start + 1, start + max(2, int(n * 0.12))          # left end of the fill
        b0, b1 = fill_end - max(2, int(n * 0.25)), fill_end - 1    # right end
        L = z[max(0, ty - 1):ty + 2, a0:a1].reshape(-1, 3).astype(float).mean(axis=0)
        Rr = z[max(0, ty - 1):ty + 2, b0:b1].reshape(-1, 3).astype(float).mean(axis=0) if b1 > b0 else L
        hue = _hue(L)
        hue_s = 0.0 if hue >= 108 else (108 - hue) / 38 if hue >= 89 else 0.5 + (89 - hue) / 88
        ratio = float(L.max() / max(1.0, Rr.max())) if n >= 12 else 1.0
        ratio_s = (0.97 - ratio) / 0.47 if n >= 12 else hue_s
        heat = float(max(0.0, min(1.0, (min(1.0, hue_s) + max(0.0, min(1.0, ratio_s))) / 2)))
        if warm is not None and warm >= 0.80:                       # backup: almost all red/orange = running
            heat = max(heat, 0.8)
    out["heat"] = heat
    # thresholds with a little hysteresis (from the last reading): danger shows at once, calming down needs a
    # clear signal - so one odd frame can't flip it
    prev = cache.get("mood")
    # A thin sliver (tension near 0, e.g. right after a run) is too short to show the gradient: its left end isn't
    # the bar's left colour, so 'heat' is noise there (the 2026-11-28 clip: a calm yellow-green sliver read as
    # "running", so it let go while the game said "Reel it in!" and the tension sat at 0). For a sliver only its
    # redness counts: a running fish's sliver is red / brown, a calm one yellow-green. Never "about to run".
    sliver = n < max(14, span * 0.09)
    if sliver and n >= 1:
        seg = z[max(0, ty - 1):ty + 2, start:fill_end + 1].reshape(-1, 3).astype(int)
        lit_px = seg[seg.max(axis=1) > 60]
        if len(lit_px):
            R, G, B = lit_px[:, 0], lit_px[:, 1], lit_px[:, 2]
            red_share = float(((R > 95) & (G < R * 0.62) & (B < R * 0.62)).mean())
        else:
            red_share = 0.0
        out["sliver_red"] = round(red_share, 2)
        mood = "run" if red_share >= (0.35 if prev == "run" else 0.5) else "reel"
        heat = 0.9 if mood == "run" else 0.0
        out["heat"] = heat
    elif heat is None or n < 4:
        mood = "reel"
    else:
        up_warn, up_run = 0.28, 0.72
        if prev == "run":
            up_run = 0.64
        if prev in ("warn", "run"):
            up_warn = 0.22
        mood = "run" if heat >= up_run else "warn" if heat >= up_warn else "reel"
    out["mood"] = mood
    cache["mood"] = mood
    out["orange"] = 0.0 if heat is None else float(max(0.0, min(1.0, (heat - 0.18) / 0.22)))
    out["visible"] = True
    return out


class Reeler:
    """
    Fights the tension, frame by frame, to keep it in a safe middle band until the progress bar is full:

        0% ....... floor ..... resume ....... ease ......... release ....... red line (100%)
        reel hard  |  reel normally   | ease off (lighter)  |  let go completely  |  never

    - Looks ahead: where the tension WILL be a moment from now (speed x lead time, further when it's red / rising
      fast), so a fast-rising red bar is caught early.
    - Past ~50-60% it eases off (shorter, fewer clicks) instead of reeling flat out.
    - At the release point (or the game's "about to run" / "running") it lets go completely, and reels again as
      soon as it's back down to the resume point - it never lets the tension sink to 0 either.
    - Every fight is recorded (peak, lowest point, red-line hits, slack) so the memory can learn from it.
    """

    LAG = 0.22                                     # default lead time (s); learned per rod

    def __init__(self, limit_hi=0.66, limit_lo=0.45):
        self.hi, self.lo = limit_hi, limit_lo
        self.ease, self.floor, self.lead = 0.52, 0.20, self.LAG
        self.strong_care, self.strong_at = 0.0, 0.6
        self.holding = False
        self.hist = []                             # (time, tension)
        self.speed = 0.0                           # tension per second (smoothed)
        self.peak_speed = 0.0

    def configure(self, params, overshoot=0.0):
        """Use a rod's learned zones (FishMemory.fight_params)."""
        self.ease, self.hi, self.lo = params["ease"], params["release"], params["resume"]
        self.floor, self.lead = params["floor"], params["lead"]
        self.strong_care = params.get("strong_care", 0.0)
        self.strong_at = params.get("strong_at", 0.6)
        self.overshoot = overshoot

    def reset(self):
        self.holding, self.hist, self.speed, self.hues, self.red = False, [], 0.0, [], 0.0
        self.backing, self.release_at, self.resume_at = False, self.hi, self.lo
        self.duty = 0.45                           # start gently until it knows how hard this fish pulls
        self.t_start = None
        self.overshoots, self._rel, self.peak = [], None, 0.0
        self.rise_k, self.pred_hist = 1.0, []           # self-correcting tension prediction (per fight)
        self.engaged, self.low, self.hit_red, self.slack, self.backs = False, None, 0, 0, 0
        self.samples = []                          # (time, tension) while engaged - for low / slack
        self.push, self.push_n, self.strength, self._down = None, 0, 0.0, False
        self.presses, self.fall = [], 0.22        # own recent clicks (time, down); how fast it drops when let go
        self.red_hold, self.red_t, self.reds = False, None, 0

    RELEASE_MAX = 0.74                             # never keep reeling past this (the red end of the bar)
    RESUME_MAX = 0.55

    def stats(self):
        """What happened in this fight (for learning). The last second is left out of low / slack: when the fish
        is landed (or gets away) the bar drops to 0 by itself - that's not slack line (fights.log showed nearly
        every catch 'dropped to almost 0' because of it)."""
        smp = getattr(self, "samples", [])
        if smp:
            end = smp[-1][0] - 1.0
            mid = [x[1] for x in smp if x[0] <= end and not (len(x) > 2 and x[2])]
            low = min(mid) if mid else None
            slack = sum(1 for t in mid if t <= 0.03)
        else:
            low, slack = self.low, self.slack
        return {"peak": round(float(self.peak), 3), "low": None if low is None else round(float(low), 3),
                "hit_red": int(self.hit_red), "slack": int(slack), "backs": int(self.backs),
                "push": None if self.push is None else round(float(self.push), 3),
                "strong": bool(float(self.strength) >= 0.5), "reds": int(getattr(self, "reds", 0))}

    def step(self, st, now=None):
        import time as _t
        now = _t.time() if now is None else now
        t, mood = float(st["tension"]), st["mood"]          # plain numbers (screen readings come as numpy)
        hue = None if st.get("hue") is None else float(st["hue"])
        red = 0.0
        if hue is not None and mood == "reel":
            self.hues = (getattr(self, "hues", []) + [hue])[-120:]
            base = sorted(self.hues)[len(self.hues) // 4]          # a typical calm reading
            red = max(0.0, min(1.0, (hue - base) * 5))
        if mood == "run" or t >= 0.6:
            red = max(red, min(1.0, (t - 0.45) * 3))               # high on the bar = the red end
        # orange warning ("about to run"): reel slower and carefully - lower zones, lighter clicks, look further
        orange = float(st.get("orange") or 0.0)
        careful = 1.0 if mood == "warn" else min(1.0, orange * 1.5)
        self.careful = careful
        self.red = red
        # speed over a short window - shorter (quicker to react) when it's high / red
        win = 0.15 if (t >= 0.45 or red > 0.3) else 0.3
        self.hist = [h for h in self.hist if now - h[0] < win] + [(now, t)]
        if len(self.hist) >= 2 and self.hist[-1][0] - self.hist[0][0] > 0.03:
            v = (self.hist[-1][1] - self.hist[0][1]) / (self.hist[-1][0] - self.hist[0][0])
            self.speed = self.speed * 0.4 + v * 0.6
        # fight record
        if t >= 0.25:
            self.engaged = True
        if self.engaged:
            self.low = t if self.low is None else min(self.low, t)
            # while the fish runs ("Ease off!") you must let go, so the bar falling to 0 then (and for a moment
            # after) is the game, not a slack line - fights.log showed "slack" on almost every catch because of it
            if mood == "run":
                self._run_t = now
            running = now - getattr(self, "_run_t", -9.0) < 1.0
            if t <= 0.03 and not running:
                self.slack += 1
            self.samples = (getattr(self, "samples", []) + [(now, t, running)])[-3000:]
        if t >= 0.95:
            self.hit_red += 1
        # how hard the fish pulls: how fast the tension climbs while the button is down (big fish - sharks,
        # orcas - pull much harder). Measured from the first clicks; the fight gets more careful the harder it is.
        # the fastest the tension shoots up (quick to rise, slow to fade): ~0.5/s for a normal fish, well over
        # 1/s for a big one
        # Only climbs the reeling caused count: while the button is down and the bar is calm. A run ("Ease off!")
        # or "about to run" makes the bar jump by itself - counting that made every fish that runs look like a
        # shark (lighter clicks, a prediction far too high: backing off at 1% - the stuttering bar)
        reeling = any(d for pt, d in getattr(self, "presses", []) if now - pt < 0.5)   # (the screen lags the clicks)
        if 0.05 < t < 0.8 and mood == "reel" and reeling and now - getattr(self, "_run_t", -9.0) > 0.8:
            self.push = max((self.push or 0.0) * 0.997, self.speed)
            self.push_n += 1
        if self.push is not None:
            base = self.strong_at
            self.strength = max(0.0, min(1.0, (self.push - base) / base))
        S = self.strength
        care = 0.08 * S + (getattr(self, "strong_care", 0.0) if S >= 0.5 else 0.0) + 0.10 * careful
        lead = self.lead * (1.0 + 0.8 * S + 0.5 * careful)
        # The screen shows the tension as it was a moment ago (capture + game delay ~ lead). Predict where it is
        # NOW from our own clicks in that window: held time x how hard this fish pulls, minus the drop while
        # let go. That's what stops a hard-pulling fish shooting into the red before the screen shows it.
        self.presses = [p for p in self.presses if now - p[0] < 1.0]
        held = idle = 0.0
        for (t0_, d0), (t1_, _) in zip(self.presses, self.presses[1:] + [(now, None)]):
            a, b = max(t0_, now - lead), t1_
            if b > a:
                held, idle = (held + b - a, idle) if d0 else (held, idle + b - a)
        if not self._down and self.speed < -0.05 and t > 0.1:
            self.fall = self.fall * 0.9 + (-self.speed) * 0.1          # learn how fast it drops
        # the climb seen on screen is smoothed and diluted by the gaps between clicks: the real climb while the
        # button is down is about 1.8x that
        rise = max(0.5, (self.push or 0.4) * 1.8) * getattr(self, "rise_k", 1.0)
        # self-correcting: compare what it predicted a moment ago with what the bar really did, and scale the
        # prediction to match (after a run, near 0, the bar climbs far slower than mid-fight)
        ph = [p for p in getattr(self, "pred_hist", []) if now - p[0] < 1.5]
        old = next((p for p in ph if now - p[0] >= lead), None)
        if old is not None and old[2] - old[1] > 0.03:
            ratio = max(0.15, min(1.5, (t - old[1]) / (old[2] - old[1])))
            self.rise_k = max(0.2, min(1.3, getattr(self, "rise_k", 1.0) * 0.85 + ratio * 0.15))
        pred = t + rise * held - self.fall * idle * 0.5
        self.pred_hist = ph[-90:] + [(now, t, pred)]
        self.pred = pred
        ahead = max(pred, t + max(0.0, self.speed) * lead * (1.0 + 1.0 * red))
        release = max(0.46, min(self.hi, self.RELEASE_MAX) - getattr(self, "overshoot", 0.0) * 0.5 - care)
        ease = max(0.32, min(self.ease - care, release - 0.06))
        resume = min(self.lo, self.RESUME_MAX, ease - 0.04)
        if t < resume and S < 0.5:
            # far below the zone a prediction alone never makes it let go - the measured climb still can
            pred = min(pred, t + (release - t) * 0.6)
            ahead = max(pred, t + max(0.0, self.speed) * lead * (1.0 + 1.0 * red))
        floor = min(self.floor, resume - 0.12)
        self.release_at, self.resume_at = release, resume
        was = self.holding
        backing = self.backing
        # RED ("Ease off, it's running!" - the fish pulls hard): let go completely and stay off - however low the
        # tension gets (15% is fine) - until the bar is back to normal green AND down to 40% or lower.
        # Reeling while it runs is what drags the bar into the red line (2026-11-22: ran at 26%, got away).
        if mood == "run" and not self.red_hold:
            self.red_hold, self.red_t = True, now
            self.reds += 1
        if self.red_hold:
            green = mood == "reel" and float(st.get("orange") or 0.0) < 0.35
            if green and t <= min(0.40, max(resume, 0.15)):
                self.red_hold = False              # normal again: reel, lightly at first
                self.after_red = now
            else:
                backing = True
        if self.red_hold:
            pass
        elif not backing:
            if ahead >= release:
                backing = True
                self.backs += 1
        else:
            # reel again once it's back down - before it sinks away (don't wait for it to stop falling)
            if t <= resume or (t <= resume + 0.05 and self.speed < -0.3):
                backing = False
            elif t <= floor:                       # never let the line go slack (not while it's red)
                backing = False
        self.backing = backing
        self.holding = not backing
        if was and not self.holding:               # learn the overshoot after a real "let go"
            self._rel = [t, t]
        elif getattr(self, "_rel", None):
            if self.holding:
                self._rel = None
            elif t > self._rel[1]:
                self._rel[1] = t
            elif self.speed < 0:
                self.overshoots = getattr(self, "overshoots", []) + [self._rel[1] - self._rel[0]]
                self._rel = None
        self.peak = max(getattr(self, "peak", 0.0), t)
        # how much of the time the button is down (fast clicks)
        if backing:
            self.duty = 0.0
        elif now - getattr(self, "after_red", -9) < 1.5:
            # just back from red: the fish stopped running and the bar is low. Bring it back up briskly to the
            # working zone (where the progress climbs fastest) - gently only once it's there. (It used to reel
            # gently from 0 for 1.5 s and flip between gentle and hard around the floor: a stuttering bar near 0%.)
            if t < resume - 0.06:
                self.duty = 1.0 - 0.5 * S                    # hold (normal fish) / firm clicks (strong fish)
            else:
                self.duty = min(getattr(self, "duty", 0.2), 0.3)
        elif min(pred, t + 0.05) < floor and self.engaged:
            # sinking mid-fight: hold it (normal fish) until it comes up - clicks that are down only half the time
            # can't lift a bar the game drains as fast (the bar sat at 0-4% between runs). Big fish: firm clicks.
            self.duty = 1.0 - 0.5 * S
        else:
            if ahead < ease:
                v_goal = 0.12 if pred < resume else 0.06     # reel in steadily
                lo_d, hi_d = 0.30 - 0.15 * S, 1.0 - 0.45 * S          # strong fish: lighter even here
            else:                                            # past ~50-60%: ease off, hold it steady
                v_goal = -0.02
                k = min(1.0, (ahead - ease) / max(0.02, release - ease))
                lo_d, hi_d = 0.0, 0.45 - 0.30 * k
            if self.t_start is None:
                self.t_start = now
            if was is False and self.holding and (self.backs or self.reds) and t >= resume - 0.1:
                self.duty = 0.12 + 0.25 * (1 - S)    # reeling again near the zone after letting go: start light
            if now - self.t_start < 1.2:                     # first moments: feel out the fish
                hi_d = min(hi_d, 0.6)
            self.duty = getattr(self, "duty", 0.7) + 0.6 * (v_goal - self.speed)
            self.duty = max(lo_d, min(hi_d, self.duty))
            if careful > 0:                                  # orange: slow, careful clicks
                self.duty = min(self.duty, 0.45 - 0.25 * careful if pred >= floor else 0.6)
        return self.holding

    def press(self, now, period=0.30):
        """Fast clicks: is the button down at this moment? Under ~12% = no press at all (a click always adds some
        tension), so letting go really means no reeling. Strong fish: quicker, shorter clicks (finer control)."""
        d = getattr(self, "duty", 0.0)
        S = getattr(self, "strength", 0.0)
        period = period - 0.10 * S
        if not self.holding or d < 0.12:
            down = False
        elif d >= 0.95:
            down = True
        else:
            # click rhythm: a phase that runs 0 -> 1 once per period (robust to a changing period / frame rate)
            last = getattr(self, "_pt", None)
            step_ = 0.0 if last is None else max(0.0, min(0.2, now - last))
            self._phase = (getattr(self, "_phase", 0.0) + step_ / period) % 1.0
            longest = 0.16 - 0.09 * S                       # never one long press on a big fish
            on = min(longest, max(0.06 - 0.03 * S, d * period)) / period
            down = self._phase < on
        self._pt = now
        self._down = down
        self.presses = getattr(self, "presses", [])[-120:] + [(now, down)]
        return down

    def escaped(self):
        """(the memory learns per rod - see FishMemory.fight_done)"""

    def landed(self):
        """(the memory learns per rod - see FishMemory.fight_done)"""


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


ITEM_LIST = ["Box of Batteries", "PVC Pipe", "Tape", "Fertilizer"]
# The inventory grid, measured on the game's inventory window (2026-11-27), as fractions of the width of the blue
# 'INVENTORY' header bar: left inset, tile size, tile spacing, top of the first row below the bar, columns.
INV_GRID = (0.029, 0.224, 0.2348, 0.1418, 4)


def inv_header_bar(img, text_box):
    """The blue 'INVENTORY' header bar (x0, y0, x1, y1) around its title text (image pixels), or None."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = (int(round(v)) for v in text_box)
    yc, xr = max(0, min(H - 1, (y0 + y1) // 2)), max(0, x0 - 3)
    ref = img[yc, xr].astype(int)
    if not (ref[2] - ref[0] > 20):                       # the bar is blue
        return None

    def near(p):
        return int(np.abs(p.astype(int) - ref).max()) < 20
    L = xr
    while L > 0 and near(img[yc, L - 1]):
        L -= 1
    R = min(W - 1, x1 + 3)
    while R < W - 1 and (near(img[yc, R + 1]) or near(img[yc, min(W - 1, R + 3)])):
        R += 1
    T = yc
    while T > 0 and near(img[T - 1, xr]):
        T -= 1
    B = yc
    while B < H - 1 and near(img[B + 1, xr]):
        B += 1
    if R - L < (x1 - x0) * 3 or B - T < 4:
        return None
    return L, T, R, B


def tile_icon(img, box):
    """
    Fingerprint of the item in an inventory tile, or None for an empty spot:
    {"h": colour histogram of the icon's pixels, "a": icon area, "e": how elongated, "l": how long}. The number
    corner (top right: '3.5', '20/20') is left out, so copies with different amounts/uses still match, and the
    tiles are see-through (scenery shows behind them), so only the icon's own bright/colourful pixels are used.
    """
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    s = x1 - x0
    cell = img[max(0, y0):y1, max(0, x0):x1, :3].astype(np.int16)
    if cell.shape[0] < 12 or cell.shape[1] < 12:
        return None
    m = np.ones(cell.shape[:2], bool)
    m[:int(s * 0.42), int(s * 0.38):] = False                   # number corner
    e = max(1, int(s * 0.06))
    m[:e, :] = m[-e:, :] = False
    m[:, :e] = m[:, -e:] = False
    mx, mn = cell.max(axis=2), cell.min(axis=2)
    icon = ((mx > 110) | ((mx - mn) > 60)) & m
    area = float(icon.mean())
    if area < 0.03:                                              # nothing drawn here: empty spot
        return None
    px = cell[icon]
    q = np.clip(px, 0, 255) // 64
    h = np.bincount(q[:, 0] * 16 + q[:, 1] * 4 + q[:, 2], minlength=64).astype(np.float64)
    h /= max(1.0, h.sum())
    ys, xs = np.nonzero(icon)
    ev = np.sort(np.linalg.eigvalsh(np.cov(np.vstack([xs, ys])))) if len(xs) > 3 else np.array([1.0, 1.0])
    return {"h": [round(float(v), 3) for v in h], "a": round(area, 4),
            "e": round(float((ev[1] / max(ev[0], 1e-6)) ** 0.5), 3), "l": round(float(np.sqrt(max(ev[1], 0)) / s), 4)}


def same_icon(a, b):
    """
    Same item? Measured on real inventory screens (2026-11-27): copies match in colour mix (0.94+) and shape;
    different items differ in colour (fuel can / pipe / box / batteries / fertilizer: 0.11 or less) or, for two
    grey items, in shape (a square sheet vs a long strip: elongation 1.1-1.4 vs 2.2, area 0.15 vs 0.21).
    """
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    try:
        hist = float(np.minimum(np.asarray(a["h"]), np.asarray(b["h"])).sum())
        if hist < 0.85:
            return False
        if abs(a["a"] - b["a"]) > 0.035 or abs(a["l"] - b["l"]) > 0.03:
            return False
        return max(a["e"], b["e"]) / max(0.5, min(a["e"], b["e"])) < 1.35
    except (KeyError, TypeError, ValueError):
        return False


def tile_value(lines, box):
    """The number shown on a tile ('20/20' -> 1.0, '8/20' -> 0.4, '3.5' -> 3.5), or None. Higher = better copy."""
    for t, b in lines:
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if not (box[0] <= cx <= box[2] and box[1] <= cy <= box[3]):
            continue
        m = re.search(r"(\d+)\s*/\s*(\d+)", t or "")
        if m and int(m.group(2)):
            return int(m.group(1)) / int(m.group(2))
        m = re.search(r"\d+(?:[.,]\d+)?", t or "")
        if m:
            return float(m.group(0).replace(",", "."))
    return None


def inventory_tiles(img, bar, bottom=None, rows=8):
    """[(box, icon)] for every occupied tile in the inventory grid (image pixels), top-left first."""
    L, T, R, B = bar
    bw = R - L
    inset, size, pitch, top, cols = INV_GRID
    out = []
    for r in range(rows):
        y0 = T + top * bw + r * pitch * bw
        if (bottom is not None and y0 + size * bw > bottom) or y0 + size * bw > img.shape[0]:
            break
        for c in range(cols):
            x0 = L + inset * bw + c * pitch * bw
            box = (x0, y0, x0 + size * bw, y0 + size * bw)
            if box[2] > img.shape[1]:
                continue
            v = tile_icon(img, box)
            if v is not None:
                out.append((box, v))
    return out
_DIGITS = str.maketrans({"O": "0", "o": "0", "D": "0", "Q": "0", "l": "1", "I": "1", "|": "1", "i": "1", "!": "1",
                         "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2", "G": "6", "g": "9"})


def rod_look_vec(img, box):
    """A small picture (12x12, colour) of the rod's hotbar slot around its name label `box` (image pixels) - what
    'equipped' looks like is learned from these. None if the box is off the picture."""
    from PIL import Image as _I
    x0, y0, x1, y1 = (int(v) for v in box)
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    X0, X1 = max(0, x0 - w // 4), min(img.shape[1], x1 + w // 4)
    Y0, Y1 = max(0, y0 - 3 * h), min(img.shape[0], y1 + h)
    if X1 - X0 < 6 or Y1 - Y0 < 6:
        return None
    crop = _I.fromarray(np.ascontiguousarray(img[Y0:Y1, X0:X1, :3])).resize((12, 12), _I.BILINEAR)
    return np.asarray(crop, dtype=np.uint8).reshape(-1).tolist()


def rod_in_hand_from(vec, eq, ne):
    """
    'yes' / 'no' / None (can't tell yet) by comparing the rod slot's look with looks learned while it was in hand
    (eq) and - if you taught it - while it wasn't (ne). Without 'not in hand' examples it only says 'no' when the
    slot looks clearly different from every 'in hand' look (and only after 5 of those were learned).
    """
    if vec is None or not eq:
        return None
    v = np.asarray(vec, dtype=np.float32)

    def dist(samples):
        return min(float(np.abs(v - np.asarray(x, dtype=np.float32)).mean()) / 255 for x in samples)
    d_eq = dist(eq)
    if ne:
        d_ne = dist(ne)
        if abs(d_eq - d_ne) < 0.01:
            return None
        return "yes" if d_eq < d_ne else "no"
    if len(eq) < 5:
        return None
    E = [np.asarray(x, dtype=np.float32) for x in eq[-12:]]
    spread = sorted(float(np.abs(a - b).mean()) / 255 for i, a in enumerate(E) for b in E[i + 1:])
    typical = spread[len(spread) // 2] if spread else 0.02
    return "yes" if d_eq <= max(0.06, typical * 3) else "no"


def rod_in_hand_text(lines, prefer_max=None):
    """
    From the hotbar text: when the rod is in your hand the game shows its name ('Master Fishing Rod') ABOVE its
    slot (and makes the slot bigger); not in hand, the slot just shows '1  942/1000'. Returns 'yes' / 'no' /
    'none' (no rod in the hotbar - other items are) / None (nothing readable). Measured on 2026-11-27 screens.
    """
    _n, cur, _mx, dbox = parse_uses(lines, prefer_max)
    if prefer_max and _mx is not None and _mx != prefer_max and not any("rod" in (t or "").lower() for t, _ in lines):
        dbox = None                                      # only other items' uses on the hotbar: the rod isn't there
    label = next((b for t, b in lines if "rod" in (t or "").lower() and not re.search(r"\d+\s*/\s*\d+", t)), None)
    if label is not None and (dbox is None or label[3] <= dbox[1] + 2):
        return "yes"
    if dbox is not None:
        return "no"
    return "none" if len(lines) >= 2 else None


def parse_uses(lines, prefer_max=None):
    """
    The fishing rod's uses left from the hotbar text, e.g. '80/100' -> (80, 100, box).
    Letters the text recognition puts in place of digits are fixed ('8O/1OO' -> 80/100). When several 'a/b'
    numbers are on the hotbar, the one closest to the rod's name wins (the rod's own slot), else the leftmost.
    Returns (name, uses, max, box) - name/uses may be None.
    """
    name, nbox = None, None
    for t, b in lines:
        if "rod" in (t or "").lower():
            name, nbox = t.strip()[:40], b
            break
    cands = []
    for t, b in lines:
        raw = (t or "").strip()
        m = re.search(r"([0-9OoDQlIi|!SsBZzGg]{1,4})\s*[/\\]\s*([0-9OoDQlIi|!SsBZzGg]{1,4})", raw)
        if not m:
            continue
        a, c = m.group(1).translate(_DIGITS), m.group(2).translate(_DIGITS)
        if not (a.isdigit() and c.isdigit()):
            continue
        cur, mx = int(a), int(c)
        if cur > mx and len(a) > 1 and int(a[1:]) <= mx:
            cur = int(a[1:])                            # the slot number got glued on: '1942/1000' = 942/1000
        if not 0 < mx <= 5000 or cur > mx * 1.02 + 1:
            continue
        if re.search(r"units?", raw, re.I):
            continue                                    # inventory space, not the rod
        d = abs((b[0] + b[2]) / 2 - (nbox[0] + nbox[2]) / 2) + abs(b[1] - nbox[1]) * 0.5 if nbox else b[0]
        cands.append((d, cur, mx, b))
    if not cands:
        return name, None, None, None
    if nbox is None:
        # no name label (the rod isn't in hand): other items in the hotbar show uses too ('20/20', '2/30') - take
        # the one with the rod's own maximum (remembered when the label was seen), else the biggest maximum
        same = [c for c in cands if prefer_max and c[2] == prefer_max]
        _d, cur, mx, b = same[0] if same else max(cands, key=lambda q: (q[2], -q[0]))
        return name, min(cur, mx), mx, b
    _d, cur, mx, b = min(cands, key=lambda q: q[0])
    return name, min(cur, mx), mx, b



def catch_note(ins):
    """One line about a catch from FishMemory.catch_insight(): 'A 1-in-37 catch (2.7%) · heavier than 82% of your
    Bullsharks · Rare+ this session: 4 vs 2.1 expected - lucky (top 9%)'."""
    if not ins:
        return ""
    bits = []
    if ins.get("first"):
        bits.append("Your first one on record!")
    elif ins.get("one_in"):
        bits.append(f"A 1-in-{ins['one_in']:,} catch ({ins['p'] * 100:.1f}%)")
    if ins.get("record"):
        bits.append(f"your heaviest {ins['species']} yet (of {ins['of']})")
    elif ins.get("weight_pct") is not None and ins.get("of", 0) >= 4:
        bits.append(f"heavier than {ins['weight_pct']}% of your {ins['species']}")
    lk = ins.get("luck")
    if lk and lk.get("expected"):
        mood = ("lucky" if lk["p_this_good"] <= 0.2 else "unlucky" if lk["rare_plus"] < lk["expected"] * 0.6
                else "about as expected")
        bits.append(f"Rare+ this session: {lk['rare_plus']} vs {lk['expected']} expected - {mood}"
                    + (f" (top {lk['p_this_good'] * 100:.0f}%)" if mood == "lucky" else ""))
    return " · ".join(bits)


def rod_slot(lines, prefer_max=None):
    """
    The hotbar slot number of the fishing rod (the small '1' left of its '910/1000'), or None if it can't be told
    for sure - the app then never presses a number (pressing the wrong one would take out another item).
    """
    _name, cur, mx, b = parse_uses(lines, prefer_max)
    if b is None:
        return None
    h = max(6, b[3] - b[1])
    for t, bb in lines:                               # '1910/1000': the slot number glued on
        raw = (t or "").strip()
        if bb == b:
            m = re.match(r"^([1-9])\s*([0-9]{1,4})\s*/", raw)
            if m and int(m.group(2)) == cur:
                return int(m.group(1))
    best = None
    for t, bb in lines:
        raw = (t or "").strip().translate(str.maketrans("lI|i", "1111"))
        if not re.fullmatch(r"[1-9]", raw):
            continue
        cy, by = (bb[1] + bb[3]) / 2, (b[1] + b[3]) / 2
        gap = b[0] - bb[2]
        if abs(cy - by) <= h * 1.2 and -h * 0.3 <= gap <= h * 4:
            if best is None or gap < best[0]:
                best = (gap, int(raw))
    return best[1] if best else None


def _nm(t):
    return re.sub(r"[^a-z]", "", (t or "").lower())


def find_named_items(lines, names):
    """
    Items like 'Box of Batteries', 'PVC Pipe', 'Tape', 'Fertilizer' in the inventory / hotbar text, from their labels.
    Returns {item: [(box, stack)]} - stack = the count shown on the tile ('x3', '3x'), 1 if none.
    Reads misread letters too ('B0x of Naiis'), but a label has to match the WHOLE item name (so 'Tape' isn't found
    inside 'Duct Tape Roll' ... unless that's what you put on the list).
    """
    import difflib
    out = {}
    targets = [(n, _nm(n)) for n in names if _nm(n)]
    for t, b in lines:
        raw = (t or "").strip()
        stack, keep = 1, []
        for tok in raw.split():                     # a count is its own word: 'x3', '3x', '×3' or '3'
            m = re.fullmatch(r"[xX×](\d{1,3})|(\d{1,3})[xX×]|(\d{1,3})", tok)
            if m:
                stack = max(stack, int(next(g for g in m.groups() if g)))
            else:
                keep.append(tok)
        txt = _nm(" ".join(keep))
        if len(txt) < 3:
            continue
        best, score = None, 0.0
        for name, n in targets:
            r = difflib.SequenceMatcher(None, n, txt).ratio()
            if r > score:
                best, score = name, r
        need = 0.86 if len(_nm(best or "")) <= 5 else 0.8           # short names must match closely
        if best and score >= need:
            if not any(abs(b[0] - c[0]) < 8 and abs(b[1] - c[1]) < 8 for c, _ in out.get(best, [])):
                out.setdefault(best, []).append((b, max(1, stack)))
    return out


def tip_matches_weight(tip_lines, static_lines, name, box, weight):
    """
    Does the pop-up belong to the fish with this weight? Looks for a weight near the name (in the name itself like
    '... (0.7lb)' or on a line just below it). No weight shown = can't tell = fine; a DIFFERENT weight = it's the
    pop-up of another fish (still on screen from the last one) - don't trust it.
    """
    try:
        want = float(weight)
    except (TypeError, ValueError):
        return True
    h = max(8, box[3] - box[1])
    seen = []
    for t, b in tip_lines:
        if any(t.strip() == s.strip() and abs(b[1] - sb[1]) < 15 for s, sb in static_lines):
            continue                                    # (labels that were on screen before hovering)
        near = t == name or (abs(b[1] - box[1]) < h * 4 and abs(b[0] - box[0]) < h * 12)
        if not near:
            continue
        for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*[lI1|]\s*[bB8]", t):
            try:
                seen.append(float(m.group(1).replace(",", ".")))
            except ValueError:
                pass
    return not seen or any(abs(v - want) < 0.051 for v in seen)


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
    # ---------------------------------------------------------------- manual mode: you play, it learns
    def start_manual(self):
        """Manual mode: a session runs (code, dashboard, phone alerts, stats) but YOU do everything - the app
        presses nothing. It watches your casts and fights and learns from them."""
        if self.running:
            self.stop_fishing("Switched to manual mode")
        self.manual, self.state = True, "MANUAL"
        self.started = self.started or time.time()
        self._run_t = time.time()
        self._m = {"cast": None, "press": None, "fight": None, "vis": 0, "gone": None}
        self.status = "Manual mode: you're in control - cast and reel, the app is learning"
        self.io.reel(False)
        self.io.ensure_session()

    def stop_manual(self, why="Manual mode off"):
        if getattr(self, "manual", False) and self.memory and getattr(self, "_run_t", None):
            self.memory.add_time(time.time() - self._run_t)
            self.memory.save()
        self.manual = False
        self.state, self.status = "IDLE", why

    @staticmethod
    def nearest_hold(seconds):
        from fish_memory import HOLDS
        return min(HOLDS, key=lambda h: abs(h - seconds))

    def manual_tick(self, now, cfg):
        """
        Watch you fish (presses nothing):
          - a press-and-release of the reel button with no fishing panel = a cast: how long you held it and where
            you aimed; the time until the panel shows = how good that cast was (casting memory)
          - the fight: the tension and when you hold the button (reeling memory: your catches teach the zones,
            escapes at the red line make it more careful); how hard the fish pulls (big-fish memory)
          - the result from the 'Caught Fish' notification: catches, escapes, stats, phone alerts
        """
        m = self._m
        pn = self.panel
        fast = pn.get("visible") or m["press"] is not None
        if now - getattr(self, "_peek_t", 0) < (0.03 if fast else 0.15):
            return
        self._peek_t = now
        pn = self.panel = read_panel(self.io.grab_panel(), self.cache)
        try:
            down = self.io.reel_down() if hasattr(self.io, "reel_down") else self.io.mouse_down()
        except Exception:
            down = False
        if getattr(self, "_run_t", None) and now - self._run_t > 60 and self.memory:     # fishing time
            self.memory.add_time(now - self._run_t)
            self._run_t = now
        m["vis"] = m["vis"] + 1 if pn.get("visible") else 0
        if m["fight"] is None:
            # ---- casting: press ... release with no panel
            if down and m["press"] is None:
                m["press"] = (now, self.io.cursor_aim() if hasattr(self.io, "cursor_aim") else "middle")
            elif not down and m["press"] is not None:
                held = now - m["press"][0]
                if 0.12 <= held <= 4.0:
                    prev = m["cast"]
                    if prev and self.memory and now - prev[2] > 8:           # recast without a bite
                        self.memory.cast_result(prev[0], prev[1], now - prev[2], False)
                    m["cast"] = (self.nearest_hold(held), m["press"][1], now)
                    self.status = f"Manual: you cast ({held:.1f}s, {m['press'][1]}) - waiting for a bite"
                m["press"] = None
            if m["vis"] >= 3:                                                 # a bite: the fight starts
                c = m["cast"]
                if c and self.memory:
                    self.memory.cast_result(c[0], c[1], now - c[2], True)
                obs = Reeler()
                if self.memory:
                    obs.configure(*self.memory.fight_params(self.rod))
                obs.reset()
                m["fight"] = {"t0": now, "pts": [], "prog": 0.0, "obs": obs}
                m["cast"], m["press"], m["gone"] = None, None, None
                self.state = "MANUAL_REEL"
                self.io.event("Fish on!", "A fish is on the line (you're reeling).", quiet=True)
            return
        # ---- the fight: record it
        f = m["fight"]
        if pn.get("visible"):
            m["gone"] = None
            f["pts"].append((round(now - f["t0"], 3), round(float(pn.get("tension", 0)), 3), bool(down)))
            f["pts"] = f["pts"][-6000:]
            f["prog"] = max(f["prog"], float(pn.get("progress", 0)))
            f["obs"]._down = bool(down)
            f["obs"].step(pn, now)                                            # (only to measure the fight)
            self.status = (f"Manual: you're reeling - progress {pn['progress'] * 100:.0f}%, "
                           f"tension {pn['tension'] * 100:.0f}%" + {"warn": " (orange)", "run": " (RED)"}.get(
                               pn.get("mood"), ""))
            return
        m["gone"] = m["gone"] or now
        if now - m["gone"] < 0.8:
            return
        # ---- the fight ended: what happened, and learn from it
        m["fight"], self.state = None, "MANUAL"
        name = self.io.read_catch() if hasattr(self.io, "read_catch") else None
        landed = f["prog"] >= 0.9 or name is not None
        stats = f["obs"].stats()
        lesson = None
        if self.memory:
            try:
                self.memory.add_result(landed)
                if getattr(self, "_run_t", None):          # fishing time up to this catch (accurate gaps)
                    self.memory.add_time(now - self._run_t)
                    self._run_t = now
                lesson = self.memory.learn_manual_fight(self.rod, f["pts"], landed)
                if landed and name:
                    self.memory.caught(name)
                    self.memory.note_pull(name, stats.get("push"))
                if hasattr(self.io, "log_fight"):
                    self.io.log_fight(landed, dict(stats, manual=True), lesson)
            except Exception as e:  # noqa: BLE001
                lesson = f"(couldn't learn from this fight: {e})"
        self.lesson = lesson or getattr(self, "lesson", None)
        self.manual_fights = getattr(self, "manual_fights", 0) + 1
        if landed:
            self.caught_t = now
            self.caught += 1
            self.last_fish = name
            self.confirmed = getattr(self, "confirmed", 0) + (1 if name else 0)
            self.io.catch_popup(name)
            try:
                keep = self.memory.keep(name, cfg.get("keep_fish", []), record=False) if (self.memory and name) else None
                self.io.add_catch(name, keep)
            except Exception:
                pass
            self.io.event("Fish caught", f"You landed {name or 'a fish'} (manual). Total this session: {self.caught}.",
                          priority=4)
            if self.memory and name and self.memory.keep(name, cfg.get("keep_fish", []), record=False):
                note = self.memory.gap_note(name, cfg.get("keep_fish", []))
                self.io.event("Keeper caught!", f"{self.memory.species_of(name)} is on your keep list."
                              + (f" That's your {note}." if note else ""), priority=4)
        else:
            self.escaped += 1
            self.io.event("Fish escaped", f"A fish got away. Escapes: {self.escaped}.", quiet=True)
        self.status = ("Manual: " + ("caught " + (name or "a fish") + "!" if landed else "it got away")
                       + (f" - learned: {lesson}" if lesson else " - cast again when you're ready"))

    def start_fishing(self):
        if getattr(self, "manual", False):
            self.stop_manual("Switched to automatic fishing")
        self.running, self.state, self.started = True, "CASTING", self.started or time.time()
        self._boat_full = False                     # check the boat again (you may have emptied it)
        self._rod_no, self._rod_chk_t = 0, 0         # check the rod is in hand before the first cast
        self._run_t = time.time()
        self.status = "Fishing"
        self.io.ensure_session()                    # phone alerts need a session: start one if needed
        try:
            st = self.io.read_rod_state() if hasattr(self.io, "read_rod_state") else None
            if st:
                self.rod = st[0] or self.rod
                if self.memory and st[1] is not None:
                    c, m, per, left, ok = self.memory.rod_uses(self.rod, st[1], st[2])
                    if ok:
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
            if busy:                                   # frame time: the look-ahead must cover it
                dt = time.time() - t0
                self.frame_dt = dt if not getattr(self, "frame_dt", None) else self.frame_dt * 0.9 + dt * 0.1
            if self.running:
                hot = busy and (self.panel.get("tension", 0) >= 0.4 or self.panel.get("mood") in ("warn", "run"))
                # reeling: as fast as the Mac can read when it's high / red, 60x a second otherwise; ~7x waiting
                # (a tiny 3 ms pause even when hot: lets the window and key presses keep up)
                idle = 0.003 if hot else 1 / 60 if busy else 0.15
            else:
                idle = 0.05 if self.panel.get("visible") else 0.6   # watching you reel by hand
            time.sleep(max(0.0, idle - (time.time() - t0)))

    def watch_water(self, now, cfg):
        """
        Overboard watch, about once a second while fishing (or in manual mode): fell in the water -> stop
        fishing (and any walk to the boat storage), alert you; back on a boat -> tell you (and start again if you
        chose that). It learns what 'on a boat' looks like while you reel / just caught a fish, so it fits any boat.
        """
        if not cfg.get("water_watch", True) or not hasattr(self.io, "water_reading"):
            return
        if now - getattr(self, "_water_t", 0) < 1.0:
            return
        self._water_t = now
        if getattr(self, "water", None) is None:
            import water as _w
            store = self.memory.data.setdefault("water", {}) if self.memory else {}
            self.water = _w.WaterWatch(store)
        f = self.io.water_reading()
        if f is None:
            return
        sure_on_boat = self.state in ("REELING", "MANUAL_REEL") or now - getattr(self, "caught_t", 0) < 4
        if sure_on_boat and not self.water.in_water and not self.water.looks_like_water(f):
            self.water.learn_on_boat(f)                  # (never learns from a reading that looks like water)
        change = self.water.update(f)
        if change == "fell_in":
            self.overboard_t = now
            self.io.water_reading(save_debug=True)
            was = self.running
            self._boat_abort = True
            if self.running:
                self.stop_fishing("You're in the water - stopped fishing")
            self.io.event("Overboard!", "You fell in the water" + (" - fishing stopped." if was else ".")
                          + " Get back on your boat.", priority=5)
            self._resume_after_water = was and cfg.get("water_resume", False)
            self.status = "You're in the water! Get back on your boat."
        elif change == "back_on_boat":
            mins = (now - getattr(self, "overboard_t", now)) / 60
            self._boat_abort = False
            self.io.event("Back on the boat", f"You're back on a boat (in the water {mins:.1f} min).", quiet=True)
            self.status = "Back on the boat"
            if getattr(self, "_resume_after_water", False):
                self._resume_after_water = False
                self.start_fishing()

    def _still_dry(self):
        """For long actions (walking to the boat storage): keep checking for falling in the water."""
        try:
            self.watch_water(time.time(), self.app.cfg)
        except Exception:  # noqa: BLE001
            pass
        return self.running and not getattr(self, "_boat_abort", False)

    def tick(self, now):
        cfg = self.app.cfg
        wet = getattr(getattr(self, "water", None), "in_water", False)
        if self.running or getattr(self, "manual", False) or wet:      # (keeps watching until you're back on)
            try:
                self.watch_water(now, cfg)
            except Exception:  # noqa: BLE001 - the watch must never stop the fishing
                pass
        if getattr(self, "manual", False):
            self.manual_tick(now, cfg)
            return
        if not self.running:
            # still watch so the Fishing page can show whether the panel is seen - and while YOU reel by hand,
            # learn the tension where you let go and press again
            fast = self.panel.get("visible")
            if now - getattr(self, "_peek_t", 0) > (0.06 if fast else 1.2):
                self._peek_t = now
                self.panel = read_panel(self.io.grab_panel(), self.cache)
                self.watch_manual(now, cfg)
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
                if self.memory:
                    self.reel.configure(*self.memory.fight_params(self.rod))
                self.reel.reset()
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
            fdt = getattr(self, "frame_dt", None)
            if fdt:
                self.reel.lead = max(self.reel.lead, 2.0 * fdt + 0.08)
            hold = self.reel.step(st, now)
            if cfg.get("reel_style", "Fast clicks") == "Fast clicks":
                hold = self.reel.press(now)            # ~3 presses a second; none at all while backing off
            self.io.reel(hold)
            if getattr(self, "_dead_warned", False):
                self.status = "The bars aren't moving - is Roblox focused? Try another 'Reel with' button."
                return
            self.status = (f"Reeling - progress {st['progress'] * 100:.0f}%, tension {st['tension'] * 100:.0f}%"
                           + ({"warn": " (orange - about to run: reeling slowly)",
                               "run": " (RED - it's running: letting go until it's green and under 40%)"}.get(
                               st["mood"]) or (" (waiting for green, under 40%)" if self.reel.red_hold else None)
                           or (f" (letting go until {self.reel.resume_at * 100:.0f}%)"
                                               if getattr(self.reel, "backing", False) else
                                               " (easing off)" if st["tension"] >= self.reel.ease else "")))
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
                try:                                   # learning must never stop the fishing
                    for ov in self.reel.overshoots:
                        self.memory.learn_overshoot(self.rod, float(ov))
                    self.lesson = self.memory.fight_done(self.rod, landed, now - getattr(self, "fight_t", now),
                                                         float(self.reel.peak), self.reel.stats())
                    if hasattr(self.io, "log_fight"):
                        self.io.log_fight(landed, self.reel.stats(), self.lesson)
                except Exception as e:  # noqa: BLE001
                    self.lesson = f"(couldn't learn from this fight: {e})"
            if landed:
                self.caught_t = now
                self.caught += 1
                self.reel.landed()
                self.last_fish = name                # "Large Uncommon Weakfish (3.3lb)" or None (couldn't read)
                self.confirmed = getattr(self, "confirmed", 0) + (1 if name else 0)
                if self.memory:
                    try:
                        self.memory.caught(name)
                        self.memory.note_pull(name, self.reel.stats().get("push"))
                    except Exception:  # noqa: BLE001
                        pass
                self.state, self.status = "CAUGHT", "Caught " + (name or "a fish") + "!"
                self.io.catch_popup(name)
                try:
                    keep = self.memory.keep(name, cfg.get("keep_fish", []), record=False) if (self.memory and name) else None
                    self.io.add_catch(name, keep)
                except Exception:
                    pass
                extra = ""
                try:
                    ins = self.memory.catch_insight() if (self.memory and name) else None
                    self.last_insight = ins
                    extra = catch_note(ins)
                except Exception:  # noqa: BLE001
                    pass
                self.io.event("Fish caught", f"You landed {name or 'a fish'}. Total this session: {self.caught}."
                              + (f" {extra}" if extra else ""), priority=4)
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
                if self.last_fish and hasattr(self.io, "rod_in_hand"):
                    try:                                 # it just caught a fish: the rod IS in hand - learn that look
                        self.io.rod_in_hand(learn=True, reuse=True)
                        self._rod_seen = True
                    except Exception:  # noqa: BLE001
                        pass
            if now - self._after_t > cfg.get("fish_pause", 2.0):
                self.state = "CASTING"
            return
        if self.state == "WAIT_ROD":
            if now - getattr(self, "_rod_chk_t", 0) >= 3:
                self._rod_chk_t = now
                st = self.io.rod_in_hand() if hasattr(self.io, "rod_in_hand") else None
                if st != "no" and st != "none":
                    self._equip_tried = False
                    self.io.event("Rod back in hand", "Your fishing rod is equipped again - fishing.", quiet=True)
                    self.state, self._rod_no = "CASTING", 0
            return
        if self.state == "CASTING" and cfg.get("rod_wait", True) and hasattr(self.io, "rod_in_hand") and \
                now - getattr(self, "_rod_chk_t", 0) >= 15:
            # don't cast without the rod in your hands (checked every 15 s, and twice before deciding)
            self._rod_chk_t = now
            st = self.io.rod_in_hand()
            self._rod_no = getattr(self, "_rod_no", 0) + 1 if st in ("no", "none") else 0
            if st == "yes":
                self._rod_seen = True
                self._equip_tried = False
            if self._rod_no == 1:
                self._rod_chk_t = now - 14                 # look again in a second
                return
            if self._rod_no >= 2 and st == "no" and cfg.get("rod_equip", True) and hasattr(self.io, "equip_rod") \
                    and not getattr(self, "_equip_tried", False):
                self._equip_tried = True                   # one press per time it's put away (a 2nd would unequip)
                self.status = "Putting the fishing rod back in your hands"
                if self.io.equip_rod():
                    self._rod_no, self._rod_seen = 0, True
                    self.io.event("Rod equipped", "Your fishing rod was put away - the app put it back in your "
                                  "hands (its own hotbar slot) and carries on.", quiet=True)
                    return
            if self._rod_no >= 2:
                what = "isn't in your hotbar" if st == "none" else "isn't in your hands"
                if getattr(self, "_rod_seen", False):
                    self.io.event("Rod unequipped", f"Your fishing rod was unequipped - it {what}. Fishing paused "
                                  "until you equip it.", priority=4)
                else:
                    self.io.event("Equip your rod", f"Your fishing rod {what}. Fishing starts once it's equipped.",
                                  priority=3)
                self._rod_seen = False
                self.state, self.status = "WAIT_ROD", f"Waiting - the fishing rod {what} (equip it)"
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
        """Read the rod's uses left from the hotbar (e.g. '80/100'), learn uses per catch, warn when it's low.
        A surprising number is read again straight away before it's believed."""
        if not self.memory or not hasattr(self.io, "read_rod_state"):
            return
        st = self.io.read_rod_state()
        if not st or st[1] is None:
            return
        name, cur, mx = st
        self.rod = name or self.rod
        res = self.memory.rod_uses(self.rod, cur, mx)
        if not res[4]:                                  # didn't make sense: look again
            st2 = self.io.read_rod_state()
            if st2 and st2[1] == cur and st2[2] == mx:
                res = self.memory.rod_uses(self.rod, cur, mx, confirm=True)
            if not res[4]:
                return                                  # misread: keep the last good reading
        cur, mx, per, left, _ok = res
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

    def watch_manual(self, now, cfg):
        """
        You're fishing by hand (app not fishing, panel on screen): record the whole fight - tension and whether
        you hold the reel button (mouse, or Space / E if that's your reel button) - and when it ends, learn from
        it: your catches teach this rod's zones; your escapes at the red line make it more careful.
        """
        pn = self.panel
        trace = getattr(self, "_manual", None)
        if pn.get("visible"):
            try:
                down = self.io.reel_down() if hasattr(self.io, "reel_down") else self.io.mouse_down()
            except Exception:
                down = False
            if trace is None:
                trace = self._manual = {"t0": now, "pts": [], "prog": 0.0}
            trace["pts"].append((round(now - trace["t0"], 3), round(pn.get("tension", 0), 3), bool(down)))
            trace["pts"] = trace["pts"][-4000:]
            trace["prog"] = max(trace["prog"], pn.get("progress", 0))
            trace["gone"] = None
            prev = getattr(self, "_hand", None)
            if self.memory and prev is not None and down != prev and pn.get("tension", 0) > 0.05:
                self.memory.learn_manual("press" if down else "release", pn["tension"])
            self._hand = down
            return
        self._hand = None
        if trace is None:
            return
        trace["gone"] = trace.get("gone") or now
        if now - trace["gone"] < 0.8:
            return
        self._manual = None
        if len(trace["pts"]) < 15 or not self.memory:
            return
        landed = trace["prog"] >= 0.9
        if not landed and hasattr(self.io, "read_catch"):
            try:
                landed = self.io.read_catch() is not None
            except Exception:
                pass
        lesson = self.memory.learn_manual_fight(self.rod, trace["pts"], landed)
        if lesson:
            self.lesson = lesson
            self.status = "Watched you fish: " + lesson
            if hasattr(self.io, "log_fight"):
                self.io.log_fight(landed, {"manual": True, "peak": max(t for _, t, _ in trace["pts"])}, lesson)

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
            note = self.memory.gap_note(self.last_fish, keep_words)
            self.io.event("Keeper caught!", f"{sp} is on your keep list - kept it." + (f" That's your {note}."
                                                                                    if note else ""), priority=4)
            # (still sort the rest: other fish in the inventory may need dropping - known ones cost nothing)
        self.status = "Sorting the inventory" if drop else "Checking inventory space"
        if hasattr(self.io, "manage_inventory"):
            m = re.search(r"\(\s*([\d.,]+)\s*lb", self.last_fish or "", re.I)
            weight = m.group(1).replace(",", ".") if m else None
            # every fish is checked each time; ones it already knows (the new one: from the catch notification)
            # are judged at once without pointing at them
            items = cfg.get("keep_one_list", ITEM_LIST) if cfg.get("keep_one_items", True) else None
            try:
                res = self.io.manage_inventory(
                    (lambda n, record=True: self.memory.keep(n, keep_words, record=record)) if drop else None,
                    weight=weight, name=self.last_fish, keep_one=items)
            except TypeError:                                   # (test stand-ins without the item reader)
                res = self.io.manage_inventory(
                    (lambda n, record=True: self.memory.keep(n, keep_words, record=record)) if drop else None,
                    weight=weight, name=self.last_fish)
            got = res.get("units")
            for n in res.get("dropped", []):
                self.dropped = getattr(self, "dropped", 0) + 1
                self.io.event("Dropped", f"Dropped {self.memory.species_of(n) or n} (not on your keep list).",
                              quiet=True)
            for n in res.get("items_dropped", []):
                self.io.event("Dropped a duplicate", f"Dropped an extra {n} (keeping one).", quiet=True)
            if res.get("items_note") and getattr(self, "_items_noted", None) != res["items_note"]:
                self._items_noted = res["items_note"]
                self.io.event("Duplicate items", res["items_note"], priority=3)
            self.items = res.get("items") or getattr(self, "items", {})
            for n in res.get("failed", []):
                self.io.event("Couldn't drop", f"Tried to drop {self.memory.species_of(n) or n} but it's still "
                              "there. Details: logs/inventory.log.", priority=3)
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
        if hasattr(self.io, "store_on_boat") and mode != "Off" and not getattr(self, "_boat_full", False) and \
                self.boat_trip_due(cfg, mode, used, total, kept_new, res if hasattr(self.io, "manage_inventory") else {}):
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

    def boat_trip_due(self, cfg, mode, used, total, kept_new, res):
        """
        Should it walk to the boat storage now? Never with nothing to store. 'Smart' plans the trips: it learns how
        much space a catch takes and goes when the inventory would be full within about 2 more catches, when it's
        past your warning level, or when several keepers are waiting - so fewer walks, and never a full inventory.
        """
        everything = cfg.get("boat_store_what", "Keepers only") == "All fish"
        kept = res.get("kept") or []
        if everything:
            waiting = len(kept)
        else:
            kw = cfg.get("keep_fish", [])
            waiting = sum(1 for n in kept if self.memory and n and n != "?" and self.memory.keep(n, kw, record=False))
        waiting = max(waiting, 1 if kept_new else 0)
        # space per catch, learned from the inventory readings
        prev = getattr(self, "_inv_prev", None)
        if prev and used > prev[0] and self.caught > prev[1]:
            per = (used - prev[0]) / (self.caught - prev[1])
            old = getattr(self, "units_per_catch", None)
            self.units_per_catch = per if old is None else old * 0.7 + per * 0.3
        self._inv_prev = (used, self.caught)
        self.keepers_waiting = waiting
        if waiting == 0:
            return False                                 # nothing to take there: don't walk
        pct = used / max(1, total) * 100
        if used >= total:
            return True
        if mode == "After each keeper":
            return kept_new
        if mode.startswith("When inventory"):
            return pct >= cfg.get("inv_warn_pct", 85)
        per = max(0.5, getattr(self, "units_per_catch", None) or 2.0)
        catches_left = (total - used) / per
        self.trip_reason = ("almost full" if catches_left <= 2.2 else "past your warning level"
                            if pct >= cfg.get("inv_warn_pct", 85) else f"{waiting} keepers waiting")
        return catches_left <= 2.2 or pct >= cfg.get("inv_warn_pct", 85) or (waiting >= 6 and pct >= 40)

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
            res = self.io.store_on_boat(decide, still_ok=still_ok or self._still_dry)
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
                          "Details: logs/inventory.log.")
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

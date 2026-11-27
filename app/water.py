"""
Overboard watch: are you standing on a boat, or in the water?

Works with any boat - it doesn't learn what one boat looks like. It compares the colours right around your
character's feet with the colours of the open sea at the sides of the screen:
  - on a boat, the deck around your feet looks clearly different from the sea
  - in the water, the area around you looks just like the sea (and your legs are under it)
and it learns what "on a boat" looks like from moments you're certainly on one (reeling, just caught a fish), so
it adapts to whichever boat you use, day or night.
"""
import numpy as np

# where to look, as fractions of the Roblox window (your character is in the middle in third-person view)
FEET = ((0.38, 0.58, 0.45, 0.68), (0.55, 0.58, 0.62, 0.68))      # left / right of your legs
# open water at the sides (clear of the chat, player list and buttons) - high and at the height of your feet
SEA = ((0.05, 0.42, 0.22, 0.62), (0.78, 0.40, 0.86, 0.62), (0.13, 0.62, 0.30, 0.72), (0.66, 0.62, 0.84, 0.72))
BINS = 6


def _patch(z, box):
    H, W = z.shape[:2]
    x0, y0, x1, y1 = box
    return z[int(H * y0):int(H * y1), int(W * x0):int(W * x1)].reshape(-1, 3)


def _hist(px, scale):
    """Colour mix: a coarse 3-D histogram on a SHARED brightness scale (feet and sea compared fairly)."""
    px = px.astype(np.float32)
    q = np.clip(px / scale * (BINS - 0.01) / 1.15, 0, BINS - 1).astype(np.int32)
    idx = q[:, 0] * BINS * BINS + q[:, 1] * BINS + q[:, 2]
    h = np.bincount(idx, minlength=BINS ** 3).astype(np.float32)
    return h / max(1.0, h.sum())


def features(img):
    """img: the Roblox window as an RGB array (any size). Returns what the watch compares."""
    z = np.asarray(img)
    feet = np.vstack([_patch(z, b) for b in FEET])
    seas = [p for p in (_patch(z, b) for b in SEA) if p.size]
    if feet.size == 0 or not seas:
        return None
    both = np.vstack([feet] + seas).astype(np.float32).mean(axis=1)
    scale = max(8.0, float(np.percentile(both, 90)))              # (stretches night scenes, keeps them comparable)
    hf = _hist(feet, scale)
    # the sea's light changes across the screen (glare near the horizon): compare with each patch, keep the best
    sims = [float(np.minimum(hf, _hist(p, scale)).sum()) for p in seas]
    best = int(np.argmax(sims))
    sim = sims[best]                                               # 1 = the same colour mix as the sea
    sea = seas[best]
    f, s = feet.astype(np.float32).mean(axis=0), sea.astype(np.float32).mean(axis=0)
    tint = lambda m: float((m[2] - m[0]) / (m.mean() + 10.0))        # how blue (sea) vs grey (deck)
    H, W = z.shape[:2]
    tp = z[int(H * 0.14):int(H * 0.32), int(W * 0.25):int(W * 0.75)].reshape(-1, 3).astype(np.float32).mean(axis=0)
    return {"sim": round(sim, 3), "tint_feet": round(tint(f), 3), "tint_sea": round(tint(s), 3),
            # under the surface the whole view turns teal - even the top, where you'd see grey sky above water
            "top_tint": round(tint(tp), 3), "top_teal": round(float((tp[1] - tp[0]) / (tp.mean() + 10.0)), 3),
            "texture": round(float(feet.astype(np.float32).std(axis=0).mean()), 1),
            "dark": bool(s.mean() < 20), "feet_lum": round(float(f.mean()), 1), "sea_lum": round(float(s.mean()), 1)}


class WaterWatch:
    """Decides 'in the water' from a few readings in a row (one odd frame - a wave, the camera - doesn't count),
    using what it has learned 'on a boat' looks like."""

    def __init__(self, memory=None):
        self.mem = memory if memory is not None else {}
        self.mem.setdefault("n", 0)
        self.mem.setdefault("sim", None)                         # typical feet/sea likeness on a boat
        self.in_water, self.streak, self.last = False, 0, None

    def learn_on_boat(self, f):
        """You're certainly on a boat now (reeling / just caught a fish): remember what that looks like."""
        if not f:
            return
        m = self.mem
        m["sim"] = f["sim"] if m["sim"] is None else round(m["sim"] * 0.9 + f["sim"] * 0.1, 3)
        m["n"] = min(1000, m["n"] + 1)

    def threshold(self):
        base = self.mem.get("sim")
        if base is None or self.mem.get("n", 0) < 5:
            return 0.62                                           # not learned yet: only clear cases
        return min(0.85, max(0.45, base + 0.25))

    def looks_like_water(self, f):
        if not f:
            return False
        if f["dark"]:
            # night: the sea is near-black and even; a deck is a little lighter and has edges / planks
            return f["feet_lum"] <= f["sea_lum"] + 3.0 and f["texture"] < 9.0
        # Measured on real screens (2026-11-22 / 11-27): swimming = the patches beside your legs are clearly blue
        # (0.40+) and smooth; any boat deck is 0.20 or less and has edges; an open inventory panel is smooth but
        # only 0.14. Under the surface the top of the view is teal (0.27 vs at most 0.12 above water).
        surface = f["tint_feet"] >= 0.30 and f["texture"] < 12 and f["tint_sea"] >= 0.15
        under = f.get("top_teal", 0) >= 0.20 and f.get("top_tint", 0) >= 0.35
        sea_blue = f["tint_feet"] >= 0.25 and abs(f["tint_feet"] - f["tint_sea"]) < 0.10 and f["texture"] < 12
        learned = f["sim"] >= self.threshold() and sea_blue
        return surface or under or learned

    def update(self, f, need=3):
        """One reading (about once a second). Returns 'fell_in', 'back_on_boat' or None."""
        self.last = f
        wet = self.looks_like_water(f)
        self.streak = self.streak + 1 if wet != self.in_water else 0
        if self.streak >= need:
            self.in_water, self.streak = wet, 0
            return "fell_in" if wet else "back_on_boat"
        return None

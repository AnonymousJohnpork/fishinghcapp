"""
Reads the Harrison County HUD: trailer load icon, fuel bar, wallet/bank money,
and the contract offer window (price + distance). Text is read with macOS's
built-in Vision text recognition (no extra OCR software needed).
"""
import io
import re

import numpy as np
from PIL import Image

try:
    import Vision
    from Foundation import NSData
    HAVE_OCR = True
except Exception:  # not on macOS / package missing
    HAVE_OCR = False

# HUD positions, measured from the BOTTOM of the Roblox window so they stay
# right whether the game is fullscreen or windowed, with or without menu bar.
#   [anchor, dx, top_from_bottom, width, height]   (screen points)
#   anchor "left"   -> dx from the window's left edge
#   anchor "center" -> dx from the window's horizontal centre
DEFAULT_ANCHORS = {
    "minimap": ["left", 13, 151, 137, 137],
    "money":   ["left", 155, 96, 85, 65],
    "trailer": ["center", 141, 121, 70, 34],
    "fuel":    ["center", -115, 49, 90, 33],
    "speed":   ["center", -45, 126, 90, 44],
    "gear":    ["center", -60, 46, 120, 30],
}

_win_cache = {"t": 0, "b": None, "found": False}

# Part of the game window where road signs and traffic lights can appear (fractions of the window).
SIGN_FRAME = (0.45, 0.04, 0.93, 0.68)


def window_bounds():
    """(x, y, w, h) of the Roblox window in screen points; main screen if not found."""
    import time
    import Quartz
    if time.time() - _win_cache["t"] < 2 and _win_cache["b"]:
        return _win_cache["b"]
    best = None
    try:
        info = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID) or []
        for w in info:
            owner = str(w.get("kCGWindowOwnerName", "")).lower()
            if "roblox" not in owner or w.get("kCGWindowLayer", 1) != 0:
                continue
            b = w.get("kCGWindowBounds", {})
            box = (int(b["X"]), int(b["Y"]), int(b["Width"]), int(b["Height"]))
            if box[2] > 300 and box[3] > 300 and (best is None or box[2] * box[3] > best[2] * best[3]):
                best = box
    except Exception:
        best = None
    found = best is not None
    elsewhere = False
    if not found:
        # Not on this screen: is it open in another Space (e.g. fullscreen Roblox while you look at this app)?
        try:
            for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionAll, Quartz.kCGNullWindowID) or []:
                if "roblox" in str(w.get("kCGWindowOwnerName", "")).lower() and w.get("kCGWindowLayer", 1) == 0:
                    b = w.get("kCGWindowBounds", {})
                    if int(b.get("Width", 0)) > 300 and int(b.get("Height", 0)) > 300:
                        elsewhere = True
                        break
        except Exception:
            pass
    if best is None:
        r = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
        best = (int(r.origin.x), int(r.origin.y), int(r.size.width), int(r.size.height))
    else:
        # fullscreen Roblox: the window covers the whole display (menu bar hidden) - that's fine to read
        pass
    _win_cache.update(t=time.time(), b=best, found=found, elsewhere=elsewhere)
    return best


def roblox_elsewhere():
    """True if Roblox is open but not on the current screen/Space (typically fullscreen in its own Space)."""
    window_bounds()
    return bool(_win_cache.get("elsewhere"))


def screen_capture_allowed():
    """True/False if macOS says we may record the screen; None if it can't tell (older macOS)."""
    import Quartz
    f = getattr(Quartz, "CGPreflightScreenCaptureAccess", None)
    try:
        return bool(f()) if f else None
    except Exception:
        return None


def request_screen_capture():
    """Shows macOS's Screen Recording prompt (once) / adds the app to the list in System Settings."""
    import Quartz
    f = getattr(Quartz, "CGRequestScreenCaptureAccess", None)
    try:
        return bool(f()) if f else None
    except Exception:
        return None


def accessibility_allowed():
    """True if macOS lets us press keys (Accessibility permission)."""
    try:
        import ctypes
        lib = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        lib.AXIsProcessTrusted.restype = ctypes.c_bool
        return bool(lib.AXIsProcessTrusted())
    except Exception:
        return None


def looks_blank(img):
    """A capture that's one flat colour (what macOS returns without Screen Recording permission)."""
    small = img[::4, ::4].astype(np.int16)
    return small.size == 0 or float(small.std()) < 3.0


def roblox_found():
    """True if a Roblox window is on screen (checked at most every 2 s)."""
    window_bounds()
    return _win_cache["found"]


def frame_region(win, frame):
    """Screen region (points) covering `frame` fractions of the window."""
    x, y, w, h = win
    return [int(x + w * frame[0]), int(y + h * frame[1]), int(w * (frame[2] - frame[0])), int(h * (frame[3] - frame[1]))]


def _zone(img, frame, zx0, zy0, zx1, zy1):
    """Cut a window-fraction zone out of an image that covers `frame`. Returns (zone, window_h, window_w) in img pixels."""
    fx0, fy0, fx1, fy1 = frame
    h, w = img.shape[:2]
    Hw, Ww = h / (fy1 - fy0), w / (fx1 - fx0)
    y0, y1 = int(max(0, (zy0 - fy0) * Hw)), int(min(h, (zy1 - fy0) * Hw))
    x0, x1 = int(max(0, (zx0 - fx0) * Ww)), int(min(w, (zx1 - fx0) * Ww))
    return img[y0:y1, x0:x1], Hw, Ww


def resolve(spec, win):
    anchor, dx, tb, w, h = spec
    x, y, ww, wh = win
    left = x + dx if anchor == "left" else x + ww // 2 + dx
    return [int(left), int(y + wh - tb), int(w), int(h)]


def to_spec(anchor, left, top, w, h, win):
    x, y, ww, wh = win
    dx = left - x if anchor == "left" else left - (x + ww // 2)
    return [anchor, int(dx), int(y + wh - top), int(w), int(h)]
TRAILER_BLUE = (103, 160, 249)
FUEL_ORANGE = (228, 161, 92)
FUEL_TRACK = (52, 52, 56)

MONEY_RE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d{1,2})?)")
DIST_RE = re.compile(r"(\d+(?:\.\d+)?)\s?(mi|miles?|km|kilometers?|studs?|m)\b", re.I)


_scale = {"v": None}


def screen_scale(sct):
    """Pixels per screen point (2 on Retina, 1 otherwise). Measured once."""
    if _scale["v"] is None:
        shot = sct.grab({"left": 0, "top": 0, "width": 10, "height": 10})
        _scale["v"] = max(1, round(shot.width / 10))
    return _scale["v"]


_nominal_ok = True


def _grab_nominal(region):
    """
    Capture at 1 pixel per point straight from macOS (on Retina that is 4x fewer pixels than a normal
    capture, so much less CPU and memory). None if unavailable.
    """
    global _nominal_ok
    if not _nominal_ok:
        return None
    try:
        import Quartz
        rect = Quartz.CGRectMake(region[0], region[1], region[2], region[3])
        img = Quartz.CGWindowListCreateImage(rect, Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID,
                                             Quartz.kCGWindowImageBoundsIgnoreFraming
                                             | Quartz.kCGWindowImageNominalResolution)
        if img is None:
            return None
        w, h = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
        bpr = Quartz.CGImageGetBytesPerRow(img)
        if Quartz.CGImageGetBitsPerPixel(img) != 32 or w == 0 or h == 0:
            _nominal_ok = False
            return None
        data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(img))
        a = np.frombuffer(data, np.uint8).reshape(h, bpr // 4, 4)[:, :w]
        return a
    except Exception:
        _nominal_ok = False                 # don't keep trying a path that doesn't work on this Mac
        return None


def grab_pts(sct, region, px_per_pt=1.0):
    """Capture a region at roughly `px_per_pt` pixels per screen point, on any display."""
    scale = screen_scale(sct)
    if scale > 1 and px_per_pt <= 1.0:
        a = _grab_nominal(region)
        if a is not None:
            step = max(1, round(1.0 / px_per_pt))
            return np.ascontiguousarray(a[::step, ::step, 2::-1])
    return grab(sct, region, step=max(1, round(scale / px_per_pt)))


def grab(sct, region, step=1):
    """Screen region -> RGB array, optionally downscaled by `step`. Reads the capture buffer
    directly (no full-size copies), which keeps CPU and memory use low."""
    shot = sct.grab({"left": region[0], "top": region[1], "width": region[2], "height": region[3]})
    a = np.frombuffer(shot.raw, np.uint8).reshape(shot.height, shot.width, 4)
    return np.ascontiguousarray(a[::step, ::step, 2::-1])


def _near(img, color, tol):
    d = img.astype(np.int32) - np.array(color, dtype=np.int32)
    return (d * d).sum(axis=2) < tol * tol


# ---------------------------------------------------------------- icons
def trailer_level(img):
    """0.0 = empty (white/grey icon), 1.0 = fully loaded (blue). None = not visible."""
    blue = _near(img, TRAILER_BLUE, 60)
    lo, hi = img.min(axis=2).astype(int), img.max(axis=2).astype(int)
    grey = (lo > 120) & (hi - lo < 25)
    n = int(blue.sum() + grey.sum())
    if n < 40:
        return None
    return float(blue.sum()) / n


def fuel_level(img):
    """Fraction of the fuel bar that is filled orange. None = bar not found."""
    orange = _near(img, FUEL_ORANGE, 45)
    track = _near(img, FUEL_TRACK, 12)
    filled_cols = orange.any(axis=0)
    track_cols = track.sum(axis=0) >= max(2, img.shape[0] // 6)
    bar = filled_cols | track_cols
    if bar.sum() < 10:
        return None
    xs = np.nonzero(bar)[0]
    span = xs.max() - xs.min() + 1
    filled = np.nonzero(filled_cols)[0]
    if filled.size == 0:
        return 0.0
    return float(min(1.0, (filled.max() - xs.min() + 1) / span))


# ---------------------------------------------------------------- text
def ocr_lines(img, upscale=2, fast=False):
    """[(text, (x0, y0, x1, y1))] in image pixels, top-left origin. fast=True uses the quicker, lighter model."""
    if not HAVE_OCR:
        return []
    im = Image.fromarray(img)
    if upscale != 1:
        im = im.resize((im.width * upscale, im.height * upscale), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG", compress_level=1)       # light compression: several times quicker to make, same pixels
    raw = buf.getvalue()
    data = NSData.dataWithBytes_length_(raw, len(raw))
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(data, None)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelFast if fast
                             else Vision.VNRequestTextRecognitionLevelAccurate)
    req.setUsesLanguageCorrection_(False)
    try:
        req.setRecognitionLanguages_(["en-US"])
    except Exception:
        pass
    handler.performRequests_error_([req], None)
    out, W, H = [], im.width, im.height
    for obs in (req.results() or []):
        cands = obs.topCandidates_(1)
        if not cands:
            continue
        bb = obs.boundingBox()
        x0 = bb.origin.x * W / upscale
        x1 = (bb.origin.x + bb.size.width) * W / upscale
        y0 = (1 - bb.origin.y - bb.size.height) * H / upscale
        y1 = (1 - bb.origin.y) * H / upscale
        out.append((str(cands[0].string()), (x0, y0, x1, y1)))
    return out


def read_speed(sct, region):
    """Speedometer value in MPH, or None."""
    return read_speed_img(grab(sct, region))


def read_speed_img(img):
    if not HAVE_OCR:
        return None
    for text, _ in ocr_lines(img, upscale=1):
        digits = "".join(c for c in text.replace("O", "0").replace("o", "0") if c.isdigit())
        if digits and len(digits) <= 3 and int(digits) <= 200:
            return int(digits)
    return None


def speeding(sct, region):
    """True when the speedometer digits turn red (the game's 'over the limit' warning)."""
    return speeding_img(grab(sct, region))


def speeding_img(img):
    img = img.astype(np.int16)
    bright = img.max(axis=2) > 150
    if bright.sum() < 20:
        return False
    px = img[bright]
    return bool(((px[:, 0] - px[:, 1]) > 70).mean() > 0.5)


def read_gear(sct, region):
    """Current gear from the gear strip: 'R', 'N', 'P' or '1'..'9'. None if unreadable."""
    if not HAVE_OCR:
        return None
    img = grab(sct, region)
    w = img.shape[1]
    cell = np.ascontiguousarray(img[:, int(w * 0.36):int(w * 0.64)])   # current gear is the big middle one
    for text, _ in ocr_lines(cell, upscale=2):
        t = text.strip().upper().replace("0", "D")
        for c in t:
            if c in "RNPD123456789":
                return c
    return None


class GlyphReader:
    """
    Reads HUD numbers ~100x faster than text recognition. Each time text recognition reads a value, the
    glyph shapes are remembered; after that, values are read by comparing shapes (about a millisecond).
    Falls back to text recognition whenever a shape isn't recognised.
    """

    SIZE = (10, 14)

    def __init__(self, thresh=150):
        self.thresh, self.templates = thresh, {}     # char -> list of flattened bool arrays

    def glyphs(self, img):
        bright = img.max(axis=2) > self.thresh if img.ndim == 3 else img > self.thresh
        cols = bright.any(axis=0)
        out, x = [], 0
        n = cols.size
        while x < n:
            if not cols[x]:
                x += 1
                continue
            x0 = x
            while x < n and cols[x]:
                x += 1
            g = bright[:, x0:x]
            rows = np.nonzero(g.any(axis=1))[0]
            if rows.size and g.sum() >= 6:
                g = g[rows[0]:rows[-1] + 1]
                out.append((x0, x, g.shape[0], g))
        if not out:
            return []
        tall = max(o[2] for o in out)
        return [o for o in out if o[2] >= tall * 0.6]     # drop specks / small marks

    def _norm(self, g):
        im = Image.fromarray((g * 255).astype(np.uint8)).resize(self.SIZE, Image.BILINEAR)
        return np.asarray(im) > 110

    def learn(self, img, text):
        gl = self.glyphs(img)
        if len(gl) != len(text):
            return
        for (_x0, _x1, _h, g), ch in zip(gl, text):
            lst = self.templates.setdefault(ch, [])
            if len(lst) < 4:
                lst.append(self._norm(g).ravel())

    def read(self, img, max_dist=0.13):
        """String of recognised characters, or None if any glyph is unknown."""
        if not self.templates:
            return None
        out = ""
        for _x0, _x1, _h, g in self.glyphs(img):
            v = self._norm(g).ravel()
            best, bd = None, 1.0
            for ch, lst in self.templates.items():
                for t in lst:
                    d = float(np.mean(v != t))
                    if d < bd:
                        best, bd = ch, d
            if best is None or bd > max_dist:
                return None
            out += best
        return out or None


_speed_glyphs = GlyphReader(150)
_gear_glyphs = GlyphReader(150)


def read_speed_fast(img):
    """Speed from the speedometer digits: shape matching first, text recognition only when needed."""
    t = _speed_glyphs.read(img)
    if t and t.isdigit() and int(t) <= 200:
        return int(t)
    v = read_speed_img(img)
    if v is not None:
        _speed_glyphs.learn(img, str(v))
    return v


def read_gear_strip(img):
    """
    The gear strip scrolls: the current gear is the big middle character, its neighbours sit either side.
    Returns {"gear": 'R'|'N'|'1'..'9'|None, "top": bool, "lowest": bool}
      top    = nothing to the right (already in the highest gear: no shifting up)
      lowest = nothing to the left (in R)
    Works for any number of gears.
    """
    w = img.shape[1]
    bright = img.min(axis=2) > 140                 # white print only (not the orange/red bars beside it)
    left, mid, right = bright[:, :int(w * 0.36)], img[:, int(w * 0.36):int(w * 0.64)], bright[:, int(w * 0.64):]
    out = {"gear": None, "top": right.sum() < 8, "lowest": left.sum() < 8}
    t = _gear_glyphs.read(mid, max_dist=0.15)
    if t and len(t) == 1:
        out["gear"] = t
    elif HAVE_OCR:
        for text, _ in ocr_lines(np.ascontiguousarray(mid), upscale=2):
            for c in text.strip().upper():
                if c in "RN123456789":
                    out["gear"] = c
                    _gear_glyphs.learn(mid, c)
                    break
            if out["gear"]:
                break
    if out["gear"] is None and out["lowest"] and mid.max() > 150:
        out["gear"] = "R"                        # the strip starts at R
    return out


def read_road_text(img, frame=(0, 0, 1, 1)):
    """
    OCR the right-hand roadside for sign text.
    Returns {"speed_limit": int|None, "railroad": bool}.
    """
    out = {"speed_limit": None, "railroad": False}
    if not HAVE_OCR:
        return out
    zone = np.ascontiguousarray(_zone(img, frame, 0.45, 0.08, 0.86, 0.65)[0])
    lines = ocr_lines(zone, upscale=1)
    words = [(t.upper(), b) for t, b in lines]
    sign_boxes = [b for t, b in words if "SPEED" in t or "LIMIT" in t]
    for t, b in words:
        if "RAIL" in t or "CROSSING" in t:
            out["railroad"] = True
        nums = [int(n) for n in re.findall(r"\b(\d{2})\b", t)]
        for n in nums:
            if not (10 <= n <= 85 and n % 5 == 0):
                continue
            if "SPEED" in t or "LIMIT" in t:
                out["speed_limit"] = n
            for sb in sign_boxes:   # number printed just below "SPEED LIMIT"
                hgt = max(sb[3] - sb[1], 4)
                if abs((b[0] + b[2]) / 2 - (sb[0] + sb[2]) / 2) < 4 * hgt and -hgt < b[1] - sb[1] < 6 * hgt:
                    out["speed_limit"] = n
    return out


def detect_lights(img, frame=(0, 0, 1, 1)):
    """
    Lit traffic / railroad lights on the right side (the ones facing our lane).
    Returns {"red": h, "green": h, "yellow": h, "rail_pair": bool}; h = lamp height / window height.
    """
    z, H, W = _zone(img, frame, 0.50, 0.04, 0.87, 0.50)
    z = z.astype(np.int16)
    r, g, b = z[:, :, 0], z[:, :, 1], z[:, :, 2]
    masks = {
        "red": (r > 205) & (g < 120) & (b < 120) & (r - g > 110),
        "green": (g > 200) & (g - r > 60) & (g - b > 30),
        "yellow": (r > 225) & (g > 185) & (b < 110),
    }
    out = {"red": 0.0, "green": 0.0, "yellow": 0.0, "rail_pair": False}
    cell = max(1, int(W // 900))
    for name, m in masks.items():
        blobs = []
        for bx0, by0, bx1, by1, fill in _components(m, cell, min_cells=2):
            bw, bh = bx1 - bx0, by1 - by0
            if bh < H * 0.03 and 0.5 < bw / max(bh, 1) < 2.0 and fill > 0.4:   # small round lamp
                blobs.append((bx0, by0, bx1, by1))
                out[name] = max(out[name], bh / H)
        if name == "red":
            for i, a in enumerate(blobs):        # two lamps side by side = railroad crossing signal
                for c in blobs[i + 1:]:
                    ha = a[3] - a[1]
                    if abs(a[1] - c[1]) < ha and 1.5 * ha < abs(a[0] - c[0]) < 8 * ha:
                        out["rail_pair"] = True
    return out


def find_minimap_in(img):
    """
    Locate the minimap in an image of the window's bottom-left corner (1 px per point).
    Looks for the square whose border ring is dark (the minimap frame) and whose inside is not dark (the map).
    Works on bright or dark scenery. Returns (x, y, w, h) of the map inside the frame, or None.
    """
    z = img.astype(np.int16)
    mx = np.maximum(np.maximum(z[:, :, 0], z[:, :, 1]), z[:, :, 2])
    mn = np.minimum(np.minimum(z[:, :, 0], z[:, :, 1]), z[:, :, 2])
    dark = ((mx < 75) & (mx - mn < 30)).astype(np.int32)
    H, W = dark.shape
    I = np.zeros((H + 1, W + 1), np.int64)
    I[1:, 1:] = dark.cumsum(0).cumsum(1)
    def box_sum(y0, x0, h, w):            # vectorised over all top-left positions
        return I[y0 + h, x0 + w] - I[y0, x0 + w] - I[y0 + h, x0] + I[y0, x0]
    t = 3                                 # frame thickness to test (points)
    best = None
    lo, hi = max(60, int(min(H, W) * 0.15)), int(min(H, W) * 0.9)
    for side in range(lo, hi, 2):
        outer = side + 2 * t
        if outer >= H or outer >= W:
            break
        ys = np.arange(0, H - outer); xs = np.arange(0, W - outer)
        Y, X = np.meshgrid(ys, xs, indexing="ij")
        inner = box_sum(Y + t, X + t, side, side)
        ring = box_sum(Y, X, outer, outer) - inner
        ring_area, inner_area = outer * outer - side * side, side * side
        score = ring / ring_area - inner / inner_area
        # the inside must be mostly map; the ring mostly frame
        score = np.where((ring / ring_area > 0.75) & (inner / inner_area < 0.3), score + side * 0.002, -1)
        k = int(np.argmax(score))
        if score.flat[k] > 0 and (best is None or score.flat[k] > best[0]):
            yy, xx = np.unravel_index(k, score.shape)
            best = (score.flat[k], int(xx) + t, int(yy) + t, side)
    if not best:
        return None
    _, x, y, side = best
    return (x + 1, y + 1, side - 2, side - 2)


def find_minimap(sct, win):
    """Find the minimap on screen. Returns its region in screen points [left, top, w, h], or None."""
    x, y, w, h = win
    zone = [x, y + int(h * 0.45), int(w * 0.32), h - int(h * 0.45)]
    img = grab_pts(sct, zone, 1.0)
    f = find_minimap_in(img)
    if not f:
        return None
    sx, sy = zone[2] / img.shape[1], zone[3] / img.shape[0]
    return [int(zone[0] + f[0] * sx), int(zone[1] + f[1] * sy), int(f[2] * sx), int(f[3] * sy)]


ROAD_BAND = (0.0, 0.29, 1.0, 0.59)
_lane_w = 0.16                              # lane width / window width (learned while driving)


def _longest_run(m):
    """Length of the longest run of True in a 1-D bool array."""
    if not m.any():
        return 0
    d = np.diff(np.concatenate(([0], m.astype(np.int8), [0])))
    return int((np.nonzero(d == -1)[0] - np.nonzero(d == 1)[0]).max())        # part of the window road_view needs


def road_view(img, band=(0.0, 1.0)):
    """
    Read the road in the game camera view (follow camera behind the vehicle). img = the game window, ~1 px/pt.
    Returns {"lane": offset, "conf": rows, "hazard_l": a, "hazard_r": b}
      lane     how far the middle of our lane (between the yellow centre line and the white edge line, US
               right-hand traffic) is from straight ahead, as a fraction of the window width (+ = right)
      conf     how many scan rows found the lane (0-6); ignore lane if < 3
      hazard_* how much guardrail / concrete barrier / curb is right beside the vehicle on each side (0-1)
    """
    h, W = img.shape[:2]
    H = h / (band[1] - band[0])                             # img may be only rows band[0]..band[1] of the window
    off = band[0] * H
    x_max = int(W * 0.86)                                   # right edge has white key-hint text: ignore it
    out = {"lane": 0.0, "conf": 0, "hazard_l": 0.0, "hazard_r": 0.0, "stop_line": 0.0, "cones": 0.0}
    centres, widths, yellow_only = [], [], []
    stop_y = 0.0
    for yf in (0.32, 0.35, 0.38, 0.41, 0.44, 0.47):        # road just ahead, above the vehicle's roof
        y = int(H * yf - off)
        rows = img[max(0, y - 2):y + 3, :x_max].astype(np.int16)      # a few rows: thin lines at low res
        r, g, b = rows[..., 0], rows[..., 1], rows[..., 2]
        mx = np.maximum(np.maximum(r, g), b); mn = np.minimum(np.minimum(r, g), b)
        yellow = np.nonzero(((r > 150) & (g > 100) & (b < 110) & (r - b > 70)).any(axis=0))[0]
        white = np.nonzero(((mn > 175) & (mx - mn < 30)).any(axis=0))[0]
        wmask = ((mn > 175) & (mx - mn < 30)).any(axis=0)
        run = _longest_run(wmask[int(W * 0.28):int(W * 0.78)])
        if run > W * 0.10 and yf >= 0.35:                     # white bar across our lane: stop line
            stop_y = max(stop_y, yf)
        if yellow.size == 0:
            continue
        mid = W // 2
        left_y = yellow[yellow < mid + W * 0.15]             # centre line: just left of (or under) us
        if left_y.size == 0:
            continue
        yx = int(left_y.max())
        right_w = white[(white > yx + W * 0.04) & (white < yx + W * 0.45)] if white.size else white
        if right_w.size == 0:
            yellow_only.append((yx - mid) / W)               # no edge line: use the remembered lane width
            continue
        wx = int(right_w.min())
        centres.append(((yx + wx) / 2 - mid) / W)
        widths.append((wx - yx) / W)
    global _lane_w
    if widths:
        _lane_w = _lane_w * 0.8 + float(np.median(widths)) * 0.2
    if centres:
        out["lane"] = float(np.median(centres))
        out["conf"] = len(centres)
    elif len(yellow_only) >= 3:                               # e.g. wide highway: keep lane-width right of yellow
        out["lane"] = float(np.median(yellow_only)) + _lane_w / 2
        out["conf"] = len(yellow_only) - 1
    out["stop_line"] = stop_y                                 # 0 = none; bigger = closer
    # cones / barricades / checkpoints: vivid orange in our path ahead
    path = img[max(0, int(H * 0.30 - off)):int(H * 0.50 - off), int(W * 0.30):int(W * 0.70)].astype(np.int16)
    orange = (path[..., 0] > 200) & (path[..., 1] > 70) & (path[..., 1] < 170) & (path[..., 2] < 70)
    out["cones"] = float(orange.mean())
    # barriers / guardrails / curbs: big light-grey areas right beside the vehicle's path
    near = img[int(H * 0.40 - off):int(H * 0.58 - off)].astype(np.int16)
    mx = np.maximum(np.maximum(near[:, :, 0], near[:, :, 1]), near[:, :, 2])
    mn = np.minimum(np.minimum(near[:, :, 0], near[:, :, 1]), near[:, :, 2])
    light = (mn > 150) & (mx - mn < 28)
    out["hazard_l"] = float(light[:, int(W * 0.10):int(W * 0.36)].mean())
    out["hazard_r"] = float(light[:, int(W * 0.62):x_max].mean())
    return out


def find_limit_signs(img, frame=(0, 0, 1, 1)):
    """
    White rectangular roadside signs with dark print (speed-limit signs) on the right side of the view.
    img = window area `frame` at ~1 px/pt. Returns [(x0, y0, x1, y1)] in img pixels, biggest first.
    """
    z, H, W = _zone(img, frame, 0.50, 0.06, 0.93, 0.62)
    z16 = z.astype(np.int16)
    mn = z16.min(2); mx = z16.max(2)
    white = (mn > 170) & (z16[..., 0] > 190) & (mx - mn < 38)
    zx0 = int(round((0.50 - frame[0]) / (frame[2] - frame[0]) * img.shape[1]))
    zy0 = int(round((0.06 - frame[1]) / (frame[3] - frame[1]) * img.shape[0]))
    out = []
    for x0, y0, x1, y1, fill in _components(white, 2, min_cells=6):
        w, h = x1 - x0, y1 - y0
        if not (6 <= w <= 90 and 1.0 <= h / max(w, 1) <= 1.8 and fill > 0.45):
            continue
        inner = z16[y0:y1, x0:x1].max(2)
        dark = float((inner < 110).mean())                 # the black "SPEED LIMIT 30" print
        gx, gy = (x0 + zx0) / img.shape[1], (y0 + zy0) / img.shape[0]
        wx = frame[0] + gx * (frame[2] - frame[0]); wy = frame[1] + gy * (frame[3] - frame[1])
        if wx > 0.88 and (wy < 0.40 or wy > 0.48):          # player list (top right) / key hints (right)
            continue
        if 0.04 < dark < 0.5:
            out.append((x0 + zx0, y0 + zy0, x1 + zx0, y1 + zy0))
    out.sort(key=lambda b: -(b[2] - b[0]) * (b[3] - b[1]))
    return out[:3]


def read_limit_sign(crop):
    """OCR one sign crop (any resolution). Returns the speed limit (int) or None."""
    if not HAVE_OCR or crop.size == 0:
        return None
    up = max(1, min(6, 120 // max(1, crop.shape[0])))
    best = None
    for t, _b in ocr_lines(np.ascontiguousarray(crop), upscale=up):
        for n in re.findall(r"\d{2}", t.replace("O", "0").replace("o", "0")):
            n = int(n)
            if 10 <= n <= 85 and n % 5 == 0:
                best = n
    return best


def police_lights(img):
    """
    Flashing red + blue emergency lights anywhere in the picture (looking back / around).
    Returns (red, blue) as fractions of the picture that are vivid red / vivid blue.
    """
    z = img.astype(np.int16)
    r, g, b = z[..., 0], z[..., 1], z[..., 2]
    red = (r > 200) & (g < 90) & (b < 100)
    blue = (b > 200) & (r < 100) & (g < 170) & (b - g > 60)
    return float(red.mean()), float(blue.mean())


def dirt_mask(mm):
    """Brown dirt paths/ground on the minimap (~(106,101,77)): redder than grass, darker than sand."""
    z = mm.astype(np.int16)
    r, g, b = z[:, :, 0], z[:, :, 1], z[:, :, 2]
    return (r > g) & (g > b) & (r - b >= 22) & (r - b <= 60) & (r >= 70) & (r <= 135) & (g - b >= 8)


def tree_mask(mm):
    """Trees on the minimap: dark olive blobs (darker than grass, greener than roofs/water)."""
    z = mm.astype(np.int16)
    r, g, b = z[:, :, 0], z[:, :, 1], z[:, :, 2]
    mx = z.max(axis=2)
    return (mx < 95) & (mx > 20) & (g >= r) & (g >= b + 8)


# ---------------------------------------------------------------- road signs
def _components(mask, cell=6, min_cells=3):
    """Group a mask into blobs on a coarse grid. Returns [(x0,y0,x1,y1,fill)] in pixels."""
    h, w = mask.shape
    gh, gw = h // cell, w // cell
    if gh == 0 or gw == 0:
        return []
    g = mask[:gh * cell, :gw * cell].reshape(gh, cell, gw, cell).mean(axis=(1, 3)) > 0.3
    if g.sum() > 4000:          # huge colour areas (wallpaper, menus) are never signs: skip, stay fast
        return []
    seen = np.zeros_like(g)
    out = []
    for sy, sx in zip(*np.nonzero(g)):
        if seen[sy, sx]:
            continue
        stack, cells = [(sy, sx)], []
        seen[sy, sx] = True
        while stack:
            cy, cx = stack.pop()
            cells.append((cy, cx))
            for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1),
                           (cy + 1, cx + 1), (cy + 1, cx - 1), (cy - 1, cx + 1), (cy - 1, cx - 1)):
                if 0 <= ny < gh and 0 <= nx < gw and g[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        if len(cells) < min_cells:
            continue
        ys, xs = zip(*cells)
        y0, y1, x0, x1 = min(ys), max(ys) + 1, min(xs), max(xs) + 1
        fill = len(cells) / ((y1 - y0) * (x1 - x0))
        out.append((x0 * cell, y0 * cell, x1 * cell, y1 * cell, fill))
    return out


def detect_signs(img, frame=(0, 0, 1, 1)):
    """
    Look for road signs on the right-hand roadside (traffic drives on the right).
    img = the game window (any scale). Returns {"stop": h, "warning": h} (warning = yellow curve/railroad/etc. sign) where h is
    the sign's height as a fraction of the window height (bigger = closer), 0 = none.
    """
    zone, H, W = _zone(img, frame, 0.52, 0.10, 0.86, 0.68)
    zone = zone.astype(np.int16)
    r, g, b = zone[:, :, 0], zone[:, :, 1], zone[:, :, 2]
    mx = np.maximum(np.maximum(r, g), b)        # element-wise: ~10x faster than .max(axis=2)
    mn = np.minimum(np.minimum(r, g), b)
    sat = (mx - mn) / np.maximum(mx, 1)
    res = {"stop": 0.0, "warning": 0.0}
    cell = max(2, int(W // 400))

    red = (r > 140) & (g < 95) & (b < 90) & (r - g > 70)
    for bx0, by0, bx1, by1, fill in _components(red, cell):
        bw, bh = bx1 - bx0, by1 - by0
        if 0.6 < bw / bh < 1.6 and fill > 0.45:
            res["stop"] = max(res["stop"], bh / H)

    # sign yellow is (165,135,68)-ish; autumn leaves are redder (g much lower than r)
    yellow = (sat > 0.42) & (mx > 140) & (r > g) & (g * 10 > r * 7) & (g > b + 30) & (r - b > 70)
    dark = mx < 70
    for bx0, by0, bx1, by1, fill in _components(yellow, cell):
        bw, bh = bx1 - bx0, by1 - by0
        if 0.5 < bw / bh < 2.0 and fill > 0.4 and bh > H * 0.012:
            if dark[by0:by1, bx0:bx1].mean() > 0.04:      # black arrow on the sign
                res["warning"] = max(res["warning"], bh / H)
    return res


def parse_money(text):
    return [float(m.replace(",", "")) for m in MONEY_RE.findall(text)]


def read_money(sct, region):
    """Wallet + bank total from the HUD, or None if it couldn't be read."""
    if not HAVE_OCR:
        return None
    vals = []
    for text, _ in ocr_lines(grab(sct, region), upscale=2):
        vals += parse_money(text)
    return sum(vals) if vals else None


def find_offer(lines, exclude=None):
    """
    Find a contract offer in OCR lines: a distance ("3.2 mi") and the dollar
    amount closest to it. `exclude` = box (x0,y0,x1,y1) to ignore (HUD money).
    Returns dict(price, distance, unit, text) or None.
    """
    def centre(b):
        return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)

    def inside(b, ex):
        cx, cy = centre(b)
        return ex and ex[0] <= cx <= ex[2] and ex[1] <= cy <= ex[3]

    prices, dists = [], []
    for text, box in lines:
        if inside(box, exclude):
            continue
        for v in parse_money(text):
            prices.append((v, box, text))
        m = DIST_RE.search(text.replace(",", "."))
        if m and "$" not in text:
            dists.append((float(m.group(1)), m.group(2).lower(), box, text))
    if not dists or not prices:
        return None
    best = None
    for dval, unit, dbox, dtext in dists:
        dc = centre(dbox)
        for pval, pbox, ptext in prices:
            pc = centre(pbox)
            d = (dc[0] - pc[0]) ** 2 + (dc[1] - pc[1]) ** 2
            if best is None or d < best[0]:
                best = (d, pval, dval, unit, f"{ptext} | {dtext}")
    _, price, dist, unit, text = best
    return {"price": price, "distance": dist, "unit": unit, "text": text}


def scan_for_offer(sct, money_region, win):
    """OCR the game window (half size, fast model) and look for a contract offer."""
    if not HAVE_OCR:
        return None
    img = grab(sct, list(win), step=2)
    s = img.shape[1] / win[2]
    mx, my = money_region[0] - win[0], money_region[1] - win[1]
    ex = [mx * s, my * s, (mx + money_region[2]) * s, (my + money_region[3]) * s]
    return find_offer(ocr_lines(img, upscale=1, fast=True), exclude=ex)

"""
Teach the app with references: gameplay video clips, screenshots/photos, and links to clips.

What it learns from them (the same things it learns while you drive):
  - how fast bends are taken (speedometer + minimap route, frame by frame)      -> corner speeds
  - how early the driver brakes before stopping                               -> braking
  - the exact colours of YOUR game: grey roads, the GPS line                  -> road / route detection
  - lane width in the game view                                               -> lane keeping
Nothing is uploaded anywhere: files are read on your Mac. Links are downloaded once, read, then deleted.

The library is a small SQLite database (references.db) holding only names, sources and what was learned,
not copies of your media.
"""
import io
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import urllib.parse
import urllib.request

import numpy as np
from PIL import Image

import net

VIDEO_EXT = {".mp4", ".mov", ".m4v"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".heic", ".webp", ".bmp", ".gif", ".tiff"}
MAX_DOWNLOAD = 1024 * 1024 * 1024          # 1 GB
FPS = 2                                    # frames read per second of video
MAX_VIDEO_S = 30 * 60


class Library:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS refs (id INTEGER PRIMARY KEY, kind TEXT, source TEXT, "
                        "name TEXT, added REAL, status TEXT, learned TEXT)")
        self.db.commit()
        self.busy = None                   # (id, progress 0-100, text) while processing

    def add(self, source):
        source = source.strip()
        if not source:
            return None
        if re.match(r"^https?://", source, re.I):
            kind, name = "link", urllib.parse.urlparse(source).netloc + urllib.parse.urlparse(source).path[-40:]
        else:
            ext = os.path.splitext(source)[1].lower()
            kind = "video" if ext in VIDEO_EXT else "photo" if ext in IMAGE_EXT else None
            if not kind or not os.path.isfile(source):
                return None
            name = os.path.basename(source)
        with self.lock:
            cur = self.db.execute("INSERT INTO refs (kind, source, name, added, status, learned) VALUES (?,?,?,?,?,?)",
                                  (kind, source, name, time.time(), "waiting", "{}"))
            self.db.commit()
            return cur.lastrowid

    def items(self):
        with self.lock:
            rows = self.db.execute("SELECT id, kind, source, name, added, status, learned FROM refs "
                                   "ORDER BY id DESC").fetchall()
        return [{"id": r[0], "kind": r[1], "source": r[2], "name": r[3], "added": r[4], "status": r[5],
                 "learned": json.loads(r[6] or "{}")} for r in rows]

    def remove(self, rid):
        with self.lock:
            self.db.execute("DELETE FROM refs WHERE id=?", (rid,))
            self.db.commit()

    def _set(self, rid, status, learned=None):
        with self.lock:
            if learned is None:
                self.db.execute("UPDATE refs SET status=? WHERE id=?", (status, rid))
            else:
                self.db.execute("UPDATE refs SET status=?, learned=? WHERE id=?", (status, json.dumps(learned), rid))
            self.db.commit()

    # ---------------------------------------------------------------- processing
    def process_waiting(self, teacher):
        """Background: work through everything that hasn't been read yet."""
        if self.busy:
            return

        def work():
            for it in self.items()[::-1]:
                if it["status"] != "waiting":
                    continue
                self.busy = (it["id"], 0, "starting")
                try:
                    learned = teacher.learn_from(it, lambda p, t, i=it["id"]: setattr(self, "busy", (i, p, t)))
                    self._set(it["id"], "done", learned)
                except Exception as e:
                    self._set(it["id"], "failed: " + str(e)[:120])
            self.busy = None
        threading.Thread(target=work, daemon=True).start()


def fetch_link(url, progress):
    """Download a link to a temp file. Pages: finds the video (or picture) on the page. Returns (path, kind)."""
    if re.search(r"(youtube\.com|youtu\.be|tiktok\.com|instagram\.com)", url, re.I):
        raise ValueError("this site doesn't allow direct downloads - save the clip and add the file instead")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (CH Trucking)"})
    with net.urlopen(req, timeout=30) as r:
        ctype = (r.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype:
            page = r.read(3 * 1024 * 1024).decode("utf-8", "replace")
            found = re.findall(r"""https?://[^\s"'<>]+?\.(?:mp4|mov|m4v)(?:\?[^\s"'<>]*)?""", page, re.I)
            if not found:
                found = re.findall(r"""<meta[^>]+property=["']og:(?:video|image)(?::url)?["'][^>]+content=["']([^"']+)""",
                                   page, re.I)
            if not found:
                raise ValueError("no video or picture found on that page")
            return fetch_link(found[0].replace("&amp;", "&"), progress)
        kind = "video" if ctype.startswith("video/") or re.search(r"\.(mp4|mov|m4v)(\?|$)", url, re.I) else \
               "photo" if ctype.startswith("image/") else None
        if not kind:
            raise ValueError(f"not a video or picture ({ctype or 'unknown type'})")
        total = int(r.headers.get("Content-Length") or 0)
        fd, path = tempfile.mkstemp(suffix=".mp4" if kind == "video" else ".img")
        got = 0
        with os.fdopen(fd, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                got += len(chunk)
                if got > MAX_DOWNLOAD:
                    raise ValueError("file is larger than 1 GB")
                f.write(chunk)
                if total:
                    progress(int(got / total * 30), "downloading")
        return path, kind


def video_frames(path, fps=FPS):
    """Yields (seconds, RGB array) from a video using macOS's own video decoder (AVFoundation)."""
    import AVFoundation
    import CoreMedia
    from AppKit import NSBitmapImageRep
    from Foundation import NSURL
    asset = AVFoundation.AVURLAsset.alloc().initWithURL_options_(NSURL.fileURLWithPath_(path), None)
    d = asset.duration()
    secs = min(MAX_VIDEO_S, d.value / max(1, d.timescale))
    gen = AVFoundation.AVAssetImageGenerator.alloc().initWithAsset_(asset)
    gen.setAppliesPreferredTrackTransform_(True)
    tol = CoreMedia.CMTimeMakeWithSeconds(0.1, 600)
    gen.setRequestedTimeToleranceBefore_(tol)
    gen.setRequestedTimeToleranceAfter_(tol)
    t = 0.0
    while t < secs:
        cg, _actual, err = gen.copyCGImageAtTime_actualTime_error_(CoreMedia.CMTimeMakeWithSeconds(t, 600), None, None)
        if cg is not None:
            rep = NSBitmapImageRep.alloc().initWithCGImage_(cg)
            data = rep.representationUsingType_properties_(3, None)      # 3 = JPEG
            yield t, secs, np.array(Image.open(io.BytesIO(bytes(data))).convert("RGB"))
        t += 1.0 / fps


class Teacher:
    """Reads references with the app's own screen-reading code and feeds the learner."""

    def __init__(self, core, app):
        self.core, self.app = core, app

    def normalise(self, frame):
        """Scale a frame to ~1 px per screen point (game window ~1470 wide) and find the minimap in it."""
        hud = self.core.hud
        h, w = frame.shape[:2]
        k = 1470.0 / w
        img = np.asarray(Image.fromarray(frame).resize((1470, max(1, int(h * k))), Image.BILINEAR))
        H = img.shape[0]
        y0 = int(H * 0.55)
        mm = hud.find_minimap_in(img[y0:, :int(1470 * 0.35)])      # minimap lives bottom-left
        if not mm:
            return None, None
        return img, [mm[0], mm[1] + y0, mm[2], mm[3]]

    def read_frame(self, frame):
        """{curve, speed, stop, road_rgb, route_rgb} from one picture of the game (any size)."""
        core, hud, cfg = self.core, self.core.hud, self.app.cfg
        img, mm = self.normalise(frame)
        if img is None:
            return None
        x, y, w, h = mm
        mini = img[y:y + h, x:x + w]
        step = max(1, round(w / 150))
        mini = np.ascontiguousarray(mini[::step, ::step])
        mask = core.route_mask(mini, cfg)
        road = core.road_mask(mini, cfg)
        p = self.app.profile()
        angle, _t, _n = core.find_target(mask, cfg["player_frac"], p["look_min"] / 100, p["look_max"] / 100, None,
                                         road=road, lane=0.0)
        out = {"curve": angle}
        win = (0, 0, img.shape[1], img.shape[0])
        try:
            sp = img[slice(*_span(hud.resolve(cfg["anchors"]["speed"], win), 1)),
                     slice(*_span(hud.resolve(cfg["anchors"]["speed"], win), 0))]
            out["speed"] = hud.read_speed_fast(np.ascontiguousarray(sp)) if sp.size else None
        except Exception:
            out["speed"] = None
        F = hud.SIGN_FRAME
        H, W = img.shape[:2]
        zone = np.ascontiguousarray(img[int(H * F[1]):int(H * F[3]), int(W * F[0]):int(W * F[2])])
        out["stop"] = hud.detect_signs(zone, F).get("stop", 0) > 0.02
        b = hud.ROAD_BAND
        hud.road_view(np.ascontiguousarray(img[int(H * b[1]):int(H * b[3])]), (b[1], b[3]))   # learns lane width
        # colours, for calibration: only clearly flat-grey road pixels near the current road colour
        z = mini.astype(int)
        flat = (z.max(2) - z.min(2)) < 10
        near_road = flat & (np.abs(z - np.array(cfg["road_color"])).max(2) < 22)
        if near_road.sum() > 50:
            out["road_rgb"] = np.median(mini[near_road], axis=0).tolist()
        return out

    def learn_from(self, item, progress):
        tmp = None
        try:
            src, kind = item["source"], item["kind"]
            if kind == "link":
                progress(0, "downloading")
                tmp, kind = fetch_link(src, progress)
                src = tmp
            frames = []
            if kind == "photo":
                frames = [(0, 1, np.array(Image.open(src).convert("RGB")))]
                it = frames
            else:
                it = video_frames(src)
            samples, used = [], 0
            for t, total, fr in it:
                r = self.read_frame(fr)
                progress(30 + int(70 * min(1.0, t / max(total, 1e-6))), f"reading {t:.0f}s / {total:.0f}s")
                if r:
                    used += 1
                    samples.append((t, r))
            return self.apply(samples, used, kind)
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def apply(self, samples, used, kind):
        """Fold what was read into the learner and the colour settings. Returns a summary."""
        core, cfg = self.core, self.app.cfg
        learner = self.app.driver.learner
        name = cfg["last_profile"]
        learned = {"frames": used, "bends": 0, "stops": 0}
        if not used:
            learned["note"] = "no game minimap found in this " + ("clip" if kind == "video" else "picture")
            return learned
        # corner speeds: speed seen in each kind of bend
        bends = [(r["curve"], r["speed"]) for _t, r in samples if r.get("curve") is not None and r.get("speed")]
        with learner.lock:
            p = learner.prof(name)
            for c, v in bends:
                if abs(c) >= 5 and v >= 4:
                    learner._set_corner(p, c, v, 0.15)
                    learned["bends"] += 1
        # braking: how long from a stop sign coming into view to standing still
        seen_t = None
        for t, r in samples:
            if r.get("stop") and seen_t is None:
                seen_t, v0 = t, r.get("speed") or 0
            elif seen_t is not None and r.get("speed") == 0:
                dur = t - seen_t
                if v0 >= 8 and dur > 0.3:
                    lead = max(0.7, min(2.0, dur / (v0 / 22.0)))
                    with learner.lock:
                        pp = learner.prof(name)
                        pp["brake_lead"] = round(pp["brake_lead"] + (lead - pp["brake_lead"]) * 0.2, 3)
                    learned["stops"] += 1
                seen_t = None
        learner._dirty_t = learner._dirty_t or time.time()
        learner.save(force=True)
        # road colour calibration: nudge towards what the references show (small steps, never far)
        roads = [r["road_rgb"] for _t, r in samples if r.get("road_rgb")]
        if len(roads) >= 3:
            med = np.median(np.array(roads), axis=0)
            old = np.array(cfg["road_color"], float)
            new = np.clip(old + np.clip(med - old, -12, 12) * 0.5, 0, 255).round().astype(int).tolist()
            if new != cfg["road_color"]:
                cfg.setdefault("road_color_original", cfg["road_color"])
                cfg["road_color"] = new
                self.app.save_config()
                learned["road_colour"] = new
        return learned


def _span(region, axis):
    x, y, w, h = region
    return (x, x + w) if axis == 0 else (y, y + h)

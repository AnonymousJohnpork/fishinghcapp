"""
Route memory: remembers each contract's road so the next run is smoother.

The game gives no map coordinates, so a position on a route is tracked from:
  - which contract it is   (contract price + distance read from the contract window = same pickup and drop-off)
  - distance driven        (speed readings added up)
  - minimap snapshots      (a tiny 24x24 road/route pattern every few metres; matched on later runs to correct
                            the distance, e.g. after a stop or a detour)

Each run records, along the distance: speed, how sharp the route bends, and events (stop sign, red light,
railroad, warning sign, hard braking, struggling in a bend, losing the line, cones, getting stuck).
Runs of the same contract are merged, so the memory gets better every trip (your own drives count too).

While driving a remembered contract, `advice()` looks 40-200 m ahead and returns a speed cap, so it slows down
BEFORE known bends and stops instead of reacting late, and drives known clean straights with confidence.

Saved in a small SQLite database (route_memory.db, built into Python, no server) in the app's data folder:
one compressed row per route, about 5-10 KB per km. 100 different contracts ~ 2-5 MB. No screenshots are kept,
only the tiny patterns. Only the route being driven is loaded into memory.
"""
import json
import os
import sqlite3
import threading
import time
import zlib

import numpy as np

STEP_M = 8.0              # one memory cell every 8 m
SIG = 24                  # minimap pattern size
MPH_TO_MS = 0.44704
EVENTS = ("stop", "red", "rail", "warn", "brake", "struggle", "lost", "cones", "stuck")


def signature(road, route):
    """24x24 bit pattern of road+route around the player (as a hex string)."""
    if road is None and route is None:
        return None
    m = np.zeros_like(route if route is not None else road, dtype=bool)
    if road is not None:
        m |= road
    if route is not None:
        m |= route
    h, w = m.shape
    ys = (np.arange(SIG) * h / SIG).astype(int)
    xs = (np.arange(SIG) * w / SIG).astype(int)
    small = m[np.ix_(ys, xs)]
    if small.sum() < 8:
        return None
    return np.packbits(small.ravel()).tobytes().hex()


def _bits(sig):
    return np.unpackbits(np.frombuffer(bytes.fromhex(sig), np.uint8))[:SIG * SIG].astype(bool)


def sig_distance(a, b):
    if not a or not b:
        return 1.0
    x, y = _bits(a), _bits(b)
    union = (x | y).sum()
    return 1.0 if union == 0 else 1.0 - (x & y).sum() / union      # 0 = same, 1 = nothing in common


class RouteMemory:
    def __init__(self, path):
        self.path = path if path.endswith(".db") else os.path.splitext(path)[0] + ".db"
        self.lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS routes (key TEXT PRIMARY KEY, runs INTEGER, updated REAL, "
                        "data BLOB)")
        self.db.commit()
        self.data = {}            # cache: only routes that were looked up
        self.key = None           # contract being driven
        self.run = None           # cells recorded this run
        self.d = 0.0              # metres driven this run
        self.offset = 0.0         # correction from minimap matching
        self._t = None
        self._last_match = 0
        self._ev = set()

    # ---------------------------------------------------------------- keys
    @staticmethod
    def key_for(offer, profile):
        if offer and offer.get("price") and offer.get("distance"):
            return f"contract ${offer['price']:.0f} {offer['distance']}{offer.get('unit', '')}"
        return f"route {profile}"

    def known(self, key=None):
        key = key or self.key
        if not key:
            return None
        with self.lock:
            if key not in self.data:
                row = self.db.execute("SELECT data FROM routes WHERE key=?", (key,)).fetchone()
                self.data[key] = json.loads(zlib.decompress(row[0])) if row else None
            return self.data[key]

    def routes(self):
        """[(key, runs, updated)] of every remembered route, newest first."""
        with self.lock:
            return self.db.execute("SELECT key, runs, updated FROM routes ORDER BY updated DESC").fetchall()

    # ---------------------------------------------------------------- recording
    def begin(self, key):
        self.key, self.run, self.d, self.offset = key, [], 0.0, 0.0
        self._t, self._ev = None, set()
        self._started = time.time()

    def event(self, name):
        if self.run is not None and name in EVENTS:
            self._ev.add(name)

    def record(self, speed, curve, sig, now):
        """Call every tick while this contract is being driven (by the app or by you)."""
        if self.run is None:
            return
        if self._t is not None and speed:
            self.d += speed * MPH_TO_MS * max(0.0, min(0.5, now - self._t))
        self._t = now
        cell = int(self.d // STEP_M)
        while len(self.run) <= cell:
            self.run.append({"v": [], "c": [], "e": set(), "s": None})
        c = self.run[cell]
        if speed is not None:
            c["v"].append(speed)
        if curve is not None:
            c["c"].append(abs(curve))
        c["e"] |= self._ev
        self._ev = set()
        if sig and not c["s"]:
            c["s"] = sig
        if now - self._last_match > 2.0 and sig:
            self._last_match = now
            self._resync(sig)

    def _resync(self, sig):
        """Match the minimap against the remembered patterns near where we think we are."""
        mem = self.known()
        if not mem:
            return
        pos = self.position()
        here = int(pos // STEP_M)
        best, bd = None, 0.35                       # only trust clear matches
        for i in range(max(0, here - 12), min(len(mem["cells"]), here + 13)):
            s = mem["cells"][i].get("s")
            if s:
                dd = sig_distance(sig, s)
                if dd < bd:
                    best, bd = i, dd
        if best is not None:
            target = best * STEP_M + STEP_M / 2
            self.offset += (target - pos) * 0.5     # move halfway: smooth, no jumps

    def position(self):
        return self.d + self.offset

    def finish(self, ok=True):
        """End of the run: merge it into the memory (only completed runs teach the route)."""
        run, key = self.run, self.key
        self.run, self.key = None, None
        if not ok or not run or len(run) < 10:
            return
        cells = [{"v": round(float(np.median(c["v"])), 1) if c["v"] else None,
                  "c": round(float(np.max(c["c"])), 1) if c["c"] else None,
                  "e": {e: 1 for e in c["e"]}, "s": c["s"]} for c in run]
        secs = time.time() - getattr(self, "_started", time.time())
        self.known(key)                               # load it into the cache
        with self.lock:
            old = self.data.get(key)
            if not old:
                self.data[key] = {"runs": 1, "cells": cells, "times": [round(secs)], "updated": time.time()}
            else:
                n = min(old["runs"], 4)             # newest run counts more, but old ones aren't forgotten
                merged = []
                for i in range(max(len(old["cells"]), len(cells))):
                    a = old["cells"][i] if i < len(old["cells"]) else None
                    b = cells[i] if i < len(cells) else None
                    if a is None or b is None:
                        merged.append(dict(a or b))
                        continue
                    m = {"s": b["s"] or a["s"], "e": dict(a["e"])}
                    for k in ("v", "c"):
                        if a[k] is None or b[k] is None:
                            m[k] = a[k] if b[k] is None else b[k]
                        else:
                            m[k] = round((a[k] * n + b[k]) / (n + 1), 1)
                    for e in set(a["e"]) | set(b["e"]):
                        m["e"][e] = round(min(5.0, a["e"].get(e, 0) * 0.8 + b["e"].get(e, 0)), 2)
                    merged.append(m)
                if len(cells) < len(old["cells"]) * 0.8:
                    merged = merged[:len(cells) + 10]        # the route got shorter: drop the stale tail
                old.update({"runs": old["runs"] + 1, "cells": merged, "updated": time.time(),
                            "times": (old.get("times", []) + [round(secs)])[-20:]})
        self.save(key)

    def save(self, key):
        with self.lock:
            mem = self.data.get(key)
            if not mem:
                return
            blob = zlib.compress(json.dumps(mem, separators=(",", ":")).encode(), 6)
            try:
                self.db.execute("INSERT OR REPLACE INTO routes (key, runs, updated, data) VALUES (?,?,?,?)",
                                (key, mem["runs"], mem["updated"], blob))
                self.db.commit()
            except sqlite3.Error:
                pass

    def forget(self, key=None):
        with self.lock:
            if key:
                self.data.pop(key, None)
                self.db.execute("DELETE FROM routes WHERE key=?", (key,))
            else:
                self.data = {}
                self.db.execute("DELETE FROM routes")
            self.db.commit()
            self.db.execute("VACUUM")

    def size_bytes(self):
        try:
            return os.path.getsize(self.path)
        except OSError:
            return 0

    # ---------------------------------------------------------------- driving help
    def advice(self, speed, curve_mph, limit):
        """
        (speed cap or None, note) for what's coming up on a remembered route.
        curve_mph = the profile's speed for sharp bends, limit = the current speed limit.
        """
        mem = self.known() if self.run is not None else None
        if not mem:
            return None, ""
        pos = self.position()
        cells = mem["cells"]
        v = max(speed or 0, 10)
        look = 40 + v * 2.2                               # metres: further ahead when faster
        cap, note = None, ""
        here = int(pos // STEP_M)
        for i in range(here + 1, min(len(cells), here + 1 + int(look // STEP_M) + 1)):
            c = cells[i]
            dist = (i - here) * STEP_M
            e = c.get("e", {})
            want = None
            if (c.get("c") or 0) >= 30:                   # sharp bend ahead
                want = c["v"] if c.get("v") else curve_mph
                want = min(want, curve_mph + 5) if (c.get("c") or 0) >= 45 else want
                why = "sharp bend"
            if e.get("stop", 0) >= 0.8 or e.get("rail", 0) >= 0.8:
                want, why = 12.0, "stop" if e.get("stop", 0) >= 0.8 else "railroad crossing"
            if e.get("struggle", 0) >= 0.8 or e.get("stuck", 0) >= 0.8 or e.get("lost", 0) >= 1.5:
                w2 = max(10.0, (c.get("v") or curve_mph) * 0.8)
                if want is None or w2 < want:
                    want, why = w2, "tricky spot"
            if e.get("cones", 0) >= 0.8:
                want, why = 10.0, "cones / checkpoint"
            if want is None:
                continue
            # brake gently: allowed speed now = want + (time to slow at ~8 mph/s over this distance)
            allowed = want + max(0.0, dist - 10) * 0.35
            if cap is None or allowed < cap:
                cap, note = allowed, f"remembered {why} in {dist:.0f} m"
        if cap is not None and cap >= limit:
            return None, ""
        return cap, note

    def summary(self, key=None):
        mem = self.known(key)
        if not mem:
            return "new route - remembering it this run" if (key or self.key) else ""
        t = mem.get("times") or []
        km = len(mem["cells"]) * STEP_M / 1000
        best = f", best {min(t) // 60}:{min(t) % 60:02d}" if t else ""
        last = f", last {t[-1] // 60}:{t[-1] % 60:02d}" if t else ""
        return f"remembered from {mem['runs']} run(s), {km:.1f} km{best}{last}"

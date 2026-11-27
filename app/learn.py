"""
Learns how this vehicle should be driven, from you and from its own driving. Learning is quick: a few corners
are enough to change its behaviour.

  Watching you (manual driving, app not steering):
    - how fast you take each kind of bend   -> its corner speeds
    - how hard you steer for a given bend   -> its steering strength
    - where you brake before stopping       -> how early it starts braking
  Watching itself (app driving):
    - a bend it couldn't hold (full steering lock and still drifting wide) -> slower there next time
    - clean bends                                                         -> creeps back up to your speed
    - running wide of the lane in the game view                          -> a little more steering

Saved per route profile in learned.json (in the app's data folder). Tuning tab -> Reset learning clears it.
"""
import json
import os
import threading
import time

BINS = (0, 5, 10, 15, 20, 30, 40, 60, 90, 181)      # bend sharpness (degrees) buckets


def _bin(curve):
    c = abs(curve)
    for i in range(len(BINS) - 1):
        if c < BINS[i + 1]:
            return i
    return len(BINS) - 2


class Learner:
    FAST = 0.30          # how much one new observation moves what it has learned (0.3 = fast)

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
        self._dirty_t = 0
        self._man = None          # manual-driving tracker
        self._auto = {}           # app-driving tracker

    def prof(self, name):
        p = self.data.setdefault(name or "Default", {})
        p.setdefault("corner_mph", [None] * (len(BINS) - 1))
        p.setdefault("steer_scale", 1.0)
        p.setdefault("brake_lead", 1.0)      # >1 = start braking earlier
        p.setdefault("samples", 0)
        return p

    # ---------------------------------------------------------------- reading
    def corner_speed(self, name, curve, default):
        """Learned speed for a bend this sharp, or `default`."""
        with self.lock:
            v = self.prof(name)["corner_mph"][_bin(curve)]
        return default if v is None else min(default + 10, v)   # never more than 10 above the profile

    def steer_scale(self, name):
        with self.lock:
            return self.prof(name)["steer_scale"]

    def brake_lead(self, name):
        with self.lock:
            return self.prof(name)["brake_lead"]

    def summary(self, name):
        with self.lock:
            p = self.prof(name)
            known = sum(1 for v in p["corner_mph"] if v is not None)
            return f"{p['samples']} observations, {known}/{len(BINS) - 1} bend types, steering x{p['steer_scale']:.2f}"

    def reset(self, name=None):
        with self.lock:
            if name:
                self.data.pop(name, None)
            else:
                self.data = {}
            self._dirty_t = 1
        self.save(force=True)

    # ---------------------------------------------------------------- learning
    def _set_corner(self, p, curve, mph, rate):
        i = _bin(curve)
        old = p["corner_mph"][i]
        p["corner_mph"][i] = round(mph if old is None else old + (mph - old) * rate, 1)
        # sharper bends are never faster than gentler ones
        for j in range(i + 1, len(p["corner_mph"])):
            if p["corner_mph"][j] is not None and p["corner_mph"][j] > p["corner_mph"][i]:
                p["corner_mph"][j] = p["corner_mph"][i]
        for j in range(0, i):
            if p["corner_mph"][j] is not None and p["corner_mph"][j] < p["corner_mph"][i]:
                p["corner_mph"][j] = p["corner_mph"][i]
        p["samples"] += 1
        self._dirty_t = self._dirty_t or time.time()

    def observe_manual(self, name, curve, speed, steer_keys, brake_key, gas_key, now):
        """
        Called ~5x a second while YOU drive (route visible, app not steering).
        curve = route bend ahead (deg), steer_keys = -1/0/+1 (A/D held), speed in mph.
        """
        if speed is None or speed < 4:
            self._man = None if speed is None else self._man
            if self._man and speed is not None and speed <= 1 and self._man.get("brake_from"):
                self._learn_stop(name, self._man)
            return
        m = self._man or {"t": now, "bend_speeds": [], "steer": [], "brake_from": None}
        self._man = m
        if abs(curve) >= 5:
            m["bend_speeds"].append((curve, speed))
        if abs(curve) >= 8:
            m["steer"].append((abs(curve), 1.0 if steer_keys else 0.0))
        if brake_key and not m["brake_from"]:
            m["brake_from"] = (now, speed)
        if gas_key:
            m["brake_from"] = None
        # every ~1.5 s fold what was seen into the profile
        if now - m["t"] > 1.5:
            m["t"] = now
            with self.lock:
                p = self.prof(name)
                if m["bend_speeds"]:
                    c = max((b[0] for b in m["bend_speeds"]), key=abs)
                    s = sum(b[1] for b in m["bend_speeds"]) / len(m["bend_speeds"])
                    self._set_corner(p, c, s, self.FAST)
                if len(m["steer"]) >= 5:
                    duty = sum(x[1] for x in m["steer"]) / len(m["steer"])
                    need = min(1.0, sum(x[0] for x in m["steer"]) / len(m["steer"]) / 45.0)
                    if need > 0.15:
                        ratio = max(0.6, min(1.6, duty / need))
                        p["steer_scale"] = round(p["steer_scale"] + (ratio - p["steer_scale"]) * 0.2, 3)
            m["bend_speeds"], m["steer"] = [], []

    def _learn_stop(self, name, m):
        t0, v0 = m["brake_from"]
        m["brake_from"] = None
        dur = time.time() - t0
        if v0 < 8 or dur <= 0.3:
            return
        # how long you took to stop from that speed vs a firm stop (~22 mph/s): >1 means you brake earlier
        lead = max(0.7, min(2.0, dur / (v0 / 22.0)))
        with self.lock:
            p = self.prof(name)
            p["brake_lead"] = round(p["brake_lead"] + (lead - p["brake_lead"]) * self.FAST, 3)
            p["samples"] += 1
            self._dirty_t = self._dirty_t or time.time()

    def observe_auto(self, name, curve, speed, steer_mag, angle, lane, now):
        """
        Called every drive tick while the app drives.
        steer_mag = 0..1 steering command, angle = heading error now (deg), lane = game-view lane offset or None.
        """
        if speed is None or speed < 6:
            return
        a = self._auto
        bend = abs(curve) >= 10
        if bend and not a.get("in"):
            a.update({"in": True, "curve": curve, "speed": speed, "worst": abs(angle), "t": now, "lock_t": 0.0,
                      "last": now})
        elif bend:
            dt = now - a["last"]
            a["last"] = now
            a["worst"] = max(a["worst"], abs(angle))
            a["curve"] = max(a["curve"], curve, key=abs)
            if steer_mag > 0.95 and abs(angle) > 18:
                a["lock_t"] += dt                      # full lock and still not pointing where it should
        elif a.get("in"):
            a["in"] = False
            if now - a["t"] > 0.6:
                with self.lock:
                    p = self.prof(name)
                    i = _bin(a["curve"])
                    cur = p["corner_mph"][i]
                    if a["lock_t"] > 0.4 or a["worst"] > 40:
                        self._set_corner(p, a["curve"], (cur or a["speed"]) * 0.85, 1.0)     # too fast: slow down
                    elif a["worst"] < 22:
                        self._set_corner(p, a["curve"], (cur or a["speed"]) + 1.0, 1.0)      # clean: creep up
        # running wide of the lane in a bend: steering a touch too weak
        if lane is not None and bend and abs(lane) > 0.06 and (lane > 0) == (curve > 0):
            with self.lock:
                p = self.prof(name)
                p["steer_scale"] = round(min(1.6, p["steer_scale"] + 0.002), 3)
                self._dirty_t = self._dirty_t or time.time()

    # ---------------------------------------------------------------- gears
    def shift_speed(self, vehicle, gear):
        """Speed (mph) to shift up out of `gear`, learned for this car (default ~12 mph per gear)."""
        with self.lock:
            v = self.data.setdefault("_shift", {}).get(vehicle, {}).get(str(gear))
        return v if v else 12.0 * gear + 4

    def learn_shift(self, vehicle, gear, mph, rate=None):
        rate = self.FAST + 0.1 if rate is None else rate
        if mph < 6:
            return
        with self.lock:
            t = self.data.setdefault("_shift", {}).setdefault(vehicle, {})
            old = t.get(str(gear))
            new = mph if old is None else old + (mph - old) * rate
            lower = t.get(str(gear - 1))
            if lower and new < lower + 3:          # each gear must reach further than the one below it
                return
            t[str(gear)] = round(new, 1)
            self._dirty_t = self._dirty_t or time.time()

    # ---------------------------------------------------------------- saving
    def save(self, force=False):
        if not self._dirty_t or (not force and time.time() - self._dirty_t < 20):
            return
        with self.lock:
            data = json.dumps(self.data, indent=1)
            self._dirty_t = 0
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w") as f:
                f.write(data)
            os.replace(tmp, self.path)
        except OSError:
            pass

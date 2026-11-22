"""
Fishing memory: the fishing loop learns from every cast and every fight, and remembers it between sessions.

  Reeling (remembered per fishing rod - "Old Fishing Rod", "Master Fishing Rod"... behave differently):
    - overshoot: how much the tension keeps rising after letting go. Learned from every release, so it lets
      go early by exactly that much (the main thing that keeps fish from escaping).
    - limits: how high it lets the tension go. Escapes make it more careful; a streak of clean catches makes
      it bolder (faster catches). Also learned from YOU when you reel by hand with the app open.
    - fight time and escape rate.
  Casting:
    - cast strength (how long the cast is held) and where it aims (middle / left / right / further out)
      are tried out and scored by how soon a fish bites; the best ones are used most of the time.
    - how long fish usually take to bite: sets when to give up and cast again.
  Catches: every species caught, how many, and the biggest one.

Saved in a small SQLite database (memory.db) in the app's data folder, after every cast, fight and catch, so
nothing is lost when the app closes or updates. It's loaded when the app starts.
"""
import json
import sqlite3
import os
import random
import re
import threading
import time

HOLDS = [0.3, 0.6, 0.9, 1.2, 1.6]                     # cast hold times to try (seconds)
AIMS = ["middle", "left", "right", "far"]           # where on the water to aim


class FishMemory:
    def __init__(self, path):
        self.lock = threading.Lock()
        folder = os.path.dirname(path)
        self.path = os.path.join(folder, "memory.db")
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS memory (name TEXT PRIMARY KEY, data TEXT, updated REAL)")
        self.db.commit()
        row = self.db.execute("SELECT data FROM memory WHERE name='fishing'").fetchone()
        self.data = {}
        if row:
            try:
                self.data = json.loads(row[0])
            except ValueError:
                self.data = {}
        elif os.path.isfile(os.path.join(folder, "fish_memory.json")):      # move the old file into the database
            try:
                with open(os.path.join(folder, "fish_memory.json")) as f:
                    self.data = json.load(f)
            except (OSError, ValueError):
                self.data = {}
        self.data.setdefault("rods", {})
        self.data.setdefault("cast", {"holds": {}, "aims": {}, "waits": []})
        self.data.setdefault("fish", {})
        self.data.setdefault("manual", {"release": None, "press": None, "n": 0})
        self.data.setdefault("timing", {"inv_open": 0.6, "tip": 0.3})
        self.save(touch=False)                       # (a fresh, empty memory never looks newer than the website's)

    # ---------------------------------------------------------------- reeling
    def rod(self, name):
        name = (name or "Fishing rod")[:40]
        with self.lock:
            r = self.data["rods"].setdefault(name, {})
            r.setdefault("hi", 0.78)
            r.setdefault("lo", 0.60)
            r.setdefault("overshoot", 0.05)
            r.setdefault("catches", 0)
            r.setdefault("escapes", 0)
            r.setdefault("streak", 0)
            r.setdefault("fight_s", None)
            return r

    def learn_overshoot(self, rod, amount):
        """Tension kept rising by `amount` after a release."""
        if amount < 0 or amount > 0.5:
            return
        r = self.rod(rod)
        with self.lock:
            r["overshoot"] = round(r["overshoot"] * 0.8 + amount * 0.2, 4)

    def fight_done(self, rod, landed, seconds, peak):
        r = self.rod(rod)
        with self.lock:
            if landed:
                r["catches"] += 1
                r["streak"] += 1
                r["fight_s"] = round(seconds if r["fight_s"] is None else r["fight_s"] * 0.8 + seconds * 0.2, 1)
                if r["streak"] >= 3 and peak < r["hi"] + 0.05:     # clean streak: a little bolder
                    r["hi"] = min(0.86, r["hi"] + 0.02)
                    r["lo"] = min(0.70, r["lo"] + 0.02)
                    r["streak"] = 0
            else:
                r["escapes"] += 1
                r["streak"] = 0
                r["hi"] = max(0.55, r["hi"] - 0.06)                # escape: clearly more careful
                r["lo"] = max(0.35, r["lo"] - 0.06)
        self.save()

    def learn_manual(self, kind, tension):
        """You reel by hand with the app open: learn the tension where you let go / press again."""
        m = self.data["manual"]
        with self.lock:
            old = m.get(kind)
            m[kind] = round(tension if old is None else old * 0.85 + tension * 0.15, 3)
            m["n"] = m.get("n", 0) + 1

    def limits(self, rod):
        """(hi, lo, overshoot) to reel with, blending in your own hand-reeling style once there's enough of it."""
        r = self.rod(rod)
        hi, lo = r["hi"], r["lo"]
        m = self.data["manual"]
        if m.get("n", 0) >= 10 and m.get("release") and m.get("press"):
            hi = (hi * 2 + min(0.86, m["release"])) / 3
            lo = (lo * 2 + min(hi - 0.08, m["press"])) / 3
        return hi, lo, r["overshoot"]

    # ---------------------------------------------------------------- casting
    def _pick(self, table, options):
        """Mostly the best-scoring option, sometimes another one to keep learning (each tried twice first)."""
        for o in options:
            if table.get(str(o), {}).get("n", 0) < 2:
                return o
        if random.random() < 0.15:
            return random.choice(options)
        return max(options, key=lambda o: table.get(str(o), {}).get("score", 0))

    def choose_cast(self, default_hold, learn=True):
        with self.lock:
            c = self.data["cast"]
            if not learn:
                return default_hold, "middle"
            hold = self._pick(c["holds"], HOLDS)
            aim = self._pick(c["aims"], AIMS)
            return hold, aim

    def cast_result(self, hold, aim, waited, bit):
        """A cast ended: a bite after `waited` seconds (bit=True) or a recast without a bite."""
        score = (60.0 / max(3.0, waited)) if bit else 0.0          # bites per minute this cast was worth
        with self.lock:
            c = self.data["cast"]
            for table, key in ((c["holds"], str(hold)), (c["aims"], aim)):
                e = table.setdefault(key, {"n": 0, "score": 0.0})
                e["n"] += 1
                e["score"] = round(score if e["n"] == 1 else e["score"] * 0.75 + score * 0.25, 3)
            if bit:
                c["waits"] = (c["waits"] + [round(waited, 1)])[-40:]
        self.save()

    def recast_after(self, default):
        """Give up on a cast after ~2.5x the usual bite wait (20-120 s), once a few bites are known."""
        w = sorted(self.data["cast"]["waits"])
        if len(w) < 4:
            return default
        return max(20.0, min(120.0, w[len(w) // 2] * 2.5))

    def best_cast(self):
        c = self.data["cast"]
        hb = max(c["holds"].items(), key=lambda kv: kv[1]["score"], default=(None, None))[0]
        ab = max(c["aims"].items(), key=lambda kv: kv[1]["score"], default=(None, None))[0]
        return hb, ab

    # ---------------------------------------------------------------- catches
    def caught(self, name):
        if not name:
            return
        m = re.search(r"\(\s*([\d.]+)\s*lb", name)
        lb = float(m.group(1)) if m else None
        species = self.species_of(name) or name.strip()[:60]
        with self.lock:
            f = self.data["fish"].setdefault(species, {"n": 0, "best": None})
            f["n"] += 1
            if lb is not None and (f["best"] is None or lb > f["best"]):
                f["best"] = lb
        self.save()

    # ---------------------------------------------------------------- keep / drop
    @staticmethod
    def _norm(t):
        return re.sub(r"[^a-z]", "", (t or "").lower())

    def species_of(self, name):
        """Clean species name from what was read ('Medium Common Atlantic Menhaden (0.7lb)' -> 'Atlantic Menhaden'),
        snapped to a species seen before when the text recognition misread a letter or two."""
        if not name:
            return None
        sp = re.sub(r"\(.*?\)", "", name).strip()
        sp = re.sub(r"^(an?\s+)?((Tiny|Small|Medium|Large|Huge|Giant|Massive)\s+)?"
                    r"((Common|Uncommon|Rare|Epic|Legendary|Mythic|Exotic)\s+)?", "", sp, flags=re.I).strip()
        import difflib
        known = list(self.data["fish"]) + list(self.data.get("seen", {}))
        close = difflib.get_close_matches(sp, known, n=1, cutoff=0.82)
        return close[0] if close else sp[:60]

    def keep(self, name, keywords, record=True):
        """True = keep, False = drop, None = can't tell (unreadable: keep it to be safe)."""
        sp = self.species_of(name)
        if not sp or len(self._norm(sp)) < 3:
            return None
        n = self._norm(sp)
        words = [self._norm(w) for w in sp.split()]
        import difflib
        verdict = False
        for k in keywords:
            kn = self._norm(k)
            if not kn:
                continue
            # a letter or two misread still counts (better to keep one fish too many than drop a shark)
            if kn in n or any(difflib.SequenceMatcher(None, kn, w).ratio() >= 0.78 for w in words):
                verdict = True
                break
        if not record:
            return verdict
        with self.lock:
            seen = self.data.setdefault("seen", {})
            e = seen.setdefault(sp, {"n": 0, "kept": 0, "dropped": 0})
            e["n"] += 1
            e["kept" if verdict else "dropped"] += 1
        return verdict

    def seen(self):
        """Species the app has looked at in the inventory, most common first."""
        return sorted(self.data.get("seen", {}).items(), key=lambda kv: -kv[1]["n"])

    # ---------------------------------------------------------------- misc
    def summary(self, rod):
        r = self.rod(rod)
        hi, lo, ov = self.limits(rod)
        total = r["catches"] + r["escapes"]
        esc = f"{r['escapes'] / total * 100:.0f}% escape" if total else "no fights yet"
        hold, aim = self.best_cast()
        waits = self.data["cast"]["waits"]
        bite = f", bites in ~{sorted(waits)[len(waits) // 2]:.0f}s" if waits else ""
        return (f"{rod or 'Rod'}: lets go at {hi * 100:.0f}% (overshoot {ov * 100:.0f}%), {esc}"
                + (f", fights ~{r['fight_s']:.0f}s" if r["fight_s"] else "")
                + (f" · best cast {hold}s aimed {aim}{bite}" if hold else ""))

    def species(self):
        return sorted(self.data["fish"].items(), key=lambda kv: -kv[1]["n"])

    def reset(self):
        with self.lock:
            self.data = {"rods": {}, "cast": {"holds": {}, "aims": {}, "waits": []}, "fish": {},
                         "manual": {"release": None, "press": None, "n": 0}, "timing": {"inv_open": 0.6, "tip": 0.3}}
        self.save()

    def snapshot(self):
        """Everything learned, for syncing through your website (encrypted before it leaves this Mac)."""
        with self.lock:
            return {"v": 1, "updated": self.data.get("_updated", 0), "fishing": json.loads(json.dumps(self.data))}

    def adopt(self, snap, force=False):
        """Use memory pulled from the database if it's newer than what's on this Mac (or always, with force).
        True if adopted."""
        if not isinstance(snap, dict) or snap.get("v") != 1 or not isinstance(snap.get("fishing"), dict):
            return False
        if not force and snap.get("updated", 0) <= self.data.get("_updated", 0):
            return False
        with self.lock:
            self.data = json.loads(json.dumps(snap["fishing"]))
            for k, v in (("rods", {}), ("cast", {"holds": {}, "aims": {}, "waits": []}), ("fish", {}),
                         ("manual", {"release": None, "press": None, "n": 0}), ("timing", {"inv_open": 0.6, "tip": 0.3})):
                self.data.setdefault(k, v)
        self.save(touch=False)
        return True

    def wipe(self):
        """Delete the memory files on this Mac and start empty (the database copy isn't touched)."""
        folder = os.path.dirname(self.path)
        with self.lock:
            try:
                self.db.close()
            except sqlite3.Error:
                pass
            for f in (self.path, self.path + "-journal", self.path + "-wal", self.path + "-shm",
                      os.path.join(folder, "fish_memory.json")):
                try:
                    os.remove(f)
                except OSError:
                    pass
            self.db = sqlite3.connect(self.path, check_same_thread=False)
            self.db.execute("CREATE TABLE IF NOT EXISTS memory (name TEXT PRIMARY KEY, data TEXT, updated REAL)")
            self.db.commit()
            self.data = {"rods": {}, "cast": {"holds": {}, "aims": {}, "waits": []}, "fish": {},
                         "manual": {"release": None, "press": None, "n": 0}, "timing": {"inv_open": 0.6, "tip": 0.3},
                         "_updated": 0}
        self.save(touch=False)

    def save(self, touch=True):
        with self.lock:
            if touch:
                self.data["_updated"] = round(time.time(), 3)
            text = json.dumps(self.data)
            try:
                self.db.execute("INSERT OR REPLACE INTO memory (name, data, updated) VALUES ('fishing', ?, ?)",
                                (text, time.time()))
                self.db.commit()
            except sqlite3.Error:
                pass

    # ---------------------------------------------------------------- fish in the inventory, by weight
    def inv_name(self, weight):
        """Name of the fish with this weight label that's in your inventory (read before), or None."""
        return self.data.get("inv_names", {}).get(str(weight)) if weight else None

    def set_inv_name(self, weight, name):
        if not weight or not name:
            return
        with self.lock:
            d = self.data.setdefault("inv_names", {})
            d.pop(str(weight), None)
            d[str(weight)] = name[:60]
            while len(d) > 300:                        # oldest first
                d.pop(next(iter(d)))

    def forget_inv_name(self, weight):
        with self.lock:
            self.data.get("inv_names", {}).pop(str(weight), None)

    # ---------------------------------------------------------------- inventory speed
    def timing(self, key):
        return self.data["timing"].get(key, 0.4)

    def learn_timing(self, key, seconds, ok=True):
        """How long the inventory takes to open / the name pop-up takes to show. Learns the shortest wait that
        works: a little shorter after a success, clearly longer after a miss."""
        with self.lock:
            t = self.data["timing"]
            old = t.get(key, 0.4)
            if ok:
                t[key] = round(max(0.08, min(old, seconds) * 0.7 + old * 0.3 - 0.01), 3)
            else:
                t[key] = round(min(1.5, old + 0.15), 3)

    # ---------------------------------------------------------------- lifetime stats (synced to the website)
    def life(self):
        with self.lock:
            return self.data.setdefault("life", {"seconds": 0.0, "caught": 0, "escaped": 0, "sessions": []})

    def add_time(self, seconds):
        L = self.life()
        with self.lock:
            L["seconds"] = round(L["seconds"] + max(0.0, seconds), 1)

    def add_result(self, landed):
        L = self.life()
        with self.lock:
            L["caught" if landed else "escaped"] += 1

    def end_session(self, start, end, caught, escaped):
        if caught == 0 and escaped == 0:
            return
        L = self.life()
        with self.lock:
            L["sessions"] = (L["sessions"] + [{"start": round(start), "end": round(end), "caught": caught,
                                              "escaped": escaped}])[-60:]
        self.save()

    def export(self):
        """What the website keeps for your code (encrypted with the code before it leaves this Mac)."""
        with self.lock:
            return {"v": 1, "updated": round(time.time()), "life": dict(self.data.get("life", {})),
                    "species": dict(self.data["fish"]),
                    "rods": {k: {x: v.get(x) for x in ("catches", "escapes", "uses", "max")}
                             for k, v in self.data["rods"].items()}}

    # ---------------------------------------------------------------- rod durability
    def rod_uses(self, rod, cur, mx):
        """Record a reading of the rod's uses left (e.g. 80/100). Returns (cur, max, uses per catch, catches left)."""
        r = self.rod(rod)
        with self.lock:
            prev = r.get("uses")
            if prev is not None and cur < prev and r.get("_c_at") is not None:
                catches = max(1, r["catches"] - r["_c_at"])
                per = (prev - cur) / catches
                r["per_catch"] = round(per if r.get("per_catch") is None else r["per_catch"] * 0.7 + per * 0.3, 3)
            if prev is None or cur != prev:
                r["_c_at"] = r["catches"]
            r["uses"], r["max"] = cur, mx
            per = r.get("per_catch") or 1.0
            left = int(cur / per) if per > 0 else None
        self.save()
        return cur, mx, r.get("per_catch"), left

    def counts(self):
        rods = self.data["rods"]
        return {"catches": sum(r.get("catches", 0) for r in rods.values()),
                "species": len(self.data["fish"]), "casts": sum(e.get("n", 0) for e in self.data["cast"]["holds"].values())}

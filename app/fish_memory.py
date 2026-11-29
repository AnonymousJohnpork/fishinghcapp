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

Saved in a small SQLite database (memory.db) in the app's data folder. Changes are written a few seconds after
they happen (grouped, so a busy fight doesn't rewrite the file over and over) and always when the app closes.
On every load the memory is checked and repaired: bad values are fixed or dropped, a damaged record is kept aside
and the last good backup (taken every 30 minutes) is used instead, and a damaged database file is moved aside
rather than crashing the app.
"""
import atexit
import json
import sqlite3
import os
import random
import re
import threading
import time

HOLDS = [0.3, 0.6, 0.9, 1.2, 1.6]                     # cast hold times to try (seconds)
AIMS = ["middle", "left", "right", "far"]           # where on the water to aim


def _plain(o):
    """numpy numbers / yes-no from screen readings -> plain JSON values."""
    if hasattr(o, "item"):
        return o.item()
    return str(o)


class FishMemory:
    SAVE_DELAY = 3.0                                 # s: changes are grouped and written this long after
    BACKUP_EVERY = 1800                              # s: a backup copy of good memory, to restore from

    def __init__(self, path):
        self.lock = threading.Lock()
        folder = os.path.dirname(path)
        self.path = os.path.join(folder, "memory.db")
        self.health = []                             # what the check on load found and fixed (shown in the app)
        self._dirty = False
        self._flush_t = None
        self._last_backup = 0.0
        self.db = self._open_db()
        self.data = self._load(folder)
        fixes = self.repair()
        if fixes:
            self.health.append(f"fixed {fixes} bad value(s) in the memory")
        self.save(touch=False)                       # (a fresh, empty memory never looks newer than the website's)
        self.flush()
        atexit.register(self.flush)

    def _open_db(self):
        """Open memory.db; a damaged file is moved aside (memory.db.damaged-<time>) instead of crashing the app."""
        for attempt in (0, 1):
            try:
                db = sqlite3.connect(self.path, check_same_thread=False)
                db.execute("CREATE TABLE IF NOT EXISTS memory (name TEXT PRIMARY KEY, data TEXT, updated REAL)")
                if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise sqlite3.DatabaseError("quick_check failed")
                db.commit()
                return db
            except sqlite3.DatabaseError:
                try:
                    db.close()
                except Exception:  # noqa: BLE001
                    pass
                if attempt:
                    break
                try:
                    os.replace(self.path, self.path + time.strftime(".damaged-%Y%m%d-%H%M%S"))
                    self.health.append("the memory database was damaged - moved it aside and started a new one")
                except OSError:
                    pass
        return sqlite3.connect(":memory:", check_same_thread=False)     # last resort: run without saving

    def _row(self, name):
        try:
            r = self.db.execute("SELECT data FROM memory WHERE name=?", (name,)).fetchone()
            return r[0] if r else None
        except sqlite3.Error:
            return None

    def _load(self, folder):
        text = self._row("fishing")
        if text is not None:
            try:
                d = json.loads(text)
                if isinstance(d, dict):
                    return d
                raise ValueError("not an object")
            except ValueError:
                try:                                  # keep the damaged copy, then use the last good backup
                    self.db.execute("INSERT OR REPLACE INTO memory (name, data, updated) VALUES (?, ?, ?)",
                                    (time.strftime("fishing.damaged-%Y%m%d-%H%M%S"), text, time.time()))
                    self.db.commit()
                except sqlite3.Error:
                    pass
                bak = self._row("fishing.bak")
                try:
                    d = json.loads(bak) if bak else None
                except ValueError:
                    d = None
                if isinstance(d, dict):
                    self.health.append("the saved memory was damaged - restored the last backup")
                    return d
                self.health.append("the saved memory was damaged and there was no backup - starting fresh "
                                   "(use Retrieve now to get your memory back from the website)")
                return {}
        old = os.path.join(folder, "fish_memory.json")
        if os.path.isfile(old):                       # move the old file into the database
            try:
                with open(old) as f:
                    d = json.load(f)
                return d if isinstance(d, dict) else {}
            except (OSError, ValueError):
                return {}
        return {}

    @staticmethod
    def _f(v, lo=None, hi=None, default=0.0):
        try:
            v = float(v)
            if v != v or v in (float("inf"), float("-inf")):
                raise ValueError
        except (TypeError, ValueError):
            return default, True
        nv = v if lo is None else max(lo, v)
        nv = nv if hi is None else min(hi, nv)
        return nv, nv != v

    def repair(self, data=None):
        """
        Check every part of the memory and fix what's broken (wrong types, impossible numbers, damaged log
        entries). Returns how many things were fixed. Never throws.
        """
        d = self.data if data is None else data
        fixes = 0
        defaults = {"rods": {}, "cast": {"holds": {}, "aims": {}, "waits": []}, "fish": {},
                    "manual": {"release": None, "press": None, "n": 0}, "timing": {"inv_open": 0.6, "tip": 0.3}}
        for k, v in defaults.items():
            if not isinstance(d.get(k), dict):
                fixes += k in d
                d[k] = json.loads(json.dumps(v))
        for k, typ in (("catch_log", list), ("life", dict), ("inv_names", dict), ("items", dict), ("rod_look", dict),
                       ("item_icons", list)):
            if k in d and not isinstance(d[k], typ):
                del d[k]
                fixes += 1
        # rods: fighting zones must be numbers inside their safe ranges, in order
        for name in list(d["rods"]):
            r = d["rods"][name]
            if not isinstance(r, dict):
                del d["rods"][name]
                fixes += 1
                continue
            for k, (lo, hi) in self.BOUNDS.items():
                if k in r:
                    r[k], bad = self._f(r[k], lo, hi, self.FIGHT[k])
                    fixes += bad
            for k in ("catches", "escapes", "streak"):
                if k in r:
                    v, bad = self._f(r[k], 0, None, 0)
                    r[k] = int(v)
                    fixes += bad
            if "lessons" in r and not isinstance(r["lessons"], list):
                r["lessons"] = []
                fixes += 1
            if all(k in r for k in ("ease", "release", "resume", "floor")):
                before = (r["ease"], r["resume"], r["floor"])
                self._tidy(r)
                fixes += before != (r["ease"], r["resume"], r["floor"])
        # fish: counts and biggest weights
        for sp in list(d["fish"]):
            f = d["fish"][sp]
            if not isinstance(f, dict) or not isinstance(sp, str) or not sp.strip():
                del d["fish"][sp]
                fixes += 1
                continue
            v, bad = self._f(f.get("n", 0), 0, None, 0)
            f["n"] = int(v)
            fixes += bad
            if f.get("best") is not None:
                v, bad = self._f(f["best"], 0, 100000, None)
                f["best"] = None if bad or not v else v
                fixes += bad
            if "rarity" in f and not isinstance(f["rarity"], dict):
                f["rarity"] = {}
                fixes += 1
        # catch log: keep only well-formed entries, oldest first
        if "catch_log" in d:
            good = []
            for e in d["catch_log"][-4000:]:
                if isinstance(e, dict) and isinstance(e.get("sp"), str) and isinstance(e.get("t"), (int, float)) \
                        and isinstance(e.get("ft", 0), (int, float)):
                    good.append(e)
                else:
                    fixes += 1
            if any(b["t"] < a["t"] for a, b in zip(good, good[1:])):
                good.sort(key=lambda e: e["t"])
                fixes += 1
            d["catch_log"] = good
        if "life" in d:
            L = d["life"]
            for k in ("seconds", "caught", "escaped"):
                v, bad = self._f(L.get(k, 0), 0, None, 0)
                L[k] = v if k == "seconds" else int(v)
                fixes += bad
            if not isinstance(L.get("sessions", []), list):
                L["sessions"] = []
                fixes += 1
        for k in list(d["timing"]):
            v, bad = self._f(d["timing"][k], 0.05, 3.0, 0.4)
            d["timing"][k] = v
            fixes += bad
        if "inv_names" in d:
            for k in list(d["inv_names"]):
                v = d["inv_names"][k]
                if not (isinstance(v, str) or (isinstance(v, dict) and isinstance(v.get("n"), str))):
                    del d["inv_names"][k]
                    fixes += 1
        return fixes

    # ---------------------------------------------------------------- reeling
    # how the app fights the tension, per rod (learned). Fractions of the bar; the red line is at 1.0.
    FIGHT = {"ease": 0.52,      # from here: ease off (lighter clicks) - "release slightly past 50-60%"
             "release": 0.66,   # here (or predicted to get here): let go completely
             "resume": 0.45,    # reel again once it's back down here (don't let it fall away)
             "floor": 0.20,     # never let it sink below this once the fight is on: reel harder
             "lead": 0.22}      # s: how far ahead it predicts (capture + key + game reaction)
    BOUNDS = {"ease": (0.38, 0.62), "release": (0.50, 0.74), "resume": (0.28, 0.55), "floor": (0.10, 0.35),
              "lead": (0.12, 0.55)}

    def rod(self, name):
        name = (name or "Fishing rod")[:40]
        with self.lock:
            r = self.data["rods"].setdefault(name, {})
            if r.get("v") != 2:                        # new fighting style: start from the safe defaults
                r.update({k: v for k, v in self.FIGHT.items()})
                r["v"] = 2
            for k, v in self.FIGHT.items():
                r.setdefault(k, v)
            r.setdefault("overshoot", 0.05)
            r.setdefault("catches", 0)
            r.setdefault("escapes", 0)
            r.setdefault("streak", 0)
            r.setdefault("fight_s", None)
            r.setdefault("lessons", [])
            r["hi"], r["lo"] = r["release"], r["resume"]          # (older names, still read in places)
            return r

    def _nudge(self, r, key, delta):
        lo, hi = self.BOUNDS[key]
        r[key] = round(max(lo, min(hi, r[key] + delta)), 3)

    def _tidy(self, r):
        """Keep the zones in order: floor < resume < ease < release."""
        r["ease"] = round(min(r["ease"], r["release"] - 0.06), 3)
        r["resume"] = round(min(r["resume"], r["ease"] - 0.04), 3)
        r["floor"] = round(min(r["floor"], r["resume"] - 0.12), 3)
        r["hi"], r["lo"] = r["release"], r["resume"]

    def learn_overshoot(self, rod, amount):
        """Tension kept rising by `amount` after a release."""
        if amount < 0 or amount > 0.5:
            return
        r = self.rod(rod)
        with self.lock:
            r["overshoot"] = round(r["overshoot"] * 0.8 + amount * 0.2, 4)

    def fight_done(self, rod, landed, seconds, peak, stats=None):
        """
        Learn from every fight - a miss AND a catch:
          - hit / got near the red line, or escaped high  -> let go earlier, predict further ahead
          - tension sank to (almost) 0 / escaped slack   -> reel again sooner, keep it higher
          - clean catch with room to spare                -> a little bolder (catches faster)
          - catch that came close to the red line         -> a little safer anyway
        Returns the lesson (shown in the app).
        """
        st = stats or {}
        if not landed and peak <= 0.02 and st.get("low") is None:
            return "got away before the tension showed - nothing learned"   # no readings: nothing to learn from
        r = self.rod(rod)
        strong = bool(st.get("strong"))
        if st.get("push") is not None:
            with self.lock:
                r["pushes"] = (r.get("pushes", []) + [st["push"]])[-60:]
        hit_red = st.get("hit_red", 0) > 0 or peak >= 0.95
        close = peak >= 0.86
        # real slack: the line went loose for a while mid-fight (a single 0 reading is noise)
        slack = st.get("slack", 0) >= 3 or (st.get("low") is not None and st["low"] <= 0.02 and st.get("slack", 0) >= 1)
        roomy = peak < r["release"] - 0.12          # never got near the top of its zone: room to push harder
        lesson = None
        with self.lock:
            if landed:
                r["catches"] += 1
                r["streak"] += 1
                r["fight_s"] = round(seconds if r["fight_s"] is None else r["fight_s"] * 0.8 + seconds * 0.2, 1)
                if hit_red or close:
                    self._nudge(r, "release", -0.02)
                    self._nudge(r, "ease", -0.015)
                    self._nudge(r, "lead", 0.02)
                    lesson = f"caught, but tension reached {peak * 100:.0f}% - letting go a bit earlier"
                elif slack:
                    self._nudge(r, "ease", 0.015 if roomy else 0.01)
                    self._nudge(r, "resume", 0.02)
                    self._nudge(r, "floor", 0.02)
                    if roomy:                                    # (otherwise resume is capped under ease and
                        self._nudge(r, "release", 0.01)          # the same lesson repeats forever)
                    lesson = "caught, but the line went slack mid-fight - reeling again sooner" + \
                        (" and a little harder" if roomy else "")
                elif r["streak"] >= 2:
                    self._nudge(r, "release", 0.01)              # clean: creep towards faster catches
                    self._nudge(r, "ease", 0.01)
                    self._nudge(r, "lead", -0.005)
                    r["streak"] = 0
                    lesson = f"clean catch (peak {peak * 100:.0f}%) - a little bolder"
                else:
                    lesson = f"clean catch (peak {peak * 100:.0f}%)"
            else:
                r["escapes"] += 1
                r["streak"] = 0
                if slack and not hit_red:
                    if roomy:
                        self._nudge(r, "release", 0.02)
                    self._nudge(r, "ease", 0.03)                 # (room for the higher resume point)
                    self._nudge(r, "resume", 0.05)
                    self._nudge(r, "floor", 0.05)
                    lesson = "escaped with slack line - keeping tension higher"
                else:
                    self._nudge(r, "release", -0.05)
                    self._nudge(r, "ease", -0.04)
                    self._nudge(r, "lead", 0.06)
                    lesson = (f"escaped at the red line (peak {peak * 100:.0f}%) - letting go earlier"
                              if hit_red else f"escaped (peak {peak * 100:.0f}%) - more careful")
            if strong:                                   # big fish (sharks, orcas...) get their own extra care
                care = r.get("strong_care", 0.0)
                if not landed or hit_red or close:
                    care = min(0.15, care + (0.04 if not landed else 0.02))
                    lesson = (lesson or "") + " · strong fish: extra careful next time"
                elif r["streak"] >= 1:
                    care = max(0.0, care - 0.01)
                r["strong_care"] = round(care, 3)
            self._tidy(r)
            r["lessons"] = (r.get("lessons", []) + [{"t": round(time.time()), "landed": bool(landed),
                                                    "peak": round(peak, 2), "low": st.get("low"),
                                                    "strong": strong, "lesson": lesson}])[-20:]
        self.save()
        return lesson

    def note_pull(self, name, push):
        """How hard this species pulls (shown in the app; sharks and orcas usually pull hardest)."""
        sp = self.species_of(name)
        if not sp or push is None:
            return
        with self.lock:
            f = self.data["fish"].get(sp)
            if f is not None:
                f["pull"] = round(push if f.get("pull") is None else f["pull"] * 0.7 + push * 0.3, 3)

    def learn_manual(self, kind, tension):
        """(old) single press/release points - kept for the summary; real learning is learn_manual_fight."""
        m = self.data["manual"]
        with self.lock:
            old = m.get(kind)
            m[kind] = round(tension if old is None else old * 0.85 + tension * 0.15, 3)
            m["n"] = m.get("n", 0) + 1

    def learn_manual_fight(self, rod, trace, landed):
        """
        You fished by hand with the app open: `trace` = [(time, tension, button down)]. From a fight YOU landed,
        learn where you ease off / let go / press again and how low you let it get, and move this rod's zones
        towards your style (a fifth of the way each time). Escapes teach what to avoid.
        """
        if len(trace) < 10:
            return None
        rels = [t for (_, t, d), (_, _, d2) in zip(trace, trace[1:]) if d and not d2]    # you let go here
        pres = [t for (_, t, d), (_, _, d2) in zip(trace, trace[1:]) if not d and d2]    # you pressed here
        ts = [t for _, t, _ in trace]
        peak = max(ts)
        on = next((i for i, t in enumerate(ts) if t > 0.25), None)
        low = min(ts[on:]) if on is not None else None
        r = self.rod(rod)
        m = self.data["manual"]
        with self.lock:
            m["fights"] = m.get("fights", 0) + 1
            m["landed"] = m.get("landed", 0) + (1 if landed else 0)
            if landed and len(rels) >= 2 and peak < 0.95:
                med = lambda xs: sorted(xs)[len(xs) // 2]
                q = lambda xs, f: sorted(xs)[int(len(xs) * f)]
                r["release"] = round(r["release"] * 0.8 + min(0.74, max(0.5, q(rels, 0.75))) * 0.2, 3)
                r["ease"] = round(r["ease"] * 0.8 + min(0.62, max(0.38, med(rels) - 0.04)) * 0.2, 3)
                if pres:
                    r["resume"] = round(r["resume"] * 0.8 + min(0.55, max(0.28, med(pres))) * 0.2, 3)
                if low is not None:
                    r["floor"] = round(r["floor"] * 0.8 + min(0.35, max(0.10, low)) * 0.2, 3)
                m["release"], m["press"] = round(med(rels), 3), (round(med(pres), 3) if pres else m.get("press"))
                lesson = (f"learned from your catch: you let go around {med(rels) * 100:.0f}%"
                          + (f", pressed again around {med(pres) * 100:.0f}%" if pres else ""))
            elif not landed and peak >= 0.95:
                self._nudge(r, "release", -0.02)
                lesson = "your fish escaped at the red line - the app will let go a bit earlier"
            else:
                lesson = None
            self._tidy(r)
            if lesson:
                r["lessons"] = (r.get("lessons", []) + [{"t": round(time.time()), "landed": bool(landed),
                                                        "peak": round(peak, 2), "low": low, "lesson": lesson,
                                                        "manual": True}])[-20:]
        self.save()
        return lesson

    def limits(self, rod):
        """(release, resume, overshoot) - older callers."""
        r = self.rod(rod)
        return r["release"], r["resume"], r["overshoot"]

    def fight_params(self, rod):
        r = self.rod(rod)
        p = {k: r[k] for k in self.FIGHT}
        p["strong_care"] = r.get("strong_care", 0.0)
        pushes = sorted(r.get("pushes", []))
        # "strong" = clearly harder than this rod's usual fish (learned), but at least the default
        p["strong_at"] = max(0.6, pushes[len(pushes) // 2] * 1.3) if len(pushes) >= 5 else 0.6
        return p, r["overshoot"]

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
        rarity = self.rarity_of(name)
        zm = re.search(r"\b(Tiny|Small|Medium|Large|Huge|Giant|Massive)\b", name, re.I)
        size = zm.group(1).title() if zm else None
        with self.lock:
            f = self.data["fish"].setdefault(species, {"n": 0, "best": None})
            f["n"] += 1
            if lb is not None and (f["best"] is None or lb > f["best"]):
                f["best"] = lb
            if rarity:
                f.setdefault("rarity", {})[rarity] = f.get("rarity", {}).get(rarity, 0) + 1
            L = self.data.setdefault("life", {"seconds": 0.0, "caught": 0, "escaped": 0, "sessions": []})
            # catch log for the statistics: when, what, how rare, and how much fishing time had passed
            self.data["catch_log"] = (self.data.get("catch_log", []) + [
                {"t": round(time.time()), "sp": species, "r": rarity, "z": size, "lb": lb,
                 "ft": round(L.get("seconds", 0.0)), "n": int(L.get("caught", 0))}])[-4000:]
        self.save()

    RARITIES = ("Common", "Uncommon", "Rare", "Epic", "Legendary", "Mythic", "Exotic")

    @classmethod
    def rarity_of(cls, name):
        m = re.search(r"\b(" + "|".join(cls.RARITIES) + r")\b", name or "", re.I)
        return m.group(1).title() if m else None

    def gap_note(self, name, keep_words=()):
        """For the alert on a special catch: 'first Shark in 23 catches (18 min of fishing)'."""
        log = self.data.get("catch_log", [])
        if not log:
            return None
        cur = log[-1]
        for label, match in self.stat_groups(keep_words)[1:] + self.stat_groups(keep_words)[:1]:
            if match(cur):
                prev = next((e for e in reversed(log[:-1]) if match(e)), None)
                if not prev:
                    return f"your first {label.lower()} on record"
                return (f"first {label.lower()} in {max(1, cur['n'] - prev['n'])} catches "
                        f"({max(0, cur['ft'] - prev['ft']) / 60:.0f} min of fishing)")
        return None

    def stat_groups(self, keep_words=()):
        """The groups to track: rare-or-better fish, the big ones you asked about, and your keep list."""
        groups = [("Rare or better", lambda e: e.get("r") in ("Rare", "Epic", "Legendary", "Mythic", "Exotic"))]
        words = ["shark", "orca", "anglerfish", "jellyfish"]
        for w in keep_words or ():
            k = self._norm(w)
            # skip a keep word that's already covered: "jelly" = Jellyfish, "angler" = Anglerfish (no duplicate cards)
            if k and not any(k in self._norm(x) or self._norm(x) in k for x in words):
                words.append(w)
        for w in words:
            k = self._norm(w)
            groups.append((w[:1].upper() + w[1:], lambda e, k=k: k in self._norm(e.get("sp"))))
        return groups

    def rare_stats(self, keep_words=(), now=None):
        """
        For each group: how many, share of all catches, how often (1 in N catches / every M min of fishing),
        when the last one was, how long since, whether one is 'due', and the best hours of the day.
        """
        now = now or time.time()
        log = list(self.data.get("catch_log", []))
        L = self.data.get("life", {})
        total_n, total_ft = int(L.get("caught", 0)), float(L.get("seconds", 0.0))
        out = []
        by_hour_all = {}
        for e in log:
            h = time.localtime(e["t"]).tm_hour
            by_hour_all[h] = by_hour_all.get(h, 0) + 1
        for label, match in self.stat_groups(keep_words):
            hits = [e for e in log if match(e)]
            g = {"group": label, "count": len(hits), "share": len(hits) / len(log) if log else 0.0,
                 "every_n": None, "every_min": None, "last_t": None, "since_n": None, "since_min": None,
                 "due": False, "best_hours": [], "species": {}}
            for e in hits:
                g["species"][e["sp"]] = g["species"].get(e["sp"], 0) + 1
            if hits:
                last = hits[-1]
                g["last_t"] = last["t"]
                g["since_n"] = max(0, total_n - last["n"])
                g["since_min"] = max(0.0, (total_ft - last["ft"]) / 60)
                if len(hits) >= 2:
                    gaps_n = [b["n"] - a["n"] for a, b in zip(hits, hits[1:]) if b["n"] >= a["n"]]
                    gaps_m = [(b["ft"] - a["ft"]) / 60 for a, b in zip(hits, hits[1:]) if b["ft"] >= a["ft"]]
                    if gaps_n:
                        g["every_n"] = sum(gaps_n) / len(gaps_n)
                    if gaps_m:
                        g["every_min"] = sum(gaps_m) / len(gaps_m)
                elif log:
                    g["every_n"] = len(log) / 1.0
                if g["every_n"]:
                    g["due"] = g["since_n"] >= g["every_n"]
                hours = {}
                for e in hits:
                    h = time.localtime(e["t"]).tm_hour
                    hours[h] = hours.get(h, 0) + 1
                rated = [(c / by_hour_all[h], h) for h, c in hours.items() if by_hour_all.get(h, 0) >= 5]
                g["best_hours"] = [h for _, h in sorted(rated, reverse=True)[:3]]
            g.update(self._predict(log, match, now))
            out.append(g)
        return {"total": total_n, "logged": len(log), "fishing_min": total_ft / 60, "groups": out,
                "pace": self._pace(log), "generated": round(now)}

    @staticmethod
    def wilson(k, n, z=1.96):
        """95% range for a rate seen k times in n tries (Wilson score interval) - honest about small samples."""
        if n <= 0:
            return 0.0, 0.0, 0.0
        p = k / n
        d = 1 + z * z / n
        c = (p + z * z / (2 * n)) / d
        h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
        return p, max(0.0, c - h), min(1.0, c + h)

    def analytics(self, now=None):
        """
        Numbers for the statistics page, worked out from the full catch log on this Mac:
          land: share of fights won (caught vs got away) with a 95% range
          per_hour: catches per hour of actual fishing time (all time) and over your last 50 catches
          rarity: catches per rarity, hours: catches and fishing minutes for each hour of the day (so a rate per
          hour can be shown, not just a count), days: the last 14 days, weights: per species
        """
        now = now or time.time()
        log = list(self.data.get("catch_log", []))
        L = self.data.get("life", {})
        caught, escaped = int(L.get("caught", 0)), int(L.get("escaped", 0))
        p, lo, hi = self.wilson(caught, caught + escaped)
        secs = float(L.get("seconds", 0.0))
        out = {"land": {"p": round(p, 4), "lo": round(lo, 4), "hi": round(hi, 4), "n": caught + escaped},
               "per_hour": round(caught / (secs / 3600), 1) if secs > 60 else None, "recent_per_hour": None,
               "rarity": {}, "hours": [[0, 0.0] for _ in range(24)], "days": [], "weights": {}}
        for sp, f in self.data.get("fish", {}).items():
            for r, n in (f.get("rarity") or {}).items():
                out["rarity"][r] = out["rarity"].get(r, 0) + int(n)
        # fishing time between catches, credited to the hour it happened in (gaps over 10 min = you weren't fishing)
        day_n, day_m = {}, {}
        for a, b in zip(log, log[1:]):
            dt = b["ft"] - a["ft"]
            hb = time.localtime(b["t"]).tm_hour
            if 0 <= dt <= 600:
                out["hours"][hb][1] += dt / 60
                d = time.strftime("%Y-%m-%d", time.localtime(b["t"]))
                day_m[d] = day_m.get(d, 0.0) + dt / 60
        for e in log:
            out["hours"][time.localtime(e["t"]).tm_hour][0] += 1
            d = time.strftime("%Y-%m-%d", time.localtime(e["t"]))
            day_n[d] = day_n.get(d, 0) + 1
        out["hours"] = [[n, round(m, 1)] for n, m in out["hours"]]
        for i in range(13, -1, -1):
            d = time.strftime("%Y-%m-%d", time.localtime(now - i * 86400))
            out["days"].append({"d": d, "n": day_n.get(d, 0), "min": round(day_m.get(d, 0.0), 1)})
        tail = log[-51:]
        if len(tail) >= 11:
            span = sum(max(0, min(600, b["ft"] - a["ft"])) for a, b in zip(tail, tail[1:]))
            if span > 60:
                out["recent_per_hour"] = round((len(tail) - 1) / (span / 3600), 1)
        w = {}
        for e in log:
            if e.get("lb") is not None:
                w.setdefault(e["sp"], []).append(float(e["lb"]))
        for sp, vals in w.items():
            vals.sort()
            n = len(vals)
            med = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2
            out["weights"][sp] = {"avg": round(sum(vals) / n, 2), "med": round(med, 2), "max": vals[-1], "n": n}
        if len(out["weights"]) > 60:
            keep = sorted(out["weights"], key=lambda k: -out["weights"][k]["n"])[:60]
            out["weights"] = {k: out["weights"][k] for k in keep}
        return out

    HALF_LIFE = 150                                   # catches: recent ones count more (your spot / rod / bait now)

    def _weights(self, log):
        """Recency weight of each catch (newest = 1, halves every HALF_LIFE catches) and the effective sample size
        (how many 'full' catches the weighted data is worth - used for honest ranges)."""
        n = len(log)
        w = [0.5 ** ((n - 1 - i) / self.HALF_LIFE) for i in range(n)]
        s1, s2 = sum(w), sum(x * x for x in w)
        return w, (s1 * s1 / s2) if s2 else 0.0

    def rarity_odds(self, log=None):
        """
        The game rolls the RARITY first (Common / Uncommon / Rare / Epic / Legendary...), then which fish of that
        rarity. Rarity tiers have far more catches each than single fish, so their chances are measured much more
        precisely - and every fish's chance is built from them. Per tier: chance next catch (recency-weighted, with
        a gentle prior), a 95% range, 1 in N, and how many catches until it's 50% / 90% likely.
        """
        import math
        log = list(self.data.get("catch_log", [])) if log is None else log
        rows = [e for e in log if e.get("r")]
        if not rows:
            return {"n": 0, "tiers": []}
        w, n_eff = self._weights(rows)
        tiers = [r for r in self.RARITIES if any(e.get("r") == r for e in rows)]
        K, W = len(tiers), sum(w)
        out = []
        for r in tiers:
            wr = sum(wi for wi, e in zip(w, rows) if e.get("r") == r)
            p = (wr + 0.5) / (W + 0.5 * K)                     # Jeffreys-style prior: no tier reads as 0% or 100%
            _c, lo, hi = self.wilson(p * n_eff, n_eff)
            row = {"rarity": r, "count": sum(1 for e in rows if e.get("r") == r), "p": round(p, 4),
                   "lo": round(lo, 4), "hi": round(hi, 4), "one_in": round(1 / p, 1) if p > 0 else None}
            if 0 < p < 1:
                row["n50"] = max(1, math.ceil(math.log(0.5) / math.log(1 - p)))
                row["n90"] = max(1, math.ceil(math.log(0.1) / math.log(1 - p)))
            out.append(row)
        return {"n": len(rows), "n_eff": round(n_eff, 1), "tiers": out}

    def catch_insight(self):
        """
        About the catch just made, measured against everything before it (fishing is a dice roll each time):
          - the chance it had (by the same estimate as the chances table, BEFORE this catch) and '1 in N'
          - its weight against every other one of that fish you've caught (percentile, record or not)
          - this session's luck for Rare-or-better: how many you got vs how many the odds expected, and how
            unusual that is (chance of doing at least this well by pure luck)
        """
        import math
        log = list(self.data.get("catch_log", []))
        if len(log) < 2:
            return None
        cur, before = log[-1], log[:-1]
        sp = cur.get("sp")
        ch = {f["species"]: f for f in self.fish_chances(log=before)["fish"]}
        p = ch.get(sp, {}).get("now") or 0.0
        out = {"species": sp, "rarity": cur.get("r"), "size": cur.get("z"), "lb": cur.get("lb"),
               "p": round(p, 4) if p else None, "one_in": round(1 / p) if p else None, "first": sp not in ch}
        same = sorted(e["lb"] for e in before if e.get("sp") == sp and e.get("lb") is not None)
        if cur.get("lb") is not None and same:
            below = sum(1 for v in same if v < cur["lb"])
            out["weight_pct"] = round(100 * below / len(same))
            out["record"] = cur["lb"] > same[-1]
            out["of"] = len(same) + 1
        # session luck: Rare or better this session vs expected from the tier odds at the time
        good = ("Rare", "Epic", "Legendary", "Mythic", "Exotic")
        L = self.data.get("life", {})
        sess = (L.get("sessions") or [])
        start = time.time() - 6 * 3600
        if sess and sess[-1].get("end", 0) > start:
            start = sess[-1]["end"]
        this = [e for e in log if e["t"] >= start and e.get("r")]
        older = [e for e in log if e["t"] < start and e.get("r")]
        if len(this) >= 3 and len(older) >= 30:
            odds = self.rarity_odds(older)
            pg = sum(t["p"] for t in odds["tiers"] if t["rarity"] in good)
            got = sum(1 for e in this if e.get("r") in good)
            exp = pg * len(this)
            # P(X >= got) for X ~ Binomial(n, pg)
            n_ = len(this)
            tail = sum(math.comb(n_, k) * pg ** k * (1 - pg) ** (n_ - k) for k in range(got, n_ + 1))
            out["luck"] = {"catches": n_, "rare_plus": got, "expected": round(exp, 1),
                           "ratio": round(got / exp, 2) if exp else None, "p_this_good": round(tail, 3)}
        return out

    def fish_chances(self, now=None, log=None):
        """
        Chance of catching each species, as a percentage of catches:
          - all_time: share of every catch you've made (species counts, including catches from before the log)
          - now: the chance the NEXT catch is this fish - recent catches count more (half-life 150 catches), with a
            little smoothing so a fish seen once in 5 catches isn't read as 20%
        Sorted most likely first. The 'now' column adds up to about 100%.
        """
        fish = self.data.get("fish", {})
        given = log is not None
        log = list(self.data.get("catch_log", [])) if log is None else list(log)
        if given:                                            # (as it stood before a catch: from the log only)
            fish = {}
            for e in log:
                fish.setdefault(e["sp"], {"n": 0, "best": None})["n"] += 1
        total = sum(int(v.get("n", 0)) for v in fish.values())
        w_list, n_eff = self._weights(log)
        w_by, den = {}, 0.0
        for w, e in zip(w_list, log):
            w_by[e["sp"]] = w_by.get(e["sp"], 0.0) + w
            den += w
        names = set(fish) | set(w_by)
        k = 3.0                                              # weight of the all-time share in the smoothing
        # rarity first, then the fish within its rarity: P(fish) = sum over tiers of P(tier) x P(fish | tier).
        # A rare fish seen 3 times borrows precision from its whole tier (seen far more often).
        tiers = {t["rarity"]: t["p"] for t in self.rarity_odds(log)["tiers"]}
        in_tier, tier_w = {}, {}
        for w, e in zip(w_list, log):
            if e.get("r"):
                in_tier.setdefault(e["r"], {})[e["sp"]] = in_tier.get(e["r"], {}).get(e["sp"], 0.0) + w
                tier_w[e["r"]] = tier_w.get(e["r"], 0.0) + w
        out = []
        for sp in names:
            n = int(fish.get(sp, {}).get("n", 0))
            share = n / total if total else 0.0
            direct = (w_by.get(sp, 0.0) + k * share) / (den + k) if (den or total) else 0.0
            hier = 0.0
            for r, pr in tiers.items():
                ws = in_tier.get(r, {}).get(sp)
                if ws:
                    kk = len(in_tier[r])
                    hier += pr * (ws + 0.5) / (tier_w[r] + 0.5 * kk)
            now_p = hier if hier > 0 else direct
            _p, lo, hi = self.wilson(n, total)                       # range of its all-time share
            _q, nlo, nhi = self.wilson(now_p * n_eff, n_eff) if n_eff else (0, lo, hi)   # range of the chance now
            out.append({"species": sp, "count": n, "all_time": round(share, 4), "now": round(now_p, 4),
                        "lo": round(lo, 4), "hi": round(hi, 4), "now_lo": round(nlo, 4), "now_hi": round(nhi, 4),
                        "best": fish.get(sp, {}).get("best"), "rarity": dict(fish.get(sp, {}).get("rarity", {})),
                        "one_in": round(1 / now_p) if now_p > 0 else None})
        s = sum(r["now"] for r in out)                      # (adds up to 100% across all fish)
        if s > 0:
            for r in out:
                r["now"] = round(r["now"] / s, 4)
                r["one_in"] = round(1 / r["now"]) if r["now"] > 0 else None
        out.sort(key=lambda r: (-r["now"], -r["count"], r["species"]))
        # estimated time to the next one of each fish (50% chance within this many catches / minutes of fishing,
        # at your recent pace) - top 40 fish, from the same careful per-catch estimate as the rare-fish cards
        # (from the row's own chance, so the chance and the time always agree)
        import math
        now = now or time.time()
        pace = self._pace(log)                      # catches per minute of fishing lately
        for r in out:
            p = r["now"]
            if 0 < p < 1:
                n50 = max(1, math.ceil(math.log(0.5) / math.log(1 - p)))
                r["n50"] = n50
                r["min50"] = round(n50 / pace, 1) if pace else None
                r["eta_t"] = round(now + r["min50"] * 60) if r["min50"] is not None else None
        conf = "none" if not total else "low" if total < 40 else "medium" if total < 200 else "high"
        return {"total": total, "logged": len(log), "confidence": conf, "fish": out}

    def next_keeper(self, keep_words, now=None):
        """The next fish on your keep list, any kind: chance per catch, 50% within N catches / M minutes."""
        log = list(self.data.get("catch_log", []))
        if not log or not keep_words:
            return None
        cache = {}

        def match(e):
            sp = e.get("sp")
            if sp not in cache:
                cache[sp] = bool(self.keep(sp, keep_words, record=False))
            return cache[sp]
        return self._predict(log, match, now or time.time())

    @staticmethod
    def _pace(log):
        """Catches per minute of fishing lately (last ~40 catches)."""
        last = log[-40:]
        if len(last) < 5:
            return None
        dn, dft = last[-1]["n"] - last[0]["n"], last[-1]["ft"] - last[0]["ft"]
        return dn / (dft / 60) if dn > 0 and dft > 60 else None

    def _predict(self, log, match, now):
        """
        When the next one is likely. Each catch is close to a dice roll - "it's been a while, one is due" isn't
        real - so the useful number is the CHANCE PER CATCH, estimated carefully:
          - recent catches count more (half-life 150 catches): your current spot, rod and time of day
          - the hour of the day you're fishing now, if you catch them more at some hours
          - a sensible starting guess that sharpens with data (1 in 3 isn't read as 33% after 3 catches)
        From that: the chance this next catch is one, how many catches (and minutes, at your recent pace)
        until it's 50% / 90% likely, and how sure the estimate is.
        """
        import math
        n = len(log)
        if not n:
            return {"p": None, "n50": None, "n90": None, "min50": None, "min90": None, "eta_t": None,
                    "confidence": "none"}
        hits = sum(1 for e in log if match(e))
        if hits == 0:                                        # never caught: only an upper limit is honest
            return {"p": None, "n50": None, "n90": None, "min50": None, "min90": None, "eta_t": None,
                    "confidence": "none", "rarer_than": max(1, n // 3)}   # (95%: fewer than 3 in n)
        base = (hits + 0.5) / (n + 10)                       # smoothed overall share
        num = den = 0.0
        for i, e in enumerate(reversed(log)):                # recency-weighted share
            w = 0.5 ** (i / 150)
            num += w * (1 if match(e) else 0)
            den += w
        k = 8.0                                              # how much the starting guess counts
        p = (num + k * base) / (den + k)
        h_now = time.localtime(now).tm_hour                  # this hour of the day
        in_h = [e for e in log if time.localtime(e["t"]).tm_hour == h_now]
        if len(in_h) >= 10:                                  # better / worse hour than usual: scale it
            ph = (sum(1 for e in in_h if match(e)) + 20 * base) / (len(in_h) + 20)
            p *= max(0.5, min(2.0, ph / base))
        p = max(1e-4, min(0.95, p))
        n50 = max(1, math.ceil(math.log(0.5) / math.log(1 - p)))
        n90 = max(1, math.ceil(math.log(0.1) / math.log(1 - p)))
        pace = self._pace(log)
        min50 = n50 / pace if pace else None
        min90 = n90 / pace if pace else None
        conf = "low" if hits < 3 or n < 40 else "medium" if hits < 10 or n < 200 else "high"
        return {"p": round(p, 4), "n50": n50, "n90": n90, "min50": None if min50 is None else round(min50, 1),
                "min90": None if min90 is None else round(min90, 1),
                "eta_t": None if min50 is None else round(now + min50 * 60), "confidence": conf}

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

    # species seen in the game (the list grows with every catch the app sees)
    BUILTIN_SPECIES = ("Anglerfish", "Hammerhead Shark", "White Shark", "Great White Shark", "Atlantic Wolffish",
                       "Bullshark", "Jellyfish", "Moon Jellyfish", "Atlantic Menhaden", "Scup", "Butterfish", "Weakfish",
                       "Cunner", "Atlantic Herring", "Little Tunny", "Atlantic Bonito", "Moonfish", "Swordfish",
                       "Blue Marlin", "Atlantic Sturgeon", "Sawfish", "Bluegill", "Tautog", "Black Sea Bass",
                       "Striped Bass", "Bluefish", "Flounder", "Summer Flounder", "Mackerel", "Atlantic Mackerel",
                       "Cod", "Atlantic Cod", "Haddock", "Pollock", "Tuna", "Bluefin Tuna", "Mahi Mahi", "Tarpon")

    def is_fish_name(self, name):
        """
        Is this really a fish's name (from its pop-up), not other text that happened to be read - 'Search', 'Stop',
        'Session code ...', 'Fish caught!', a notification? Must contain a known species (allowing a misread letter),
        or the game's 'Size Rarity Species' pattern. Anything else is treated as unreadable: never dropped.
        """
        if not name or len(name) < 3:
            return False
        if re.search(r"\b(Tiny|Small|Medium|Large|Huge|Giant|Massive)\s+(" + "|".join(self.RARITIES) + r")\s+[A-Za-z]{3,}",
                     name, re.I):
            return True
        n = self._norm(re.sub(r"\(.*?\)", "", name))
        known = set(self.BUILTIN_SPECIES) | set(self.data.get("fish", {})) | set(self.data.get("seen", {}))
        for sp in known:
            k = self._norm(sp)
            if len(k) >= 4 and (n == k or (len(n) >= len(k) - 1 and self._fuzzy_in(k, n, 0.85))):
                return True
        return False

    @classmethod
    def _fuzzy_in(cls, kn, n, cut=0.8):
        """Is keyword kn in text n, allowing a misread letter or two? (both already normalised)"""
        if not kn or not n:
            return False
        if kn in n:
            return True
        if len(kn) < 4:
            return False
        import difflib
        L = len(kn)
        for w in (L - 1, L, L + 1):                  # a letter dropped / swapped / added by the text recognition
            if w <= 0 or w > len(n):
                continue
            for i in range(0, len(n) - w + 1):
                if difflib.SequenceMatcher(None, kn, n[i:i + w]).ratio() >= cut:
                    return True
        return False

    def keep(self, name, keywords, record=True):
        """
        True = keep, False = drop, None = can't tell (unreadable: keep it to be safe).
        The keep list is checked against the WHOLE name as read (so words like 'Rare', 'Legendary' or 'Huge' on the
        list work), the cleaned species and the species it was matched to - a fish is kept if any of them matches,
        allowing for a misread letter or two. Dropping a fish you wanted is the one mistake to never make.
        """
        sp = self.species_of(name)
        if not sp or len(self._norm(sp)) < 3:
            return None
        raw = re.sub(r"\(.*?\)", "", name or "")
        unsnapped = re.sub(r"^(an?\s+)?((Tiny|Small|Medium|Large|Huge|Giant|Massive)\s+)?"
                           r"((Common|Uncommon|Rare|Epic|Legendary|Mythic|Exotic)\s+)?", "", raw.strip(), flags=re.I)
        verdict = False
        self.last_keep_match = None
        for k in keywords:
            if any(self._kw_match(k, t) for t in (raw, sp, unsnapped) if t):
                verdict = True
                self.last_keep_match = k                     # (logged: which keep word kept this fish)
                break
        if not record:
            return verdict
        with self.lock:
            seen = self.data.setdefault("seen", {})
            e = seen.setdefault(sp, {"n": 0, "kept": 0, "dropped": 0})
            e["n"] += 1
            e["kept" if verdict else "dropped"] += 1
        return verdict

    @classmethod
    def _kw_match(cls, keyword, text):
        """
        Does a keep-list word match this name? Whole words, so 'tuna' keeps a Bluefin Tuna but NOT a Little Tunny
        (the old letter-dropping match kept every 'Tunny' for 'tuna'). A word may also sit at the start or end of a
        longer word ('shark' keeps a Bullshark), and a misread letter is allowed only in longer words of about the
        same length ('jeliyfish'). Misread species are already snapped to the right name before this.
        """
        import difflib
        kw = [cls._norm(w) for w in re.split(r"[\s\-]+", keyword or "") if cls._norm(w)]
        ws = [cls._norm(w) for w in re.split(r"[\s\-]+", text or "") if cls._norm(w)]
        if not kw or not ws:
            return False
        n = len(kw)
        for i in range(len(ws) - n + 1):
            ok = True
            for a, b in zip(kw, ws[i:i + n]):
                if a == b:
                    continue
                if n == 1 and len(a) >= 4 and (b.endswith(a) or b.startswith(a)):
                    continue
                if len(a) >= 5 and abs(len(a) - len(b)) <= 1 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8:
                    continue
                ok = False
                break
            if ok:
                return True
        k, joined = "".join(kw), "".join(ws)                 # 'whiteshark' / 'hammerheadshark' written as one word
        return len(k) >= 6 and k in joined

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
        last = (r.get("lessons") or [{}])[-1].get("lesson")
        return (f"{rod or 'Rod'}: eases off at {r['ease'] * 100:.0f}%, lets go at {r['release'] * 100:.0f}%, reels "
                f"again at {r['resume'] * 100:.0f}%, never below {r['floor'] * 100:.0f}% · {esc}"
                + (f" · last: {last}" if last else "")
                + (f", fights ~{r['fight_s']:.0f}s" if r["fight_s"] else "")
                + (f" · best cast {hold}s aimed {aim}{bite}" if hold else "")
                + (f" · watched you fish {self.data['manual'].get('fights', 0)} times "
                   f"(you landed {self.data['manual'].get('landed', 0)})" if self.data["manual"].get("fights") else ""))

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
            return {"v": 1, "updated": self.data.get("_updated", 0), "fishing": json.loads(json.dumps(self.data, default=_plain))}

    def adopt(self, snap, force=False):
        """Use memory pulled from the database if it's newer than what's on this Mac (or always, with force).
        True if adopted."""
        if not isinstance(snap, dict) or snap.get("v") != 1 or not isinstance(snap.get("fishing"), dict):
            return False
        if not force and snap.get("updated", 0) <= self.data.get("_updated", 0):
            return False
        incoming = json.loads(json.dumps(snap["fishing"]))
        fixes = self.repair(incoming)                 # never take in broken values from the website copy
        with self.lock:
            self.data = incoming
        if fixes:
            self.health.append(f"fixed {fixes} bad value(s) in the memory downloaded from the website")
        self.save(touch=False)
        self.flush()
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
        """Mark the memory as changed; it's written a few seconds later (grouped) and when the app closes."""
        with self.lock:
            if touch:
                self.data["_updated"] = round(time.time(), 3)
            self._dirty = True
            if self._flush_t is None:
                self._flush_t = threading.Timer(self.SAVE_DELAY, self.flush)
                self._flush_t.daemon = True
                self._flush_t.start()

    def flush(self):
        """Write the memory now (and a backup copy every 30 minutes)."""
        with self.lock:
            t, self._flush_t = self._flush_t, None
            if t is not None:
                t.cancel()
            if not self._dirty:
                return
            self._dirty = False
            text = json.dumps(self.data, default=_plain)
            now = time.time()
            try:
                self.db.execute("INSERT OR REPLACE INTO memory (name, data, updated) VALUES ('fishing', ?, ?)",
                                (text, now))
                if now - self._last_backup > self.BACKUP_EVERY and self.data.get("fish") is not None:
                    self.db.execute("INSERT OR REPLACE INTO memory (name, data, updated) VALUES ('fishing.bak', ?, ?)",
                                    (text, now))
                    self._last_backup = now
                self.db.commit()
            except sqlite3.Error:
                self._dirty = True                    # try again next time

    # ---------------------------------------------------------------- fish in the inventory, by weight
    def inv_name(self, weight):
        """Name of the fish with this weight label that's in your inventory (read before), or None."""
        return self.inv_entry(weight)[0]

    def set_inv_name(self, weight, name, source="tip"):
        """Remember the name of the fish with this weight label, with when and how it was learned
        ('catch' = from the catch notification, 'tip' = read from the pop-up)."""
        if not weight or not name:
            return
        with self.lock:
            d = self.data.setdefault("inv_names", {})
            d.pop(str(weight), None)
            d[str(weight)] = {"n": name[:60], "t": round(time.time()), "src": source}
            while len(d) > 300:                        # oldest first
                d.pop(next(iter(d)))

    def inv_entry(self, weight):
        """(name, seconds since learned, source) or (None, None, None)."""
        e = self.data.get("inv_names", {}).get(str(weight)) if weight else None
        if isinstance(e, str):                        # (older memory: name only)
            return e, 1e9, "tip"
        if isinstance(e, dict) and isinstance(e.get("n"), str):
            return e["n"], max(0.0, time.time() - float(e.get("t", 0))), e.get("src", "tip")
        return None, None, None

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

    def export(self, keep_words=()):
        """What the website keeps for your code (encrypted with the code before it leaves this Mac)."""
        rs = self.rare_stats(keep_words)
        with self.lock:
            return {"v": 1, "updated": round(time.time()), "life": dict(self.data.get("life", {})),
                    "species": dict(self.data["fish"]),
                    "rare": [{k: g[k] for k in ("group", "count", "share", "every_n", "every_min", "last_t",
                                                 "since_n", "since_min", "best_hours", "species", "p", "n50", "n90",
                                                 "min50", "min90", "eta_t", "confidence", "rarer_than")
                              if k in g}
                             for g in rs["groups"]],
                    "rare_meta": {"pace": rs["pace"], "generated": rs["generated"], "logged": rs["logged"]},
                    "chances": self.fish_chances()["fish"][:60],
                    "rarity_odds": self.rarity_odds(),
                    "last_catch": self.catch_insight(),
                    "next_keeper": self.next_keeper(keep_words),
                    "analytics": self.analytics(),
                    "rods": {k: {x: v.get(x) for x in ("catches", "escapes", "uses", "max")}
                             for k, v in self.data["rods"].items()}}

    # ---------------------------------------------------------------- rod durability
    def rod_uses(self, rod, cur, mx, confirm=False):
        """
        Record a reading of the rod's uses left (e.g. 80/100). Returns (cur, max, uses per catch, catches left,
        trusted). A reading only counts if it makes sense: uses go DOWN, by about what the catches since the last
        reading explain. A jump up (repaired / new rod), a different maximum, an unexpected drop or 0 has to be
        read twice in a row (or with confirm=True after a re-read) before it's believed - one misread number never
        stops fishing. Uses per catch = total uses spent / catches since the last repair (steadier than one step).
        """
        r = self.rod(rod)
        with self.lock:
            prev, pmx = r.get("uses"), r.get("max")
            per = r.get("per_catch") or 1.0
            ok = True
            if prev is not None:
                since = max(0, r["catches"] - (r.get("_c_at") or r["catches"]))
                allowed = max(2.0, (since + 1) * max(2.0, per * 2.5))
                if pmx is not None and mx != pmx:
                    ok = False                                      # different maximum: misread or another rod
                elif cur > prev:
                    ok = False                                      # repaired / new rod - or a misread
                elif prev - cur > allowed:
                    ok = False                                      # dropped more than the catches explain
                elif cur == 0 and prev > per * 2 + 1:
                    ok = False                                      # 'broken' out of nowhere
            if not ok:
                pend = r.get("_pending")
                if confirm or (pend and pend[0] == cur and pend[1] == mx):
                    ok = True                                       # seen twice: it's real
                    if prev is not None and (cur > prev or mx != pmx):
                        r["_hist"] = []                             # repaired / new rod: learn from here
                else:
                    r["_pending"] = [cur, mx]
                    return prev, pmx, r.get("per_catch"), None if prev is None else int(prev / per), False
            r.pop("_pending", None)
            if prev is None or cur != prev:
                r["_c_at"] = r["catches"]
            hist = [h for h in r.get("_hist", []) if isinstance(h, list) and len(h) == 2]
            if not hist or hist[-1][1] != cur:
                hist.append([r["catches"], cur])
            r["_hist"] = hist[-40:]
            h0, h1 = r["_hist"][0], r["_hist"][-1]
            if h1[0] > h0[0] and h0[1] > h1[1]:
                r["per_catch"] = round((h0[1] - h1[1]) / (h1[0] - h0[0]), 3)
            r["uses"], r["max"] = cur, mx
            per = r.get("per_catch") or 1.0
            left = int(cur / per) if per > 0 else None
        self.save()
        return cur, mx, r.get("per_catch"), left, True

    def item_name(self, icon):
        """Name of an inventory item learned from its picture (pointed at once before), or None."""
        import fishing
        for e in self.data.get("item_icons", []):
            if isinstance(e, dict) and fishing.same_icon(e.get("v"), icon):
                return e.get("n")
        return None

    def set_item_name(self, icon, name):
        if not icon or not name:
            return
        import fishing
        with self.lock:
            lst = [e for e in self.data.get("item_icons", []) if isinstance(e, dict) and not fishing.same_icon(e.get("v"), icon)]
            self.data["item_icons"] = (lst + [{"v": dict(icon), "n": str(name)[:40]}])[-60:]
        self.save()

    def add_rod_look(self, in_hand, vec):
        """Remember what the rod's hotbar slot looks like with the rod in hand (True) or not (False)."""
        if not vec:
            return
        with self.lock:
            d = self.data.setdefault("rod_look", {"eq": [], "ne": []})
            k = "eq" if in_hand else "ne"
            d[k] = (d.get(k, []) + [list(vec)])[-24:]
        self.save()

    def rod_looks(self):
        d = self.data.get("rod_look") or {}
        return d.get("eq", []), d.get("ne", [])

    def counts(self):
        rods = self.data["rods"]
        return {"catches": sum(r.get("catches", 0) for r in rods.values()),
                "species": len(self.data["fish"]), "casts": sum(e.get("n", 0) for e in self.data["cast"]["holds"].values())}

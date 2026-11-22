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


def _plain(o):
    """numpy numbers / yes-no from screen readings -> plain JSON values."""
    if hasattr(o, "item"):
        return o.item()
    return str(o)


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
        r["resume"] = min(r["resume"], r["ease"] - 0.04)
        r["floor"] = min(r["floor"], r["resume"] - 0.12)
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
        r = self.rod(rod)
        strong = bool(st.get("strong"))
        if st.get("push") is not None:
            with self.lock:
                r["pushes"] = (r.get("pushes", []) + [st["push"]])[-60:]
        hit_red = st.get("hit_red", 0) > 0 or peak >= 0.95
        close = peak >= 0.86
        slack = st.get("slack", 0) > 0 or (st.get("low") is not None and st["low"] <= 0.05)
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
                    self._nudge(r, "ease", 0.01)
                    self._nudge(r, "resume", 0.02)
                    self._nudge(r, "floor", 0.02)
                    lesson = "caught, but tension dropped to almost 0 - reeling again sooner"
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
                {"t": round(time.time()), "sp": species, "r": rarity, "lb": lb,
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
            if self._norm(w) and self._norm(w) not in [self._norm(x) for x in words]:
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

    def fish_chances(self, now=None):
        """
        Chance of catching each species, as a percentage of catches:
          - all_time: share of every catch you've made (species counts, including catches from before the log)
          - now: the chance the NEXT catch is this fish - recent catches count more (half-life 150 catches), with a
            little smoothing so a fish seen once in 5 catches isn't read as 20%
        Sorted most likely first. The 'now' column adds up to about 100%.
        """
        fish = self.data.get("fish", {})
        total = sum(int(v.get("n", 0)) for v in fish.values())
        log = list(self.data.get("catch_log", []))
        w_by, den = {}, 0.0
        for i, e in enumerate(reversed(log)):
            w = 0.5 ** (i / 150)
            w_by[e["sp"]] = w_by.get(e["sp"], 0.0) + w
            den += w
        names = set(fish) | set(w_by)
        k = 3.0                                              # weight of the all-time share in the smoothing
        out = []
        for sp in names:
            n = int(fish.get(sp, {}).get("n", 0))
            share = n / total if total else 0.0
            now_p = (w_by.get(sp, 0.0) + k * share) / (den + k) if (den or total) else 0.0
            out.append({"species": sp, "count": n, "all_time": round(share, 4), "now": round(now_p, 4),
                        "best": fish.get(sp, {}).get("best"), "rarity": dict(fish.get(sp, {}).get("rarity", {})),
                        "one_in": round(1 / now_p) if now_p > 0 else None})
        out.sort(key=lambda r: (-r["now"], -r["count"], r["species"]))
        conf = "none" if not total else "low" if total < 40 else "medium" if total < 200 else "high"
        return {"total": total, "logged": len(log), "confidence": conf, "fish": out}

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
            text = json.dumps(self.data, default=_plain)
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

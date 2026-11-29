"""
Fishing check: runs the fishing loop on recorded panel states (no game, no screen) and checks it lets go
before the red line, eases off when the fish runs, counts the catch and casts again.
Run: python tests/fishing_test.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import fishing  # noqa: E402

# (tension, progress, mood) every 0.1 s, shaped like a real catch (clip from 2026-11-21)
FIGHT = ([(0.1, 0.05, "warn")] * 4 + [(0.35, 0.1, "run")] * 6 + [(t / 100, p / 100, "reel") for t, p in
         zip(range(20, 80, 2), range(10, 60, 2))] + [(0.5, 0.58, "warn")] * 3 + [(0.6, 0.58, "run")] * 8 +
         [(t / 100, p / 100, "reel") for t, p in zip(range(30, 90, 2), range(58, 100, 1))] + [(0.83, 0.99, "warn")] * 5)


class IO:
    def __init__(self):
        self.i, self.held, self.casts, self.popups, self.max_t_holding, self.held_running = 0, False, 0, 0, 0, 0

    def grab_panel(self):
        return self.i

    def reel(self, h):
        self.held = h

    def cast(self, hold=None, aim="middle"):
        self.casts += 1

    def mouse_down(self):
        return False

    def read_rod(self):
        return "Old Fishing Rod"

    def read_catch(self):
        return "Test Fish (1.0lb)"

    def catch_popup(self, n):
        self.popups += 1

    def add_catch(self, n, kept=None):
        pass

    def event(self, *a, **k):
        pass

    def ensure_session(self):
        pass

    def start_reeling(self):
        self.started_reeling = True

    def check_inventory(self):
        self.inv_checks = getattr(self, "inv_checks", 0) + 1
        return (90, 100)


def fake_read(i, cache=None):
    if i < len(FIGHT):
        t, p, m = FIGHT[i]
        return {"visible": True, "tension": t, "progress": p, "mood": m}
    return {"visible": False, "tension": 0, "progress": 0, "mood": None}


fishing._real_read_panel = fishing.read_panel
fishing.read_panel = fake_read


class App:
    cfg = {"fish_pause": 1.5, "fish_recast_s": 45}


import tempfile  # noqa: E402
import fish_memory  # noqa: E402
mem = fish_memory.FishMemory(os.path.join(tempfile.mkdtemp(), "fm.json"))
io = IO()
f = fishing.Fisher(App(), io, mem)
f.start_fishing()
f.state, f.cast_t = "WAITING", 0
for i in range(len(FIGHT) + 30):
    io.i = i
    f.tick(i / 10)
    if io.held:
        io.max_t_holding = max(io.max_t_holding, FIGHT[i][0] if i < len(FIGHT) else 0)
        if i < len(FIGHT) and FIGHT[i][2] == "run":
            io.held_running += 1
# keep/drop: a non-keeper catch opens the inventory and drops non-keepers, keeps sharks
dec = {}


class IO2(IO):
    def read_catch(self):
        return "Medium Common Atlantic Menhaden (0.7lb)"

    def manage_inventory(self, decide=None, weight=None, name=None):
        if decide:
            for n in ("Atlantic Menhaden", "Great White Shark", "Moon Jellyfish", "Weakfish"):
                dec[n] = decide(n)
        return {"units": (50, 100), "dropped": [n for n, v in dec.items() if v is False], "kept": []}


App.cfg = dict(App.cfg, keep_fish=["shark", "orca", "jellyfish", "anglerfish"], drop_enabled=True)
io2 = IO2()
f2 = fishing.Fisher(App(), io2, mem)
f2.start_fishing()
f2.state, f2.cast_t = "WAITING", 0
for i in range(len(FIGHT) + 30):
    io2.i = i
    f2.tick(i / 10)
# reading real screenshots of the fishing panel (day, night, empty bars, inventory open)
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
real_read = fishing.__dict__.get("_real_read_panel")


def shot(name):
    return real_read(np.array(Image.open(os.path.join(FIX, name)).convert("RGB")), {})


checks = [("night, empty bars: seen, tension 0, reel", (lambda r: r["visible"] and r["tension"] < 0.02 and
                                                     r["mood"] in (None, "reel"))(shot("panel_night_empty.png"))),
          ("night retina screenshot: seen, tension 0", (lambda r: r["visible"] and r["tension"] < 0.02)(
              shot("panel_night_empty_retina.png"))),
          ("day: reading tension ~30%", (lambda r: r["visible"] and 0.2 < r["tension"] < 0.45)(
              shot("panel_day_reel.png"))),
          ("day: fish running detected", shot("panel_day_running.png")["mood"] == "run"),
          ("inventory screen isn't the fishing panel", not shot("no_panel_inventory.png")["visible"]),
          ("orange warning at 43% tension read as 'about to run' (2026-11-22 screenshot)",
           (lambda r: r["visible"] and r["mood"] == "warn" and 0.38 < r["tension"] < 0.48 and r["orange"] > 0.6)(
               shot("panel_orange_warn_43.png"))),
          ("red 'Ease off, it's running!' at 26% tension read as running (2026-11-22 screenshot)",
           (lambda r: r["visible"] and r["mood"] == "run" and 0.2 < r["tension"] < 0.32)(shot("panel_red_running_26.png"))),
          ("normal 'Reel it in!' bars (green-led, 39% and 73%) read as normal, not orange",
           all((lambda r: r["visible"] and r["mood"] == "reel" and r["orange"] < 0.2)(shot(f))
               for f in ("panel_normal_day_39.png", "panel_normal_day_73.png"))
           and abs(shot("panel_normal_day_73.png")["tension"] - 0.73) < 0.03),
          ("calm green-yellow bar at 57% stays 'reel'",
           (lambda r: r["mood"] == "reel" and r["orange"] < 0.3)(shot("panel_clip_calm_57.png"))),
          ("clip: 86% fill right by the red line still read", (lambda r: r["visible"] and 0.8 < r["tension"] < 0.92)(
              shot("panel_clip_warn_86.png"))),
          ("clip: red fill touching the red line still seen (full tension, running)", (lambda c: (
              real_read(np.array(Image.open(os.path.join(FIX, "panel_clip_warn_82.png")).convert("RGB")), c),
              real_read(np.array(Image.open(os.path.join(FIX, "panel_clip_red_merged.png")).convert("RGB")), c))[1])(
              {}).get("tension", 0) >= 0.97),
          ("drops fish not on the keep list", dec.get("Atlantic Menhaden") is False and dec.get("Weakfish") is False),
          ("keeps sharks and jellyfish", dec.get("Great White Shark") is True and dec.get("Moon Jellyfish") is True),
("fish counted", f.caught == 1), ("catch pop-up shown", io.popups == 1), ("cast again", io.casts >= 1),
          ("never held near the red line", io.max_t_holding < 0.9), ("let go while the fish runs", io.held_running == 0),
          ("inventory checked after the catch", getattr(io, "inv_checks", 0) == 1),
          ("memory: catch and bite remembered", mem.rod("Old Fishing Rod")["catches"] >= 1
           and len(mem.data["cast"]["waits"]) >= 1 and "Test Fish" in mem.data["fish"])]
# drop system: find the fish (hotbar too) and read its name from the pop-up (lines like the 2026-11-21 screenshot)
SCREEN = [("41 units used", (280, 102, 330, 112)), ("/ 100 units", (280, 114, 315, 123)),
          ("0 selected", (475, 110, 512, 119)), ("ADDITIONALS", (42, 3, 88, 10)),
          ("Master Fishing Rod", (187, 250, 258, 259)), ("643/1000", (213, 267, 248, 276)), ("1", (200, 268, 204, 276)),
          ("3.3lb", (340, 268, 360, 277)), ("3", (316, 268, 320, 276)), ("2", (260, 268, 264, 276))]
found = fishing.find_fish_items(SCREEN)
TIP = [("Master Fishing Rod", (187, 250, 258, 259)), ("Large Uncommon Weakfish", (330, 228, 420, 238)),
       ("Uncommon", (330, 240, 365, 248)), ("3.3lb", (330, 250, 350, 258))]
checks += [("finds the fish in the hotbar", [t for t, _ in found] == ["3.3lb"]),
           ("weights like '1,2 LB' and '0.7 lbs' count", len(fishing.find_fish_items(
               [("1,2 LB", (0, 0, 9, 9)), ("0.7 lbs", (50, 50, 60, 60)), ("643/1000", (90, 90, 99, 99))])) == 2),
           ("misread weights ('3.31b', '3.316', '3.31\u042c') read as 3.3", all(
               fishing.weight_of(w) == "3.3" and fishing.find_fish_items([(w, (0, 0, 9, 9))])
               for w in ("3.31b", "3.316", "3.31\u042c", "3.3lb", "3.3 lb"))
            and not fishing.find_fish_items([("643/1000", (0, 0, 9, 9)), ("3", (0, 0, 9, 9)), ("12", (0, 0, 9, 9))])),
           ("reads the fish name from the pop-up", fishing.pick_tip_name(TIP, SCREEN, (345, 285)) ==
            "Large Uncommon Weakfish"),
           ("drops a non-keeper read from the pop-up", mem.keep("Large Uncommon Weakfish", ["shark"], record=False)
            is False)]
# reeling simulation shaped like the 2026-11-22 00:24 clip: reeling raises tension (faster when high), letting go
# lowers it - except past ~78% where it keeps climbing on its own ("about to run"), and at the red line it escapes.
def simulate(seed_lag=3, secs=90.0, dt=1 / 30):
    rl = fishing.Reeler(0.78, 0.60)
    rl.reset()
    t, prog, hist, peak, escaped, clicks_backing, backs = 0.05, 0.0, [], 0.0, False, 0, 0
    low, on = 1.0, False
    now = 0.0
    while now < secs and prog < 1.0:
        hist.append(t)
        seen = hist[-seed_lag] if len(hist) >= seed_lag else t        # what the screen shows (capture lag)
        mood = "run" if seen > 0.86 else "warn" if seen > 0.79 else "reel"
        was = rl.backing
        rl.step({"tension": seen, "mood": mood, "hue": 0.53}, now)
        down = rl.press(now)
        backs += (rl.backing and not was)
        clicks_backing += (down and rl.backing)
        if down:
            t += dt * (0.30 + 0.45 * t)
            prog += dt * 0.06
        elif t > 0.78:
            t += dt * 0.10
        else:
            t -= dt * 0.22
        t = max(0.0, t)
        peak = max(peak, t)
        on = on or t > 0.3
        if on:
            low = min(low, t)
        if t >= 0.965:
            escaped = True
            break
        now += dt
    simulate.low = low
    return escaped, prog, peak, clicks_backing, backs


sim = simulate()
sim_low = simulate.low
sim_slow = simulate(seed_lag=6)                    # a slower Mac / more lag
sim_slow_low = simulate.low
print("reeling sim: escaped=%s progress=%.2f peak=%.2f backs=%d" % (sim[0], sim[1], sim[2], sim[4]))
checks += [("sim: fish landed, never escaped", not sim[0] and sim[1] >= 1.0),
           ("sim: lets go before the red end (peak under 80%)", sim[2] < 0.80),
           ("sim: no clicks at all while backing off", sim[3] == 0),
           ("sim: keeps the tension in the middle band (peak under 70%) without stopping the fight",
            sim[2] < 0.70 and sim[1] >= 1.0),
           ("sim: tension never sinks to 0 once the fight is on (stays above 15%)", sim_low > 0.15),
           ("sim (slow Mac, double lag): landed, never near the red line, never slack",
            not sim_slow[0] and sim_slow[1] >= 1.0 and sim_slow[2] < 0.85 and sim_slow_low > 0.1)]
_e = fishing.Reeler()
_e.reset()
for _k in range(12):
    _e.step({"tension": 0.35, "mood": "reel", "hue": 0.5}, _k * 0.03)
_d_low = _e.duty
_e2 = fishing.Reeler()
_e2.reset()
for _k in range(12):
    _e2.step({"tension": 0.58, "mood": "reel", "hue": 0.5}, _k * 0.03)
checks.append(("eases off past 50-60% (lighter clicks than at 35%)", _e2.duty < _d_low and _e2.duty <= 0.45
               and not _e2.backing))
# strong fish (sharks, orcas pull much harder): same simulation with the fish pulling 2.5x / 3.5x harder
def simulate_power(power, lag, secs=150.0, dt=1 / 30):
    rl = fishing.Reeler()
    rl.reset()
    t, prog, hist, peak, low, on, now = 0.05, 0.0, [], 0.0, 1.0, False, 0.0
    while now < secs and prog < 1.0:
        hist.append(t)
        seen = hist[-lag] if len(hist) >= lag else t
        mood = "run" if seen > 0.86 else "warn" if seen > 0.79 else "reel"
        rl.step({"tension": seen, "mood": mood, "hue": 0.53}, now)
        if rl.press(now):
            t += dt * (0.30 + 0.45 * t) * power
            prog += dt * 0.06
        elif t > 0.78:
            t += dt * 0.10 * power
        else:
            t -= dt * 0.22
        t = max(0.0, t)
        peak = max(peak, t)
        on = on or t > 0.3
        if on:
            low = min(low, t)
        if t >= 0.965:
            return True, prog, peak, low, rl
        now += dt
    return False, prog, peak, low, rl


for _p, _lag in ((2.5, 3), (2.5, 6), (3.5, 6)):
    _r = simulate_power(_p, _lag)
    print(f"strong fish x{_p} lag {_lag}: escaped={_r[0]} progress={_r[1]:.2f} peak={_r[2]:.2f} low={_r[3]:.2f} "
          f"strength={_r[4].strength:.2f}")
    checks.append((f"strong fish (pulls x{_p}, lag {_lag} frames): never escapes, never near the red line, never slack",
                   not _r[0] and _r[2] < 0.85 and _r[3] > 0.1 and (_p > 3 or _r[1] >= 1.0)))
checks.append(("strong fish recognised (big pull -> strong mode)", simulate_power(3.5, 3, secs=10)[4].strength >= 0.5
               and simulate_power(1.0, 3, secs=10)[4].strength < 0.3))

# screen readings arrive as numpy numbers: the fight record must still save (2026-11-22: "Object of type bool is
# not JSON serializable" stopped fishing after every catch)
import json as _json  # noqa: E402
_n = fishing.Reeler()
_n.reset()
for _k in range(40):
    _n.step({"tension": np.float64(0.2 + _k * 0.012), "mood": "reel", "hue": np.float32(0.53)}, _k / 30)
    _n.press(_k / 30)
_ok = True
try:
    _json.dumps(_n.stats())
except TypeError:
    _ok = False
checks.append(("fight record saves with numpy screen readings (no 'bool is not JSON serializable')", _ok))
# orange spells: every few seconds the fish gets "about to run" for a while; then reeling raises the tension much
# faster and reeling hard past ~55% makes it run (and keep climbing). The app must reel slowly through them.
def simulate_orange(lag=3, secs=150.0, dt=1 / 30):
    rl = fishing.Reeler()
    rl.reset()
    t, prog, hist, peak, low, on, now, running = 0.05, 0.0, [], 0.0, 1.0, False, 0.0, 0.0
    warn_frames = clicks_warn = 0
    while now < secs and prog < 1.0:
        warn = (now % 9.0) > 6.0                   # 3 s orange spell every 9 s
        hist.append((t, warn, running > 0))
        seen, w_seen, r_seen = hist[-lag] if len(hist) >= lag else hist[-1]
        mood = "run" if r_seen or seen > 0.86 else "warn" if w_seen else "reel"
        rl.step({"tension": seen, "mood": mood, "hue": 0.53, "orange": 0.97 if w_seen else 0.0}, now)
        down = rl.press(now)
        if warn:
            warn_frames += 1
            clicks_warn += down
        if down:
            t += dt * (0.30 + 0.45 * t) * (1.8 if warn else 1.0)
            prog += dt * 0.06
            if warn and t > 0.55:
                running = 1.5                      # reeled too hard while orange: it runs
        if running > 0:
            t += dt * 0.12
            running -= dt
        elif not down:
            t -= dt * 0.22
        t = max(0.0, t)
        peak = max(peak, t)
        on = on or t > 0.3
        if on:
            low = min(low, t)
        if t >= 0.965:
            return True, prog, peak, low, clicks_warn / max(1, warn_frames)
        now += dt
    return False, prog, peak, low, clicks_warn / max(1, warn_frames)


_o = simulate_orange()
print("orange spells sim: escaped=%s progress=%.2f peak=%.2f low=%.2f clicking while orange=%.0f%%" % (
    _o[0], _o[1], _o[2], _o[3], _o[4] * 100))
checks += [("orange spells: landed, never near the red line, never slack", not _o[0] and _o[1] >= 1.0 and _o[2] < 0.8
            and _o[3] > 0.1),
           ("orange spells: reels slowly while orange (button down < 30% of the time)", _o[4] < 0.30)]

# RED: running at 26%, then sinking to 12% while still red -> no clicks at all; green at 30% -> reels again
_rr = fishing.Reeler()
_rr.reset()
_clicks = 0
for _k, (_t, _m, _o) in enumerate([(0.30, "reel", 0.0), (0.26, "run", 1.0), (0.24, "run", 1.0), (0.20, "run", 1.0),
                                   (0.16, "run", 1.0), (0.12, "run", 1.0), (0.10, "run", 1.0), (0.13, "warn", 0.9),
                                   (0.45, "reel", 0.0)]):
    for _j in range(6):
        _rr.step({"tension": _t, "mood": _m, "hue": 0.6, "orange": _o}, _k + _j / 30)
        _clicks += bool(_rr.press(_k + _j / 30)) and _k >= 1
checks.append(("red: no clicks at all while it runs, even at 10-15% tension", _clicks == 0 and _rr.red_hold))
for _j in range(12):
    _rr.step({"tension": 0.32, "mood": "reel", "hue": 0.5, "orange": 0.0}, 10 + _j / 30)
checks.append(("red: reels again once it's green and under 40%", not _rr.red_hold and not _rr.backing))


# run spells: the fish runs (red) for 3 s every 10 s. Clicking while it runs drags the tension up fast; letting
# go lets it sink slowly (even below 15%). Then it's orange for a moment before green again.
def simulate_runs(lag=3, secs=160.0, dt=1 / 30):
    rl = fishing.Reeler()
    rl.reset()
    t, prog, hist, peak, now = 0.05, 0.0, [], 0.0, 0.0
    run_frames = clicks_run = 0
    while now < secs and prog < 1.0:
        ph = now % 10.0
        state = "run" if 6.0 <= ph < 9.0 else "warn" if 9.0 <= ph < 9.6 else "reel"
        hist.append((t, state))
        seen, ms = hist[-lag] if len(hist) >= lag else hist[-1]
        rl.step({"tension": seen, "mood": ms, "hue": 0.6, "orange": {"run": 1.0, "warn": 0.9}.get(ms, 0.0)}, now)
        down = rl.press(now)
        if state == "run":
            run_frames += 1
            clicks_run += down
            t += dt * (1.2 if down else -0.10)
        elif down:
            t += dt * (0.30 + 0.45 * t) * (1.6 if state == "warn" else 1.0)
            prog += dt * 0.06
        else:
            t -= dt * 0.22
        t = max(0.0, t)
        peak = max(peak, t)
        if t >= 0.965:
            return True, prog, peak, clicks_run / max(1, run_frames)
        now += dt
    return False, prog, peak, clicks_run / max(1, run_frames)


_ru = simulate_runs()
_ru6 = simulate_runs(lag=6)
print("run spells sim: escaped=%s progress=%.2f peak=%.2f clicks while red=%.1f%% | lag 6: escaped=%s peak=%.2f" % (
    _ru[0], _ru[1], _ru[2], _ru[3] * 100, _ru6[0], _ru6[2]))
checks += [("run spells: landed, never near the red line (normal and slow Mac)", not _ru[0] and _ru[1] >= 1.0
            and _ru[2] < 0.8 and not _ru6[0] and _ru6[2] < 0.85),
           ("run spells: (almost) no clicks while red", _ru[3] < 0.03)]

checks.append(("normal fish: reels it in and keeps the peak between 55% and 75% (never past 70-85%)",
               not sim[0] and sim[1] >= 1.0 and 0.5 <= sim[2] <= 0.75))
# MANUAL MODE: you play, the app only watches and learns. Scripted: you cast (hold 0.6 s), a bite after 10 s,
# you reel by hand (let go ~62%, press again ~44%) until progress is full, then "You landed ..." shows.
class ManualIO:
    def __init__(self):
        self.screen, self.button, self.reel_calls, self.events = {"visible": False, "tension": 0, "progress": 0,
                                                                   "mood": None}, False, 0, []

    def grab_panel(self):
        return self.screen

    def reel(self, h):
        if h:
            self.reel_calls += 1                     # the app must never press anything in manual mode

    def reel_down(self):
        return self.button

    def cursor_aim(self):
        return "left"

    def read_catch(self):
        return "Large Uncommon Weakfish (3.3lb)" if self.screen.get("landed") else None

    def ensure_session(self):
        pass

    def event(self, title, msg, **k):
        self.events.append(title)

    def catch_popup(self, n):
        pass

    def add_catch(self, n, kept=None):
        pass


_saved_read = fishing.read_panel
fishing.read_panel = lambda img, cache=None: dict(img)
import fish_memory as _fmm  # noqa: E402
_mm2 = _fmm.FishMemory(os.path.join(tempfile.mkdtemp(), "fish_memory.json"))
mio = ManualIO()
mf = fishing.Fisher(App(), mio, _mm2)
mf.start_manual()
_now = 1000.0
_clock = [_now]


def _mt(dt):
    _clock[0] += dt
    mf.tick(_clock[0])


for _k in range(5):
    _mt(0.2)
mio.button = True                                   # cast: hold 0.6 s
for _k in range(20):
    _mt(0.03)
mio.button = False
for _k in range(6):
    _mt(0.2)
_clock[0] += 10                                     # waiting for a bite
_tt, _pp, _dn = 0.1, 0.0, True
for _k in range(900):                               # the fight, 30 frames a second
    if _dn and _tt >= 0.62:
        _dn = False
    elif not _dn and _tt <= 0.44:
        _dn = True
    _tt += 0.012 if _dn else -0.01
    _pp = min(1.0, _pp + (0.0015 if _dn else 0.0))
    mio.button = _dn
    mio.screen = {"visible": True, "tension": _tt, "progress": _pp, "mood": "reel", "hue": 0.5, "orange": 0.0}
    _mt(1 / 30)
    if _pp >= 1.0:
        break
mio.button = False
mio.screen = {"visible": False, "tension": 0, "progress": 0, "mood": None, "landed": True}
for _k in range(12):
    _mt(0.2)
fishing.read_panel = _saved_read
_cast = _mm2.data["cast"]
print("manual mode:", mf.status, "| caught", mf.caught, "| casts", {k: v for k, v in _cast["holds"].items()},
      _cast["aims"], "| zones", {k: _mm2.rod(None)[k] for k in ("release", "resume")})
checks += [("manual mode: the app presses nothing", mio.reel_calls == 0),
           ("manual mode: your catch counted (caught 1, in the stats, phone alert)", mf.caught == 1
            and _mm2.data.get("catch_log") and "Fish caught" in mio.events),
           ("manual mode: learns from your cast (0.6 s, aimed left, got a bite)",
            _cast["holds"].get("0.6", {}).get("n") == 1 and _cast["aims"].get("left", {}).get("score", 0) > 0
            and _cast["waits"]),
           ("manual mode: learns from your reeling (zones move towards where you let go / press)",
            _mm2.data["manual"].get("fights") == 1 and _mm2.data["manual"].get("landed") == 1
            and abs(_mm2.rod(None)["release"] - 0.63) < abs(0.66 - 0.63)
            and abs(_mm2.rod(None)["resume"] - 0.43) < abs(0.45 - 0.43)),
           ("manual mode: back to normal when switched off", (mf.stop_manual(), mf.state)[1] == "IDLE"
            and not mf.manual)]

# the update helper the app really writes must be valid bash (vA1.6.04-1.6.09 wrote a broken password step:
# "syntax error near unexpected token `then'") - and its admin step must not depend on nested quotes surviving
import subprocess as _sp  # noqa: E402
import updater as _upd  # noqa: E402
_ud = tempfile.mkdtemp()
_upd.write_swap_scripts(_ud)
checks.append(("update helper scripts the app writes are valid bash",
               all(_sp.run(["bash", "-n", os.path.join(_ud, n)]).returncode == 0 for n in ("swap.sh", "admin.sh"))
               and "previous-$$" in open(os.path.join(_ud, "swap.sh")).read()))
# learning from every fight
import fish_memory as _fm  # noqa: E402
import tempfile as _tf  # noqa: E402
_m = _fm.FishMemory(os.path.join(_tf.mkdtemp(), "fish_memory.json"))
_r0 = dict(_m.rod("Rod"))
_m.fight_done("Rod", False, 20, 0.97, {"hit_red": 3, "low": 0.3})
_r1 = dict(_m.rod("Rod"))
_m.fight_done("Rod", False, 20, 0.5, {"slack": 4, "low": 0.0})
_r2 = dict(_m.rod("Rod"))
_m.fight_done("Rod", True, 30, 0.88, {"low": 0.3})
_r3 = dict(_m.rod("Rod"))
for _k in range(4):
    _m.fight_done("Rod", True, 25, 0.6, {"low": 0.35})
_r4 = dict(_m.rod("Rod"))
checks += [("learns: escape at the red line -> lets go earlier, looks further ahead",
            _r1["release"] < _r0["release"] and _r1["lead"] > _r0["lead"]),
           ("learns: slack escape -> reels again sooner / keeps it higher",
            _r2["resume"] > _r1["resume"] and _r2["floor"] > _r1["floor"]),
           ("learns from a catch too: a close call (88%) -> a little safer", _r3["release"] < _r2["release"]),
           ("learns from clean catches -> a little bolder", _r4["release"] > _r3["release"]),
           ("zones stay in order (floor < resume < ease < release)",
            _r4["floor"] < _r4["resume"] < _r4["ease"] < _r4["release"] <= 0.74)]
# rare / big-catch statistics
_ms = _fm.FishMemory(os.path.join(_tf.mkdtemp(), "fish_memory.json"))
for _k in range(30):
    _ms.add_result(True)
    _ms.add_time(60)
    _ms.caught("Huge Rare Great White Shark (140.8lb)" if _k % 10 == 9 else "Medium Common Atlantic Menhaden (0.7lb)")
_st = {g["group"]: g for g in _ms.rare_stats(["shark", "orca"])["groups"]}
checks += [("stats: sharks counted, about every 10 catches / 10 min",
            _st["Shark"]["count"] == 3 and abs(_st["Shark"]["every_n"] - 10) < 0.01 and abs(_st["Shark"]["every_min"] - 10) < 0.01),
           ("stats: rare-or-better tracked, orca none yet", _st["Rare or better"]["count"] == 3 and _st["Orca"]["count"] == 0),
           ("stats: alert note for a special catch", "shark in 10 catches" in (_ms.gap_note("Huge Rare Great White Shark (140.8lb)") or ""))]
# predictions: chance per catch from a known rate, recency, and "never caught" handled honestly
import random as _rnd  # noqa: E402
_rnd.seed(7)
_mp = _fm.FishMemory(os.path.join(_tf.mkdtemp(), "fish_memory.json"))
for _k in range(600):
    _mp.add_result(True)
    _mp.add_time(45)
    _mp.caught("Huge Rare Great White Shark (140lb)" if _rnd.random() < 0.05 else "Medium Common Atlantic Menhaden (1lb)")
_g = {g["group"]: g for g in _mp.rare_stats(["shark", "orca"])["groups"]}
_mr = _fm.FishMemory(os.path.join(_tf.mkdtemp(), "fish_memory.json"))
for _k in range(700):                                 # 2% for a long time, then 12% lately
    _mr.add_result(True)
    _mr.add_time(45)
    _mr.caught("Huge Rare Great White Shark (140lb)" if _rnd.random() < (0.02 if _k < 500 else 0.12)
               else "Medium Common Atlantic Menhaden (1lb)")
_gr = {g["group"]: g for g in _mr.rare_stats(["shark"])["groups"]}
print("predict: shark p=%.3f (true 0.05) 50%% by %s catches / %s min; recent-change p=%.3f (overall %.3f, lately 0.12)" % (
    _g["Shark"]["p"], _g["Shark"]["n50"], _g["Shark"]["min50"], _gr["Shark"]["p"], _gr["Shark"]["share"]))
checks += [("predict: chance per catch close to the real rate (5%)", 0.03 <= _g["Shark"]["p"] <= 0.075
            and _g["Shark"]["n50"] and _g["Shark"]["min50"] and _g["Shark"]["confidence"] == "high"),
           ("predict: follows a recent change (2% -> 12% lately)", _gr["Shark"]["p"] > _gr["Shark"]["share"] + 0.02),
           ("predict: never caught -> 'rarer than 1 in N', no made-up time", _g["Orca"]["p"] is None
            and _g["Orca"]["rarer_than"] >= 100 and _g["Orca"]["n50"] is None),
           ("predict: sent to the website with the all-time stats", any(r.get("group") == "Shark" and r.get("p")
                                                                          for r in _mp.export(["shark"])["rare"]))]
# OVERBOARD WATCH: on a boat (real screenshots, day + night) vs in the water (the area around the character covered
# with the real sea from the sides of the same screen), any boat
import water as _wt  # noqa: E402


def _fake_in_water(img):
    z = img.copy()
    H, W = z.shape[:2]
    sea = z[int(H * 0.44):int(H * 0.60), int(W * 0.06):int(W * 0.22)]
    for x0, y0, x1, y1 in _wt.FEET:
        ys, xs = int(H * y0), int(W * x0)
        h, w = int(H * y1) - ys, int(W * x1) - xs
        z[ys:ys + h, xs:xs + w] = np.resize(sea, (h, w, 3)) if sea.size else 0
    return z


_ww = _wt.WaterWatch()
_boats = {n: np.array(Image.open(os.path.join(FIX, n + ".png")).convert("RGB"))
          for n in ("water_day_boat_a", "water_day_boat_b", "water_night_boat")}
_on = {n: _ww.looks_like_water(_wt.features(z)) for n, z in _boats.items()}
_wet_imgs = {n: np.array(Image.open(os.path.join(FIX, n + ".png")).convert("RGB"))
             for n in ("water_in_swim_boat", "water_in_swim_open", "water_in_underwater")}
_more_boats = {n: np.array(Image.open(os.path.join(FIX, n + ".png")).convert("RGB"))
               for n in ("water_boat_players_a", "water_boat_players_b", "water_boat_players_c", "water_boat_inventory",
                         "water_boat_fishing")}
_on.update({n: _ww.looks_like_water(_wt.features(z)) for n, z in _more_boats.items()})
_in = {n: _ww.looks_like_water(_wt.features(z)) for n, z in _wet_imgs.items()}
print("overboard watch: on boat ->", _on, "| in water ->", _in)
checks += [("overboard: on a boat is NOT water (8 real screens: day, night, players, inventory open)", not any(_on.values())),
           ("overboard: in the water IS water (real screens: swimming by a boat, open sea, underwater)", all(_in.values()))]
_w2 = _wt.WaterWatch()
_dry, _wet = _wt.features(_boats["water_day_boat_a"]), _wt.features(_wet_imgs["water_in_swim_boat"])
_seq = [_w2.update(x) for x in (_dry, _wet, _dry, _wet, _wet, _wet, _wet, _dry, _dry, _dry)]
checks.append(("overboard: needs 3 readings in a row (one odd frame doesn't count); back on the boat too",
               _seq.count("fell_in") == 1 and _seq.index("fell_in") == 5 and _seq[-1] == "back_on_boat"))


class WaterIO(IO2):                                   # fishing, then you fall in
    wet = False

    def __init__(self):
        super().__init__()
        self.events = []

    def event(self, title, msg, **k):
        self.events.append(title)

    def water_reading(self, save_debug=False):
        return _wt.features(_wet_imgs["water_in_swim_open"] if self.wet else _boats["water_day_boat_a"])


_wio = WaterIO()
_wf = fishing.Fisher(App(), _wio, _fm.FishMemory(os.path.join(_tf.mkdtemp(), "fish_memory.json")))
_wf.start_fishing()
_tw = 5000.0
for _k in range(8):
    _tw += 1.1
    _wf.tick(_tw)
_wio.wet = True
for _k in range(6):
    _tw += 1.1
    _wf.tick(_tw)
_stopped = not _wf.running
_wio.wet = False
for _k in range(5):
    _tw += 1.1
    _wf.tick(_tw)
checks.append(("overboard: falling in stops fishing and alerts you; back on the boat is noticed",
               _stopped and "Overboard!" in _wio.events and "Back on the boat" in _wio.events
               and not _wf.water.in_water))

# learning from YOUR manual fishing: you let go ~62%, press ~44%, landed
_mm = _fm.FishMemory(os.path.join(_tf.mkdtemp(), "fish_memory.json"))
_tr, _tt, _dn = [], 0.1, True
for _k in range(400):
    if _dn and _tt >= 0.62:
        _dn = False
    elif not _dn and _tt <= 0.44:
        _dn = True
    _tt += 0.012 if _dn else -0.01
    _tr.append((_k * 0.05, round(_tt, 3), _dn))
_before = dict(_mm.rod("Rod"))
_lesson = _mm.learn_manual_fight("Rod", _tr, True)
_after = dict(_mm.rod("Rod"))
print("manual lesson:", _lesson, {k: _after[k] for k in ("ease", "release", "resume", "floor")})
checks.append(("learns from your manual catch (moves towards where you let go / press)",
               bool(_lesson) and abs(_after["release"] - 0.62) < abs(_before["release"] - 0.62)
               and abs(_after["resume"] - 0.44) <= abs(_before["resume"] - 0.44)))
_rl = fishing.Reeler(0.78, 0.60)
_rl.reset()
for _i, _t in enumerate([0.43, 0.47, 0.49, 0.54, 0.57, 0.61, 0.65, 0.68, 0.71, 0.75]):   # clip readings, 6 fps
    _rl.step({"tension": _t, "mood": "reel", "hue": 0.53}, _i / 6)
    if _t >= 0.75:
        break
checks.append(("clip: backing off by 75% (red end)", _rl.backing and not _rl.press(2.0)))
_rl.step({"tension": 0.66, "mood": "reel", "hue": 0.53}, 2.2)
_rl.step({"tension": 0.60, "mood": "reel", "hue": 0.53}, 2.4)
checks.append(("clip: still letting go at 60% (not safe yet)", _rl.backing))
for _k, _t in enumerate([0.53, 0.50, 0.48, 0.46, 0.44]):
    _rl.step({"tension": _t, "mood": "reel", "hue": 0.53}, 2.6 + _k * 0.17)
checks.append(("clip: reels again once back down (~45%), before it sinks", not _rl.backing))

# boat storage (lines like the 2026-11-22 clip: YOUR INVENTORY | MOTORBOAT INVENTORY)
import boats  # noqa: E402
STORE = [("YOUR INVENTORY", (210, 165, 270, 173)), ("MOTORBOAT INVENTORY", (461, 165, 546, 173)),
         ("635/1000", (270, 184, 312, 193)), ("366.5lb", (330, 184, 368, 193)), ("3.5", (492, 184, 508, 193)),
         ("140.8lb", (530, 184, 566, 193)), ("4.51b", (598, 184, 625, 193)), ("9 units used", (206, 430, 248, 439)),
         ("/ 100 units", (206, 441, 240, 449)), ("0 selected", (405, 437, 441, 445)),
         ("85 units used", (457, 430, 504, 439)), ("/ 250 units", (457, 441, 492, 449)), ("Search", (472, 148, 496, 156))]
ps = boats.parse_storage(STORE, fishing.find_fish_items)
FERRY = [("Search", (521, 165, 552, 173)), ("X", (763, 164, 771, 174)), ("YOUR INVENTORY", (232, 184, 300, 192)),
         ("ROLL-ON FERRY INVENTORY", (512, 184, 618, 192)), ("366.5lb", (262, 205, 300, 214)),
         ("4 units used", (229, 479, 275, 487)), ("/ 100 units", (229, 491, 268, 499)), ("0 selected", (451, 487, 490, 495)),
         ("72 units used", (508, 479, 560, 487)), ("/ 1500 units", (508, 491, 550, 499)), ("0 selected", (730, 487, 769, 495))]
_fer = boats.parse_storage(FERRY, fishing.find_fish_items)
_fx = boats.close_spot(FERRY, _fer)
_fx2 = boats.close_spot([q for q in FERRY if q[0] != "X"], _fer)
path = [[["W"], 1.2], [["W", "A"], 0.4], [["Space"], 0.2]]


class FakeKeys:
    def __init__(self):
        self.log = []

    def set(self, c, d):
        self.log.append((c, d))


fk = FakeKeys()
boats.walk([[["W"], 0.01], [["W", "A"], 0.01]], fk, {"W": 13, "A": 0})


class IO3(IO2):
    def store_on_boat(self, decide, still_ok=lambda: True):
        self.store_calls = getattr(self, "store_calls", 0) + 1
        self.decided = {n: decide(n) for n in ("Great White Shark", "Atlantic Menhaden")}
        return {"ok": True, "moved": [n for n, v in self.decided.items() if v], "failed": [], "yours": (9, 100),
                "boat": (240, 250), "kind": "Motorboat", "boat_name": "Motorboat 558", "note": None}

    def read_catch(self):
        return "Large Rare Great White Shark (140.8lb)"


io3 = IO3()
f3 = fishing.Fisher(App(), io3, mem)
App.cfg = dict(App.cfg, boat_store="After each keeper", boat_store_what="Keepers only")
f3.app.cfg = App.cfg
f3.start_fishing()
f3.state, f3.cast_t = "WAITING", 0
for i in range(len(FIGHT) + 30):
    io3.i = i
    f3.tick(i / 10)
checks += [("boat storage window read (Motorboat, 9/100 and 85/250)", ps["open"] and ps["kind"] == "Motorboat"
            and ps["yours"] == (9, 100) and ps["boat"] == (85, 250)),
           ("fish split between you and the boat", [t for t, _ in ps["your_fish"]] == ["366.5lb"]
            and sorted(t for t, _ in ps["boat_fish"]) == ["140.8lb", "4.51b"]),
           ("no boat window = not open", not boats.parse_storage(SCREEN, fishing.find_fish_items)["open"]),
           ("in-reach ferry storage (2026-11-27 clip): Roll-On Ferry, 4/100 and 72/1500, nothing selected",
            _fer["open"] and _fer["kind"] == "Roll-On Ferry" and _fer["yours"] == (4, 100) and _fer["boat"] == (72, 1500)
            and _fer["your_sel"] == 0 and [t for t, _ in _fer["your_fish"]] == ["366.5lb"] and not _fer["boat_fish"]),
           ("storage X found (read, or at the right end of the Search bar when too small to read)",
            _fx and abs(_fx[0] - 767) < 4 and abs(_fx[1] - 169) < 4 and _fx2 and abs(_fx2[0] - 767) < 6
            and abs(_fx2[1] - 169) < 4 and boats.close_spot(SCREEN, {"open": False}) is None),
           ("'View Inventory [F]' prompt seen", boats.prompt_seen([("View Inventory F", (190, 196, 236, 204))]) is not None),
           ("walk back = reversed steps, opposite directions", boats.reverse_path(path) ==
            [[["Space"], 0.2], [["S", "D"], 0.4], [["S"], 1.2]]),
           ("walking presses and releases every key", fk.log[0] == (13, True) and (0, False) in fk.log
            and (13, False) in fk.log),
           ("keeper caught -> taken to the boat (keepers only)", getattr(io3, "store_calls", 0) == 1
            and io3.decided == {"Great White Shark": True, "Atlantic Menhaden": False}),
           ("boat nearly full noticed", getattr(f3, "boat_space", None) == ("Motorboat 558", 240, 250))]
# the whole inventory pass with a scripted screen (needs the app core, so only on a Mac)
try:
    import hc_driver as core  # noqa: E402
    core.load_modules()
    assert core.hud is not None
except Exception as e:  # noqa: BLE001
    core = None
    print("skip inventory pass check:", e)
if core is not None:
    import fish_memory as fm  # noqa: E402
    import tempfile  # noqa: E402
    W0 = (0, 0, 1000, 700)
    # x, y of each item's weight label; names the game shows when pointing at it
    ITEMS = {"3.3lb": [(600, 220), "Large Uncommon Weakfish"], "140.8lb": [(660, 220), "Huge Rare Great White Shark"],
             "0.71b": [(720, 220), "Medium Common Atlantic Menhaden"], "4.5lb": [(540, 220), "Small Common Bluegill"]}
    state = {"mouse": (0, 0), "sel": set(), "hovers": 0, "hot_clicks": 0, "presses": 0}

    def _screen():                                  # everything on screen (the window also reaches over the hotbar)
        return [("41 units used", (300, 400, 360, 410)), ("/ 100 units", (300, 412, 340, 420)),
                (f"{len(state['sel'])} selected", (500, 405, 540, 413))] + \
            [(k, (x, y, x + 30, y + 9)) for k, ((x, y), _) in ITEMS.items()] + \
            [(k, (300 + 60 * i, 640, 330 + 60 * i, 649)) for i, k in enumerate(ITEMS)] + \
            [("Master Fishing Rod", (200, 640, 280, 650))]

    def fake_ocr(self, frac, scale=2.0, fast=False):
        """Like a real screen: whatever lies inside the region read (a small spot shows what's in that spot)."""
        state["reads"] = state.get("reads", 0) + 1
        x0, y0, x1, y1 = frac[0] * 1000, frac[1] * 700, frac[2] * 1000, frac[3] * 700
        out = [(t, b) for t, b in _screen() if x0 <= (b[0] + b[2]) / 2 <= x1 and y0 <= (b[1] + b[3]) / 2 <= y1]
        if frac == self.INV_AREA:                   # reaches over the hotbar too: its copies must never be clicked
            return _screen()
        if frac == self.HOTBAR_AREA:
            return out
        mx, my = state["mouse"]                     # pop-up next to the mouse
        for k, ((x, y), nm) in ITEMS.items():
            if abs(mx - (x + 15 - 9 * 0.6)) < 3 and abs(my - (y + 9 + 9 * 1.2)) < 3:
                return [(nm, (mx + 10, my - 30, mx + 120, my - 20)), (k, (mx + 10, my - 18, mx + 40, my - 10))] + out
        return out

    def fake_move(x, y):
        state["mouse"] = (x, y)
        state["hovers"] += 1

    def fake_button(down, x=None, y=None):       # a click adds the fish to the selection (or takes it out)
        if not down:
            px, py = state["mouse"] if x is None else (x, y)
            if py > 574:
                state["hot_clicks"] += 1             # a hotbar slot: that would EQUIP the item
            for k, ((ix, iy), _) in ITEMS.items():
                if abs(px - (ix + 15 - 9 * 0.6)) < 3 and abs(py - (iy + 9 + 9 * 1.2)) < 3:
                    state["sel"] ^= {k}

    class K:
        def set(self, code, down):
            if down and code == core.KEYCODES["E"] and state["sel"]:
                state["presses"] += 1
                for k in list(state["sel"]):
                    ITEMS.pop(k, None)
                state["sel"] = set()

    core.FishIO._ocr_region = fake_ocr
    core.mouse_move, core.mouse_button = fake_move, fake_button
    core.hud.window_bounds = lambda: W0
    core.hud.HAVE_OCR = True
    core.time.sleep = lambda s: None
    tmpd = tempfile.mkdtemp()
    m2 = fm.FishMemory(os.path.join(tmpd, "fish_memory.json"))
    m2.set_inv_name("140.8", "Huge Rare Great White Shark")          # seen in an earlier pass

    class A:
        cfg = {"keys": {}}
        fish_mem = m2
    fio = object.__new__(core.FishIO)
    fio.app, fio.keys = A(), K()
    res = fio.manage_inventory(lambda n, record=True: m2.keep(n, ["shark"], record=record),
                               weight="3.3", name="Large Uncommon Weakfish (3.3lb)")
    print("inventory pass:", res, "hovers:", state["hovers"])
    checks += [("inventory pass: every fish checked, non-keepers dropped",
                sorted(res["dropped"]) == ["Large Uncommon Weakfish (3.3lb)", "Medium Common Atlantic Menhaden",
                                           "Small Common Bluegill"] and set(ITEMS) == {"140.8lb"}),
               ("inventory pass: all unwanted fish dropped with ONE press of E", state["presses"] == 1),
               ("inventory pass: the hotbar is never clicked (no fish equipped)", state["hot_clicks"] == 0),
               ("inventory pass: shark kept", any("Shark" in k for k in res["kept"])),
               ("inventory pass: known fish not pointed at (new catch known from the notification)",
                m2.inv_name("0.7") is None and state["hovers"] <= 2 + 3)]

if core is not None:                       # two fish share the label '0.7lb': a keeper must never be dropped by
    ITEMS.clear()                          # the name remembered for the OTHER one
    ITEMS.update({"0.7lb": [(600, 220), "Small Common Moon Jellyfish"], "0.71b": [(660, 220), "Medium Common Atlantic Menhaden"],
                  "2.2lb": [(720, 220), "Small Common Bluegill"]})
    state.update({"mouse": (0, 0), "sel": set(), "hovers": 0})
    m3 = fm.FishMemory(os.path.join(tempfile.mkdtemp(), "fish_memory.json"))
    m3.set_inv_name("0.7", "Medium Common Atlantic Menhaden")        # learned in an earlier pass
    m3.set_inv_name("2.2", "Small Common Bluegill")
    m3.data["inv_names"]["2.2"]["t"] -= 3600                         # an hour old
    A.fish_mem = m3
    res3 = fio.manage_inventory(lambda n, record=True: m3.keep(n, ["jellyfish"], record=record))
    print("same-weight pass:", res3, "hovers:", state["hovers"])
    checks += [("inventory: keeper sharing a weight label with a dropped fish is KEPT", "0.7lb" in ITEMS
                and "Small Common Moon Jellyfish" in res3["kept"] and "Small Common Moon Jellyfish" not in res3["dropped"]),
               ("inventory: the other fish with that label is still dropped (its own name read)",
                "Medium Common Atlantic Menhaden" in res3["dropped"]),
               ("inventory: an old remembered name is re-checked before dropping",
                "Small Common Bluegill" in res3["dropped"] and state["hovers"] >= 3)]

if core is not None:                       # something else already selected (e.g. a tile you clicked): drop nothing
    ITEMS.clear()
    ITEMS.update({"1.2lb": [(600, 220), "Small Common Atlantic Menhaden"], "2/30": [(660, 220), "Duct Tape"]})
    state.update({"mouse": (0, 0), "sel": {"2/30"}, "hovers": 0, "presses": 0})
    m4 = fm.FishMemory(os.path.join(tempfile.mkdtemp(), "fish_memory.json"))
    A.fish_mem = m4
    res4 = fio.manage_inventory(lambda n, record=True: m4.keep(n, ["shark"], record=record))
    checks += [("inventory: something else already selected -> nothing dropped at all", state["presses"] == 0
                and "1.2lb" in ITEMS and "2/30" in ITEMS and res4["note"] and "selected" in res4["note"])]

if core is not None:                       # keep one of each item, on the REAL inventory picture (2026-11-27)
    _inv = np.array(Image.open(os.path.join(FIX, "inventory_items.png")).convert("RGB"))
    _bar = fishing.inv_header_bar(_inv, (26, 17, 76, 25))
    _orig = fishing.inventory_tiles(_inv, _bar, bottom=388)
    _names = ["Box of Batteries", "PVC Pipe", "Fertilizer"]            # what the game shows when pointing at them
    _L, _T, _R, _B = _bar
    _bw = _R - _L

    def _cell(r, c):
        return (int(round(_L + 0.029 * _bw + c * 0.2348 * _bw)), int(round(_T + 0.1418 * _bw + r * 0.2348 * _bw)))
    _b0 = tuple(int(round(v)) for v in _orig[0][0])
    _tile = _inv[_b0[1]:_b0[3], _b0[0]:_b0[2]].copy()
    _empty = _inv[_cell(1, 2)[1]:_cell(1, 2)[1] + _tile.shape[0], _cell(1, 2)[0]:_cell(1, 2)[0] + _tile.shape[1]].copy()
    for _rc in ((0, 3), (1, 0)):                                      # two extra Box of Batteries
        _x, _y = _cell(*_rc)
        _inv[_y:_y + _tile.shape[0], _x:_x + _tile.shape[1]] = _tile
    _canvas = np.full((518, 800, 3), 60, np.uint8)
    _canvas[40:40 + _inv.shape[0], 300:300 + _inv.shape[1]] = _inv
    _reg = (150, 84, 800, 518)                                        # INV_AREA of a (0, 0, 1000, 700) window
    _hdr = ("INVENTORY", (_reg[0] + 300 + 26, _reg[1] + 40 + 17, _reg[0] + 300 + 76, _reg[1] + 40 + 25))
    _units = ("14 units used", (_reg[0] + 300 + 20, _reg[1] + 40 + 388, _reg[0] + 300 + 70, _reg[1] + 40 + 396))
    ist = {"sel": None, "mouse": (0, 0), "tips": 0}

    def _tile_at(sx, sy):
        x, y = sx - _reg[0] - 300, sy - _reg[1] - 40
        for b, v in fishing.inventory_tiles(_canvas[40:40 + _inv.shape[0], 300:300 + _inv.shape[1]], _bar, bottom=388):
            if b[0] <= x <= b[2] and b[1] <= y <= b[3]:
                return b, v
        return None, None

    class IK:
        def set(self, code, down):
            if down and code == core.KEYCODES["E"] and ist["sel"]:
                b, _v = _tile_at(*ist["sel"])
                if b:
                    x0, y0 = int(round(b[0])) + 300, int(round(b[1])) + 40
                    _canvas[y0:y0 + _empty.shape[0], x0:x0 + _empty.shape[1]] = _empty
    iio = object.__new__(core.FishIO)
    iio.app, iio.keys = A(), IK()
    A.fish_mem = fm.FishMemory(os.path.join(tempfile.mkdtemp(), "fish_memory.json"))
    iio._sct = lambda: None
    iio._inv_scan = lambda: [_hdr, _units]
    iio._inv_log = lambda *a: None

    def _tip(self, hx, hy, static, mem, weight=None):
        ist["tips"] += 1
        _b, v = _tile_at(hx, hy)
        return next((n for (bb, vv), n in zip(_orig, _names) if fishing.same_icon(v, vv)), None)
    _old_tip, _old_mm, _old_mb = core.FishIO._read_tip, core.mouse_move, core.mouse_button
    core.FishIO._read_tip = _tip
    _old_grab, _old_bounds = core.hud.grab_pts, core.hud.window_bounds
    core.hud.grab_pts = lambda sct, region, px=1.0: _canvas.copy()
    core.hud.window_bounds = lambda: (0, 0, 1000, 700)
    core.mouse_move = lambda x, y: ist.update(mouse=(x, y))
    core.mouse_button = lambda down, x=None, y=None: ist.update(sel=(x, y)) if not down else None
    iout = {"items": {}, "items_dropped": [], "items_note": None}
    iio._keep_one_each(fishing.ITEM_LIST, [_hdr, _units], iout)
    _left = fishing.inventory_tiles(_canvas[40:40 + _inv.shape[0], 300:300 + _inv.shape[1]], _bar, bottom=388)
    _tips1 = ist["tips"]
    iout2 = {"items": {}, "items_dropped": [], "items_note": None}
    iio._keep_one_each(fishing.ITEM_LIST, [_hdr, _units], iout2)       # second pass: names remembered
    core.hud.grab_pts, core.hud.window_bounds = _old_grab, _old_bounds
    core.FishIO._read_tip, core.mouse_move, core.mouse_button = _old_tip, _old_mm, _old_mb
    print("keep one each (real picture):", iout, "tiles left", len(_left), "pointed", _tips1, "then", ist["tips"] - _tips1)
    checks += [("items: real inventory picture - 3 items found by their pictures (no names on the tiles)", len(_orig) == 3),
               ("items: the 2 extra Box of Batteries dropped, one of each kept",
                iout["items_dropped"] == ["Box of Batteries", "Box of Batteries"] and len(_left) == 3
                and iout["items"] == {"Box of Batteries": 1, "PVC Pipe": 1, "Fertilizer": 1}),
               ("items: names learned once from the pop-up, then remembered (no pointing next time)",
                _tips1 == 3 and ist["tips"] - _tips1 == 0 and iout2["items_dropped"] == [])]

if core is not None:                       # many items (real picture): keep the BEST copy, drop the worst first
    _mz = np.array(Image.open(os.path.join(FIX, "inventory_many.png")).convert("RGB"))
    _mbar = (17, 15, 337, 33)
    _mt = fishing.inventory_tiles(_mz, _mbar, bottom=290)
    _mnames = ["Gas Can", "Gas Can", "Gas Can", "PVC Pipe", "Box of Batteries", "Gas Can", "Sheet", "Sheet", "Sheet",
               "Sheet", "Strip", "Sheet"]
    _mlabels = ["3.5", "3.5", "3.5", None, None, "2.8", "20/20", "8/20", "20/20", "20/20", "2/30", "20/20"]
    _flat = _mz[300:300 + 72, 26:26 + 72].copy()
    _mc = np.full((518, 800, 3), 60, np.uint8)
    _mc[40:40 + _mz.shape[0], 300:300 + _mz.shape[1]] = _mz
    _gone = set()
    _reg = (150, 84, 800, 518)
    _sc = lambda b: (_reg[0] + 300 + b[0], _reg[1] + 40 + b[1], _reg[0] + 300 + b[2], _reg[1] + 40 + b[3])

    def _mlines():
        L = [("INVENTORY", _sc((26, 21, 76, 29))), ("80 units used", _sc((20, 300, 70, 308)))]
        for k, (b, _v) in enumerate(_mt):
            if k not in _gone and _mlabels[k]:
                L.append((_mlabels[k], _sc((b[0] + 40, b[1] + 4, b[2] - 4, b[1] + 16))))
        return L

    def _mtile(sx, sy):
        x, y = sx - _reg[0] - 300, sy - _reg[1] - 40
        return next((k for k, (b, _v) in enumerate(_mt) if b[0] <= x <= b[2] and b[1] <= y <= b[3] and k not in _gone), None)
    mst = {"sel": None}

    class MK:
        def set(self, code, down):
            if down and code == core.KEYCODES["E"] and mst["sel"]:
                k = _mtile(*mst["sel"])
                if k is not None:
                    _gone.add(k)
                    x0, y0 = int(round(_mt[k][0][0])) + 300, int(round(_mt[k][0][1])) + 40
                    _mc[y0:y0 + 72, x0:x0 + 72] = _flat
    mio = object.__new__(core.FishIO)
    mio.app, mio.keys = A(), MK()
    A.fish_mem = fm.FishMemory(os.path.join(tempfile.mkdtemp(), "fish_memory.json"))
    mio._sct = lambda: None
    mio._inv_scan = _mlines
    mio._inv_log = lambda *a: None
    _sv = (core.FishIO._read_tip, core.mouse_move, core.mouse_button, core.hud.grab_pts, core.hud.window_bounds)
    core.FishIO._read_tip = lambda self, hx, hy, static, mem, weight=None: (lambda k: _mnames[k] if k is not None else None)(_mtile(hx, hy))
    core.mouse_move = lambda x, y: None
    core.mouse_button = lambda down, x=None, y=None: mst.update(sel=(x, y)) if not down else None
    core.hud.grab_pts = lambda sct, region, px=1.0: _mc.copy()
    core.hud.window_bounds = lambda: (0, 0, 1000, 700)
    _order = []
    _orig_add = _gone.add
    mout = {"items": {}, "items_dropped": [], "items_note": None}
    mio._keep_one_each(["Gas Can", "Box of Batteries", "PVC Pipe"], _mlines(), mout)
    core.FishIO._read_tip, core.mouse_move, core.mouse_button, core.hud.grab_pts, core.hud.window_bounds = _sv
    print("many items:", mout, "dropped tiles", sorted(_gone))
    checks += [("items: 12 real tiles grouped (4 fuel cans, 5 grey sheets, pipe, box, strip) and only listed items touched",
                mout["items"].get("Gas Can") == 1 and mout["items"].get("PVC Pipe") == 1 and len(mout["items_dropped"]) == 3
                and not (_gone & {6, 7, 8, 9, 10, 11})),
               ("items: the worst copy goes first (the 2.8 can), the best are kept", 5 in _gone and len(_gone & {0, 1, 2}) == 2)]

if core is not None:                       # the boat storage trip with a scripted screen
    import boats as B  # noqa: E402
    B.time.sleep = lambda s: None
    bs = {"walked": 0, "open": False, "f_on_pickup": 0, "f_presses": 0, "nudges": 0,
          "mine": {"366.5lb": (330, 184), "0.7lb": (370, 184)}, "boat": {"140.8lb": (530, 184)}, "used": 85,
          "mouse": (0, 0), "down": None}
    NAMES = {"366.5lb": "Huge Rare White Shark", "0.7lb": "Medium Common Atlantic Menhaden"}

    def boat_ocr(self, frac, scale=2.0, fast=False):
        if frac == self.STORE_AREA:
            if not bs["open"]:
                return []
            L = [("YOUR INVENTORY", (210, 165, 270, 173)), ("MOTORBOAT INVENTORY", (461, 165, 546, 173)),
                 ("X", (688, 148, 694, 156)), ("9 units used", (206, 430, 248, 439)), ("/ 100 units", (206, 441, 240, 449)),
                 (f"{bs['used']} units used", (457, 430, 504, 439)), ("/ 250 units", (457, 441, 492, 449))]
            L += [(k, (x, y, x + 30, y + 9)) for k, (x, y) in bs["mine"].items()]
            L += [(k, (x, y, x + 30, y + 9)) for k, (x, y) in bs["boat"].items()]
            return L
        if frac == (0.1, 0.3, 0.9, 0.95):           # prompts on screen
            return [("Pick Up White Shark F", (190, 420, 260, 430))] if bs["nudges"] == 0 else \
                [("View Inventory F", (190, 196, 236, 204))]
        mx, my = bs["mouse"]                        # name pop-up
        for k, (x, y) in bs["mine"].items():
            if abs(mx - (x + 15 - 9 * 0.6)) < 3 and abs(my - (y + 9 + 9 * 1.2)) < 3:
                return [(NAMES[k], (215, 180, 300, 189))]
        return []

    class BK:
        def set(self, code, down):
            if not down:
                return
            if code == core.KEYCODES["F"]:
                bs["f_presses"] += 1
                if bs["nudges"] == 0:
                    bs["f_on_pickup"] += 1
                else:
                    bs["open"] = not bs["open"]
            elif bs["walked"] and code in (core.KEYCODES["W"], core.KEYCODES["S"], core.KEYCODES["A"],
                                           core.KEYCODES["D"]) and not bs["open"]:
                bs["nudges"] += 1

    def b_move(x, y):
        bs["mouse"] = (x, y)

    def b_drag(x0, y0, x1, y1, **k):                # only a drag into the boat's side moves the fish
        for kk, (x, y) in list(bs["mine"].items()):
            if abs(x0 - (x + 15 - 9 * 0.6)) < 3 and x1 > 461:
                del bs["mine"][kk]
                bs["boat"][kk] = (600, 184)
                bs["used"] += 10

    def b_click(x, y, double=False):
        if abs(x - 691) < 4 and abs(y - 152) < 4:
            bs["open"] = False                      # the X

    _walk = B.walk

    def counting_walk(path, keys, codes, still_ok=lambda: True):
        if path and len(path) > 1:
            bs["walked"] += 1
        return _walk(path, keys, codes, still_ok)
    B.walk = counting_walk
    core.FishIO._ocr_region = boat_ocr
    core.mouse_move, core.mouse_drag, core.mouse_click = b_move, b_drag, b_click
    core.focus_roblox = lambda: True
    tmpd2 = tempfile.mkdtemp()
    book = B.BoatBook(os.path.join(tmpd2, "boats.json"))
    bt = book.add("Motorboat 558")
    book.update(bt["id"], path_there=[[["W"], 1.0], [["A"], 0.3]])
    m3 = fm.FishMemory(os.path.join(tmpd2, "fish_memory.json"))

    class A2:
        cfg = {"keys": {}}
        fish_mem = m3
        boats = book
    bio = object.__new__(core.FishIO)
    bio.app, bio.keys = A2(), BK()
    bio.reel = lambda h: None
    br = bio.store_on_boat(lambda n: bool(n and m3.keep(n, ["shark"], record=False)))
    print("boat trip:", br, bs["f_presses"], bs["f_on_pickup"])
    checks += [("boat: never presses F on a 'Pick Up' prompt", bs["f_on_pickup"] == 0),
               ("boat: shark dragged into the boat, menhaden stays", br["moved"] == ["Huge Rare White Shark"]
                and "366.5lb" in bs["boat"] and "0.7lb" in bs["mine"]),
               ("boat: storage closed and walked back", not bs["open"] and bs["walked"] == 2),
               ("boat: remembers 'drag' and reads the boat space", book.get(bt["id"])["move"] == "drag"
                and book.get(bt["id"])["used"] == 95 and book.get(bt["id"])["kind"] == "Motorboat")]
    checks += [("boat: 'Pick Up' prompt recognised as in the way", B.other_prompt([("Pick Up White Shark F", (0, 0, 1, 1))])
                and not B.other_prompt([("View Inventory F", (0, 0, 1, 1))])),
               ("boat: turns back to face the sea after the walk back",
                B.face_tap(B.reverse_path([[["W"], 1.0], [["A"], 0.3]])) == [[["W"], 0.06]])]

    # in reach (ferry, 2026-11-27 clip): no walking; click the kept fish, press T; close with the X by the Search bar
    fs = {"open": False, "sel": set(), "mine": {"366.5lb": (262, 205), "0.7lb": (330, 205)}, "boat": {}, "used": 72,
          "moves": 0, "keys": [], "mouse": (0, 0)}

    def ferry_ocr(self, frac, scale=2.0, fast=False):
        if frac == self.STORE_AREA:
            if not fs["open"]:
                return []
            L = [("Search", (521, 165, 552, 173)), ("YOUR INVENTORY", (232, 184, 300, 192)),
                 ("ROLL-ON FERRY INVENTORY", (512, 184, 618, 192)), ("4 units used", (229, 479, 275, 487)),
                 ("/ 100 units", (229, 491, 268, 499)), (f"{len(fs['sel'])} selected", (451, 487, 490, 495)),
                 (f"{fs['used']} units used", (508, 479, 560, 487)), ("/ 1500 units", (508, 491, 550, 499)),
                 ("0 selected", (730, 487, 769, 495))]                                 # the X is too small to read
            L += [(k, (x, y, x + 38, y + 9)) for k, (x, y) in fs["mine"].items()]
            L += [(k, (x, y, x + 38, y + 9)) for k, (x, y) in fs["boat"].items()]
            return L
        if frac == (0.1, 0.3, 0.9, 0.95):
            fs["polls"] = fs.get("polls", 0) + 1         # the prompt comes back a moment after the inventory closed
            return [("View Inventory F", (450, 380, 530, 392))] if fs["polls"] > fs.get("delay", 0) else []
        mx, my = fs["mouse"]
        for k, (x, y) in fs["mine"].items():
            if abs(mx - (x + 19 - 9 * 0.6)) < 3 and abs(my - (y + 9 + 9 * 1.2)) < 3:
                return [(NAMES[k], (240, 200, 330, 209))]
        return []

    class FK:
        def set(self, code, down):
            if not down:
                return
            fs["keys"].append(code)
            if code == core.KEYCODES["F"]:
                if fs.get("polls", 0) <= fs.get("delay", 0):
                    fs["early_f"] = fs.get("early_f", 0) + 1      # pressed before the prompt showed: ignored
                    return
                fs["open"] = True
            elif code == core.KEYCODES["T"] and fs["open"]:
                for k in list(fs["sel"]):
                    fs["boat"][k] = (540, 205)
                    del fs["mine"][k]
                    fs["used"] += 10
                fs["sel"] = set()

    def f_click(x, y, double=False):
        if abs(x - 767) < 6 and abs(y - 169) < 4:
            fs["open"] = False                      # the X at the right end of the Search bar
            return
        for k, (tx, ty) in fs["mine"].items():
            if abs(x - (tx + 19 - 9 * 0.6)) < 3:
                fs["sel"] ^= {k}

    def f_move(x, y):
        fs["mouse"] = (x, y)

    def f_drag(*a, **k):
        fs["moves"] += 1                            # drag does nothing in this game
    core.FishIO._ocr_region = ferry_ocr
    core.mouse_move, core.mouse_drag, core.mouse_click = f_move, f_drag, f_click
    fb = book.add("Roll-On Ferry")
    book.update(fb["id"], reach=True)
    book.choose(fb["id"]) if hasattr(book, "choose") else book.update(fb["id"])
    bio2 = object.__new__(core.FishIO)
    bio2.app, bio2.keys = A2(), FK()
    bio2.reel = lambda h: None
    _cur = book.current
    book.current = lambda: book.get(fb["id"])
    _wk = bs["walked"]
    fr = bio2.store_on_boat(lambda n: bool(n and m3.keep(n, ["shark"], record=False)))
    book.current = _cur
    print("ferry trip:", fr, fs)
    _moves = [c for c in fs["keys"] if c in (core.KEYCODES["W"], core.KEYCODES["A"], core.KEYCODES["S"], core.KEYCODES["D"])]
    checks += [("in reach: no walking or stepping at all", not _moves and bs["walked"] == _wk),
               ("in reach: shark clicked + T into the ferry, menhaden stays", fr["moved"] == ["Huge Rare White Shark"]
                and "366.5lb" in fs["boat"] and "0.7lb" in fs["mine"] and fs["moves"] == 0),
               ("in reach: storage closed with its X, 'click + T' remembered", not fs["open"] and fr["ok"]
                and book.get(fb["id"])["move"] == "click_t" and fr["boat"] == (82, 1500) and fr["kind"] == "Roll-On Ferry")]

    # two keepers + one to keep with you: both keepers go with ONE press of T
    NAMES.update({"212.4lb": "Huge Rare Great White Shark", "1.1lb": "Small Common Atlantic Menhaden"})
    fs.update(open=False, sel=set(), mine={"366.5lb": (262, 205), "1.1lb": (330, 205), "212.4lb": (398, 205)},
              boat={}, used=72, moves=0, keys=[])
    fr2 = bio2.store_on_boat(lambda n: bool(n and m3.keep(n, ["shark"], record=False))) if (
        setattr(book, "current", lambda: book.get(fb["id"])) or True) else None
    book.current = _cur
    print("ferry trip 2:", fr2, fs["keys"])
    checks += [("in reach: two keepers moved with ONE press of T, the menhaden stays and is never clicked",
                sorted(fr2["moved"]) == ["Huge Rare Great White Shark", "Huge Rare White Shark"]
                and fs["keys"].count(core.KEYCODES["T"]) == 1 and set(fs["mine"]) == {"1.1lb"} and not fs["open"])]

    # the prompt only shows ~1 s after the inventory closed: wait for it, press F once, never step
    fs.update(open=False, sel=set(), mine={"366.5lb": (262, 205)}, boat={}, used=72, keys=[], polls=0, delay=8, early_f=0)
    book.current = lambda: book.get(fb["id"])
    fr3 = bio2.store_on_boat(lambda n: bool(n and m3.keep(n, ["shark"], record=False)))
    book.current = _cur
    checks += [("in reach: waits for 'View Inventory' after the inventory closes - F pressed once, only when it shows, "
                "no stepping", fr3["moved"] == ["Huge Rare White Shark"] and fs["early_f"] == 0
                and fs["keys"].count(core.KEYCODES["F"]) == 1
                and not [c for c in fs["keys"] if c in (core.KEYCODES["W"], core.KEYCODES["A"], core.KEYCODES["S"],
                                                        core.KEYCODES["D"])])]
    fs.update(polls=0, delay=5)
    book.current = lambda: book.get(fb["id"])
    bio2._ui_closed_t = 0
    bio2._ui_cooldown()
    book.current = _cur
    checks.append(("storage in reach: the inventory key waits until 'View Inventory' shows (game ready)",
                   fs["polls"] > 5))

# ---- 'Moderation!' notification cards (2026-11-27 screenshots)
import modcards as MC  # noqa: E402
_ML = [("Player Left - X", (16, 734, 240, 754)), ("iiGalaxy19 has left the", (26, 768, 200, 788)), ("game!", (26, 792, 75, 810)),
       ("Player Joined", (26, 935, 140, 955)), ("X", (225, 935, 238, 955)), ("iiGalaxy19 has joined the", (26, 969, 222, 989)),
       ("game!", (26, 993, 75, 1010)), ("Moderation!", (26, 1035, 128, 1055)), ("-", (205, 1035, 212, 1055)),
       ("X", (225, 1035, 238, 1055)), ("ReversedDuk has been", (26, 1069, 204, 1089)),
       ("banned indefinitely for", (26, 1092, 200, 1112)), ('"Rule 4 (Exploitative Game', (26, 1115, 233, 1135)),
       ('Actions)".', (26, 1138, 105, 1158)), ("Caught Fish", (26, 1181, 121, 1201)),
       ("You landed a Large", (26, 1215, 175, 1235)), ("Uncommon Weakfish", (26, 1238, 180, 1258)), ("(4lb)!", (26, 1261, 68, 1281)),
       ("Nov 27, 2026 10:49 PM UTC - real_Saqua23 (148908527)", (499, 110, 948, 130))]
_ML2 = [("Player Left", (32, 676, 143, 698)), ("AlexRokossovsky has left", (32, 718, 236, 740)), ("the game!", (32, 746, 128, 768)),
        ("Moderation!", (32, 800, 157, 822)), ("racksgdp has been banned", (32, 843, 291, 865)),
        ("indefinitely for", (37, 871, 180, 893)), ('"Exploiting".', (32, 899, 152, 921)),
        ("Player Died", (32, 953, 149, 975)), ("racksgdp has died!", (32, 995, 214, 1017))]
_mc1, _mc2 = MC.moderation(_ML), MC.moderation(_ML2)
checks += [("moderation card: who, banned, how long, why", len(_mc1) == 1 and _mc1[0]["who"] == "ReversedDuk"
            and _mc1[0]["action"] == "banned" and _mc1[0]["length"] == "indefinitely"
            and _mc1[0]["reason"] == "Rule 4 (Exploitative Game Actions)"),
           ("moderation card: second layout ('Exploiting')", len(_mc2) == 1 and _mc2[0]["who"] == "racksgdp"
            and _mc2[0]["reason"] == "Exploiting" and MC.describe(_mc2[0]) == 'racksgdp was banned indefinitely for "Exploiting"'),
           ("other cards (joined / left / died / caught fish) are not moderation",
            [c["title"] for c in MC.cards(_ML)] == ["Player Left", "Player Joined", "Moderation", "Caught Fish"]
            and not MC.moderation([q for q in _ML if "Moderation" not in q[0]])),
           ("your Roblox name read from the top bar", MC.own_name(_ML) == "real_Saqua23")]
if core is not None:
    class _MF:
        running, why = True, None

        def stop_fishing(self, why):
            self.running, self.why = False, why

    class _MS:
        active, ev = True, []

        def event(self, title, msg, **k):
            self.ev.append((title, msg))

    class _MA:
        cfg = {"mod_pause": True}
        fisher, driver, session = _MF(), None, _MS()
    _sv_n, _sv_b = core.notify, core.beep
    core.notify, core.beep = (lambda *a, **k: None), (lambda *a, **k: None)
    _mw = core.ModWatch(_MA())
    _mw.own = "real_Saqua23"
    _mw.raise_card(_mc1[0])
    core.notify, core.beep = _sv_n, _sv_b
    checks.append(("moderation card: alerts (who/why) and pauses fishing", not _MA.fisher.running
                   and _MA.session.ev and _MA.session.ev[0][0] == "Moderation!" and "ReversedDuk was banned" in _MA.session.ev[0][1]
                   and "Rule 4" in _MA.session.ev[0][1]))

# ---- real fish names only (2026-11-27 inventory.log: 'Search', 'Stop ()', 'Session code' were read as names)
_fmv = fish_memory.FishMemory(os.path.join(tempfile.mkdtemp(), "fish_memory.json"))
_good = ["Medium Rare Jellyfish (3.6lb)", "Jellyfish", "Atlantic Wolffish", "Huge Rare Hammerhead Shark (417.4lb)",
         "Small Rare Hammerbead Sharki (226.5lb)", "Medium ncommon Weakfish (3.1lb)", "Medium Common Atiantici Menhaden (0.6lb)",
         "Large Rare Anglerfish (25", "Little Tunny", "Sawfish", "White Shark", "Bullshark"]
_bad = ["Search", "• Search", "Stop ()", "Start ()", "Session code P7PXE-WN97J", "Sessior", "Fish caught!", "caught!",
        "CH Fishing: player nearby", "real Saqua23", "Hide", "Wearing", "Gear", "the hook", "Sorting the invel", "> FulI",
        "otopty", "9 caught", "arch", "Q Search", "≥ Full|", "vaugnt"]
checks += [("fish names: real ones accepted (also misread a little)", all(_fmv.is_fish_name(n) for n in _good)),
           ("fish names: other text is never taken as a fish name (so never dropped)",
            not any(_fmv.is_fish_name(n) for n in _bad)),
           ("storage: the 'View Inventory' prompt alone is NOT the storage window",
            not boats.parse_storage([("View Inventory", (450, 380, 530, 392)), ("F", (535, 380, 545, 392))],
                                    fishing.find_fish_items)["open"]
            and not boats.parse_storage([("View Inventory", (450, 380, 530, 392)), ("3.6lb", (300, 600, 330, 609))],
                                        fishing.find_fish_items)["open"])]

# ---- statistics per catch: rarity first, then the fish within it (2026-11-27)
import random as _rnd  # noqa: E402
_rnd.seed(7)
_sm = fish_memory.FishMemory(os.path.join(tempfile.mkdtemp(), "s.json"))
_TRUE = [("Common", 0.70, ["Atlantic Menhaden", "Scup", "Atlantic Herring"]), ("Uncommon", 0.22, ["Weakfish", "Cunner"]),
         ("Rare", 0.07, ["White Shark", "Bullshark", "Anglerfish", "Hammerhead Shark"]), ("Epic", 0.01, ["Sawfish"])]
for _i in range(600):
    _x, _acc = _rnd.random(), 0.0
    for _r, _pr, _sps in _TRUE:
        _acc += _pr
        if _x <= _acc:
            _sm.caught(f"Medium {_r} {_rnd.choice(_sps)} ({_rnd.uniform(1, 300):.1f}lb)")
            break
_ro = {t["rarity"]: t for t in _sm.rarity_odds()["tiers"]}
_fc = {f["species"]: f for f in _sm.fish_chances()["fish"]}
_sm.caught("Large Rare White Shark (999.0lb)")
_ins = _sm.catch_insight()
print("rarity odds:", {k: (v["p"], v["lo"], v["hi"]) for k, v in _ro.items()}, "insight:", _ins)
checks += [("stats: rarity chances close to the true odds, true odds inside the 95% range",
            all(_ro[r]["lo"] <= pr <= _ro[r]["hi"] for r, pr, _ in _TRUE if r in _ro)
            and abs(_ro["Common"]["p"] - 0.70) < 0.06),
           ("stats: chances of all fish add up to 100%, a rare fish ~ its tier share (7% / 4 sharks ~ 1.75%)",
            abs(sum(f["now"] for f in _fc.values()) - 1) < 0.01 and 0.005 < _fc["White Shark"]["now"] < 0.035),
           ("stats: the catch just made - its chance before, 1 in N, record weight",
            _ins and _ins["species"] == "White Shark" and _ins["one_in"] and 20 < _ins["one_in"] < 200
            and _ins["record"] is True),
           ("stats: per-catch line reads well", "1-in-" in fishing.catch_note(_ins) and "heaviest" in fishing.catch_note(_ins))]

# ---- fights: the bar dropping to 0 when the fish is landed is not 'slack line' (fights.log 2026-11-27)
_rf2 = fishing.Reeler()
_rf2.reset()
_t0 = 1000.0
for _k in range(60):                      # a fight holding 30-60%
    _rf2.step({"tension": 0.3 + 0.3 * ((_k % 10) / 10), "mood": "reel", "hue": None}, now=_t0 + _k * 0.05)
for _k in range(10):                      # landed: bar drops to 0 for the last half second
    _rf2.step({"tension": 0.0, "mood": "reel", "hue": None}, now=_t0 + 3.0 + _k * 0.05)
_st2 = _rf2.stats()
checks.append(("fights: zeros at the very end of a fight don't count as slack", _st2["slack"] == 0
               and (_st2["low"] or 0) >= 0.25))

# ---- chance of each fish
import tempfile as _tf  # noqa: E402
_cm = fish_memory.FishMemory(os.path.join(_tf.mkdtemp(), "m.json")) if hasattr(fish_memory, "FishMemory") else None
if _cm:
    for _n in ["Medium Common Atlantic Menhaden (0.7lb)"] * 70 + ["Small Common Red Snapper (2.1lb)"] * 25 \
              + ["Huge Rare White Shark (366.5lb)"] * 5:
        _cm.caught(_n)
    _ch = _cm.fish_chances()
    _by = {f["species"]: f for f in _ch["fish"]}
    print("chances:", [(f["species"], f["now"], f["all_time"], f["one_in"]) for f in _ch["fish"]])
    checks += [("chances: one row per fish, most likely first", [f["species"] for f in _ch["fish"]][:1] == ["Atlantic Menhaden"]
                and len(_ch["fish"]) == 3),
               ("chances: all-time share is exact (shark 5%)", abs(_by["White Shark"]["all_time"] - 0.05) < 1e-9),
               ("chances: next-catch chances add up to 100%", abs(sum(f["now"] for f in _ch["fish"]) - 1) < 0.01),
               ("chances: sent to the website", len(_cm.export(["shark"])["chances"]) == 3)]

# ---- ntfy: phone alerts must not be crowded out by background data, and 429 is respected
import session as SS  # noqa: E402
import time  # noqa: E402
import urllib.error as _ue  # noqa: E402
import email.message as _em  # noqa: E402
_sent, _mode = [], {"limit": False}
class _Resp:
    def read(self, n=-1):
        return b"{}"
def _fake_open(req, timeout=8):
    if _mode["limit"]:
        h = _em.Message(); h["Retry-After"] = "1800"
        raise _ue.HTTPError(req.full_url, 429, "Too Many Requests", h, None)
    _sent.append((req.full_url.rsplit("/", 1)[1][:4], dict(req.header_items())))
    return _Resp()
SS.net.urlopen = _fake_open
_pub = SS.Publisher("https://ntfy.sh")
_pub.start()
def _wait(cond, secs=5.0):
    end = time.time() + secs
    while time.time() < end and not cond():
        time.sleep(0.02)
    time.sleep(0.05)
_pub.send("hcp-x", "Fish caught", {"Title": "CH Fishing: Keeper caught \u00b7 shark"})
_wait(lambda: _sent and _pub.q.empty())
_title_ok = bool(_sent) and all(ord(c) < 128 for c in _sent[0][1].get("Title", ""))
_mode["limit"] = True
_pub.send("hcp-x", "alert during limit")
_wait(lambda: _pub.blocked_until > 0)
_lim = _pub.status()
_before = len(_sent)
_mode["limit"] = False
_pub.send("hcd-x", "blob", kind=SS.Publisher.DATA)
_wait(lambda: _pub.q.empty(), 1.0)
print("ntfy:", _lim, "| sent", len(_sent))
checks += [("ntfy: alert titles with symbols are made safe (not silently dropped)", _title_ok),
           ("ntfy: 'too many messages' (429) pauses and is shown to you", _lim[0] == "limited" and "resume in about 30 min" in _lim[1]),
           ("ntfy: no background data is sent while limited", len(_sent) == _before)]
_s = SS.Session.__new__(SS.Session)
_s._last_snapshot = 0
_s.live_put = lambda *a: (True, None)
_s.live_status = {"ok": True}
_web_ok = _s.relay_due(10_000)
_s.live_status = {"ok": False}
_web_bad = _s.relay_due(10_000)
_s._last_snapshot = 10_000 - 60
_web_bad_recent = _s.relay_due(10_000)
checks += [("ntfy: no backup copies while your website gets the session", _web_ok is False),
           ("ntfy: backup only when the website fails, at most every 5 min", _web_bad is True and _web_bad_recent is False)]

# ---- Telegram phone alerts (simulated Telegram)
import json as _json  # noqa: E402
import io as _io  # noqa: E402
_tgs = {"calls": [], "limit_once": True, "blocked": False}
def _tg_open(req, timeout=10):
    method = req.full_url.rsplit("/", 1)[1]
    body = _json.loads(req.data or b"{}")
    _tgs["calls"].append((method, body))
    def err(code, j, hdr=None):
        raise _ue.HTTPError(req.full_url, code, "x", _em.Message(), _io.BytesIO(_json.dumps(j).encode()))
    if method == "getMe":
        r = {"ok": True, "result": {"username": "ch_fish_bot"}}
    elif method == "getUpdates":
        r = {"ok": True, "result": [{"update_id": 1, "message": {"chat": {"id": 55501, "type": "private",
                                                                          "first_name": "Saqua"}}}]}
    elif method == "sendMessage":
        if _tgs["blocked"]:
            err(403, {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked by the user"})
        if _tgs["limit_once"]:
            _tgs["limit_once"] = False
            err(429, {"ok": False, "error_code": 429, "parameters": {"retry_after": 1}})
        r = {"ok": True, "result": {}}
    class R:
        def read(self, n=-1):
            return _json.dumps(r).encode()
    return R()
SS.net.urlopen = _tg_open
_tg = SS.Telegram()
_tg.start()
_tg.configure("123456789:AAFabcdefghijklmnopqrstuvwxyz012345", "")
_tok_ok = _tg.check_token()
_chat = _tg.find_chat()
_tg.configure("123456789:AAFabcdefghijklmnopqrstuvwxyz012345", _chat[0])
_tg.send("Keeper caught!", "Huge Rare White Shark (366.5lb)", 4)
_wait(lambda: _tg.last_ok is not None and _tg.q.empty(), 15.0)
_sends = [b for m, b in _tgs["calls"] if m == "sendMessage"]
_tgs["blocked"] = True
_tg.send("Fish caught", "x", 3)
_wait(lambda: _tg.status()[0] == "error", 15.0)
_bad = SS.Telegram(); _bad.configure("not-a-token", "1")
print("telegram:", _tok_ok, _chat, len(_sends), _tg.status())
checks += [("telegram: checks the bot token and finds your chat after you press Start",
            _tok_ok == (True, "ch_fish_bot") and _chat == ("55501", "Saqua")),
           ("telegram: alert delivered (after waiting out 'slow down')", len(_sends) == 2 and _tg.sent == 1
            and _sends[-1]["chat_id"] == "55501" and "White Shark" in _sends[-1]["text"]),
           ("telegram: a blocked bot is explained, not silently ignored", "blocked the bot" in _tg.status()[1]),
           ("telegram: a malformed token is never used", not _bad.ready())]
_ss = SS.Session.__new__(SS.Session)
_ss.push_service, _ss.tg, _ss.pub = "Telegram", _tg, _pub
checks.append(("telegram: status shows the service you picked", "blocked" in _ss.push_status()[1]))

# ---- test alert reports the real result of THIS message, per service
_tgs["blocked"] = False
_tr = {}
_ss2 = SS.Session.__new__(SS.Session)
_ss2.tg, _ss2.pub, _ss2.code = _tg, SS.Publisher("https://ntfy.sh"), None
_ss2.saved_code = lambda: "ABCD-EFGH"
_ss2.pub.start()
_ss2.push_service = "Both"
def _both_open(req, timeout=10):
    if "api.telegram.org" in req.full_url:
        return _tg_open(req, timeout)
    class R:
        def read(self, n=-1):
            return b"{}"
    return R()
SS.net.urlopen = _both_open
_tg.last_error = None
_want = _ss2.test_push(lambda r: _tr.update(r))
_wait(lambda: len(_tr) == 2, 15.0)
_tr_fail = {}
_tgs["blocked"] = True
_ss2.push_service = "Telegram"
_ss2.test_push(lambda r: _tr_fail.update(r))
_wait(lambda: len(_tr_fail) == 1, 15.0)
_tr_nocode = {}
_ss2.saved_code = lambda: None
_ss2.push_service = "ntfy"
_ss2.test_push(lambda r: _tr_nocode.update(r))
print("test alert:", _want, _tr, _tr_fail, _tr_nocode)
checks += [("test alert: both services report delivered (ntfy works without starting fishing)",
            _tr.get("ntfy", (0,))[0] is True and _tr.get("Telegram", (0,))[0] is True),
           ("test alert: a failed Telegram send says why (not 'Sent' from an older alert)",
            _tr_fail.get("Telegram", (1,))[0] is False and "blocked" in str(_tr_fail["Telegram"][1])),
           ("test alert: no session code explained", _tr_nocode.get("ntfy", (1,))[0] is False)]

# ---- Telegram: finding your chat after Start
_upd = {"list": [], "webhook": "https://old.example/hook", "deleted": 0}
def _find_open(req, timeout=10):
    method = req.full_url.rsplit("/", 1)[1]
    if method == "getWebhookInfo":
        r = {"ok": True, "result": {"url": _upd["webhook"]}}
    elif method == "deleteWebhook":
        _upd["webhook"] = ""; _upd["deleted"] += 1
        r = {"ok": True, "result": True}
    elif method == "getUpdates":
        if _upd["webhook"]:
            raise _ue.HTTPError(req.full_url, 409, "x", _em.Message(), _io.BytesIO(b'{"ok":false,"error_code":409,"description":"Conflict: can\'t use getUpdates method while webhook is active"}'))
        r = {"ok": True, "result": list(_upd["list"])}
    else:
        r = {"ok": True, "result": {"username": "ch_fish_bot"}}
    class R:
        def read(self, n=-1):
            return _json.dumps(r).encode()
    return R()
SS.net.urlopen = _find_open
_ft = SS.Telegram(); _ft.configure("123456789:AAFabcdefghijklmnopqrstuvwxyz012345", "")
_fixed = _ft.prepare()
_none = _ft.find_chat("n0nce", wait=0)
_note = _ft.find_note
_upd["list"] = [{"update_id": 5, "my_chat_member": {"chat": {"id": 777, "type": "private", "first_name": "Saqua"}}}]
_mcm = _ft.find_chat("n0nce")
_upd["list"] = [{"update_id": 6, "message": {"chat": {"id": -100123, "type": "group"}, "text": "hi"}},
                {"update_id": 7, "message": {"chat": {"id": 888, "type": "private", "first_name": "Saqua"},
                                             "text": "/start n0nce"}}]
_nonce_hit = _ft.find_chat("n0nce")
_upd["list"] = [{"update_id": 8, "message": {"chat": {"id": -100123, "type": "group"}, "text": "hi"}}]
_grp = _ft.find_chat(None)
print("find chat:", _fixed, _none, repr(_note), _mcm, _nonce_hit, _grp, repr(_ft.find_note))
checks += [("telegram: a webhook that blocks reading messages is removed", _fixed and _upd["deleted"] >= 1),
           ("telegram: nothing yet -> says Telegram has no messages", _none == (None, None) and "no messages" in _note),
           ("telegram: picks you up from pressing Start (any update kind)", _mcm == ("777", "Saqua")
            and _nonce_hit == ("888", "Saqua")),
           ("telegram: group messages are not mistaken for you", _grp == (None, None) and "none from a private chat" in _ft.find_note)]

# ---- keep-list words that repeat a built-in group don't make duplicate rare-fish cards
_grp_names = [g for g, _ in fish_memory.FishMemory.stat_groups(_cm, ["jelly", "angler", "Barracuda", "shark"])] if _cm else []
checks.append(("stats: no duplicate groups for keep words like 'jelly' / 'angler'",
               _grp_names == ["Rare or better", "Shark", "Orca", "Anglerfish", "Jellyfish", "Barracuda"]))

# ---- live statistics: analytics, session totals, stats sent on each catch
if _cm:
    _an = _cm.analytics()
    print("analytics:", _an["land"], _an["rarity"], _an["per_hour"], sum(h[0] for h in _an["hours"]), len(_an["days"]),
          list(_an["weights"].items())[:1])
    _ch2 = {f["species"]: f for f in _cm.fish_chances()["fish"]}
    checks += [("stats: 95% range around each fish's share (shark 5 of 100 -> about 2-11%)",
                0.015 < _ch2["White Shark"]["lo"] < 0.03 and 0.10 < _ch2["White Shark"]["hi"] < 0.12),
               ("stats: catches by rarity and per species weights", _an["rarity"].get("Rare") == 5
                and _an["weights"]["White Shark"]["max"] == 366.5),
               ("stats: hour-of-day counts cover every logged catch", sum(h[0] for h in _an["hours"]) == 100
                and len(_an["days"]) == 14)]
_r, _lb, _sp = SS.parse_fish("Medium Common Atlantic Menhaden (0.7lb)")
_puts = []
_ls = SS.Session.__new__(SS.Session)
_ls.lock = __import__("threading").Lock()
_ls.code, _ls.key, _ls.started = None, None, time.time() - 700
_ls.catches, _ls.agg = [], SS.new_agg()
_ls.snapshot = lambda *a, **k: None
_ls.add_catch("Huge Rare White Shark (366.5lb)", True)
_ls.add_catch("Medium Common Atlantic Menhaden (0.7lb)", False)
_ag = _ls.agg
print("session agg:", _ag)
checks += [("session stats: reads rarity, weight and species from the catch name", (_r, _lb, _sp) == ("Common", 0.7, "Atlantic Menhaden")),
           ("session stats: rarity / species / kept / best fish / 5-minute timeline", _ag["n"] == 2 and _ag["rar"] == {"Rare": 1, "Common": 1}
            and _ag["kept"] == 1 and _ag["dropped"] == 1 and _ag["best"]["lb"] == 366.5 and _ag["tl"][2] == 2)]

# ---- statistics only go to a website that supports them (old site: no garbage on the dashboard)
import updater as UPD  # noqa: E402
_sl = UPD.SiteLink.__new__(UPD.SiteLink); _sl.base = "https://example.invalid/"
_old_ok = _sl.live_put("a" * 64, "b" * 64, "hc1.x", slot="stats")
checks.append(("live stats: not sent to a website that hasn't been updated", _old_ok[0] is False and "support" in _old_ok[1]))
if core is not None:
    checks.append(("versions: patch notes show as 'Patch Note #N'", core.version_label("vA1.6.18.2") == "vA1.6.18.2 (Patch Note #2)"
                   and core.version_label("vA1.6.19") == "vA1.6.19"))
checks.append(("versions: a patch note (vA1.6.18.1) is newer than vA1.6.18 and older than vA1.6.19",
               UPD.is_newer("vA1.6.18.1", "vA1.6.18") and UPD.is_newer("vA1.6.19", "vA1.6.18.1")
               and UPD.is_newer("vA1.6.18.2", "vA1.6.18.1") and not UPD.is_newer("vA1.6.18", "vA1.6.18.1")
               and UPD.parse("vA1.6.18 Patch Note 1") is None and UPD.parse("vA1.6.18.") is None))

# ---- memory health: damaged record, damaged database file, impossible values
import sqlite3 as _sq  # noqa: E402
_hd = _tf.mkdtemp()
_m1 = fish_memory.FishMemory(os.path.join(_hd, "m.json"))
_m1.caught("Medium Common Atlantic Menhaden (0.7lb)")
_m1._last_backup = 0
_m1.save(); _m1.flush()                                   # writes memory + backup
_db = _sq.connect(os.path.join(_hd, "memory.db"))
_db.execute("UPDATE memory SET data='{broken json' WHERE name='fishing'"); _db.commit(); _db.close()
_m2 = fish_memory.FishMemory(os.path.join(_hd, "m.json"))
_restored = _m2.data["fish"].get("Atlantic Menhaden", {}).get("n") == 1 and any("backup" in h for h in _m2.health)
_kept_aside = any(r[0].startswith("fishing.damaged") for r in _sq.connect(os.path.join(_hd, "memory.db")).execute("SELECT name FROM memory"))
_hd2 = _tf.mkdtemp()
with open(os.path.join(_hd2, "memory.db"), "wb") as _fh:
    _fh.write(b"this is not a database" * 100)
_m3 = fish_memory.FishMemory(os.path.join(_hd2, "m.json"))
_moved = any(n.startswith("memory.db.damaged") for n in os.listdir(_hd2)) and isinstance(_m3.data.get("fish"), dict)
_bad = {"rods": {"Old Rod": {"ease": 9, "release": "x", "resume": -4, "floor": 0.2, "catches": -3}, "junk": 5},
        "fish": {"Bluefish": {"n": "7", "best": -2}, "": {"n": 1}}, "catch_log": [{"t": 5, "sp": "A"}, "junk", {"t": 1, "sp": "B"}],
        "life": {"seconds": -10, "caught": "abc"}, "timing": {"tip": 99}, "cast": [], "manual": None}
_fx = _m3.repair(_bad)
_r = _bad["rods"]["Old Rod"]
print("memory health:", _restored, _kept_aside, _moved, _fx, _r, _bad["fish"], _bad["catch_log"], _bad["life"])
checks += [("memory: damaged record -> kept aside and the backup restored", _restored and _kept_aside),
           ("memory: damaged database file -> moved aside, app starts (no crash)", _moved),
           ("memory: impossible values are fixed (zones in range and in order, counts, log, life)",
            _fx >= 10 and 0.50 <= _r["release"] <= 0.74 and _r["floor"] < _r["resume"] < _r["ease"] < _r["release"]
            and _bad["fish"] == {"Bluefish": {"n": 7, "best": None}} and [e["sp"] for e in _bad["catch_log"]] == ["B", "A"]
            and _bad["life"]["seconds"] == 0 and isinstance(_bad["cast"], dict))]

# ---- tension colour by the left end of the bar (works in dim light), fast window after the first reading
def _dim(name, k):
    return (np.array(Image.open(os.path.join(FIX, name)).convert("RGB")).astype(np.float32) * k).astype(np.uint8)
_cases = [("panel_clip_calm_57.png", "reel"), ("panel_orange_warn_43.png", "warn"), ("panel_clip_warn_82.png", "warn"),
          ("panel_red_running_26.png", "run"), ("panel_day_running.png", "run"), ("panel_normal_day_73.png", "reel")]
_dim_ok = all(real_read(_dim(n, k), {})["mood"] == m for n, m in _cases for k in (1.0, 0.65, 0.5))
_c = {}
_full = real_read(_dim("panel_normal_day_73.png", 1.0), _c)
_fast = real_read(_dim("panel_normal_day_73.png", 1.0), _c)
_heats = {n: real_read(_dim(n, 1.0), {}).get("heat") for n, _m in _cases}
print("tension colour:", {k[:22]: round(v, 2) for k, v in _heats.items()}, "fast window", "roi" in _c, round(float(_fast["tension"]), 3))
checks += [("tension colour: calm / orange / red right in normal AND dim light (65%, 50%)", _dim_ok),
           ("tension colour: clear gap between calm (<0.1), orange (0.4-0.6) and red (>0.9)",
            _heats["panel_clip_calm_57.png"] < 0.1 and 0.4 < _heats["panel_orange_warn_43.png"] < 0.6 and _heats["panel_red_running_26.png"] > 0.9),
           ("tension: fast window reads the same as the full picture", "roi" in _c and abs(float(_fast["tension"]) - float(_full["tension"])) < 0.01
            and _fast["mood"] == _full["mood"])]

# ---- item reader: keep one of each item
_il = [("Box of Batteries", (10, 10, 60, 20)), ("B0x of Batterles", (110, 10, 160, 20)), ("Tape x3", (310, 10, 350, 20)),
       ("Duct Tape Roll", (410, 10, 470, 20)), ("Fertilizer", (510, 10, 560, 20)), ("Master Fishing Rod", (10, 600, 90, 610)), ("3.3lb", (810, 10, 830, 20))]
_fi = fishing.find_named_items(_il, fishing.ITEM_LIST)
checks += [("items: labels read (misread letters ok, stack 'x3', 'Duct Tape Roll' isn't 'Tape')",
            len(_fi.get("Box of Batteries", [])) == 2 and _fi["Tape"][0][1] == 3 and len(_fi["Tape"]) == 1
            and len(_fi.get("Fertilizer", [])) == 1 and "PVC Pipe" not in _fi)]

# ---- rod durability: the rod's own number, misread digits fixed, nonsense readings ignored
_pu = fishing.parse_uses([("41/100 units", (100, 10, 160, 20)), ("Master Fishing Rod", (300, 40, 380, 50)),
                          ("8O/1OO", (310, 60, 340, 70)), ("12/20", (100, 60, 130, 70))])
_rm = fish_memory.FishMemory(os.path.join(_tf.mkdtemp(), "m.json"))
_rd = "Master Fishing Rod"
_seq = []
def _uses(c, n_catches, **k):
    _rm.rod(_rd)["catches"] = n_catches
    _seq.append(_rm.rod_uses(_rd, c, 100, **k))
    return _seq[-1]
_uses(80, 0); _uses(79, 2); _uses(78, 4)
_mis0 = _uses(0, 5)                                   # misread '0/100': not believed
_mis8 = _uses(18, 5)                                  # misread '18' for '78': not believed
_ok77 = _uses(77, 6)
_rep1 = _uses(100, 7); _rep2 = _uses(100, 7)          # repaired: believed on the 2nd reading
print("rod durability:", _pu, [(x[0], x[2], x[4]) for x in _seq])
checks += [("rod: reads its own slot's number, letters fixed ('8O/1OO' = 80/100), not inventory space", _pu[1:3] == (80, 100)),
           ("rod: a misread 0 or a big unexplained drop is ignored (no false 'Rod broken')",
            not _mis0[4] and _mis0[0] == 78 and not _mis8[4] and _ok77[4] and _ok77[0] == 77),
           ("rod: uses per catch from the whole stretch (3 uses over 6 catches = 0.5)", abs(_ok77[2] - 0.5) < 0.01),
           ("rod: a repair (jump up) is believed once it's seen twice", not _rep1[4] and _rep2[4] and _rep2[0] == 100)]

# ---- rod in hand: learned looks, never blocks before it has learned enough
_rng = np.random.default_rng(3)
_eqv = [list(np.clip(120 + _rng.normal(0, 4, 432), 0, 255).astype(int)) for _ in range(6)]   # in-hand looks
_offv = list(np.clip(60 + _rng.normal(0, 4, 432), 0, 255).astype(int))                      # slot not highlighted
_onv = list(np.clip(121 + _rng.normal(0, 4, 432), 0, 255).astype(int))
checks += [("rod in hand: can't tell before 5 in-hand looks (never blocks fishing early)",
            fishing.rod_in_hand_from(_offv, _eqv[:3], []) is None),
           ("rod in hand: same look = in hand, clearly different = not in hand",
            fishing.rod_in_hand_from(_onv, _eqv, []) == "yes" and fishing.rod_in_hand_from(_offv, _eqv, []) == "no"),
           ("rod in hand: taught 'not in hand' looks are used", fishing.rod_in_hand_from(_offv, _eqv[:2], [_offv]) == "no"
            and fishing.rod_in_hand_from(_onv, _eqv[:2], [_offv]) == "yes")]


class _RodIO(IO):
    def __init__(self, seq):
        super().__init__()
        self.seq, self.evs, self.casts = list(seq), [], 0
        self.i = 10 ** 6                               # no fishing panel on screen

    def rod_in_hand(self, learn=None, reuse=False):
        return self.seq.pop(0) if self.seq else "yes"

    def event(self, title, message, **k):
        self.evs.append(title)

    def cast(self, *a):
        self.casts += 1


_rio = _RodIO(["yes", "no", "no", "no", "yes"])
_rf = fishing.Fisher(App(), _rio, None)
_rf.start_fishing()
_rt, _states = 0.0, []
for _k in range(400):
    _rt += 0.5
    _rf.tick(_rt)
    if _rf.state == "WAITING":                       # pretend nothing bites: back to casting soon
        _rf.cast_t = -1e9
    _states.append(_rf.state)
print("rod in hand loop:", _rio.evs, "casts", _rio.casts, "waited", "WAIT_ROD" in _states)
checks += [("rod in hand: unequipped -> stops casting, alerts 'Rod unequipped', resumes when back in hand",
            "WAIT_ROD" in _states and "Rod unequipped" in _rio.evs and "Rod back in hand" in _rio.evs
            and _rf.state != "WAIT_ROD" and _rio.casts >= 2)]


class _EqIO(_RodIO):
    def __init__(self, seq, works):
        super().__init__(seq)
        self.works, self.presses = works, 0

    def equip_rod(self):
        self.presses += 1
        if self.works:
            self.seq = []                              # in hand from now on
        return self.works


def _run_eq(io, n=200):
    f = fishing.Fisher(App(), io, None)
    f.start_fishing()
    t, st = 0.0, []
    for _k in range(n):
        t += 0.5
        f.tick(t)
        if f.state == "WAITING":
            f.cast_t = -1e9
        st.append(f.state)
    return st


_eq1 = _EqIO(["yes", "no", "no"], True)
_eqs1 = _run_eq(_eq1)
_eq2 = _EqIO(["yes"] + ["no"] * 60, False)
_eqs2 = _run_eq(_eq2)
_eq3 = _EqIO(["yes", "none", "none"] + ["none"] * 30, True)
_run_eq(_eq3)
checks += [("rod put away: the app puts it back in hand (one press of its own slot) and keeps fishing",
            _eq1.presses == 1 and "Rod equipped" in _eq1.evs and "WAIT_ROD" not in _eqs1),
           ("rod put away and equipping didn't work: pressed once only (a 2nd press would unequip), then waits + alerts",
            _eq2.presses == 1 and "WAIT_ROD" in _eqs2 and "Rod unequipped" in _eq2.evs),
           ("no rod in the hotbar at all: nothing is pressed", _eq3.presses == 0),
           ("rod slot: the '1' next to 910/1000 (or glued '1910/1000'); unknown = None (never guess)",
            fishing.rod_slot([("Master Fishing Rod", (1057, 1395, 1208, 1413)), ("1", (1083, 1433, 1092, 1450)),
                              ("910/1000", (1115, 1433, 1190, 1450)), ("2", (1215, 1440, 1225, 1456)),
                              ("4.0lb", (1270, 1440, 1310, 1456))]) == 1
            and fishing.rod_slot([("1910/1000", (1083, 1433, 1190, 1450))], 1000) == 1
            and fishing.rod_slot([("910/1000", (1115, 1433, 1190, 1450))], 1000) is None),
           ("boat storage: fish in the hotbar under the window are never clicked",
            [t for t, _ in boats.parse_storage(FERRY + [("4.0lb", (560, 640, 590, 650))], fishing.find_fish_items)["your_fish"]
             + boats.parse_storage(FERRY + [("4.0lb", (560, 640, 590, 650))], fishing.find_fish_items)["boat_fish"]]
            == ["366.5lb"])]

# ---- boat storage: smart trips, never a walk with nothing to store
_bf = fishing.Fisher(App(), IO(), mem)
_bf.caught = 10
_cfgb = {"keep_fish": ["shark"], "boat_store_what": "Keepers only", "inv_warn_pct": 85}
_no_keepers = _bf.boat_trip_due(_cfgb, "When inventory is nearly full", 90, 100, False, {"kept": ["Medium Common Atlantic Menhaden"]})
_bf._inv_prev = (60, 8); _bf.caught = 10                              # +4 units in 2 catches = 2 units per catch
_early = _bf.boat_trip_due(_cfgb, "Smart (fewer trips)", 64, 100, True, {"kept": ["Huge Rare White Shark"]})
_bf._inv_prev = (64, 10); _bf.caught = 12
_nearly = _bf.boat_trip_due(_cfgb, "Smart (fewer trips)", 96, 100, False, {"kept": ["Huge Rare White Shark"]})
_many = _bf.boat_trip_due(_cfgb, "Smart (fewer trips)", 50, 100, False, {"kept": ["Huge Rare White Shark"] * 6})
print("boat trips:", _no_keepers, _early, _nearly, _many, round(_bf.units_per_catch, 2), getattr(_bf, "trip_reason", ""))
checks += [("boat: no walk when there's nothing to store", _no_keepers is False),
           ("boat: smart waits while there's room (1 keeper, 64% full)", _early is False),
           ("boat: smart goes when only ~2 catches of room are left / 6 keepers are waiting", _nearly is True and _many is True)]

# ---- next fish estimate agrees with its chance (50% within n50 catches)
import math as _math  # noqa: E402
if _cm:
    _ck = _cm.fish_chances()["fish"]
    _cons = all(f.get("n50") == max(1, _math.ceil(_math.log(0.5) / _math.log(1 - f["now"]))) for f in _ck if 0 < f["now"] < 1)
    _nk = _cm.next_keeper(["shark"])
    checks += [("next fish: each fish's 'next likely' agrees with its chance per catch", _cons),
               ("next fish: next keeper (any keep-list fish) estimated", _nk is not None and _nk.get("p") and _nk.get("n50"))]

# ---- rod in hand from the hotbar text (real layout 2026-11-27): name above the slot = in hand
_in_hand = [("Master Fishing Rod", (560, 640, 680, 652)), ("1", (575, 668, 580, 678)), ("942/1000", (600, 668, 660, 678))]
_not = [("1 942/1000", (585, 668, 650, 678))]
_items_only = [("1", (500, 660, 505, 670)), ("2", (560, 660, 565, 670))]
checks += [("rod in hand: name above the slot = in hand; slot without it = not; durability read 942/1000",
            fishing.rod_in_hand_text(_in_hand) == "yes" and fishing.rod_in_hand_text(_not) == "no"
            and fishing.parse_uses(_in_hand)[1:3] == (942, 1000) and fishing.parse_uses(_not)[1:3] == (942, 1000)
            and fishing.parse_uses([("1942/1000", (585, 668, 650, 678))])[1:3] == (942, 1000)),
           ("rod in hand: hotbar with only other items = no rod in the hotbar", fishing.rod_in_hand_text(_items_only) == "none")]

# ---- rod durability with other items in the hotbar (real layout 2026-11-27: '20/20', '2/30' items, '3.5' cans)
_hb_label = [("Master Fishing Rod", (560, 640, 680, 652)), ("942/1000", (600, 668, 660, 678)), ("20/20", (700, 668, 740, 678)), ("3.5", (450, 668, 470, 678))]
_hb_nolabel = [("20/20", (450, 668, 490, 678)), ("1 942/1000", (585, 668, 650, 678)), ("2/30", (700, 668, 740, 678))]
_hb_norod = [("3.5", (450, 668, 470, 678)), ("20/20", (520, 668, 560, 678)), ("2/30", (700, 668, 740, 678))]
checks += [("rod: durability is the rod's even with items showing '20/20' / '2/30' / '3.5' in the hotbar",
            fishing.parse_uses(_hb_label)[1:3] == (942, 1000) and fishing.parse_uses(_hb_nolabel)[1:3] == (942, 1000)
            and fishing.parse_uses(_hb_nolabel, 1000)[1:3] == (942, 1000)),
           ("rod: rod not in the hotbar isn't mistaken for an item's '20/20'",
            fishing.rod_in_hand_text(_hb_norod, 1000) == "none" and fishing.rod_in_hand_text(_hb_nolabel, 1000) == "no"
            and fishing.rod_in_hand_text(_hb_label, 1000) == "yes")]

_cans = [("3.5", (10, 10, 30, 20)), ("2.8", (60, 10, 80, 20)), ("20/20", (110, 10, 150, 20)), ("8/20", (160, 10, 190, 20)),
         ("2/30", (210, 10, 240, 20)), ("3.3lb", (260, 10, 290, 20))]
checks.append(("items: fuel cans' '3.5' / '2.8' and '20/20' uses are not fish (only '3.3lb' is)",
               [t for t, _ in fishing.find_fish_items(_cans)] == ["3.3lb"]))

# ---- nearby players (text as read from the real screenshots)
import players as PL  # noqa: E402
_me = PL.own_name("Nov 22, 2026 4:16 PM UTC - real_Saqua23 (148908527)")
_roster = PL.roster_from_lines([(n, (0, 0, 1, 1)) for n in ["KaroWalker", "Kejserjam", "ltls_Meh", "mehtabwali1", "nordelag",
                                "rehani_1", "SpeedyJusticeForAll", "Xdub98", "altyzv", "E_3neALT", "real_Saqua23"]], _me)
_ui = [(t, (0, 0, 1, 1)) for t in ["It's about to run. Get ready!", "PROGRESS", "TENSION", "Master Fishing Rod",
                                   "942/1000", "0.5lb", "Harrison County - Version 34229", "Send Location", "Inventory"]]
_tag = [("Kejserjarn", (0, 0, 1, 1))]                       # OCR misread of a name tag (m -> rn)
_stranger = [("Chicken_wings1213", (0, 0, 1, 1))]           # not in the visible part of the list
_nb = PL.Nearby(cooldown=300, gone_after=20)
_a1 = _nb.update(PL.names_from_lines(_tag, _roster, _me), now=0)[0]
_a2 = _nb.update(PL.names_from_lines(_tag, _roster, _me), now=3)[0]
_a3 = _nb.update(set(), now=6)[0]
_a4 = _nb.update(PL.names_from_lines(_tag, _roster, _me), now=9)[0]
_gone = _nb.update(set(), now=40)[1]
print("players: me", _me, "| roster", len(_roster), "| alerts", _a1, _a2, _a3, _a4, "| left", _gone)
checks += [("players: reads your own name from the top line and leaves it out", _me == "real_Saqua23"
            and "real_Saqua23" not in _roster and not PL.names_from_lines([("real_Saqua23", (0, 0, 1, 1))], _roster, _me)),
           ("players: game UI text is never a player", not PL.names_from_lines(_ui, _roster, _me)
            and not PL.names_from_lines(_ui, [], _me)),
           ("players: misread name tag snaps to the player list", PL.names_from_lines(_tag, _roster, _me) == {"Kejserjam"}),
           ("players: name not on the visible list still counts", PL.names_from_lines(_stranger, _roster, _me) == {"Chicken_wings1213"}),
           ("players: alert only after 2 sightings, once, then cooldown", _a1 == [] and _a2 == ["Kejserjam"]
            and _a3 == [] and _a4 == []),
           ("players: marked gone after a while unseen", _gone == ["Kejserjam"]),
           ("players: plain short words are not names", not PL.looks_like_name("each") and not PL.looks_like_name("dang")
            and PL.looks_like_name("Xdub98") and PL.looks_like_name("rehani_1"))]

# ---- players: team-coloured name tags (real screen 2026-11-27) - nothing depends on avatars
_pz = np.array(Image.open(os.path.join(FIX, "players_boat.png")).convert("RGB"))
_S = 2940 / 2380
def _fb(b):
    return (b[0] * _S / 2, (b[1] * _S - 53) / 2, b[2] * _S / 2, (b[3] * _S - 53) / 2)
_tags = {n: PL.tag_colour(_pz, _fb(b)) for n, b in (("Seki2875", (1408, 845, 1530, 878)), ("razedelysium", (375, 548, 510, 572)),
                                                     ("profanate", (2190, 637, 2290, 662)))}
_ui = {n: PL.tag_colour(_pz, _fb(b)) for n, b in (("Send Location", (2140, 1168, 2312, 1198)), ("g_looper (list)", (2085, 138, 2150, 155)),
                                                   ("MRN 1", (80, 270, 135, 290)), ("Income", (25, 1182, 90, 1200)))}
_cn = PL.Nearby()
_c = [_cn.update(PL.sightings_from_lines([("Seki2875", (500, 400, 560, 412), True)], [], "real_Saqua23"), now=i)[0] for i in range(2)]
_in_world = all(any(f[0] <= x <= f[2] and f[1] <= y <= f[3] for f in PL.WORLD)
                for x, y in ((0.605, 0.405), (0.61, 0.555), (0.185, 0.36), (0.94, 0.42), (0.575, 0.57)))
print("name tags:", {k: round(v, 2) for k, v in _tags.items()}, "ui:", {k: round(v, 2) for k, v in _ui.items()}, _c)
_rl = PL.roster_from_lines([("TOURIST FerapontVarfolomey", (0, 0, 1, 1)), ("g_looper", (0, 0, 1, 1)),
                            ("RESIDENT antematik", (0, 0, 1, 1)), ("Cray0n_Eater2", (0, 0, 1, 1))], "real_Saqua23")
checks += [("players: player list read past the TOURIST / RESIDENT badges", _rl == ["FerapontVarfolomey", "g_looper", "antematik", "Cray0n_Eater2"]),
           ("players: team-coloured name tags (blue/pink) told apart from white/grey UI text",
            min(_tags.values()) >= 0.22 > max(_ui.values())),
           ("players: a coloured name tag alerts after 2 looks even when not in the visible list and standing still",
            _c == [[], ["Seki2875"]]),
           ("players: every name tag position on the real screens is inside the areas that are read", _in_world)]

# ---- players: scenery that never moves is ignored, unlisted names need an extra sighting, closeness
_np2 = PL.Nearby(cooldown=300)
_sign = ("Bait_Shop42", (500, 300, 560, 312), False)
_got = []
for _k in range(12):
    _walker = ("Xdub98", (300 + _k * 9, 280, 350 + _k * 9, 296), True)
    _got.append(_np2.update([_sign, _walker], now=_k * 3)[0])
_stranger = PL.Nearby()
_a = [_stranger.update([("Chicken_wings1213", (100 + i * 5, 200, 180 + i * 5, 212), False)], now=i)[0] for i in range(3)]
_listed = PL.Nearby()
_b = [_listed.update([("Xdub98", (100 + i * 5, 200, 150 + i * 5, 216), True)], now=i)[0] for i in range(2)]
_boat = PL.sightings_from_lines([("Motorboat 558", (10, 10, 90, 20)), ("My Boat Nora", (10, 30, 90, 40))], [], "", ["My Boat Nora"])
print("players smarter:", sorted(_np2.scenery), [g for g in _got if g], _a, _b, _boat, _np2.closeness("Xdub98", 800))
checks += [("players: a label that never moves (a sign) is scenery, never an alert", "Bait_Shop42" in _np2.scenery
            and all("Bait_Shop42" not in g for g in _got) and any("Xdub98" in g for g in _got)),
           ("players: a name not on the player list needs one more sighting; a listed one alerts after 2",
            _a == [[], [], ["Chicken_wings1213"]] and _b == [[], ["Xdub98"]]),
           ("players: boat names (yours and generic) aren't players", _boat == []),
           ("players: closeness from the name tag size", _np2.closeness("Xdub98", 800) in ("close", "nearby", "further away"))]


try:                                       # real text recognition on the screenshot (only on a Mac)
    sys.path.insert(0, os.path.join(os.path.dirname(FIX), "..", "app"))
    import hud  # noqa: E402
    if hud.HAVE_OCR:
        img = np.array(Image.open(os.path.join(FIX, "no_panel_inventory.png")).convert("RGB"))
        H, W = img.shape[:2]
        bar = img[int(H * 0.82):, int(W * 0.18):int(W * 0.82)]          # the hotbar strip, as the app reads it
        got = fishing.find_fish_items(hud.ocr_lines(bar, upscale=3)) + fishing.find_fish_items(hud.ocr_lines(img, upscale=3))
        checks.append(("Mac text recognition finds the 3.3lb fish in the hotbar screenshot",
                       any(fishing.weight_of(t) == "3.3" for t, _ in got)))
        print("OCR fish:", [t for t, _ in got])
except Exception as e:  # noqa: BLE001
    print("skip OCR check:", e)
# slack line: the bar at 0 while the fish runs ("Ease off!") is the game, not slack (fights.log: "slack" every catch)
_r = fishing.Reeler(); _r.reset()
_t = 1000.0
for _i in range(60):                                  # a fight: calm, a run where the bar falls to 0, calm again
    _mood = "run" if 20 <= _i < 40 else "reel"
    _v = 0.0 if 25 <= _i < 42 else 0.45
    _r.step({"tension": _v, "mood": _mood, "progress": 0.5}, now=_t + _i * 0.05)
for _i in range(60, 120):
    _r.step({"tension": 0.4, "mood": "reel", "progress": 0.6}, now=_t + _i * 0.05)
_st = _r.stats()
checks.append(("slack: the bar falling to 0 while the fish runs isn't counted as slack line (%s)" % _st["slack"],
               _st["slack"] == 0))
_r2 = fishing.Reeler(); _r2.reset()
for _i in range(40):
    _r2.step({"tension": 0.45 if _i < 10 or _i > 30 else 0.0, "mood": "reel", "progress": 0.5}, now=_t + _i * 0.05)
for _i in range(40, 80):
    _r2.step({"tension": 0.4, "mood": "reel", "progress": 0.6}, now=_t + _i * 0.05)
checks.append(("slack: a real slack line (calm, bar at 0) still counts", _r2.stats()["slack"] >= 3))
_fm = fish_memory.FishMemory(os.path.join(tempfile.mkdtemp(), "m.json")) if hasattr(fish_memory, "FishMemory") else None
if _fm is not None:
    _les = _fm.fight_done("Test Rod", False, 3.0, 0.0, {"peak": 0.0, "low": None, "slack": 0})
    checks.append(("a fight with no tension readings teaches nothing (%s)" % _les, "nothing learned" in (_les or "")))
# 2026-11-28 clip: a thin sliver near 0% after a run - calm (yellow-green) must read "reel", a red one "run"
for _f, _want in [("calm_sliver", "reel"), ("calm_sliver2", "reel"), ("run_sliver", "run"), ("warn_36", "warn")]:
    _p = np.array(Image.open(os.path.join(os.path.dirname(__file__), "fixtures", f"panel_clip1128_{_f}.png")).convert("RGB"))
    _o = fishing._read_panel_fast(_p, {})
    checks.append((f"clip 11-28 {_f}: reads {_want} (got {_o['mood']}, {_o['tension']:.2f})", _o["mood"] == _want))
# after a run, the bar near 0 and slow to climb: it must hold and bring the tension back up quickly (it used to
# tap lightly and back off at 1% - a stuttering bar that sat near 0% between runs)
_rr = fishing.Reeler(0.70, 0.40)
_rr.reset()
_tt, _now, _lag, _reach = 0.0, 0.0, [], None
while _now < 6:
    _lag.append(_tt)
    _md = "run" if _now < 1.0 else "reel"
    _rr.step({"tension": _lag[-4] if len(_lag) >= 4 else _tt, "mood": _md, "progress": 0.5, "orange": 0.0}, now=_now)
    _dn = _rr.press(_now)
    if _md == "run":
        _tt = min(0.5, 0.05 + _now * 0.9) if _now < 0.5 else max(0.0, 0.5 - (_now - 0.5) * 1.2)
    else:
        _tt = max(0.0, _tt + ((0.55 * (0.4 + _tt)) if _dn else -0.30) / 60)
    if _now >= 1.0 and _reach is None and _tt >= 0.25:
        _reach = _now - 1.0
    _now += 1 / 60
checks.append((f"after a run: tension back up to 25% quickly ({_reach})", _reach is not None and _reach < 1.5))
# keep list: whole words (the 2026-11-28 clip: 'tuna' on the list kept every Little Tunny, so none were dropped)
_km = fish_memory.FishMemory(os.path.join(tempfile.mkdtemp(), "k.json"))
for _n, _k, _e in [("Large Common Little Tunny (9.6lb)", ["tuna"], False), ("Large Rare Bluefin Tuna", ["tuna"], True),
                   ("Medium Rare Bullshark (220lb)", ["shark"], True), ("Large Rare White Shark", ["white shark"], True),
                   ("Medium Rare Jeliyfish (3.7lb)", ["jellyfish"], True), ("Medium Rare Jellyfish", ["Rare"], True),
                   ("Large Common Little Tunny", ["Rare", "Legendary"], False), ("Large Epic Sawfish", ["shark"], False),
                   ("Huge Rare Anglerfish (28lb)", ["angler"], True), ("Small Uncommon Cunner", ["orca", "shark"], False)]:
    checks.append((f"keep list {_k} -> {_n}: {'keep' if _e else 'drop'}", _km.keep(_n, _k, record=False) is _e))
# logs folder: old logs move in, crashes in threads go to crash.log
import logs as _logs  # noqa: E402
_d = tempfile.mkdtemp()
_prev = os.environ.get("HC_DATA_DIR")
os.environ["HC_DATA_DIR"] = _d
open(os.path.join(_d, "fights.log"), "w").write("old fight\n")
_logs.move_old_logs()
checks.append(("logs: old fights.log moved into the logs folder",
               open(os.path.join(_d, "logs", "fights.log")).read() == "old fight\n"
               and not os.path.exists(os.path.join(_d, "fights.log"))))
_logs.install_crash_log("vTEST")
import threading as _th  # noqa: E402
_t = _th.Thread(target=lambda: 1 / 0, name="crashy")
_t.start()
_t.join()
_cl = open(os.path.join(_d, "logs", "crash.log")).read()
checks.append(("logs: a crash in a thread is written to crash.log", "crashy" in _cl and "ZeroDivisionError" in _cl
               and "vTEST" in _cl))
if _prev is None:
    os.environ.pop("HC_DATA_DIR", None)
else:
    os.environ["HC_DATA_DIR"] = _prev
for name, ok in checks:
    print(("PASS " if ok else "FAIL ") + name)
sys.exit(0 if all(ok for _, ok in checks) else 1)

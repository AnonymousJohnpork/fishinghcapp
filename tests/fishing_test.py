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

    def manage_inventory(self, decide=None, weight=None):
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
          ("drops fish not on the keep list", dec.get("Atlantic Menhaden") is False and dec.get("Weakfish") is False),
          ("keeps sharks and jellyfish", dec.get("Great White Shark") is True and dec.get("Moon Jellyfish") is True),
("fish counted", f.caught == 1), ("catch pop-up shown", io.popups == 1), ("cast again", io.casts >= 1),
          ("never held near the red line", io.max_t_holding < 0.9), ("let go while the fish runs", io.held_running == 0),
          ("inventory checked after the catch", getattr(io, "inv_checks", 0) == 1),
          ("memory: catch and bite remembered", mem.rod("Old Fishing Rod")["catches"] >= 1
           and len(mem.data["cast"]["waits"]) >= 1 and "Test Fish" in mem.data["fish"])]
for name, ok in checks:
    print(("PASS " if ok else "FAIL ") + name)
sys.exit(0 if all(ok for _, ok in checks) else 1)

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
# boat storage (lines like the 2026-11-22 clip: YOUR INVENTORY | MOTORBOAT INVENTORY)
import boats  # noqa: E402
STORE = [("YOUR INVENTORY", (210, 165, 270, 173)), ("MOTORBOAT INVENTORY", (461, 165, 546, 173)),
         ("635/1000", (270, 184, 312, 193)), ("366.5lb", (330, 184, 368, 193)), ("3.5", (492, 184, 508, 193)),
         ("140.8lb", (530, 184, 566, 193)), ("4.51b", (598, 184, 625, 193)), ("9 units used", (206, 430, 248, 439)),
         ("/ 100 units", (206, 441, 240, 449)), ("0 selected", (405, 437, 441, 445)),
         ("85 units used", (457, 430, 504, 439)), ("/ 250 units", (457, 441, 492, 449)), ("Search", (472, 148, 496, 156))]
ps = boats.parse_storage(STORE, fishing.find_fish_items)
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
           ("'View Inventory [F]' prompt seen", boats.prompt_seen([("View Inventory F", (190, 196, 236, 204))]) is not None),
           ("walk back = reversed steps, opposite directions", boats.reverse_path(path) ==
            [[["Space"], 0.2], [["S", "D"], 0.4], [["S"], 1.2]]),
           ("walking presses and releases every key", fk.log[0] == (13, True) and (0, False) in fk.log
            and (13, False) in fk.log),
           ("keeper caught -> taken to the boat (keepers only)", getattr(io3, "store_calls", 0) == 1
            and io3.decided == {"Great White Shark": True, "Atlantic Menhaden": False}),
           ("boat nearly full noticed", getattr(f3, "boat_space", None) == ("Motorboat 558", 240, 250))]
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
for name, ok in checks:
    print(("PASS " if ok else "FAIL ") + name)
sys.exit(0 if all(ok for _, ok in checks) else 1)

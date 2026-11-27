"""
Nearby-player watch.

Other players show a name tag floating above their character. The app reads the 3D part of the game screen
(not the chat, player list, notifications, buttons, hotbar or fishing panel) for text that looks like a Roblox
name, double-checks it against the names in the player list when it can, ignores your own name, and only
reports a player once they've been seen in 2 of the last 3 looks (so one bad OCR read never alerts you).

Pure logic lives here so it can be tested without a Mac; PlayerWatch in hc_driver does the screen reading.
"""
import re

import numpy as np
import time
from difflib import SequenceMatcher

# Parts of the window (fractions x0, y0, x1, y1) where name tags can appear: the 3D world, minus the UI.
# (measured on the 2026-11-27 screens: name tags showed up as far right as 96% of the width, below the player list)
WORLD = ((0.23, 0.10, 0.86, 0.70),        # middle of the screen, above the fishing panel
         (0.105, 0.20, 0.23, 0.80),       # left side: below the radio bar, right of the notifications
         (0.86, 0.27, 0.995, 0.60),       # right side: below the player list, above the key hints
         (0.23, 0.70, 0.86, 0.88))        # lower middle, above the hotbar
PLAYER_LIST = (0.86, 0.03, 1.0, 0.36)     # Roblox player list (top right)
TOP_INFO = (0.20, 0.04, 0.60, 0.10)       # "... - real_Saqua23 (148908527)"

NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|_(?!_)){1,18}[A-Za-z0-9]$")

# Words that show up in the world area but aren't players (game UI, fishing panel text, common words).
NOT_NAMES = {w.lower() for w in """
progress tension master fishing rod reel cast send location map wallet inventory mouse lock sprint aphone
harrison county version player died fish caught escaped dropped storage boat view pick up drive seat
the and you your its about run get ready keep going nice catch hold release reeling sell shop dock hcta mrn
utc pm am lb lbs nov dec jan feb mar apr may jun jul aug sep oct today motorboat speedboat yacht rowboat
fishingboat canoe kayak jetski pier marina harbor harbour bait tackle market store open closed welcome exit
tourist resident tourists residents police sheriff civilian citizen staff admin moderator team joined left game
income combat
""".split()}


def tag_colour(img, box):
    """
    How colourful the TEXT in a box is (0 = white/grey, 1 = vivid), from the pixels that stand out from the box's
    own background - so a white sign over the blue sea doesn't count as blue. Player name tags in this game are in
    their team's colour (Tourist pink, Resident blue: 0.38-0.84 on real screens); the game's own UI text, signs
    and chat bubbles are white or grey (0.14 or less).
    """
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    H, W = img.shape[:2]
    x0, x1, y0, y1 = max(0, x0), min(W, x1), max(0, y0), min(H, y1)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return 0.0
    p = img[y0:y1, x0:x1, :3].reshape(-1, 3).astype(np.float32)
    edge = np.concatenate([img[y0, x0:x1, :3], img[y1 - 1, x0:x1, :3], img[y0:y1, x0, :3], img[y0:y1, x1 - 1, :3]]).astype(np.float32)
    bg = np.median(edge, axis=0)
    txt = p[np.abs(p - bg).max(axis=1) > 45]
    if len(txt) < 6:
        return 0.0
    mx, mn = txt.max(axis=1), txt.min(axis=1)
    return float(np.median((mx - mn) / np.maximum(mx, 1.0)))


def own_name(text):
    """Your Roblox username from the top info line ('... UTC - real_Saqua23 (148908527)')."""
    m = re.search(r"-\s*([A-Za-z0-9_]{3,20})\s*\(\d{5,}\)", text or "")
    return m.group(1) if m else ""


def clean(tok):
    tok = tok.strip().strip("@[]()<>:;,.!?'\"|")
    return tok


def looks_like_name(tok):
    t = clean(tok)
    if not NAME_RE.match(t) or t.lower() in NOT_NAMES:
        return False
    if t.isdigit() or re.fullmatch(r"\d+(?:[.,]\d+)?(?:lb|lbs|kg|m|ft|%)?", t.lower()):
        return False
    # real usernames nearly always mix case / digits / underscores, or are long; plain short lowercase words aren't names
    mixed = any(c.isdigit() for c in t) or "_" in t or (any(c.isupper() for c in t[1:]) and any(c.islower() for c in t))
    return mixed or len(t) >= 6


def similar(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def match_list(tok, roster, need=0.8):
    """Best player-list name for an OCR'd token (OCR mixes up l/I/1, O/0 ...), or ''."""
    best, score = "", 0.0
    for name in roster:
        s = similar(tok, name)
        if s > score:
            best, score = name, s
    return best if score >= need else ""


def sightings_from_lines(lines, roster=(), me="", ignore=()):
    """
    OCR lines from the world area [(text, box[, coloured])] -> [(player name, box, sure)]. 'sure' = it matches the
    server's player list OR is written in a team colour (real name tags are; signs and the UI are white/grey).
    Anything else must look very much like a username, needs an extra sighting and has to move (see Nearby).
    Nothing here depends on what avatars look like - only on the name tag text.
    """
    ign = {re.sub(r"[^a-z0-9]", "", i.lower()) for i in ignore if i}
    out = []
    for text, box, *extra in lines:
        coloured = bool(extra and extra[0])           # team-coloured text = a name tag, not a sign or the UI
        if re.sub(r"[^a-z0-9]", "", (text or "").lower()) in ign:
            continue
        for tok in re.split(r"[\s/]+", text or ""):
            t = clean(tok)
            if len(t) < 3 or re.sub(r"[^a-z0-9]", "", t.lower()) in ign:
                continue
            hit = match_list(t, roster) if roster else ""
            if hit:
                name = hit
            elif looks_like_name(t) and (not roster or len(t) >= 5):
                name = t
            else:
                continue
            if me and similar(name, me) >= 0.8:
                continue
            if not any(n == name for n, *_ in out):
                out.append((name, box, bool(hit) or coloured))
    return out


def names_from_lines(lines, roster=(), me=""):
    """Names only (see sightings_from_lines)."""
    return {n for n, *_ in sightings_from_lines(lines, roster, me)}


def roster_from_lines(lines, me=""):
    """Names in the player list (one per row; team badges like 'TOURIST' / 'RESIDENT' on the same line skipped)."""
    out = []
    for text, *_ in lines:
        for tok in (text or "").split():
            t = clean(tok)
            if NAME_RE.match(t) and t.lower() not in NOT_NAMES:
                if not (me and t.lower() == me.lower()) and t not in out:
                    out.append(t)
                break
    return out


class Nearby:
    """
    Remembers what each look saw and decides who's really nearby.
    update(names or [(name, box)]) -> (arrived, left): arrived = newly confirmed players to alert about (per-player
    cooldown), left = players not seen for a while. Text that stays at exactly the same spot look after look (a sign,
    a label in the world) is recognised as scenery and ignored for the rest of the session - players move.
    """

    def __init__(self, confirm=2, window=4, cooldown=300, gone_after=20, still_looks=8):
        self.confirm, self.window, self.cooldown, self.gone_after = confirm, window, cooldown, gone_after
        self.still_looks = still_looks
        self.looks = []                    # recent sets of names
        self.present = {}                  # name -> last time seen (confirmed players)
        self.alerted = {}                  # name -> last alert time
        self.track = {}                    # name -> recent boxes
        self.scenery = set()               # names that never move: not players
        self.size = {}                     # name -> name tag height (bigger = closer)

    def _moving(self, name, box):
        tr = self.track.setdefault(name, [])
        tr.append(tuple(box[:4]))
        del tr[:-self.still_looks]
        if len(tr) >= self.still_looks:
            x0 = [b[0] for b in tr]
            y0 = [b[1] for b in tr]
            if max(x0) - min(x0) <= 3 and max(y0) - min(y0) <= 3:
                self.scenery.add(name)       # same pixel spot for ~25 s: scenery
                return False
        return True

    def _has_moved(self, name):
        tr = self.track.get(name, [])
        return len(tr) >= 2 and (max(b[0] for b in tr) - min(b[0] for b in tr) > 3 or
                                 max(b[1] for b in tr) - min(b[1] for b in tr) > 3)

    def update(self, names, now=None):
        now = time.time() if now is None else now
        boxes, listed = {}, set()
        if names and isinstance(next(iter(names)), tuple):
            for n, b, *rest in names:
                boxes[n] = b
                if not rest or rest[0]:
                    listed.add(n)
            names = set(boxes)
        else:
            listed = set(names)
        names = {n for n in names if n not in self.scenery}
        for n, b in boxes.items():
            if n in names and not self._moving(n, b):
                names.discard(n)
                self.present.pop(n, None)
            elif n in names:
                self.size[n] = b[3] - b[1]
        self.looks.append(set(names))
        self.looks = self.looks[-self.window:]
        arrived = []
        for n in set().union(*self.looks):
            need = self.confirm if n in listed else self.confirm + 1     # not on the player list: one more look
            recent = self.looks[-(need + 1):]
            if n not in names or sum(n in s for s in recent) < need:
                continue
            if n not in listed and boxes and not self._has_moved(n):
                continue                                 # not on the list and hasn't moved yet: could be a sign
            if n not in self.present and now - self.alerted.get(n, -1e9) >= self.cooldown:
                arrived.append(n)
                self.alerted[n] = now
            self.present[n] = now
        left = [n for n, t in self.present.items() if now - t > self.gone_after]
        for n in left:
            del self.present[n]
        return sorted(arrived), sorted(left)

    def closeness(self, name, window_h):
        """'close' / 'nearby' / 'further away' from how big the name tag is."""
        h = self.size.get(name)
        if not h or not window_h:
            return "nearby"
        r = h / window_h
        return "close" if r >= 0.022 else "nearby" if r >= 0.013 else "further away"

    def names(self):
        return sorted(self.present)

    def reset(self):
        self.looks.clear()
        self.present.clear()
        self.track.clear()

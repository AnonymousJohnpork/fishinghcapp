"""
Nearby-player watch.

Other players show a name tag floating above their character. The app reads the 3D part of the game screen
(not the chat, player list, notifications, buttons, hotbar or fishing panel) for text that looks like a Roblox
name, double-checks it against the names in the player list when it can, ignores your own name, and only
reports a player once they've been seen in 2 of the last 3 looks (so one bad OCR read never alerts you).

Pure logic lives here so it can be tested without a Mac; PlayerWatch in hc_driver does the screen reading.
"""
import re
import time
from difflib import SequenceMatcher

# Parts of the window (fractions x0, y0, x1, y1) where name tags can appear: the 3D world, minus the UI.
WORLD = ((0.23, 0.10, 0.86, 0.70),        # middle of the screen, above the fishing panel
         (0.10, 0.36, 0.23, 0.76),        # left side, below the chat and above the notifications
         (0.86, 0.36, 0.89, 0.72))        # thin strip right of the middle, below the player list
PLAYER_LIST = (0.86, 0.03, 1.0, 0.36)     # Roblox player list (top right)
TOP_INFO = (0.20, 0.04, 0.60, 0.10)       # "... - real_Saqua23 (148908527)"

NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|_(?!_)){1,18}[A-Za-z0-9]$")

# Words that show up in the world area but aren't players (game UI, fishing panel text, common words).
NOT_NAMES = {w.lower() for w in """
progress tension master fishing rod reel cast send location map wallet inventory mouse lock sprint aphone
harrison county version player died fish caught escaped dropped storage boat view pick up drive seat
the and you your its about run get ready keep going nice catch hold release reeling sell shop dock hcta mrn
utc pm am lb lbs nov dec jan feb mar apr may jun jul aug sep oct today
""".split()}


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


def names_from_lines(lines, roster=(), me=""):
    """
    OCR lines from the world area -> set of player names. With a roster (player list), names are snapped to it;
    tokens that match nobody on the list still count if they look very much like a username.
    """
    out = set()
    for text, *_ in lines:
        for tok in re.split(r"[\s/]+", text or ""):
            t = clean(tok)
            if len(t) < 3:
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
            out.add(name)
    return out


def roster_from_lines(lines, me=""):
    """Names in the player list (one per row)."""
    out = []
    for text, *_ in lines:
        t = clean((text or "").split()[0]) if (text or "").split() else ""
        if NAME_RE.match(t) and t.lower() not in NOT_NAMES and not (me and t.lower() == me.lower()):
            out.append(t)
    return out


class Nearby:
    """
    Remembers what each look saw and decides who's really nearby.
    update(names) -> (arrived, left): arrived = newly confirmed players to alert about (respecting a per-player
    cooldown), left = players no longer seen for a while.
    """

    def __init__(self, confirm=2, window=3, cooldown=300, gone_after=20):
        self.confirm, self.window, self.cooldown, self.gone_after = confirm, window, cooldown, gone_after
        self.looks = []                    # recent sets of names
        self.present = {}                  # name -> last time seen (confirmed players)
        self.alerted = {}                  # name -> last alert time

    def update(self, names, now=None):
        now = time.time() if now is None else now
        self.looks.append(set(names))
        self.looks = self.looks[-self.window:]
        arrived = []
        for n in set().union(*self.looks):
            if n not in names or sum(n in s for s in self.looks) < self.confirm:
                continue
            if n not in self.present and now - self.alerted.get(n, -1e9) >= self.cooldown:
                arrived.append(n)
                self.alerted[n] = now
            self.present[n] = now
        left = [n for n, t in self.present.items() if now - t > self.gone_after]
        for n in left:
            del self.present[n]
        return sorted(arrived), sorted(left)

    def names(self):
        return sorted(self.present)

    def reset(self):
        self.looks.clear()
        self.present.clear()

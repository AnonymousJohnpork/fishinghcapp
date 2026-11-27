"""
The game's notification cards (bottom left): a coloured title bar - 'Player Joined', 'Player Left', 'Player Died',
'Caught Fish', 'Moderation!' - with '- X' on the right, and the message under it. The 'Moderation!' card is the one
to watch: e.g. 'ReversedDuk has been banned indefinitely for "Rule 4 (Exploitative Game Actions)".' - staff are
active in this server.

Pure text work on text-recognition lines [(text, (x0, y0, x1, y1))]; no screen access here.
"""
import re

TITLE = re.compile(r"^\s*(moderation|player\s*(?:joined|left|died)|caught\s*fish|player\s*arrested|warning|announcement)\s*!?\s*"
                   r"(?:[-–—_]\s*)?(?:[xX×✕])?\s*$", re.I)
ACTION = re.compile(r"^\s*(?P<who>[A-Za-z0-9_]{3,20})\s+has\s+been\s+(?P<action>banned|kicked|warned|muted|jailed|"
                    r"suspended|removed)\b\s*(?P<length>.*?)\s*(?:\bfor\b\s*[\"“”']?(?P<reason>.+?)"
                    r"[\"“”']?\s*\.?\s*)?$", re.I)


def cards(lines):
    """Group lines into cards: [{"title", "body", "box"}], top first. A title line starts a card; the lines under
    it (until the next title) are its message."""
    rows = sorted(((t or "").strip(), b) for t, b in lines if (t or "").strip())
    rows.sort(key=lambda q: (q[1][1], q[1][0]))
    out, cur = [], None
    for t, b in rows:
        if t in ("-", "X", "x", "- X", "-X", "×"):
            continue                                       # the card's own minimise / close buttons
        m = TITLE.match(t)
        if m and len(t) <= 30:
            cur = {"title": re.sub(r"\s+", " ", m.group(1)).strip(" !").title(), "body": "", "box": list(b)}
            out.append(cur)
        elif cur is not None and b[1] - cur["box"][3] < 4 * max(8, b[3] - b[1]):
            cur["body"] = (cur["body"] + " " + t).strip()
            cur["box"] = [min(cur["box"][0], b[0]), cur["box"][1], max(cur["box"][2], b[2]), max(cur["box"][3], b[3])]
    return out


def moderation(lines):
    """The 'Moderation!' cards on screen: [{"who", "action", "length", "reason", "text"}]."""
    found = []
    for c in cards(lines):
        if not c["title"].lower().startswith("moderation"):
            continue
        body = re.sub(r"\s+", " ", c["body"]).strip()
        m = ACTION.match(body)
        found.append({"box": c["box"], "who": m.group("who") if m else None,
                      "action": m.group("action").lower() if m else None,
                      "length": (m.group("length") or "").strip() or None if m else None,
                      "reason": (m.group("reason") or "").strip(" \"'“”.") or None if m else None,
                      "text": body[:200]})
    return found


def describe(card):
    """'ReversedDuk was banned indefinitely for "Rule 4 (Exploitative Game Actions)"'."""
    if not card.get("action"):
        return card.get("text") or "Moderation message"
    s = f"{card['who']} was {card['action']}"
    if card.get("length"):
        s += f" {card['length']}"
    if card.get("reason"):
        s += f" for \"{card['reason']}\""
    return s


def own_name(lines):
    """Your Roblox name from the top bar: 'Nov 27, 2026 10:49 PM UTC - real_Saqua23 (148908527)'."""
    for t, _ in lines:
        m = re.search(r"UTC\s*-\s*([A-Za-z0-9_]{3,20})\s*\(\d+\)", t or "")
        if m:
            return m.group(1)
    return None

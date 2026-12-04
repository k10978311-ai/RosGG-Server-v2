"""Classify an LDPlayer screenshot (1600x900) as lobby / supply / title / events / other.

Compares fixed crops with reference screenshots in logs/checklist/refs/ (git-ignored; capture them on
the device: lobby.png, supply.png, title.png, events.png). Used by full_sequence.sh so a tap only
happens on a recognised screen: the Supply screen has DRAW 10x where the lobby has START.

    python tools/cycles/screen_state.py <shot.png>   ->  "<state> <scores>"
"""
import os
import sys

from PIL import Image, ImageChops, ImageStat

REFS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "logs", "checklist", "refs")
CHECKS = (
    ("lobby", "lobby.png", (1060, 760, 1500, 850)),      # START
    ("supply", "supply.png", (60, 200, 230, 620)),        # Supply side menu
    ("events", "events.png", (555, 60, 1580, 130)),       # Events popup header
    ("title", "title.png", (560, 620, 1040, 690)),        # [ PLAY ]
)
LIMIT = 25.0


def classify(path):
    try:
        cur = Image.open(path).convert("L")
    except (OSError, ValueError):          # empty or partly written screenshot
        return "other", {}
    scores = {}
    for name, ref, box in CHECKS:
        refp = os.path.join(REFS, ref)
        if not os.path.exists(refp):
            continue
        r = Image.open(refp).convert("L").crop(box)
        scores[name] = ImageStat.Stat(ImageChops.difference(r, cur.crop(box))).mean[0]
    best = min(scores, key=scores.get) if scores else None
    state = best if best is not None and scores[best] < LIMIT else "other"
    return state, scores


if __name__ == "__main__":
    s, sc = classify(sys.argv[1])
    print(s, " ".join("%s=%.0f" % kv for kv in sorted(sc.items())))

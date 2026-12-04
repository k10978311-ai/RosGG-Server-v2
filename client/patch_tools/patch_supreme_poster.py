"""Give the current Supreme box its own poster on the Supreme Supply page.

    python -I patch_supreme_poster.py <assets.npk> <out dir> [--sid 9782]

The supply box table is plain Python source inside the device's assets.npk
(files/netease/h45na/assets.npk -> assets/data/properties/supplement/data_supplement.py,
loaded by shared.lib.gametoolslib.properties). No Supreme box sets UI_POSTER_IMG, so
UIAdvanceSupplyPackage._initAdvBoxWidget_ThisWeek skips loadTexture and the page keeps the
placeholder baked into ui_monthly_supply_package.csb ("LET'S WIPE 'EM OUT").

Patch: add 'UI_POSTER_IMG' = the box's own UI_IMG (9782 "The Dead": month_78.png) to that one
row. Output: <out dir>/assets/data/properties/supplement/data_supplement.py, a loose override
pushed to the same relative path under files/netease/h45na/ (checked on LDPlayer 2026-12-01: the
page then shows "SING MY CHILDREN!"). Undo: delete that file. No game files go into the repo.
"""
import argparse
import os
import re
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from npk_decrypt import read_index  # noqa: E402

REL = "assets/data/properties/supplement/data_supplement.py"
MARKER = b"types_supplement_item"


def find_table(npk):
    """data_supplement.py source from assets.npk (entries are zlib-compressed, names hashed)."""
    best = None
    for e in read_index(npk):
        raw = npk[e[1]:e[1] + e[2]]
        try:
            data = zlib.decompress(raw)
        except zlib.error:
            continue
        # Other tables import types_supplement_item too; the box table holds the box rows.
        if MARKER in data[:400] and b"OneSupplementBox" in data and (best is None or len(data) > len(best)):
            best = data
    if best is None:
        sys.exit("data_supplement.py not found in assets.npk")
    return best


def patch(src, sid):
    s = src.decode("utf-8")
    start = s.find("\n    %d: {" % sid)
    if start < 0:
        sys.exit("box %d not in the table" % sid)
    nxt = re.search(r"\n    \d+: \{", s[start + 5:])
    end = start + 5 + nxt.start() if nxt else len(s)
    row = s[start:end]
    if "'UI_POSTER_IMG'" in row:
        sys.exit("box %d already has UI_POSTER_IMG" % sid)
    m = re.search(r"\n            'UI_IMG': '([^']+)',\n", row)
    if not m:
        sys.exit("box %d has no top-level UI_IMG" % sid)
    add = "            'UI_POSTER_IMG': '%s',\n" % m.group(1)
    row = row[:m.end()] + add + row[m.end():]
    return (s[:start] + row + s[end:]).encode("utf-8"), m.group(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("npk")
    ap.add_argument("out")
    ap.add_argument("--sid", type=int, default=9782)
    a = ap.parse_args()
    src = find_table(open(a.npk, "rb").read())
    new, img = patch(src, a.sid)
    compile(new.decode("utf-8"), REL, "exec")       # still valid source
    dst = os.path.join(a.out, *REL.split("/"))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    open(dst, "wb").write(new)
    print("box %d UI_POSTER_IMG = %s -> %s" % (a.sid, img, dst))


if __name__ == "__main__":
    main()

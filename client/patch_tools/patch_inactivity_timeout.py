"""Give the client more time before it drops a connection while it loads the lobby.

    python -I patch_inactivity_timeout.py <script.npk> <out dir> [--key neox_rotor_key.txt]
                                          [--default 120] [--hall 60]

GameInit.updateInactivityTimeout sets BigWorld.setInactivityTimeout from common/const.py:
CLIENT_INACTIVE_DEFAULT_TIME 40 s (login and while the hall scene loads), _HALL_TIME 30 s
(hall loaded), _GAME_TIME 15 s (match), _WATCH_AD 60 s. scene/hall/hall.scn blocks the game
thread 45-48 s on the Note10+ (SM-N976N), so the client gives up with REASON_INACTIVITY, logs
in again and loads the hall again, forever. The gateway cannot change this: the check runs on
the client and the blocked thread does not read the server's packets.

Patch: two new float constants are appended to the module's consts tuple and the LOAD_CONST
before STORE_NAME CLIENT_INACTIVE_DEFAULT_TIME / _HALL_TIME points at them. Bytecode length and
jump targets stay the same; the original 40.0 / 30.0 constants stay for any other user.
The match timeout (15 s) is not changed.
Output: <out dir>/common/const.nxs, a loose override for the device's
files/netease/h45na/script/ folder. Undo: delete that file. No game files go into the repository.
"""
import argparse
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from neox_marshal import Reader, xs  # noqa: E402
from patch_month_supplement import decode_float, encode_float  # noqa: E402

MODULE = "common/const.py"
LOAD_CONST, STORE_NAME = 0x65, 0x9D  # NeoX-remapped opcodes
ORIGINAL = {b"CLIENT_INACTIVE_DEFAULT_TIME": 40.0, b"CLIENT_INACTIVE_HALL_TIME": 30.0}


def patch_module(code, values):
    """The marshalled const module with each name in `values` stored from a new float constant."""
    reader = Reader(code)
    top = reader.obj()
    co = top.code
    spans = [(o, n) for o, n, _t in reader.spans if n == len(co) and xs(code[o:o + n]) == co]
    twins = [c for c in top.walk() if c.code == co]
    assert len(spans) == len(twins) == 1, "module co_code: %d spans, %d code objects" % (len(spans), len(twins))
    off, length = spans[0]

    tup = off + length
    assert code[tup:tup + 1] == b"(", code[tup:tup + 1]
    count = struct.unpack_from("<i", code, tup + 1)[0]
    assert count == len(top.consts)
    end_reader = Reader(code)
    end_reader.p, end_reader.refs = tup, [b""] * 100000
    end_reader.obj()
    end = end_reader.p

    new_co = bytearray(co)
    added = b""
    for k, (name, value) in enumerate(values.items()):
        idx = top.names.index(name)
        stores = [p for p in range(3, len(co) - 2, 1)
                  if co[p] == STORE_NAME and co[p + 1:p + 3] == struct.pack("<H", idx) and co[p - 3] == LOAD_CONST]
        assert len(stores) == 1, "%s: %d LOAD_CONST/STORE_NAME pairs" % (name.decode(), len(stores))
        p = stores[0]
        old = struct.unpack_from("<H", co, p - 2)[0]
        assert decode_float(top.consts[old]) == ORIGINAL[name], (name, decode_float(top.consts[old]))
        new_idx = count + k
        assert new_idx <= 0xFFFF
        new_co[p - 2:p] = struct.pack("<H", new_idx)
        added += encode_float(float(value))
    assert len(new_co) == len(co)
    return (code[:off] + xs(bytes(new_co)) + b"(" + struct.pack("<i", count + len(values))
            + code[tup + 5:end] + added + code[end:])


def check(new, values):
    top = Reader(new).obj()
    co = top.code
    for name, value in values.items():
        idx = top.names.index(name)
        p = next(p for p in range(3, len(co) - 2)
                 if co[p] == STORE_NAME and co[p + 1:p + 3] == struct.pack("<H", idx) and co[p - 3] == LOAD_CONST)
        got = decode_float(top.consts[struct.unpack_from("<H", co, p - 2)[0]])
        assert got == float(value), (name, got)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("npk")
    ap.add_argument("out")
    ap.add_argument("--key", default=os.path.join(here, "neox_rotor_key.txt"))
    ap.add_argument("--default", type=float, default=120.0, help="seconds; login and hall loading (was 40)")
    ap.add_argument("--hall", type=float, default=60.0, help="seconds; hall loaded (was 30)")
    args = ap.parse_args()
    from npk_decrypt import FastRotor, read_index, reverse_string, unreverse_string

    values = {b"CLIENT_INACTIVE_DEFAULT_TIME": args.default, b"CLIENT_INACTIVE_HALL_TIME": args.hall}
    data = open(args.npk, "rb").read()
    entries = read_index(data)
    rotor = FastRotor(open(args.key, encoding="latin-1").read(), max(e[2] for e in entries) + 65536)
    for entry in entries:
        try:
            code = reverse_string(zlib.decompress(rotor.decrypt(data[entry[1]:entry[1] + entry[2]])))
            if Reader(code).obj().filename.replace(b"\\", b"/") != MODULE.encode():
                continue
        except Exception:
            continue
        new = patch_module(code, values)
        check(new, values)
        encoded = rotor.encrypt(zlib.compress(unreverse_string(new), 9))
        assert reverse_string(zlib.decompress(rotor.decrypt(encoded))) == new
        dst = os.path.join(args.out, MODULE[:-3] + ".nxs")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as fh:
            fh.write(encoded)
        print("patched %s -> %s (default %gs, hall %gs)" % (MODULE, dst, args.default, args.hall))
        return
    sys.exit("module %s not found in %s" % (MODULE, args.npk))


if __name__ == "__main__":
    main()

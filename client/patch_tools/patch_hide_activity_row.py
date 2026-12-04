"""Hide the lobby activity row (Carnival, Monthly Offer, Recruit Guide).

Same idea as patch_hide_ros2_banner.py: a same-length loose script override.

UIMainActivityEntrance.onMainEntranceOpenStateChange fills the carousel from local
entrance data. Its first instruction becomes RETURN, so that carousel stays empty.

UIMainActivityRightTop.on_enter shows the column with setVisible(True). That True
becomes the function's unused const 0, and const 0 is changed from None to False.
setVisible(None) is not a bool and aborts the whole lobby (UIMain.on_enter).

    python -I client/patch_tools/patch_hide_activity_row.py runtime/script.npk runtime/patched

Undo: delete ui/main/UIMainActivityEntrance.nxs and ui/main/UIMainActivityRightTop.nxs
from the device loose script dir.
"""
import os
import sys
import zlib

sys.path.insert(0, os.path.dirname(__file__))
from neox_marshal import Code, Reader, xs  # noqa: E402
from npk_decrypt import FastRotor, KEY_FILE, read_index, reverse_string, unreverse_string  # noqa: E402

# (path, function, bytecode offset, old, new, also flip that function's const 0 from None to False)
PATCHES = (
    (b"ui/main/UIMainActivityEntrance.py", b"onMainEntranceOpenStateChange", 0, bytes.fromhex("720000"), bytes.fromhex("5e0000"), False),
    (b"ui/main/UIMainActivityRightTop.py", b"on_enter", 28, bytes.fromhex("9b0500"), bytes.fromhex("650000"), True),
)


def flip_unused_none(blob, fn_name):
    """Turn this function's unused const 0 from None ('N') into False ('F')."""
    pos = [None]

    class Scan(Reader):
        def obj(self):
            start = self.p
            value = Reader.obj(self)
            if isinstance(value, Code) and value.name == fn_name:
                pos[0] = start
            return value

    Scan(blob).obj()
    start = pos[0]
    assert start is not None and blob[start] == ord("c")
    p = start + 1 + 16
    assert blob[p] in (ord("s"), ord("t"))
    n = int.from_bytes(blob[p + 1:p + 5], "little")
    p = p + 5 + n
    assert blob[p] == ord("(")
    assert int.from_bytes(blob[p + 1:p + 5], "little") >= 1
    q = p + 5
    assert blob[q] == ord("N"), hex(blob[q])
    out = bytearray(blob)
    out[q] = ord("F")
    return bytes(out)


def main():
    npk, out = sys.argv[1:3]
    d = open(npk, "rb").read()
    entries = read_index(d)
    fr = FastRotor(open(KEY_FILE, encoding="latin-1").read(), max(x[2] for x in entries) + 65536)
    wanted = {path: (fn, off, old, new, flip) for path, fn, off, old, new, flip in PATCHES}
    found = 0
    for e in entries:
        try:
            code = reverse_string(zlib.decompress(fr.decrypt(d[e[1]:e[1] + e[2]])))
            top = Reader(code).obj()
        except Exception:
            continue
        path = top.filename.replace(b"\\", b"/")
        spec = next((wanted[key] for key in wanted if path.endswith(key)), None)
        if spec is None:
            continue
        fn_name, off, old, newb, flip_none = spec
        fn = [c for c in top.walk() if c.name == fn_name]
        assert len(fn) == 1, (path, len(fn))
        co = fn[0].code
        assert co[off:off + 3] == old, (path, co[off:off + 3].hex())
        if flip_none:
            assert fn[0].consts[0] is None and b"\x65\x00\x00" not in co
        r = Reader(code)
        r.obj()
        spans = [(o, n) for o, n, t in r.spans if n == len(co) and xs(code[o:o + n]) == co]
        assert len(spans) == 1, spans
        o, n = spans[0]
        new_co = co[:off] + newb + co[off + 3:]
        buf = bytearray(code)
        buf[o:o + n] = xs(new_co)
        new = bytes(buf)
        if flip_none:
            new = flip_unused_none(new, fn_name)
        chk = [c for c in Reader(new).obj().walk() if c.name == fn_name][0]
        assert chk.code == new_co
        if flip_none:
            assert chk.consts[0] is False
        enc = fr.encrypt(zlib.compress(unreverse_string(new), 9))
        assert reverse_string(zlib.decompress(fr.decrypt(enc))) == new
        rel = path.decode("latin-1").rsplit(".", 1)[0] + ".nxs"
        dst = os.path.join(out, "nxs", rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, "wb").write(enc)
        print("wrote", dst)
        found += 1
        if found == len(PATCHES):
            break
    if found != len(PATCHES):
        raise SystemExit("patched %s of %s modules" % (found, len(PATCHES)))


if __name__ == "__main__":
    main()

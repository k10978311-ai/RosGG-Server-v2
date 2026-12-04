"""Log in from the title screen by itself, so RoS Launcher PLAY goes straight to the lobby.

    python -I patch_auto_login.py <script.npk> <out dir> [--with-hidden-buttons]

The launcher signs the player in, reserves the account for this device
(POST /api/v1/players/me/game-launch) and opens the game. Without this patch the player still
has to tap PLAY on the game's own title screen.

The original client already has an auto-enter path, used by its debug switch
EnableAutoEnterFuben. At the end of ui/UILogin.on_enter:

    if switches.EnableAutoEnterFuben:          # LOAD_GLOBAL switches, LOAD_ATTR, POP_JUMP_IF_FALSE
        self.startLogin()

The three instructions of the condition (9 bytes; the load pushes one value and the jump pops it,
so the stack stays balanced) become JUMP_FORWARD 0 no-ops, like patch_hide_login_buttons.py.
startLogin() is the same call the PLAY button ends in (it does the channel login itself and is
guarded by self._loginStarted). Only this one check changes; the switch itself is untouched.

Side effect: every time the title screen opens (also after logging out or being kicked), the
client logs in again by itself.

--with-hidden-buttons also applies patch_hide_login_buttons.py's UILogin change, because both
patches write ui/UILogin.nxs and the device can only hold one copy.

Output: <out>/ui/UILogin.nxs, a loose override for the device's files/netease/h45na/script/
folder (docs/CLIENT_DECOMPILE.md). Undo: delete that file.
"""
import os
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from npk_decrypt import FastRotor, KEY_FILE, read_index, reverse_string, unreverse_string  # noqa: E402
from patch_hide_login_buttons import NOP, PATCHES as HIDE_PATCHES, patch_module  # noqa: E402

UILOGIN_SIGN = 0xC6A16D1C
MODULE = "ui/UILogin.py"
# LOAD_GLOBAL switches (5), LOAD_ATTR EnableAutoEnterFuben (55), POP_JUMP_IF_FALSE 643
AUTO_ENTER = (UILOGIN_SIGN, MODULE, b"on_enter", None, bytes.fromhex("9b0500 603700 948302"), NOP * 3)


def find_offset(code, func, old):
    from neox_marshal import Reader
    found = [c for c in Reader(code).obj().walk() if c.name == func]
    assert len(found) == 1, (func, len(found))
    names = found[0].names
    assert names[5] == b"switches" and names[55] == b"EnableAutoEnterFuben", (names[5], names[55])
    assert found[0].code.count(old) == 1, "auto-enter check not found exactly once"
    return found[0].code.index(old)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    npk, out = sys.argv[1:3]
    with_hidden = "--with-hidden-buttons" in sys.argv[3:]
    d = open(npk, "rb").read()
    entries = read_index(d)
    fr = FastRotor(open(KEY_FILE, encoding="latin-1").read(), max(x[2] for x in entries) + 65536)
    e = next(x for x in entries if x[0] == UILOGIN_SIGN)
    code = reverse_string(zlib.decompress(fr.decrypt(d[e[1]:e[1] + e[2]])))

    _sign, module, func, _off, old, rep = AUTO_ENTER
    code = patch_module(code, module, func, find_offset(code, func, old), old, rep)
    if with_hidden:
        for sign, mod, fn, off, o, r in HIDE_PATCHES:
            if sign == UILOGIN_SIGN:
                code = patch_module(code, mod, fn, off, o, r)

    enc = fr.encrypt(zlib.compress(unreverse_string(code), 9))
    assert reverse_string(zlib.decompress(fr.decrypt(enc))) == code
    dst = os.path.join(out, "ui", "UILogin.nxs")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(enc)
    print("wrote", dst)


if __name__ == "__main__":
    main()

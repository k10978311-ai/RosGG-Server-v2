"""Hide the login screen's "PC LOGIN", "Follow Us on Facebook" and "ACCOUNT" buttons.

    python -I patch_hide_login_buttons.py <script.npk> <out dir>

Community builds are installed and logged in through the RoS Launcher, so the login screen does
not need the PC QR login, the Facebook link or the NetEase account center.

Every button already has a hide branch in the original client; the patch only removes the
condition in front of it, or makes the "show" branch hide too (NeoX-remapped opcodes, decoded by hand):

ui/UILanguageBtn._get_ui  ("PC LOGIN" = top_right/btn_scan, QR scan for PC login)
    self.scan_btn = self.get_widget_by_path('top_right/btn_scan')
    if Globals.isWin32 or Globals.isMac:        # offset 43, 18 bytes
        self.scan_btn.setVisible(False)

ui/UIFollowonFacebook.on_enter  ("Follow Us on Facebook")
    if self.isVIRemoveEn():                     # offset 26, 9 bytes
        self.get_widget_by_path('follow_facebook').setVisible(False)

ui/UILogin.refreshChannelLoginState  ("ACCOUNT" = RightUpAnchor/user_center/UserCenterBtn)
    if client_utils.canOpenUserCenter():
        self.uiUserCenter.setVisible(True)      # offset 133: LOAD_GLOBAL True (name 17)
    else:
        self.uiUserCenter.setVisible(False)
  This is the only place UILogin shows it. In-game Settings keep their own account entry.

The first two conditions (each pushes and pops its own values, so the stack stays balanced)
become `JUMP_FORWARD 0` no-ops (0x84 00 00), the same trick as patch_month_supplement.py; the
third loads the name False (8) instead of True (17). Same length, so the marshal layout and every
jump target are untouched.

Output: <out>/ui/UILanguageBtn.nxs, <out>/ui/UIFollowonFacebook.nxs and <out>/ui/UILogin.nxs,
loose overrides for the device's files/netease/h45na/script/ folder (docs/CLIENT_DECOMPILE.md).
Undo: delete those files.
"""
import os
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from neox_marshal import Reader, xs  # noqa: E402
from npk_decrypt import FastRotor, KEY_FILE, read_index, reverse_string, unreverse_string  # noqa: E402

NOP = bytes.fromhex("840000")          # JUMP_FORWARD 0

# (npk sign, module path, function, offset, original bytes, replacement bytes)
PATCHES = [
    (0x68DDCC51, "ui/UILanguageBtn.py", b"_get_ui", 43,
     # LOAD_GLOBAL Globals, LOAD_ATTR isWin32, POP_JUMP_IF_TRUE 61,
     # LOAD_GLOBAL Globals, LOAD_ATTR isMac,   POP_JUMP_IF_FALSE 77
     bytes.fromhex("9b0600 600700 6e3d00 9b0600 600800 944d00"), NOP * 6),
    (0x1BC412BE, "ui/UIFollowonFacebook.py", b"on_enter", 26,
     # self.isVIRemoveEn (LOAD_SELF_ATTR 4), CALL_FUNCTION 0, POP_JUMP_IF_FALSE 57
     bytes.fromhex("a00400 830000 943900"), NOP * 3),
    (0xC6A16D1C, "ui/UILogin.py", b"refreshChannelLoginState", 133,
     # LOAD_GLOBAL True (17) -> LOAD_GLOBAL False (8)
     bytes.fromhex("9b1100"), bytes.fromhex("9b0800")),
]


def patch_module(code, module, func, off, old, rep):
    reader = Reader(code)
    top = reader.obj()
    assert top.filename.replace(b"\\", b"/").endswith(module.encode()), top.filename
    found = [c for c in top.walk() if c.name == func]
    assert len(found) == 1, (module, func, len(found))
    co = found[0].code
    assert co[off:off + len(old)] == old, (module, co[off:off + len(old)].hex())
    assert len(rep) == len(old)
    new_co = co[:off] + rep + co[off + len(old):]
    assert len(new_co) == len(co)
    spans = [(o, n) for o, n, _t in reader.spans if n == len(co) and xs(code[o:o + n]) == co]
    assert len(spans) == 1, (module, spans)
    o, n = spans[0]
    buf = bytearray(code)
    buf[o:o + n] = xs(new_co)
    new = bytes(buf)
    chk = [c for c in Reader(new).obj().walk() if c.name == func]
    assert len(chk) == 1 and chk[0].code == new_co
    return new


def main():
    npk, out = sys.argv[1:3]
    d = open(npk, "rb").read()
    entries = read_index(d)
    fr = FastRotor(open(KEY_FILE, encoding="latin-1").read(), max(x[2] for x in entries) + 65536)
    for sign, module, func, off, old, rep in PATCHES:
        e = next(x for x in entries if x[0] == sign)
        code = reverse_string(zlib.decompress(fr.decrypt(d[e[1]:e[1] + e[2]])))
        new = patch_module(code, module, func, off, old, rep)
        enc = fr.encrypt(zlib.compress(unreverse_string(new), 9))
        assert reverse_string(zlib.decompress(fr.decrypt(enc))) == new
        dst = os.path.join(out, module[:-3] + ".nxs")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as f:
            f.write(enc)
        print("wrote", dst)


if __name__ == "__main__":
    main()

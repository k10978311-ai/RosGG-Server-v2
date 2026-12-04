"""Athlete base-method wire codec: message ids, argument reader, and the game clock.

Message ids (fitted on logged traffic, every sample's argument sizes match its .def types):
the client's exposed base-method table has 1191 entries (extract/athlete_base_exposed.json,
read from client memory). Index i < 57 is sent as msg 0xC0 + i. Larger indices are sent as
msg 0xF9 + (k >> 8) followed by one sub byte k & 0xff, where k = i - 57.
"""
import json
import os
import pickle
import struct
import time

from . import bwdefs

from core.paths import EXTRACT_DIR

_EXTRACT = os.fspath(EXTRACT_DIR)

# Game clock. The client's date-gated data ends in 2022 (season 21: 2022.03.16-05.24, last
# monthly Supreme box until 2022.12.30), so a real 2026 clock shows "LEFT -1640 days" and blank
# boxes. Every timestamp sent to the client uses this clock: GAME_DATE (UTC), advancing in real
# time from server start. GAME_DATE=real uses the real clock.
_START = time.time()


def game_now():
    spec = os.environ.get("GAME_DATE", "2022-04-20 12:00:00")
    if spec == "real":
        return time.time()
    import calendar
    base = calendar.timegm(time.strptime(spec, "%Y-%m-%d %H:%M:%S"))
    return base + (time.time() - _START)


DIRECT = 57
_names = None
_args = None


def _load_names():
    global _names, _args
    if _names is None:
        with open(os.path.join(_EXTRACT, "athlete_base_exposed.json"), encoding="utf-8") as f:
            _names = json.load(f)["names"]
        _args = {m[0]: m[1] for m in bwdefs.shared().methods("Athlete", "BaseMethods")}
    return _names


def decode(msgid, payload):
    """(name, arg bytes) for one Athlete base call, or None if msgid is not one."""
    names = _load_names()
    if 0xC0 <= msgid < 0xC0 + DIRECT:
        idx, args = msgid - 0xC0, payload
    elif 0xC0 + DIRECT <= msgid <= 0xFD and payload:
        idx, args = DIRECT + ((msgid - (0xC0 + DIRECT)) << 8) + payload[0], payload[1:]
    else:
        return None
    if idx >= len(names):
        return None
    return names[idx], args


def encode_call(name, args=b""):
    """Inverse of decode (used by tests)."""
    idx = _load_names().index(name)
    if idx < DIRECT:
        return 0xC0 + idx, args
    k = idx - DIRECT
    return 0xC0 + DIRECT + (k >> 8), bytes([k & 0xFF]) + args


class Reader:
    """Read BigWorld-encoded arguments in order."""

    def __init__(self, data):
        self.b, self.i = data, 0

    def _fixed(self, fmt):
        v = struct.unpack_from(fmt, self.b, self.i)[0]
        self.i += struct.calcsize(fmt)
        return v

    def i8(self):
        return self._fixed("<b")

    def i16(self):
        return self._fixed("<h")

    def i32(self):
        return self._fixed("<i")

    def u64(self):
        return self._fixed("<Q")

    def u32(self):
        return self._fixed("<I")

    def blob(self):
        n = self.b[self.i]
        self.i += 1
        if n == 0xFF:
            n = int.from_bytes(self.b[self.i:self.i + 3], "little")
            self.i += 3
        v = self.b[self.i:self.i + n]
        self.i += n
        return v

    def string(self):
        return self.blob().decode("utf-8", errors="replace")

    def i32_array(self):
        return [self.i32() for _ in range(self.u32())]


def blob(b):
    if isinstance(b, str):
        b = b.encode()
    if len(b) < 255:
        return bytes([len(b)]) + b
    return b"\xff" + struct.pack("<I", len(b))[:3] + b


def py(obj):
    return blob(pickle.dumps(obj, protocol=2))

"""Missing or duplicate entity ids seen on the outbound stream.

Create framing is enterAoI (0x0b) followed by a 4-byte id. leaveAoI is 0x0f with a var16 id.
A wrong guess is recorded as a count, not applied back onto the match.
"""

from __future__ import annotations

import struct

ENTER = 0x0B
LEAVE = 0x0F


class EntityValidator:
    def __init__(self):
        self.created = []
        self.left = []

    def note_out(self, body: bytes):
        data = bytes(body or b"")
        if not data:
            return
        if data[0] == ENTER and len(data) >= 5:
            eid = struct.unpack_from("<I", data, 1)[0]
            self.created.append(int(eid))
        if len(data) >= 7 and data[0] == LEAVE:
            ln = struct.unpack_from("<H", data, 1)[0]
            if ln >= 4 and len(data) >= 3 + 4:
                eid = struct.unpack_from("<I", data, 3)[0]
                self.left.append(int(eid))

    def check(self, session):
        issues = []
        ids = []
        space = getattr(session, "space_module", None)
        if space is not None and getattr(space, "created", False):
            ids.append(int(getattr(space, "space_id", 0) or 0))
        plane = getattr(session, "plane_module", None)
        if plane is not None and getattr(plane, "created", False):
            ids.append(int(getattr(plane, "plane_id", 0) or 0))
        bots = getattr(session, "bots_module", None)
        if bots is not None:
            ids.extend(int(i) for i in (getattr(bots, "bot_ids", None) or []))
        dupes = sorted({i for i in ids if i and ids.count(i) > 1})
        if dupes:
            issues.append("duplicate entity ids %s" % dupes)
        return issues

    def unreleased(self, session):
        created = [i for i in self.created if i]
        left = set(self.left)
        stuck = [i for i in created if i not in left]
        if not stuck:
            return []
        return ["%d created ids had no leaveAoI before close" % len(stuck)]

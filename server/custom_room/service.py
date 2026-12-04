"""Facade used by the mode tests. The Athlete wire uses ``gameplay.custom_room``.

Both paths share that room table. Ranked rewards stay off. Fearless Fiord is refused
because it has no verified battle map id.
"""

from dataclasses import dataclass

import gameplay.custom_room as rooms


@dataclass(frozen=True)
class StartPlan:
    map_id: int = 700
    ranked_rewards: bool = False


def reset() -> None:
    rooms.reset()


def room_of_host(gid: int):
    for room in rooms._ROOMS.values():
        if room.host == int(gid) and room.state != "closed":
            return room
    return None


def open_room(host_gid: int, name: str, password: str = "",
              mode_id: str = "custom_room", map_key: str = "700"):
    if str(map_key) not in ("700", "ghillie_island"):
        return None
    previous = room_of_host(host_gid)
    if previous is not None:
        previous.state = "closed"
        rooms._ROOMS.pop(previous.room_idx, None)
    host = rooms.Member(int(host_gid), None, "Host", "")
    room = rooms.Room(host, name or "Room", password or "", 4)
    room.members[int(host_gid)].role = "prepare"
    room.ranked_rewards = False
    room.id = room.room_idx
    room.mode_id = mode_id
    rooms._ROOMS[room.room_idx] = room
    return room


def _reason_text(args: bytes) -> str:
    if not args:
        return "room not found"
    size = args[0]
    text = args[1:1 + size].decode("utf-8", errors="replace")
    return {
        "BAD_PASSWORD": "bad password",
        "ROOM_NOT_FOUND": "room not found",
        "BANNED": "banned",
        "FULL": "room full",
        "ALREADY_STARTED": "room not found",
    }.get(text, text)


class _Reader:
    def __init__(self, host_gid: int, password: str):
        from protocol.codecs.athlete import blob

        self.b = __import__("struct").pack("<Q", int(host_gid)) + blob(password or "")
        self.i = 0

    def u64(self):
        import struct

        value = struct.unpack_from("<Q", self.b, self.i)[0]
        self.i += 8
        return value

    def string(self):
        size = self.b[self.i]
        self.i += 1
        text = self.b[self.i:self.i + size]
        self.i += size
        return text.decode("utf-8", errors="replace")


def join_room(host_gid: int, gid: int, password: str):
    seen = {}

    def call(name, args):
        seen["name"] = name
        seen["args"] = args
        return b""

    rooms.handle(
        "joinDtsCustomGame", _Reader(host_gid, password),
        gid=int(gid), nickname="Player", addr=None, call=call, national_flag="",
    )
    if seen.get("name") == "onJoinDtsCustomGameFailure":
        return None, _reason_text(seen.get("args") or b"")
    room = rooms._room_of(int(gid))
    if room is not None:
        room.ranked_rewards = False
    return room, ""


def set_ready(gid: int, ready: bool) -> bool:
    room = rooms._room_of(int(gid))
    if room is None or room.state != "configure":
        return False
    member = room.members.get(int(gid))
    if member is None:
        return False
    member.role = "prepare" if ready else "free"
    if not ready:
        member.team = None
        member.slot = None
    return True


def enter_room(host_gid: int) -> StartPlan | None:
    room = room_of_host(host_gid)
    if room is None:
        return None

    def call(name, args):
        return b"\x01"

    body = rooms._start(call, None, None, room, int(host_gid))
    if not body:
        return None
    room.ranked_rewards = False
    return StartPlan()


def close_room(host_gid: int) -> bool:
    room = room_of_host(host_gid)
    if room is None or room.host != int(host_gid):
        return False
    room.state = "closed"
    rooms._ROOMS.pop(room.room_idx, None)
    return True

"""Custom rooms for Athlete methods in build 1.610637.617289.

Wire layouts come from the entity defs:

- ``createDtsCustomGame`` arguments and ``DTS_CUSTOM_ROOM_INFO_FOR_CLIENT``
- ``DTS_CUSTOM_CLIENT_ROOM_INFO`` for the room list
- ``onJoinDtsCustomGameFailure(STRING)`` when a join is refused

``onJoinDtsCustomGame`` is a PYTHON argument whose dict keys were not captured.
A successful join therefore sends ``onCreateDtsCustomGame`` with the same
fixed dict the host already receives, which is the layout the def names.
Custom rooms do not enter the public matchmaking queue and do not grant ranked
records. The battle they start is the existing map 700 engine.
"""

from __future__ import annotations

import json
import struct
import time

from gameplay.maps import resolve_playable_map
from gameplay.platform import expansion_enabled, snapshot_path

REQUESTS = frozenset((
    "createDtsCustomGame",
    "joinDtsCustomGame",
    "enterDtsCustomGame",
    "removeDtsCustomRoom",
    "requestRoomListInfo",
    "requestRoomCountInfo",
    "requestSearchRoom",
    "modifyCustomRoomParams",
    "moveFreeItemToPrepare",
    "movePrepareItemToFree",
    "moveNormalFreeItemToPrepare",
    "moveNormalPrepareItemToFree",
    "moveNormalFreeItemToPrepareFixedPoint",
    "moveOBFreeItemToPrepareFixedPoint",
    "movePrepareItemToWatch",
    "moveFreeItemToWatch",
    "moveWatchItemToFree",
    "moveNormalWatchItemToFree",
    "moveOBWatchItemToPrepareFixedPoint",
    "moveNormalWatchItemToPrepareFixedPoint",
    "hideOBRoomTips",
    "hideNormalRoomTips",
    "removePlayerFromRoom",
    "removeNormalPlayerFromRoom",
    "changeLockMoveState",
    "requestCustomRoomScoreConfigID",
    "requestSetCustomRoomScoreConfigID",
    "banPlayerFromCustomRoom",
    "reportCustomRoomHost",
    "requestRoomPassWord",
    "checkPlayerHasDownloadedMap",
    "gmRequestPlayerJoinCustomGame",
    "gmSendInviteMail",
))

MAX_MEMBERS = 100
ABANDON_SECONDS = 1800.0
COUNTDOWN_SECONDS = 5.0
PAGE_SIZE = 20
_TEAM_SIZES = (1, 2, 4, 5)
_KNOWN_UNPLAYABLE = {701, 702, 703, 710, 722, 800}

_ROOMS: dict[int, "Room"] = {}
_NEXT = [1001]


def reset() -> None:
    _ROOMS.clear()
    _NEXT[0] = 1001


class Member:
    def __init__(self, gid: int, addr, name: str, flag: str):
        self.gid = int(gid)
        self.addr = addr
        self.name = name or "Player"
        self.flag = flag or ""
        self.role = "free"          # free, prepare, watch
        self.team = None
        self.slot = None
        self.in_battle = False
        self.needs_restore = False


class Room:
    def __init__(self, host: Member, name: str, password: str, team_size: int):
        self.room_idx = _NEXT[0]
        _NEXT[0] += 1
        self.host = int(host.gid)
        self.name = name or ("%s's Room" % host.name)
        self.password = password or ""
        self.team_size = team_size if team_size in _TEAM_SIZES else 1
        # The room UI reads getBattleGroundParamData(mapTypeID).MAP_MODE_PARAM.
        # Map group 1 is the hall selector, and that lookup returns None, which
        # freezes the room on getTeamShowSize. The param table key is 700.
        self.map_type_id = 700
        self.battle_map_id = resolve_playable_map(700)
        self.min_players = 1
        self.lock_move = False
        self.state = "configure"     # configure, battle, closed
        self.members: dict[int, Member] = {host.gid: host}
        self.banned: set[int] = set()
        self.invited: set[int] = set()
        self.score_config_id = 0
        self.reports: list[dict] = []
        self.hide_ob_tips = False
        self.hide_normal_tips = False
        self.created = time.time()
        self.touched = self.created
        self.raw_create = {}

    def touch(self) -> None:
        self.touched = time.time()

    def players(self) -> list[Member]:
        return [member for member in self.members.values() if member.role != "watch"]

    def full(self) -> bool:
        return len(self.members) >= MAX_MEMBERS


def _blob(text: str) -> bytes:
    from protocol.codecs.athlete import blob

    return blob(text.encode("utf-8"))


def _py(obj) -> bytes:
    from protocol.codecs.athlete import py

    return py(obj)


def _member_bytes(member: Member) -> bytes:
    return _blob(member.name) + struct.pack("<Q", member.gid) + _blob(member.flag)


def _array(members: list[Member]) -> bytes:
    return struct.pack("<I", len(members)) + b"".join(_member_bytes(member) for member in members)


def encode_room_info(room: Room) -> bytes:
    """DTS_CUSTOM_ROOM_INFO_FOR_CLIENT in def order."""
    host = room.members.get(room.host)
    flag = host.flag if host is not None else ""
    name = host.name if host is not None else ""
    prepare = [member for member in room.members.values() if member.role == "prepare"]
    watch = [member for member in room.members.values() if member.role == "watch"]
    free = [member for member in room.members.values() if member.role == "free"]
    # The playing list is the fixed-dict members array. Free players stay in it too
    # so the client can show everyone who has joined. teamInfo carries the slots.
    everyone = free + prepare
    teams: dict[str, list[int]] = {}
    for member in prepare:
        if member.team is None:
            continue
        teams.setdefault(str(int(member.team)), []).append(int(member.gid))
    return (
        _blob(room.name)
        + _blob(name)
        + _blob(flag)
        + struct.pack("<Q", int(room.host))
        + bytes([1 if room.password else 0])
        + struct.pack("<iii", int(room.room_idx), int(room.team_size), int(room.min_players))
        + _array(everyone)
        + _py(teams)
        + bytes([1 if room.lock_move else 0])
        + _array(watch)
        + struct.pack("<i", int(room.map_type_id))
        + bytes([0])
    )


def encode_list_row(room: Room) -> bytes:
    """DTS_CUSTOM_CLIENT_ROOM_INFO in def order."""
    host = room.members.get(room.host)
    return (
        _blob(room.name)
        + _blob(host.name if host else "")
        + struct.pack("<Q", int(room.host))
        + bytes([1 if room.password else 0])
        + struct.pack("<iii", int(room.room_idx), int(room.team_size), 1 if room.full() else 0)
        + struct.pack("<i", int(room.map_type_id))
        + bytes([0])
        + struct.pack("<i", int(room.room_idx))
    )


def _room_of(gid: int) -> Room | None:
    for room in _ROOMS.values():
        if int(gid) in room.members and room.state != "closed":
            return room
    return None


def _by_addr(addr):
    for room in _ROOMS.values():
        if room.state == "closed":
            continue
        for member in room.members.values():
            if member.addr == addr:
                return room, member
    return None, None


def _find_join_target(gid_or_idx: int) -> Room | None:
    for room in _ROOMS.values():
        if room.state == "closed":
            continue
        if room.host == int(gid_or_idx):
            return room
    value = int(gid_or_idx)
    if 0 < value <= 0x7FFFFFFF:
        room = _ROOMS.get(value)
        if room is not None and room.state != "closed":
            return room
    return None


def _publish() -> None:
    try:
        path = snapshot_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"rooms": snapshot(), "at": time.time()}, indent=2), encoding="utf-8")
    except Exception:
        return


def snapshot() -> list[dict]:
    rows = []
    for room in _ROOMS.values():
        if room.state == "closed":
            continue
        rows.append({
            "room_idx": room.room_idx,
            "name": room.name,
            "host": room.host,
            "state": room.state,
            "team_size": room.team_size,
            "map_type_id": room.map_type_id,
            "battle_map_id": room.battle_map_id,
            "need_password": bool(room.password),
            "members": [
                {"gid": member.gid, "name": member.name, "role": member.role, "team": member.team, "slot": member.slot,
                 "in_battle": member.in_battle}
                for member in room.members.values()
            ],
            "banned": sorted(room.banned),
            "grant_ranked": False,
        })
    return rows


def sweep(now: float | None = None) -> None:
    moment = time.time() if now is None else float(now)
    stale = []
    for idx, room in _ROOMS.items():
        if room.state == "closed":
            stale.append(idx)
            continue
        if room.state != "battle" and moment - room.touched > ABANDON_SECONDS:
            stale.append(idx)
        elif not room.members:
            stale.append(idx)
    for idx in stale:
        _ROOMS.pop(idx, None)


def _failure(call, reason: str) -> bytes:
    return call("onJoinDtsCustomGameFailure", _blob(reason))


def _refresh(call, push, room: Room, requester: int) -> bytes:
    body = call("onCreateDtsCustomGame", encode_room_info(room))
    if push is not None:
        for gid in room.members:
            if gid != requester:
                push(gid, body)
    room.touch()
    _publish()
    return body


def _take_team_size(values: list[int]) -> int:
    hits = [value for value in values if value in _TEAM_SIZES]
    if len(set(hits)) == 1:
        return hits[0]
    return 1


def _read_create(rd) -> dict:
    """Parse createDtsCustomGame. A short payload falls back to an empty room description."""
    params = []
    try:
        for _ in range(16):
            params.append(struct.unpack_from("<f", rd.b, rd.i)[0])
            rd.i += 4
        observe = rd.i32()
        poison = rd.i8()
        name = rd.string()
        first_int = rd.i32()
        password = rd.string()
        second_int = rd.i32()
        flags = [rd.i8() for _ in range(4)]
        tail = [rd.i32() for _ in range(3)]
    except Exception:
        return {"name": "", "password": "", "team_size": 1, "params": [], "raw_ints": []}
    ints = [first_int, second_int, *tail]
    return {
        "name": name,
        "password": password,
        "team_size": _take_team_size(ints),
        "params": params,
        "observe": observe,
        "poison": poison,
        "flags": flags,
        "raw_ints": ints,
    }


def _move_role(room: Room, member: Member, role: str, team=None, slot=None) -> bool:
    if room.lock_move and member.gid != room.host:
        return False
    if role == "prepare" and team is not None:
        team = int(team)
        slot = int(slot)
        if slot < 0 or slot >= room.team_size or team < 0:
            return False
        for other in room.members.values():
            if other is not member and other.role == "prepare" and other.team == team and other.slot == slot:
                return False
        member.team = team
        member.slot = slot
    if role != "prepare":
        member.team = None
        member.slot = None
    member.role = role
    return True


def handle(name, rd, *, gid, nickname, addr, call, push=None, schedule=None, national_flag=""):
    """Reply bytes for a custom-room request, or None when ``name`` is not one of them."""
    if name not in REQUESTS:
        return None
    sweep()
    gid = int(gid)
    if name == "createDtsCustomGame":
        parsed = _read_create(rd)
        existing = _room_of(gid)
        if existing is not None and existing.host == gid and existing.state == "configure":
            if parsed["name"]:
                existing.name = parsed["name"]
            existing.password = parsed["password"]
            existing.team_size = parsed["team_size"]
            existing.touch()
            return _refresh(call, push, existing, gid)
        if existing is not None and existing.host == gid:
            return _refresh(call, push, existing, gid)
        if existing is not None:
            existing.members.pop(gid, None)
        host = Member(gid, addr, nickname, national_flag)
        room = Room(host, parsed["name"], parsed["password"], parsed["team_size"])
        room.raw_create = {key: parsed[key] for key in ("params", "raw_ints") if key in parsed}
        _ROOMS[room.room_idx] = room
        print("      [CUSTOM] room %s created by %s team %s" % (room.room_idx, gid, room.team_size))
        return _refresh(call, push, room, gid)

    if name == "requestRoomListInfo":
        page = rd.i32() if rd.i + 4 <= len(rd.b) else 0
        visible = [room for room in _ROOMS.values() if room.state == "configure"]
        start = max(0, int(page)) * PAGE_SIZE
        chunk = visible[start:start + PAGE_SIZE]
        body = struct.pack("<I", len(chunk)) + b"".join(encode_list_row(room) for room in chunk)
        reply = call("onRequestRoomListInfo", body + struct.pack("<i", int(page)))
        return reply + _restore(call, gid)

    if name == "requestRoomCountInfo":
        waiting = sum(1 for room in _ROOMS.values() if room.state == "configure")
        battling = sum(1 for room in _ROOMS.values() if room.state == "battle")
        # Three INT32 population counters. The client labels for the three fields were not in the def.
        reply = call("onRequestRoomCountInfo", struct.pack("<iii", waiting + battling, waiting, battling))
        return reply + _restore(call, gid)

    if name == "requestSearchRoom":
        wanted = rd.i32() if rd.i + 4 <= len(rd.b) else 0
        found = [room for room in _ROOMS.values() if room.room_idx == int(wanted) and room.state != "closed"]
        body = struct.pack("<I", len(found)) + b"".join(encode_list_row(room) for room in found)
        return call("onRequestRoomListInfo", body + struct.pack("<i", int(wanted)))

    if name == "joinDtsCustomGame":
        target = rd.u64()
        password = rd.string() if rd.i < len(rd.b) else ""
        room = _find_join_target(target)
        if room is None:
            return _failure(call, "ROOM_NOT_FOUND")
        if gid in room.banned:
            return _failure(call, "BANNED")
        if room.state != "configure":
            return _failure(call, "ALREADY_STARTED")
        if room.password and password != room.password and gid not in room.invited and gid != room.host:
            return _failure(call, "BAD_PASSWORD")
        if gid not in room.members and room.full():
            return _failure(call, "FULL")
        member = room.members.get(gid) or Member(gid, addr, nickname, national_flag)
        member.addr = addr
        member.name = nickname or member.name
        member.flag = national_flag or member.flag
        room.members[gid] = member
        room.invited.discard(gid)
        print("      [CUSTOM] %s joined room %s" % (gid, room.room_idx))
        return _refresh(call, push, room, gid)

    room = _room_of(gid)
    if name == "checkPlayerHasDownloadedMap":
        other = rd.u64() if rd.i + 8 <= len(rd.b) else gid
        label = rd.string() if rd.i < len(rd.b) else ""
        first = rd.i32() if rd.i + 4 <= len(rd.b) else 0
        second = rd.i32() if rd.i + 4 <= len(rd.b) else 0
        blocked = first in _KNOWN_UNPLAYABLE or second in _KNOWN_UNPLAYABLE
        flag = 0 if blocked else 1
        return call(
            "onCheckPlayerHasDownloadedMap",
            bytes([flag]) + struct.pack("<Q", int(other)) + _blob(label) + struct.pack("<ii", int(first), int(second)),
        )

    if room is None:
        return b""
    member = room.members.get(gid)
    if member is None:
        return b""
    member.addr = addr

    if name == "removeDtsCustomRoom":
        if room.host != gid:
            return b""
        room.state = "closed"
        body = call("onQuitCustomRoom", b"")
        if push is not None:
            for other in list(room.members):
                if other != gid:
                    push(other, body)
        _ROOMS.pop(room.room_idx, None)
        _publish()
        return body

    if name == "removeNormalPlayerFromRoom":
        return _leave(call, push, room, gid)

    if name == "removePlayerFromRoom":
        if room.host != gid:
            return b""
        target = rd.u64()
        if target == gid or target not in room.members:
            return b""
        return _leave(call, push, room, int(target), requester=gid)

    if name == "banPlayerFromCustomRoom":
        if room.host != gid:
            return b""
        target = rd.u64()
        if target == gid:
            return b""
        room.banned.add(int(target))
        if target in room.members:
            return _leave(call, push, room, int(target), requester=gid)
        room.touch()
        _publish()
        return b""

    if name == "modifyCustomRoomParams":
        if room.host != gid or room.state != "configure":
            return b""
        new_name = rd.string()
        new_password = rd.string()
        raw = rd.i32() if rd.i + 4 <= len(rd.b) else 0
        if new_name:
            room.name = new_name
        room.password = new_password
        if raw in (2, 4, 5):
            room.team_size = raw
        renamed = call("onBroadCastRoomNameChange", _blob(room.name))
        if push is not None:
            for other in room.members:
                if other != gid:
                    push(other, renamed)
        return renamed + _refresh(call, push, room, gid)

    if name == "changeLockMoveState":
        if room.host != gid:
            return b""
        room.lock_move = not room.lock_move
        return _refresh(call, push, room, gid)

    if name == "requestCustomRoomScoreConfigID":
        return call("onRequestCustomRoomScoreConfigID", struct.pack("<i", int(room.score_config_id)))

    if name == "requestSetCustomRoomScoreConfigID":
        if room.host != gid:
            return b""
        room.score_config_id = rd.i32() if rd.i + 4 <= len(rd.b) else 0
        return call("onRequestCustomRoomScoreConfigID", struct.pack("<i", int(room.score_config_id)))

    if name == "requestRoomPassWord":
        shown = room.password if gid == room.host else ""
        # The four INT8 fields have no names in the def. They stay 0.
        return call("onRequestRoomPassWord", _blob(shown) + bytes(4))

    if name == "reportCustomRoomHost":
        kind = rd.i32() if rd.i + 4 <= len(rd.b) else 0
        text = rd.string() if rd.i < len(rd.b) else ""
        extra = rd.i32() if rd.i + 4 <= len(rd.b) else 0
        room.reports.append({"by": gid, "kind": int(kind), "text": text, "extra": int(extra), "at": time.time()})
        room.touch()
        return b""

    if name == "gmRequestPlayerJoinCustomGame":
        if room.host != gid or room.state != "configure":
            return b""
        target = rd.u64()
        if target not in room.banned:
            room.invited.add(int(target))
        room.touch()
        _publish()
        return b""

    if name == "gmSendInviteMail":
        if room.host != gid:
            return b""
        target = rd.u64()
        title = rd.string() if rd.i < len(rd.b) else ""
        body = rd.string() if rd.i < len(rd.b) else ""
        room.invited.add(int(target))
        room.reports.append({"invite": int(target), "title": title, "body": body, "at": time.time()})
        room.touch()
        return b""

    if name == "hideOBRoomTips":
        room.hide_ob_tips = True
        return call("onHideOBRoomTips", b"")

    if name == "hideNormalRoomTips":
        room.hide_normal_tips = True
        return call("onHideNormalRoomTips", b"")

    if name == "enterDtsCustomGame":
        return _start(call, push, schedule, room, gid)

    if room.state != "configure":
        return b""
    if name == "moveNormalFreeItemToPrepare":
        if not _move_role(room, member, "prepare"):
            return b""
        return _refresh(call, push, room, gid)
    if name == "moveNormalPrepareItemToFree":
        if not _move_role(room, member, "free"):
            return b""
        return _refresh(call, push, room, gid)
    if name in ("moveFreeItemToPrepare", "movePrepareItemToFree", "movePrepareItemToWatch",
                "moveFreeItemToWatch", "moveWatchItemToFree", "moveNormalWatchItemToFree"):
        target = rd.u64()
        if target != gid and room.host != gid:
            return b""
        person = room.members.get(int(target))
        if person is None:
            return b""
        role = {
            "moveFreeItemToPrepare": "prepare",
            "movePrepareItemToFree": "free",
            "movePrepareItemToWatch": "watch",
            "moveFreeItemToWatch": "watch",
            "moveWatchItemToFree": "free",
            "moveNormalWatchItemToFree": "free",
        }[name]
        if not _move_role(room, person, role):
            return b""
        return _refresh(call, push, room, gid)
    if name in ("moveNormalFreeItemToPrepareFixedPoint", "moveOBFreeItemToPrepareFixedPoint",
                "moveOBWatchItemToPrepareFixedPoint", "moveNormalWatchItemToPrepareFixedPoint"):
        target = rd.u64()
        team = rd.i32()
        slot = rd.i32()
        if target != gid and room.host != gid:
            return b""
        person = room.members.get(int(target))
        if person is None:
            return b""
        if not _move_role(room, person, "prepare", team, slot):
            return b""
        return _refresh(call, push, room, gid)
    return b""


def _restore(call, gid: int) -> bytes:
    room = _room_of(gid)
    if room is None:
        return b""
    member = room.members.get(gid)
    if member is None or not member.needs_restore:
        return b""
    member.needs_restore = False
    return call("onCreateDtsCustomGame", encode_room_info(room))


def _leave(call, push, room: Room, gid: int, requester: int | None = None) -> bytes:
    member = room.members.get(gid)
    if member is None:
        return b""
    if member.role == "watch":
        notice = call("onBroadcastRemovePlayerFromRoomInWatch", struct.pack("<Q", gid))
    elif member.role == "prepare":
        notice = call(
            "onBroadcastRemovePlayerFromRoomInPrepare",
            struct.pack("<i", int(member.team or 0)) + _blob(member.name) + struct.pack("<Q", gid),
        )
    else:
        notice = call("onBroadcastRemovePlayerFromRoomInFree", struct.pack("<Q", gid))
    room.members.pop(gid, None)
    if push is not None:
        for other in room.members:
            push(other, notice)
        if requester is not None and gid != requester:
            push(gid, call("onQuitCustomRoom", b""))
    if room.host == gid or not room.members:
        room.state = "closed"
        _ROOMS.pop(room.room_idx, None)
        gone = call("onQuitCustomRoom", b"")
        if push is not None:
            for other in list(room.members):
                push(other, gone)
        _publish()
        return notice + gone
    _publish()
    who = requester if requester is not None else gid
    return notice + _refresh(call, push, room, who)


def _start(call, push, schedule, room: Room, gid: int) -> bytes:
    if room.host != gid or room.state != "configure":
        return b""
    if not expansion_enabled("classic-br"):
        print("      [CUSTOM] room %s start refused: classic-br expansion is off" % room.room_idx)
        return b""
    players = room.players()
    if not players:
        return b""
    for member in players:
        if member.gid != gid and member.role != "prepare":
            print("      [CUSTOM] room %s start refused: %s is not ready" % (room.room_idx, member.gid))
            return b""
    host = room.members[gid]
    if host.role != "prepare":
        _move_role(room, host, "prepare")
    from gameplay.team_state import register

    groups: dict[int, list[int]] = {}
    for member in players:
        team_id = int(member.team) if member.team is not None else int(member.gid)
        groups.setdefault(team_id, []).append(member.gid)
    for team_id, gids in groups.items():
        if len(gids) > 1:
            register("custom:%s:%s" % (room.room_idx, team_id), gids)
    room.state = "battle"
    room.touch()
    body = call("onBroadCastCustomGameCountdownFive", b"")
    if push is not None:
        for other in room.members:
            if other != gid:
                push(other, body)
    for member in players:
        member.in_battle = True
        team_id = int(member.team) if member.team is not None else int(member.gid)
        mates = groups.get(team_id, [member.gid])
        ticket = {
            "queue": "custom",
            "map_id": room.battle_map_id,
            "team_size": room.team_size if len(mates) > 1 else 1,
            "team_id": team_id,
            "group_key": "custom:%s" % room.room_idx,
            "grant_ranked": False,
            "team_key": ("custom:%s:%s" % (room.room_idx, team_id)) if len(mates) > 1 else None,
            "fill_human_team": len(mates) > 1,
            "human_count": len(mates),
            "human_team_id": team_id,
            "team_gids": list(mates),
        }
        if schedule is not None and member.addr is not None:
            schedule(COUNTDOWN_SECONDS, member.addr, ticket)
    print("      [CUSTOM] room %s starting %s players on map %s" % (room.room_idx, len(players), room.battle_map_id))
    _publish()
    return body


def on_returned_to_lobby(addr) -> None:
    """A custom-room player left the battle. The room stays up for the next ready check."""
    room, member = _by_addr(addr)
    if room is None or member is None:
        return
    member.in_battle = False
    member.needs_restore = True
    member.role = "free"
    member.team = None
    member.slot = None
    if not any(person.in_battle for person in room.members.values()):
        room.state = "configure"
    room.touch()
    _publish()

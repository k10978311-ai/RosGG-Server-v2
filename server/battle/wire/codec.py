"""Battle flow for the original client: the space entity (safe zone), the plane, and the
countdown -> plane -> jump -> zone timeline.

ClientInterface wire ids are extract/message_map.txt seq - 21 (id 0 = authenticate):
  7 spaceData (var16), 9 createEntity (var16), 10 updateEntity (var16), 11 enterAoI (fixed 5),
  15 leaveAoI (var16), 0x58 detailedPosition (fixed 30), 0x59 forcedPosition (fixed 36).
Entity messages: 0x80 | index = client method (ros_server.client_method_ex),
0xC0 | index = property update (docs/ENTITY_PROPERTY_UPDATE_FORMAT.md; avatar verified live).

Verified createEntity layout (RO-056 / docs/CREATE_ENTITY_FRAMING.md): u32 id, u16 type,
3xf32 pos, 3xint8 packed yaw/pitch/roll, u8 flag=0, u8 compression=0, u8 mask_flag=1,
ceil(N/8) mask bytes, then OTHER/ALL_CLIENTS property values in list order.

Legacy experiment env switches (removed; do not reintroduce):
  CE_PROPS, CE_PREFIX — early property-stream experiments before the mask layout.
  CE_INDEX — toggled createEntity vs update property index lists.
  CE_DIR — alternate float32 direction packing (verified path is packed int8).
  CE_MASK / CE_ENTER_AOI — always-on verified defaults (mask + enterAoI).

The client reads the zone from Globals.spaceEntity, a BattleGroundSpace entity
(circleStage, whiteCircleCenter/Radius, blueCircle*), and the plane from the entity whose id is
the player's planeID (Plane: movePath, moveSpeed, inJumpArea).
"""
import json
import math
import pickle
import os
import struct

import protocol.codecs.bwdefs as bwdefs

from core.paths import EXTRACT_DIR, SERVER_ROOT

HERE = os.fspath(SERVER_ROOT)  # server package; client tables are EXTRACT_DIR

MSG_CREATE_ENTITY = 9
MSG_ENTER_AOI = 11
MSG_LEAVE_AOI = 15
MSG_FORCED_POSITION = 0x59
NO_ID_ALIAS = 0xFF

# DataDescription flags that are sent to a client (own or other), i.e. clientServer properties.
CLIENT_FLAGS = ("ALL_CLIENTS", "OTHER_CLIENTS", "OWN_CLIENT", "BASE_AND_CLIENT", "CELL_PUBLIC_AND_OWN")
OTHER_CLIENT_FLAGS = ("ALL_CLIENTS", "OTHER_CLIENTS")

_DEFS = None
_TYPES = None


def defs():
    global _DEFS
    if _DEFS is None:
        _DEFS = bwdefs.Defs()
    return _DEFS


def client_type(name):
    global _TYPES
    if _TYPES is None:
        _TYPES = json.load(open(os.path.join(os.fspath(EXTRACT_DIR), "client_entity_types.json")))
    return _TYPES.index(name)


def client_props(entity):
    """[(name, type, flags)] of the properties a client knows, in .def order (the index space
    of tagged property data and 0xC0 property updates)."""
    return [p[:3] for p in defs().properties(entity) if p[2] in CLIENT_FLAGS]


def other_client_props(entity):
    """The client's createEntity property list (docs/CREATE_ENTITY_FORMAT.md): .def parse order, a
    re-defined name keeps its FIRST position and takes its LAST definition (type and flags), then only
    ALL_CLIENTS / OTHER_CLIENTS. BattleGroundSpace = 92 entries, Plane = 8."""
    order, last = [], {}
    for p in defs().properties(entity):
        if p[0] not in last:
            order.append(p[0])
        last[p[0]] = p
    # Flag bit 1 (value 2) as the client tests it, so the aliases ALL_CLIENT / OTHER_CLIENT count too.
    # 2026-11-30: BattleGroundAvatar has four ALL_CLIENT properties (petType, petStyle, petId, hideflag at
    # 8-11); matching only the spelled-out names dropped them and shifted every later index by 4, which
    # is why the full / masked other-avatar createEntity desynced (PYTHON / Integer "Not enough data").
    return [last[n][:3] for n in order if _PF.get(last[n][2], 0) & 2]


def prop_index(entity, name):
    """Index in the createEntity OTHER/ALL_CLIENTS list (desc+0x88). For 0xC0 updates use
    update_prop_list instead (desc+0x70)."""
    for i, p in enumerate(other_client_props(entity)):
        if p[0] == name:
            return i
    raise KeyError(f"{entity}.{name} is not an ALL_CLIENTS/OTHER_CLIENTS property")


def _var16(msgid, payload):
    return bytes([msgid]) + struct.pack("<H", len(payload)) + payload


def enter_aoi(eid, alias=NO_ID_ALIAS):
    return bytes([MSG_ENTER_AOI]) + struct.pack("<IB", eid, alias)


def leave_aoi(eid):
    return _var16(MSG_LEAVE_AOI, struct.pack("<I", eid))


def _direction(yaw, pitch, roll):
    # PackedYawPitchRoll<false>: angle / pi * 128 as int8 (RO-056 verified).
    q = lambda a: max(-128, min(127, int(round(a / math.pi * 128))))
    return struct.pack("<3b", q(yaw), q(pitch), q(roll))


def prop_data(entity, values):
    """Bytes after the 3 direction bytes of createEntity (verified RO-056 layout):
    [flag u8 = 0][compression u8 = 0][mask flag u8 = 1][ceil(N/8) mask][selected values].
    Mask bit i set = property i uses the .def default (not on the stream)."""
    props = other_client_props(entity)
    names = [p[0] for p in props]
    for n in values:
        if n not in names:
            raise KeyError(f"{entity}.{n} is not an ALL_CLIENTS/OTHER_CLIENTS property")
    mask, body = bytearray((len(props) + 7) // 8), b""
    for i, (name, typ, flags) in enumerate(props):
        if name in values:
            body += values[name]
        else:
            mask[i >> 3] |= 1 << (i & 7)
    return bytes([0, 0, 1]) + bytes(mask) + body


def create_entity(eid, entity, pos=(0.0, 0.0, 0.0), direction=(0.0, 0.0, 0.0), values=None):
    """enterAoI + createEntity for a non-player entity (verified RO-056 framing)."""
    payload = (struct.pack("<IH", eid, client_type(entity)) + struct.pack("<3f", *pos)
               + _direction(*direction) + prop_data(entity, values or {}))
    return enter_aoi(eid) + _var16(MSG_CREATE_ENTITY, payload)


# ---- value encoders -------------------------------------------------------------------------
def i8(v): return struct.pack("<b", v)
def i32(v): return struct.pack("<i", v)
def f32(v): return struct.pack("<f", v)
def vec2(x, y): return struct.pack("<2f", x, y)
def vec3(x, y, z): return struct.pack("<3f", x, y, z)
def arr_i32(vals): return struct.pack("<I", len(vals)) + b"".join(i32(v) for v in vals)
def arr_vec3(vals): return struct.pack("<I", len(vals)) + b"".join(vec3(*v) for v in vals)


# ---- flight sequence --------------------------------------------------------------------------
# After the PREPARE countdown: (delay in seconds after it ends, debug_command lines). {stage} is the game
# clock (BigWorld.serverTime) at send time. Observed on the client: planeID puts the player in the
# plane UI ("N Onboard", jump button, PARAGLIDER / PARACHUTE), gameStatus 2 (BEFORE_FIGHT) removes the
# countdown banner, and with planeID back to 0, fallPhase 2 (CAN_FALL) and the player lifted in the air the
# client falls on its own physics. The plane does not carry the player yet: the position is a fixed point.
FLIGHT_START = (698.0, 19300.0, -373.0)
# Plane route across map 700 at the drop height (inside CIRCLE_BOUND_BOX (-22430, -20648) .. (8451, 10375)),
# passing over FLIGHT_START. FLIGHT_ROUTE="x1,z1,x2,z2" overrides. Speed in map units per second.
FLIGHT_ROUTE = tuple(float(v) for v in os.environ.get("FLIGHT_ROUTE", "-16000,-14000,7000,6000").split(","))
FLIGHT_SPEED = float(os.environ.get("FLIGHT_SPEED", "500"))
FLIGHT_POS_EVERY = 0.2        # s between detailedPosition updates (the client's AvatarFilter interpolates)
# planeID in the same bundle as the plane's createEntity does not attach the player (getOnPlane needs the
# loaded plane): set it a few seconds later. Verified 2026-11-26: plane at +0 s, planeID at +3 s -> on the
# plane (camera behind the aircraft, "Onboard", Jump button).
_PLANE = int(os.environ.get("PLANE_ENTITY_ID", "20002"))
FLIGHT_STEPS = (
    (0.0, ("flight",)),
    (1.0, ("leave %d" % int(os.environ.get("SPACE_ENTITY_ID", "20001")), "spaces 2 {stage}")),
    (3.0, ("setp planeID 0", "setp planeID %d" % _PLANE, "setp leftPlayerNumOnPlane 1", "setp fallPhase 2")),
)
# The Jump button releases the player (Match.handle requestGetOffPlane: planeID 0, FLIGHT_START, CAN_FALL).
# FLIGHT_AUTO_RELEASE=on adds the old timed release instead, 2.5 s after boarding.
if os.environ.get("FLIGHT_AUTO_RELEASE", "off") == "on":
    FLIGHT_STEPS = FLIGHT_STEPS + ((5.5, ("setp planeID 0", "tp %s %s %s" % FLIGHT_START, "setp fallPhase 2")),)


# ---- test trigger ---------------------------------------------------------------------------
SPACE_ID = int(os.environ.get("SPACE_ENTITY_ID", "20001"))
PLANE_ID = int(os.environ.get("PLANE_ENTITY_ID", "20002"))


def debug_command(line, map_id=700, match=None):
    """One line of server/trigger_battle.txt -> bytes to send (experiments on a live match).
      space0          BattleGroundSpace with no properties
      space           BattleGroundSpace with mapID and a circle at the player's area
      leave <eid>     leaveAoI
      raw <hex>       raw ClientInterface bytes"""
    _adopt(match)
    parts = line.split()
    if not parts:
        return b""
    cmd = parts[0]
    if cmd == "space0":                 # default dictionary only (framing check)
        return create_entity(SPACE_ID, "BattleGroundSpace")
    if cmd == "spacemap":               # mapID only: should get enterWorld past the maps_utils failure
        return create_entity(SPACE_ID, "BattleGroundSpace", values={"mapID": i32(map_id)})
    if cmd == "tp":                     # tp <x> <y> <z> [spaceID]: forcedPosition (0x59, fixed 36) of the own player
        x, y, z = (float(v) for v in parts[1:4])
        space_id = int(parts[4]) if len(parts) > 4 else 1
        # entity id, spaceID, vehicleID, position (3 x float32), direction (3 x float32)  [layout: unverified]
        return bytes([MSG_FORCED_POSITION]) + struct.pack("<III3f3f", AVATAR_ID, space_id, 0, x, y, z, 0.0, 0.0, 0.0)
    if cmd == "spaces":                 # spaces <gameStatus 0-4> <stage start> [x z]: space in a given game status
        x, z = (float(v) for v in (parts[3:5] if len(parts) >= 5 else (845.0, -2467.0)))
        return create_entity(SPACE_ID, "BattleGroundSpace", values={
            "mapID": i32(map_id), "gameStatus": i32(int(parts[1])), "aliveNum": i32(100), "circleStage": i32(1),
            "gameStageStartTime": f32(float(parts[2])),
            "whiteCircleCenter": vec2(x, z), "whiteCircleRadius": i32(300),
            "blueCircleCenter": vec2(x, z), "blueCircleRadius": i32(1200),
            "blueCircleStartCenter": vec2(x, z), "blueCircleStartRadius": i32(1200),
            "planeEntityIDs": arr_i32([PLANE_ID])})
    if cmd == "spacet":                 # spacet <now|real|seconds> [x z]: space with gameStageStartTime set
        x, z = (float(v) for v in (parts[2:4] if len(parts) >= 4 else (845.0, -2467.0)))
        when = parts[1] if len(parts) > 1 else "now"
        if when == "now":               # the game clock the client was given by syncServerTime
            import protocol.athlete.requests as athlete_requests
            stamp = float(athlete_requests.game_now())
        elif when == "real":
            import time
            stamp = time.time()
        else:
            stamp = float(when)
        return create_entity(SPACE_ID, "BattleGroundSpace", values={
            "mapID": i32(map_id), "gameStatus": i32(1), "aliveNum": i32(100), "circleStage": i32(1),
            "gameStageStartTime": f32(stamp),
            "whiteCircleCenter": vec2(x, z), "whiteCircleRadius": i32(300),
            "blueCircleCenter": vec2(x, z), "blueCircleRadius": i32(1200),
            "blueCircleStartCenter": vec2(x, z), "blueCircleStartRadius": i32(1200),
            "planeEntityIDs": arr_i32([PLANE_ID])})
    if cmd == "space":
        x, z = (float(v) for v in (parts[1:3] if len(parts) >= 3 else (845.0, -2467.0)))
        return create_entity(SPACE_ID, "BattleGroundSpace", values={
            "mapID": i32(map_id), "gameStatus": i32(1), "aliveNum": i32(100), "circleStage": i32(1),
            "whiteCircleCenter": vec2(x, z), "whiteCircleRadius": i32(300),
            "blueCircleCenter": vec2(x, z), "blueCircleRadius": i32(1200),
            "blueCircleStartCenter": vec2(x, z), "blueCircleStartRadius": i32(1200),
            "planeEntityIDs": arr_i32([PLANE_ID])})
    if cmd == "plane0":                 # Plane with the default dictionary (framing check)
        return create_entity(PLANE_ID, "Plane")
    if cmd == "flight":                 # flight: Plane at the start of FLIGHT_ROUTE, then flown by the match timeline
        x1, z1, x2, z2 = FLIGHT_ROUTE
        y = FLIGHT_START[1]
        path = [(x1, y, z1), (x2, y, z2)]
        hp = b""
        if match is not None:
            import time
            match.flight = {"start": path[0], "end": path[1], "t0": time.time(), "last": 0.0, "done": False}
            match.hp = MAX_HP
            hp = hp_messages(MAX_HP, MAX_HP)
        return hp + create_entity(PLANE_ID, "Plane", pos=path[0], values={
            "mapID": i32(map_id), "moveSpeed": f32(FLIGHT_SPEED), "inJumpArea": i8(1), "mode": i32(1),
            "movePath": arr_vec3(path)})
    if cmd == "plane":                  # Plane flying a two-point path at height 300
        return create_entity(PLANE_ID, "Plane", values={
            "mapID": i32(map_id), "moveSpeed": f32(60.0), "inJumpArea": i8(0), "mode": i32(0),
            "movePath": arr_vec3([(0.0, 300.0, 0.0), (2000.0, 300.0, 2000.0)])})
    if cmd == "ce":                     # ce <eid> <Entity> <raw prop-data hex>
        payload = (struct.pack("<IH", int(parts[1]), client_type(parts[2])) + struct.pack("<3f", 0, 0, 0)
                   + _direction(0, 0, 0) + bytes.fromhex("".join(parts[3:])))
        return enter_aoi(int(parts[1])) + _var16(MSG_CREATE_ENTITY, payload)
    if cmd == "pidx":                   # pidx <global index> <hex args> [eid]: entity message by raw index
        return indexed_call(int(parts[1]), int(parts[3]) if len(parts) > 3 else AVATAR_ID, bytes.fromhex(parts[2]))
    if cmd == "setp":                   # setp <name> <number>: own player INT8 / INT32 / FLOAT property
        kind = dict((q[0], q[1]) for q in update_prop_list("BattleGroundAvatar")).get(parts[1])
        enc = {"INT8": lambda v: i8(int(v)), "INT32": lambda v: i32(int(v)), "FLOAT": lambda v: f32(float(v))}.get(kind)
        if enc is None:
            raise ValueError("setp: property %r has type %r (INT8, INT32 and FLOAT only)" % (parts[1], kind))
        return prop_update("BattleGroundAvatar", AVATAR_ID, parts[1], enc(parts[2]))
    if cmd == "board":                  # board [x z]: zone + plane over (x, z), put the player on it
        x, z = (float(v) for v in (parts[1:3] if len(parts) >= 3 else (0.0, 0.0)))
        return board_messages(map_id, (x, z))
    if cmd == "setp8":                  # setp8 <name> <int8>: own player INT8 property
        return prop_update("BattleGroundAvatar", AVATAR_ID, parts[1], i8(int(parts[2])))
    if cmd == "dpos":                   # dpos <eid> <x> <y> <z> [yaw]: detailedPosition (0x58, fixed 30) test
        eid = int(parts[1])
        x, y, z = (float(v) for v in parts[2:5])
        yaw = float(parts[5]) if len(parts) > 5 else 0.0
        return detailed_position(eid, (x, y, z), (0.0, 0.0, yaw))
    if cmd == "zone" and match is not None:     # zone [time scale] [away]: (re)start the safe zone now
        import time
        return match.zone_start(time.time(), float(parts[1]) if len(parts) > 1 else None, away="away" in parts)
    if cmd == "result" and match is not None:   # result <rank> [total]: result screen now (once per match)
        match.finished = False
        return match.finish(int(parts[1]) if len(parts) > 1 else 1, total=int(parts[2]) if len(parts) > 2 else None)
    if cmd == "chute" and match is not None:    # chute client|server: who drives CAN_OPEN / OPENED (07.10)
        match.chute_client = parts[1:2] == ["client"]
        return b""
    if cmd == "hp" and match is not None:       # hp <n>: set the own hp (zone-death tests without waiting)
        match.hp = int(parts[1])
        return hp_messages(match.hp)
    if cmd == "die" and match is not None:      # die: hp 0, battleState Died, result screen (last place)
        match.hp, match.finished, match.death_cause = 0, False, "trigger"
        return (hp_messages(0) + prop_update("BattleGroundAvatar", AVATAR_ID, "battleState", i8(STATE_DIED))
                + match.finish(RESULT_TOTAL))
    if cmd == "drop" and match is not None:     # drop: repeat the Jump release in the current match (tests)
        match.jump_y, match.fall_phase, match.landed, match.fall_started, match.chute_open = FLIGHT_START[1], FALL_CAN, False, False, False
        match.max_y, match.still_since = None, None
        return (prop_update("BattleGroundAvatar", AVATAR_ID, "planeID", i32(0))
                + forced_position(AVATAR_ID, FLIGHT_START)
                + prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(FALL_CAN)))
    if cmd == "fpos":                   # fpos <x> <y> <z>: forcedPosition of the own player
        return forced_position(AVATAR_ID, tuple(float(v) for v in parts[1:4]))
    if cmd == "sprop":                  # sprop <name> <int32>: BattleGroundSpace INT32 property
        return prop_update("BattleGroundSpace", SPACE_ID, parts[1], i32(int(parts[2])))
    if cmd in ("car", "airdrop", "geton", "getoff") and match is not None: return __import__("battle.world.service", fromlist=["service"]).hook_debug(match, parts)   # lane 5
    if cmd == "leave":
        return leave_aoi(int(parts[1]))
    if cmd == "raw":
        return bytes.fromhex("".join(parts[1:]))
    raise ValueError(f"unknown battle trigger {cmd!r}")


FALL_NORMAL, FALL_BEFORE, FALL_CAN, FALL_BEFORE_OPEN, FALL_CAN_OPEN, FALL_OPENED = range(6)   # const.FallPhase
STATE_NORMAL, STATE_PARACHUTE = 0, 4                                   # const.PlayerState
GS_READY, GS_PREPARE, GS_BEFORE_FIGHT, GS_FIGHT, GS_END = range(5)     # BattleGroundGameStatusEnum
PLANE_HEIGHT = float(os.environ.get("PLANE_HEIGHT", "500"))
PLANE_SPEED = float(os.environ.get("PLANE_SPEED", "60"))


def plane_path(center, half=1800.0):
    """Straight flight line through `center` (x, z) along the map diagonal."""
    x, z = center
    return [(x - half, PLANE_HEIGHT, z - half), (x + half, PLANE_HEIGHT, z + half)]


CELL_SPACE_ID = int(os.environ.get("CCP_SPACE", "1"))


def forced_position(eid, pos, direction=(0.0, 0.0, 0.0), vehicle=0):
    """ClientInterface::forcedPosition(id, spaceID, vehicleID, position, direction): moves the own
    player (BigWorld 2.x layout, 4+4+4+12+12 = 36 bytes)."""
    return bytes([MSG_FORCED_POSITION]) + struct.pack("<III3f3f", eid, CELL_SPACE_ID, vehicle, *pos, *direction)


# ---- safe zone (BattleGroundSpace circles) -----------------------------------------------------------
# Map 700 (maps_utils.getBattleGroundParamData(700), read with client/frida/payloads/circle_param.py):
# initial blue circle (-7507, -4674) r 32000; per stage (PREPARE_TIME wait, SCALE_TIME shrink, RADIUS).
# The client animates the blue circle toward each new blueCircleRadius / blueCircleCenter value
# (BattleGroundSpace.updateBlueCircle, 0.05 s steps), so the server sends the interpolated circle
# about once a second while it shrinks. updateCircleRestTime(INT32) drives the HUD zone timer.
ZONE_INIT = ((-7507.0, -4674.0), 32000)
ZONE_STAGES = ((270, 180, 16000), (150, 150, 10000), (120, 120, 6000), (120, 80, 3000),
               (90, 60, 1500), (90, 60, 750), (90, 60, 300), (120, 120, 0))
ZONE_TIME_SCALE = float(os.environ.get("ZONE_TIME_SCALE", "1.0"))    # < 1 speeds the zone up (tests)
# Damage outside the blue circle per stage: (DAMAGE hp, every INTERVAL s) from CIRCLE_PARAM.
ZONE_DAMAGE = ((1, 5.0), (1, 3.3), (1, 2.0), (1, 1.0), (2, 1.0), (3, 1.0), (5, 1.0), (7, 1.0))
MAX_HP = int(os.environ.get("BATTLE_MAX_HP", "100"))
STATE_DIED = 2                                                      # const.PlayerState.Died

# ---- match result (death / win screen) ------------------------------------------------------------
# BattleGroundAvatar.onBattleGroundDie(PYTHON killerInfo) -> death UI (iBattleGround._delayShowResult).
# BattleGroundAvatar.onBattleGroundResult(INT32 gameType, INT8 teamSize, INT32 rank, INT32 total,
# INT32 bannerID, PY_DICT results, PY_DICT killerInfo) -> iBattleGround._delayShowResult (2 s) ->
# ui.UIBattlegroundsResult. Read with client/frida/payloads/result_dis*.py, result_ui_dis.py, result_consts.py.
# results = {gid: row}; the screen reads its own row by the avatar's gid: gps (timeGP, killGP, rankGP,
# healGP, moveGP, collectGP), dailyFirstGameReward (amount, MallCurrencyType), randomGP, GPMul, exp, and
# for every member nickname, kill, score, moveDis, collectCount, healTeammate. modeMark is
# teamSizeToModeName[teamSize] + '-' + const.DTS_TYPE_NAME[gameType] (a missing key breaks the screen).
# Exit / Next send base.requestLeaveDynamicSpace, which the gateway already answers with the lobby.
RESULT_GAME_TYPE = int(os.environ.get("RESULT_GAME_TYPE", "1"))     # const.GameEnterType.MATCHING
RESULT_TOTAL = int(os.environ.get("RESULT_TOTAL", "100"))           # players in the match (HUD "100 LEFT")
BANNER_WIN_SINGLE, BANNER_LOSE_SINGLE_TOP10, BANNER_LOSE = 7, 9, 10  # const.BattleGroundBannerType


def die_call(killer_info=None):
    """BattleGroundAvatar.onBattleGroundDie(PYTHON killerInfo) before the result screen on elimination."""
    import pickle
    return client_call("BattleGroundAvatar", "onBattleGroundDie", AVATAR_ID,
                       bwdefs.blob(pickle.dumps(killer_info if killer_info is not None else {}, protocol=2)))


def result_call(rank, total, gid, nickname, kills=0, collected=0, move=0, exp=0):
    """onBattleGroundResult for a solo player. No GP is granted (reward rows 0); `exp` is the match exp
    from profile_screens.grant_match_exp (the row's "exp", read with row.get('exp', 0))."""
    import pickle
    banner = BANNER_WIN_SINGLE if rank == 1 else BANNER_LOSE_SINGLE_TOP10 if rank <= 10 else BANNER_LOSE
    # UIBattlegroundsResultGold.showResult (client/frida/payloads/result_gold_keys.py, 2026-11-28):
    # row = results.get(BigWorld.player().gid); row['getGPs'] = (totalGP, rate, avgGP, getGP, piece),
    # row['randomGP'], row.get('exp', 0); per member row['nickname'], row['kill'], row['getGPs'][0..1].
    # The older UIBattlegroundsResult keys (gps, dailyFirstGameReward, GPMul ...) stay for that screen.
    row = {"getGPs": (0, 0, 0, 0, 0), "randomGP": 0, "exp": int(exp),
           "gps": (0, 0, 0, 0, 0, 0), "dailyFirstGameReward": (0, 1), "GPMul": 1,
           "nickname": nickname, "name": nickname, "kill": kills, "score": 0, "moveDis": move,
           "collectCount": collected, "healTeammate": 0, "nationalFlag": "",
           # UIBattlegroundsResult.showResult subscripts these too (client_frida result_ui_keys,
           # 2026-11-28; run 5: KeyError 'randomScore' at line 708 left the member row empty).
           "randomScore": 0, "dtsNameplateAppearance": 0, "newPrizeMatchScore": 0, "oldPrizeMatchScore": 0}
    args = (i32(RESULT_GAME_TYPE) + i8(1) + i32(rank) + i32(total) + i32(banner)
            + bwdefs.blob(pickle.dumps({gid: row}, protocol=2)) + bwdefs.blob(pickle.dumps({}, protocol=2)))
    if os.environ.get("RESULT_CM_INDEX"):         # override if the +3 client index offset is wrong here
        return indexed_call(int(os.environ["RESULT_CM_INDEX"]), AVATAR_ID, args,
                            n_total=client_methods("BattleGroundAvatar")[1])
    return client_call("BattleGroundAvatar", "onBattleGroundResult", AVATAR_ID, args)


def hp_messages(hp, max_hp=None):
    """hp (and maxHp) of the own player; the HUD health bar reads them (both were 0 before)."""
    out = b""
    if max_hp is not None:
        out += prop_update("BattleGroundAvatar", AVATAR_ID, "maxHp", i32(max_hp))
    return (out + prop_update("BattleGroundAvatar", AVATAR_ID, "hp", i32(hp))
            + prop_update("BattleGroundAvatar", AVATAR_ID, "actualHP", i32(hp)))
# Legacy zone after the landing. Off: battle/modules/zone.py runs the same client stages (one zone).
ZONE_AUTO = os.environ.get("ZONE_AUTO", "off") == "on"


def _toward(center, target, limit):
    """Point from `center` toward `target`, at most `limit` away (keeps the white circle inside the blue)."""
    import math
    dx, dz = target[0] - center[0], target[1] - center[1]
    d = math.hypot(dx, dz)
    if d <= limit or d == 0:
        return target
    return (center[0] + dx * limit / d, center[1] + dz * limit / d)


AUTO_BOARD = os.environ.get("AUTO_BOARD", "off") == "on"   # alternative to FLIGHT_STEPS
BOARD_DELAY = float(os.environ.get("BOARD_DELAY", "3"))        # s between plane createEntity and planeID
PARACHUTE_HEIGHT = float(os.environ.get("PARACHUTE_HEIGHT", "150"))   # m above ground: open parachute
LAND_HEIGHT = float(os.environ.get("LAND_HEIGHT", "3"))                # m above ground: landed
MSG_AVATAR_UPDATE = 2              # client -> server position report: x, y, z floats first


MSG_DETAILED_POSITION = 0x58       # message_map seq 109 - 21, fixed 30 bytes


def detailed_position(eid, pos, direction=(0.0, 0.0, 0.0)):
    """ClientInterface::detailedPosition for a non-player entity. 30 bytes: id, position 3f, direction 3f
    (= 28, the BigWorld 2.x layout) + 2 bytes whose meaning is unknown (sent as 0). DPOS_TAIL=front moves
    the 2 bytes after the id instead (alternative layout)."""
    if os.environ.get("DPOS_TAIL", "end") == "front":
        return bytes([MSG_DETAILED_POSITION]) + struct.pack("<IH3f3f", eid, 0, *pos, *direction)
    return bytes([MSG_DETAILED_POSITION]) + struct.pack("<I3f3fH", eid, *pos, *direction, 0)


def board_entities(map_id, center, ground_y):
    """Zone in BEFORE_FIGHT + a Plane parked over (x, z) at ground + PLANE_HEIGHT. planeID must be set
    a moment later: PlayerAvatar.set_planeID needs BigWorld.entities[planeID] to exist and be loaded,
    else getOnPlane does not run (seen live 2026-11-21)."""
    x, z = center
    y = ground_y + PLANE_HEIGHT
    path = [(x, y, z), (x + 1.0, y, z + 1.0)]       # parked: plane movement is not streamed yet
    space = create_entity(SPACE_ID, "BattleGroundSpace", values={
        "mapID": i32(map_id), "gameStatus": i32(GS_BEFORE_FIGHT), "aliveNum": i32(1), "circleStage": i32(0),
        "whiteCircleCenter": vec2(x, z), "whiteCircleRadius": i32(1500),
        "blueCircleCenter": vec2(x, z), "blueCircleRadius": i32(3000),
        "blueCircleStartCenter": vec2(x, z), "blueCircleStartRadius": i32(3000),
        "planeEntityIDs": arr_i32([PLANE_ID])})
    plane = create_entity(PLANE_ID, "Plane", pos=path[0], values={
        "mapID": i32(map_id), "moveSpeed": f32(PLANE_SPEED), "inJumpArea": i8(1), "mode": i32(1),
        "movePath": arr_vec3(path)})
    return space + plane, path[0]


def board_player():
    return (prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(FALL_CAN))
            + prop_update("BattleGroundAvatar", AVATAR_ID, "leftPlayerNumOnPlane", i32(1))
            + prop_update("BattleGroundAvatar", AVATAR_ID, "planeID", i32(PLANE_ID)))


def board_messages(map_id, center):
    """Zone (BattleGroundSpace) + Plane entity, then put the player on the plane.
    Client: PlayerAvatar.set_planeID(id) -> BigWorld.entities[id] -> getOnPlane (parents the player
    to the plane, opens UIBattlegroundsFall); set_leftPlayerNumOnPlane updates that panel while
    fallPhase is BEFORE_FALL / CAN_FALL."""
    x, z = center
    path = plane_path(center)
    space = create_entity(SPACE_ID, "BattleGroundSpace", values={
        "mapID": i32(map_id), "gameStatus": i32(1), "aliveNum": i32(1), "circleStage": i32(0),
        "whiteCircleCenter": vec2(x, z), "whiteCircleRadius": i32(1500),
        "blueCircleCenter": vec2(x, z), "blueCircleRadius": i32(3000),
        "blueCircleStartCenter": vec2(x, z), "blueCircleStartRadius": i32(3000),
        "planeEntityIDs": arr_i32([PLANE_ID])})
    plane = create_entity(PLANE_ID, "Plane", pos=path[0], values={
        "mapID": i32(map_id), "moveSpeed": f32(PLANE_SPEED), "inJumpArea": i8(1), "mode": i32(0),
        "movePath": arr_vec3(path)})
    return (space + plane
            + prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(FALL_CAN))
            + prop_update("BattleGroundAvatar", AVATAR_ID, "leftPlayerNumOnPlane", i32(1))
            + prop_update("BattleGroundAvatar", AVATAR_ID, "planeID", i32(PLANE_ID)))


# ---- in-battle client requests and replies --------------------------------------------------
# Client -> server cell-method call: msg id 0x80 | k (var16), payload = target entity id u32 + args.
# k is the position in the target type's exposed cell-method list (verified: openElement = 0x88,
# closeElement = 0x89 on BattleGroundSpace). Server -> client call: same framing, k from the
# type's client-method list (client_method_ex scheme for long lists).
AVATAR_ID = int(os.environ.get("AVATAR_ID", "10003"))
# client index - raw .def index, measured per method where it differs from the entity default
# (onAddItemToTemporary ran when sending raw 420 + 2... see docs/LOBBY_FINDINGS.md section 10)
# Measured: raw 419 onAddItem is client index +2; sent 267 (raw 264 onBattleGroundResult + 3) ran raw 265
# onBattleGroundGoldBattleResult (run 2, 2026-11-28: _showGoldArenaResult traceback, FailedUnpickle,
# casual-points panel), so 263..265 are +2 too. +3 holds from raw 745 (onPickUpPropEntity).
CM_DELTAS = {"BattleGroundAvatar": {
    # Pre-202 methods sit before the first two self-closing tags (<onFireEnd/>, <stopAnimation/>)
    # so their client index equals bwdefs index (delta = 0).
    "onStartBattleRecoverSing": 0, "onFinishBattleRecover": 0,
    "damage": 0, "die": 0, "onKillOther": 0, "onFire": 0,
    # raw 202..615 are client index +2 (two self-closing method tags before 616). The default +3
    # sends onRecvServerPing (raw 602) and onHeartbeatUpdate (raw 444) one method too far.
    # LOBBY_FINDINGS 2026-11-30 (7).
    "onReload": 2, "onShieldDamage": 2, "onHealed": 2, "dtsKillTip": 2,
    "onBroadcastShootHitScene": 2, "onBroadcastShootHitEntity": 2, "onBroadcastShootTrace": 2,
    "onRecoverHP": 2, "onRecoverShield": 2,
    "onAddItem": 2, "onBattleGroundDie": 2, "onBattleGroundResult": 2,
    "onRecvServerPing": 2, "onHeartbeatUpdate": 2, "onClientHeartbeat": 2,
}, "Robot": {
    "onReload": 2, "onHealed": 2, "dtsKillTip": 2, "onBattleGroundDie": 2,
}}
PROP_BASE = 30000
_CACHE = {}


def entity_type_of(eid):
    if 26000 <= eid < 27000: return __import__("battle.world.service", fromlist=["service"]).hook_entity_type(eid) or "BattleGroundAvatar"   # lane 5
    if eid == SPACE_ID:
        return "BattleGroundSpace"
    if eid == PLANE_ID:
        return "Plane"
    if eid >= PROP_BASE:
        return "DtsProp"
    return "BattleGroundAvatar"


def exposed_cell(entity):
    key = ("exp", entity)
    if key not in _CACHE:
        _CACHE[key] = [m for m in defs().methods(entity, "CellMethods") if m[2]]
    return _CACHE[key]


def client_methods(entity):
    key = ("cm", entity)
    if key not in _CACHE:
        # raw .def parse order. Measured on the client: for BattleGroundAvatar the client's index is the
        # raw index + 3 (sent raw 748 for onPickUpPropEntity, the client ran raw 745
        # onUpdateRos2WeaponReloadTimeScale). Space/Plane/DtsProp use offset 0 until measured otherwise.
        tab = defs().methods(entity, "ClientMethods")
        off = int(os.environ.get("CM_OFFSET_" + entity.upper(), 3 if entity == "BattleGroundAvatar" else 0))
        idx = {m[0]: i + off for i, m in reversed(list(enumerate(tab)))}
        for name, delta in CM_DELTAS.get(entity, {}).items():       # measured per method (offset is not constant)
            if name in idx:
                idx[name] = idx[name] - off + delta
        _CACHE[key] = (idx, len(tab) + off)
    return _CACHE[key]


def client_call(entity, name, eid, args=b""):
    """Server -> client method call on an entity (same message scheme as ros_server.client_method_ex)."""
    idx, n = client_methods(entity)
    i = idx[name]
    eff = 62 - (n + 192) // 255
    if i < eff:
        return _var16(0x80 | i, struct.pack("<I", eid) + args)
    k = i - eff
    return _var16(0x80 | (eff + (k >> 8)), struct.pack("<I", eid) + bytes([k & 0xFF]) + args)


def entity_method(eid, entity, name, args=b""):
    """RO-059 encoder: server -> client method on a non-player (or any) entity.
    Layout: 0x80|idx var16 + eid u32 + args (extended index when needed)."""
    return client_call(entity, name, eid, args)


# The client's BattleGroundAvatar exposed-method table is EXPOSED_SHIFT entries ahead of the raw .def
# list from EXPOSED_SHIFT_FROM up. One rule for every decoder (battle/requests.py imports these).
# Measured from LDPlayer run 2026-11-27 (every Avatar request parsed against its .def signature):
# unshifted up to wire 171 (onGetFallDamage 88, verifyClientValue 150 x68, verifyClientWeaponValue
# 152, logAnticheatValue 169, verifyCurrentWeaponProperty 171) and +2 from wire 199
# (reqFallFollowCurrentInfo 199, setPerspectPlayers 207, onRecvClientFPS 291, jumpEnd 306,
# onRecvClientFrameLevel 327, syncDtsWeaponOperate 351). The step lies in 172..198 (no traffic there
# yet; chooseParachute/chooseGlider, raw 188/189, are in it), so 180 is the working value. The Jump
# button is requestGetOffPlane at wire 77, unshifted. Override with EXPOSED_SHIFT_FROM / EXPOSED_SHIFT.
EXPOSED_SHIFT = int(os.environ.get("EXPOSED_SHIFT", "2"))
EXPOSED_SHIFT_FROM = int(os.environ.get("EXPOSED_SHIFT_FROM", "180"))


def avatar_raw_index(wire_k):
    """Raw .def exposed index for a BattleGroundAvatar client (wire) index."""
    return wire_k - EXPOSED_SHIFT if wire_k >= EXPOSED_SHIFT_FROM else wire_k


def avatar_wire_index(raw_k):
    """Client (wire) index for a raw BattleGroundAvatar exposed index (inverse of the above)."""
    return raw_k + EXPOSED_SHIFT if raw_k >= EXPOSED_SHIFT_FROM else raw_k


def decode_request(msgid, payload):
    """(eid, entity, method name, arg bytes) for a client cell-method call, or None."""
    if not (0x80 <= msgid <= 0xBF) or len(payload) < 4:
        return None
    eid = struct.unpack_from("<I", payload)[0]
    entity = entity_type_of(eid)
    tab = exposed_cell(entity)
    j = msgid - 0x80
    eff = 62 - (len(tab) + 192) // 255          # same extended-index scheme as server->client calls
    args = payload[4:]
    if j < eff:
        k = j
    else:
        if not args:
            return eid, entity, "exposed#%d+?" % j, args
        k = eff + ((j - eff) << 8) + args[0]
        args = args[1:]
    if entity == "BattleGroundAvatar":
        k = avatar_raw_index(k)
    if k >= len(tab):
        return eid, entity, "exposed#%d" % k, args
    return eid, entity, tab[k][0], args


_PROP_TYPES = None


PLAYER_POSES = frozenset({0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15})
POSE_STAND, POSE_FALL, POSE_PARACHUTE = 0, 5, 6


def prop_type(prop_id):
    """Client PROP_TYPE class name for a battle prop id ('Gun', 'Bullet', 'ColdWeapon', ...), or None."""
    global _PROP_TYPES
    if _PROP_TYPES is None:
        data = json.load(open(os.path.join(os.fspath(EXTRACT_DIR), "battle_prop_types.json"),
                              encoding="utf-8"))["types"]
        _PROP_TYPES = {int(i): t for t, ids in data.items() for i in ids}
    pid = int(prop_id)
    found = _PROP_TYPES.get(pid)
    if found is not None:
        return found
    row = _battle_prop_row(pid)
    if row is not None and row.get("type"):
        return str(row["type"])
    return None


_BATTLE_PROP_ROWS = None


def _battle_prop_row(prop_id):
    """One row from extract/battle_props.json, or None."""
    global _BATTLE_PROP_ROWS
    if _BATTLE_PROP_ROWS is None:
        root = json.load(open(os.path.join(os.fspath(EXTRACT_DIR), "battle_props.json"), encoding="utf-8"))
        rows = root["props"] if isinstance(root, dict) and "props" in root else root
        _BATTLE_PROP_ROWS = {int(r["id"]): r for r in rows if "id" in r}
    return _BATTLE_PROP_ROWS.get(int(prop_id))


# Combat package types that may use equip_area icons (scopes/silencers) but are real loot.
PACKAGE_COMBAT_TYPES = frozenset({
    "Gun", "Bullet", "ColdWeapon", "BombWeapon", "Package",
    "bulletProofHelmet", "bulletProofVest",
    "GunComponentAim", "GunComponentNumeric", "RandomWeaponComp",
    "GentleMedicine", "InstantMedicine", "FuelTank", "RepairVehicle",
})


def package_item_ok(prop_id):
    """False for Appearance / hall cosmetics that must not enter dtsItemPackage (ITEMS tab).

    Some hall skins (hairstyles, faces) are mis-tagged as bulletProofHelmet/Vest in
    battle_prop_types.json but use equip_area or dts_appearance icon paths. Real gun
    attachments also live under equip_area/ — those stay allowed via PACKAGE_COMBAT_TYPES.
    """
    pid = int(prop_id)
    ptype = prop_type(pid)
    if ptype == "Appearance":
        return False
    row = _battle_prop_row(pid)
    if row is None:
        return True
    if str(row.get("type") or "") == "Appearance":
        return False
    name = str(row.get("name") or "")
    if "Hairstyle" in name or name.startswith("Face ") or name.startswith("Face Default"):
        return False
    row_type = str(row.get("type") or "")
    if ptype in PACKAGE_COMBAT_TYPES or row_type in PACKAGE_COMBAT_TYPES:
        # Mis-tagged cosmetic armor ids still use equip_area icons.
        if (ptype in ("bulletProofHelmet", "bulletProofVest")
                or row_type in ("bulletProofHelmet", "bulletProofVest")):
            icon = str(row.get("icon_path") or row.get("pickup_icon_path") or "")
            if "/equip_area/" in icon or "/dts_appearance/" in icon:
                return False
        return True
    icon = str(row.get("icon_path") or row.get("pickup_icon_path") or "")
    if "/dts_appearance/" in icon or "/equip_area/" in icon:
        return False
    return True


NOISY = {"verifyClientValue", "onTryingToRun", "verifyClientWeaponValue", "checkAnticheatValue",
         "logAnticheatValue", "verifyClientConstantValue", "verifyClientCollisionValue", "verifyClientGameValue",
         "onRefreshFlyingAccessory", "setPerspectPlayers", "onRecvClientFPS"}
# Battle gun id -> backpack ammo prop (extract/battle_props.json). Used so pickups are not stuck at 0/0.
GUN_AMMO = {
    # Shotguns -> SG Ammo (1101)
    1003: 1101, 1004: 1101, 1005: 1101, 1019: 1101, 1020: 1101,
    # Rifles / LMGs -> Rifle Ammo (1102)
    327: 1102, 1001: 1102, 1002: 1102, 1008: 1102, 1009: 1102, 1010: 1102,
    1016: 1102, 1023: 1102, 1024: 1102, 1026: 1102, 1028: 1102, 1032: 1102,
    1035: 1102, 1039: 1102, 1042: 1102, 1043: 1102, 1045: 1102, 1046: 1102,
    1047: 1102, 1048: 1102, 1049: 1102, 1050: 1102, 1055: 1102, 1056: 1102,
    1070: 1102, 1071: 1102, 1075: 1102, 1079: 1102, 1082: 1102, 1088: 1102,
    1091: 1102, 1092: 1102, 1094: 1102,
    # Snipers -> SR Ammo (1103)
    1006: 1103, 1007: 1103, 1021: 1103, 1022: 1103, 1027: 1103, 1029: 1103,
    1036: 1103, 1044: 1103, 1063: 1103, 1083: 1103,
    # SMGs -> SMG Ammo (1104)
    1011: 1104, 1012: 1104, 1013: 1104, 1017: 1104, 1018: 1104, 1025: 1104,
    1033: 1104, 1034: 1104, 1038: 1104, 1041: 1104, 1073: 1104, 1076: 1104,
    1077: 1104, 1078: 1104, 1087: 1104,
    # Pistols -> Pistol Ammo (1105)
    1014: 1105, 1015: 1105, 1064: 1105, 1065: 1105, 1066: 1105, 1067: 1105,
    1068: 1105, 1069: 1105, 1072: 1105,
    # Launchers / Pyroclasm -> RPG Ammo (1106)
    318: 1106, 321: 1106, 324: 1106, 1030: 1106, 1031: 1106,
    # Bows / Crossbows -> Bolts (1109)
    300: 1109, 1040: 1109, 1074: 1109, 1084: 1109, 1085: 1109,
}
GUN_AMMO_GRANT = 90  # bag rounds with a picked-up gun (one mag auto-fills; the rest stays as reserve)

# Magazine capacity per common gun (gateway defaults; not original balance tables).
GUN_MAG = {
    # Assault Rifles & LMGs
    327: 100, 1001: 30, 1002: 30, 1008: 100, 1009: 30, 1010: 30, 1016: 20,
    1023: 30, 1024: 30, 1026: 30, 1028: 30, 1032: 30, 1035: 30, 1039: 30,
    1042: 30, 1043: 30, 1045: 30, 1046: 30, 1047: 30, 1048: 30, 1049: 30,
    1050: 150, 1055: 30, 1056: 30, 1070: 30, 1071: 30, 1075: 100, 1079: 30,
    1082: 30, 1088: 30, 1091: 30, 1092: 150, 1094: 30,
    # Shotguns
    1003: 5, 1004: 2, 1005: 8, 1019: 5, 1020: 2,
    # Snipers / DMRs
    1006: 5, 1007: 5, 1021: 10, 1022: 10, 1027: 10, 1029: 5, 1036: 5,
    1044: 5, 1063: 6, 1083: 10,
    # SMGs
    1011: 30, 1012: 50, 1013: 50, 1017: 20, 1018: 50, 1025: 30, 1033: 50,
    1034: 30, 1038: 50, 1041: 30, 1073: 30, 1076: 50, 1077: 50, 1078: 50,
    1087: 30,
    # Pistols
    1014: 15, 1015: 7, 1064: 12, 1065: 12, 1066: 12, 1067: 12, 1068: 12,
    1069: 15, 1072: 7,
    # Bows / Launchers
    300: 1, 318: 1, 321: 1, 324: 1, 1030: 1, 1031: 1, 1040: 1, 1074: 1,
    1084: 1, 1085: 1,
}
EX_MAG_BONUS = {
    1252: 10, 1253: 10,  # Rifle Ex-Mag / Ex-QD-Mag
    1264: 5, 1266: 5,    # SR Ex-Mag / EX-QD-Mag
    1277: 10, 1278: 10,  # SMG Ex-Mag / EX-QD-Mag
}

# (base_damage, falloff_start_units, max_range_units, headshot_mult)
WEAPON_COMBAT_SPECS = {
    # Assault Rifles & LMGs (1 unit ~10 cm; 600 units = 60 m, 2500 units = 250 m)
    1001: (41.0, 550.0, 3000.0, 2.0),  # M4A1
    1002: (48.0, 500.0, 2800.0, 2.0),  # AKM
    1008: (44.0, 600.0, 3000.0, 1.9),  # M249
    327:  (44.0, 600.0, 3000.0, 1.9),  # M249
    1009: (50.0, 650.0, 3200.0, 2.1),  # M14EBR
    1010: (41.0, 550.0, 2800.0, 2.0),  # AR15
    1016: (38.0, 450.0, 2200.0, 2.0),  # AS VAL
    1023: (41.0, 550.0, 2900.0, 2.0),  # ACR
    1024: (46.0, 520.0, 2900.0, 2.0),  # AN94
    1026: (43.0, 580.0, 3000.0, 2.0),  # AUG
    1042: (42.0, 550.0, 2900.0, 2.0),  # QBZ
    1094: (42.0, 580.0, 3000.0, 2.0),  # M16A4
    # Shotguns (devastating close range)
    1003: (72.0, 120.0, 500.0, 1.6),   # M870
    1004: (88.0, 140.0, 550.0, 1.6),   # M1887
    1005: (56.0, 110.0, 480.0, 1.5),   # AA12
    1019: (64.0, 120.0, 500.0, 1.6),   # SAIGA-12
    1020: (95.0, 140.0, 600.0, 1.6),   # WRO
    # Snipers & DMRs
    1006: (120.0, 1200.0, 5000.0, 2.5),  # AWM
    1007: (125.0, 1300.0, 5500.0, 2.5),  # Barrett
    1021: (58.0, 800.0, 3800.0, 2.2),    # SVD
    1022: (58.0, 800.0, 3800.0, 2.2),    # M110
    1027: (55.0, 800.0, 3800.0, 2.2),    # QBU88
    1036: (79.0, 1000.0, 4500.0, 2.4),   # Kar98k
    1044: (78.0, 1000.0, 4500.0, 2.4),   # DSR-1
    # SMGs
    1011: (32.0, 300.0, 1600.0, 1.8),  # MP7
    1012: (33.0, 300.0, 1600.0, 1.8),  # PP19
    1013: (35.0, 300.0, 1600.0, 1.8),  # Thompson
    1017: (32.0, 280.0, 1500.0, 1.8),  # Vector
    1018: (33.0, 320.0, 1700.0, 1.8),  # P90
    1025: (33.0, 300.0, 1600.0, 1.8),  # MP5
    # Pistols
    1014: (26.0, 200.0, 1000.0, 1.8),  # G18C
    1015: (52.0, 280.0, 1400.0, 2.0),  # Desert Eagle
    # Cold weapons & throwables
    1301: (18.0, 40.0, 60.0, 1.5),     # Unarmed / Fist
    1302: (40.0, 45.0, 70.0, 1.6),     # Damascus Knife
    1303: (42.0, 45.0, 70.0, 1.6),     # Crowbar
    1304: (48.0, 45.0, 70.0, 1.6),     # Axe
    1401: (95.0, 20.0, 80.0, 1.0),     # Grenade
    1404: (30.0, 20.0, 60.0, 1.0),     # Molotov
}


def weapon_combat_spec(weapon_id):
    """Return ``(base_damage, falloff_start, max_range, headshot_mult)`` for a weapon/melee/bomb id."""
    wid = int(weapon_id)
    if wid in WEAPON_COMBAT_SPECS:
        return WEAPON_COMBAT_SPECS[wid]
    ptype = prop_type(wid)
    if ptype == "ColdWeapon":
        return (40.0, 45.0, 70.0, 1.6)
    if ptype == "BombWeapon":
        return (90.0, 20.0, 80.0, 1.0)
    desc = str((_battle_prop_row(wid) or {}).get("description") or "").lower()
    if "shotgun" in desc:
        return (68.0, 120.0, 500.0, 1.6)
    if "sniper" in desc:
        return (78.0, 950.0, 4200.0, 2.3)
    if "smg" in desc:
        return (33.0, 300.0, 1600.0, 1.8)
    if "pistol" in desc:
        return (30.0, 220.0, 1100.0, 1.8)
    return (42.0, 550.0, 2800.0, 2.0)


def gun_mag_size(gun_id, attachments=None):
    gid = int(gun_id)
    base = int(GUN_MAG.get(gid, 30))
    if attachments:
        mag_comp = int((attachments or {}).get("magazine", 0) or 0)
        base += int(EX_MAG_BONUS.get(mag_comp, 0))
    return base


def gun_comp_field(prop_id):
    """BATTLE_GROUND_WEAPON_ITEM field name for a gun attachment prop."""
    pid = int(prop_id)
    ptype = prop_type(pid) or ""
    row = _battle_prop_row(pid) or {}
    name = str(row.get("name") or "").lower()
    if ptype == "GunComponentAim" or "sight" in name or "scope" in name:
        return "telescope"
    if any(k in name for k in ("silencer", "compensator", "flash", "choke", "hider", "smoke")):
        return "muzzle"
    if "mag" in name or "loop" in name:
        return "magazine"
    if any(k in name for k in ("stock", "cheek", "collapsible")):
        return "gun_stock"
    if any(k in name for k in ("grip", "launcher", "m203", "g-launcher", "tracker")):
        return "hangdown"
    if "barrel" in name:
        return "barrel"
    return "telescope" if ptype == "GunComponentAim" else "muzzle"


def encode_on_reload_bullet(ammo_id, count):
    """Server -> client: fill current weapon mag from backpack ammo."""
    return entity_method(
        AVATAR_ID,
        "BattleGroundAvatar",
        "onReloadDtsWeaponBullet",
        i32(int(ammo_id)) + i32(int(count)),
    )


def encode_fill_gun_bullet(gun_id, ammo_id, count):
    """Server -> client: put rounds into a worn gun magazine."""
    return entity_method(
        AVATAR_ID,
        "BattleGroundAvatar",
        "fillGunWithBullet",
        i32(int(gun_id)) + i32(int(ammo_id)) + i32(int(count)),
    )


def encode_on_wear_gun_comp(slot, comp_id, field_code=0):
    return entity_method(
        AVATAR_ID,
        "BattleGroundAvatar",
        "onWearDtsGunComp",
        i32(int(slot)) + i32(int(comp_id)) + i32(int(field_code)),
    )


def _adopt(match):
    """Move a match object created before a hot reload onto the current Match class."""
    if match is not None and type(match).__name__ == "Match":
        from battle.wire.match import Match
        if type(match) is not Match:
            match.__class__ = Match
    return match




def indexed_call(index, eid, args=b"", n_total=769):
    """Entity message for a global message index (method or property) using the same
    extended-index scheme as client_call: direct below `eff`, else msg 0x80 | (eff + (k >> 8)) + sub byte."""
    eff = 62 - (n_total + 192) // 255
    if index < eff:
        return _var16(0x80 | index, struct.pack("<I", eid) + args)
    k = index - eff
    return _var16(0x80 | (eff + (k >> 8)), struct.pack("<I", eid) + bytes([k & 0xFF]) + args)


# ---- property updates (docs/ENTITY_PROPERTY_UPDATE_FORMAT.md) --------------------------------
_PF = {'CELL_PRIVATE': 0, 'PRIVATE': 0, 'CELL_PUBLIC': 1, 'CELL': 1, 'GHOSTED': 1, 'OTHER_CLIENTS': 3, 'OTHER_CLIENT': 3,
       'OWN_CLIENT': 4, 'BASE': 8, 'BASE_AND_CLIENT': 0xC, 'CELL_PUBLIC_AND_OWN': 5, 'GHOSTED_AND_OWN': 5,
       'CELL_AND_OWN': 5, 'ALL_CLIENTS': 7, 'ALL_CLIENT': 7, 'EDITOR_ONLY': 0x40, '': 0}


def update_prop_list(entity):
    """The client's property index list for updates: parse order, first position / last definition,
    flags & 6 (includes BASE_AND_CLIENT). BattleGroundAvatar = 495 entries."""
    key = ("upd", entity)
    if key not in _CACHE:
        order, last = [], {}
        for p in defs().properties(entity):
            if p[0] not in last:
                order.append(p[0])
            last[p[0]] = p
        _CACHE[key] = [last[n][:3] for n in order if _PF.get(last[n][2], 0) & 6]
    return _CACHE[key]


def prop_update(entity, eid, name, value):
    """Server -> client change of one whole property: id 0xC0|idx (var8) for idx <= 60, else 0xFD (var16)
    + entity id + 2-byte bit path (index, more-bit 0) + value."""
    lst = update_prop_list(entity)
    idx = [p[0] for p in lst].index(name)
    if idx <= 60:
        payload = struct.pack("<I", eid) + value
        return bytes([0xC0 | idx, len(payload)]) + payload
    # bit path = index (enough bits for the list) + one "more" bit, padded to whole bytes: 2 bytes for
    # BattleGroundAvatar (495 -> 9 + 1 bits), 1 byte for BattleGroundSpace (95 -> 7 + 1). A fixed 2-byte
    # path shifted every zone value by one byte (radius x 256 on the client, 2026-11-26).
    total = (len(lst) - 1).bit_length() + 1
    nbytes = (total + 7) // 8
    path = ((idx << 1) << (8 * nbytes - total)).to_bytes(nbytes, "big")
    return _var16(0xFD, struct.pack("<I", eid) + path + value)


def update_property(entity, name, value, eid=None):
    """RO-059 encoder: property update for entity type ``entity``.
    ``value`` is the already-encoded property bytes. ``eid`` defaults to AVATAR_ID for
    BattleGroundAvatar and SPACE_ID for BattleGroundSpace; pass eid for Plane/DtsProp/Robot."""
    if eid is None:
        if entity == "BattleGroundAvatar":
            eid = AVATAR_ID
        elif entity == "BattleGroundSpace":
            eid = SPACE_ID
        elif entity == "Plane":
            eid = PLANE_ID
        else:
            raise TypeError("update_property requires eid for entity type %r" % entity)
    return prop_update(entity, eid, name, value)


def weapon_item(weapon_id, *, muzzle=0, barrel=0, magazine=0, gun_stock=0, telescope=0, hangdown=0):
    """BATTLE_GROUND_WEAPON_ITEM with weaponID and optional attachment IDs set."""
    tail = bwdefs.encode_default(defs().resolve("BATTLE_GROUND_WEAPON_ITEM"), None)[28:]
    return struct.pack(
        "<Iiiiiii",
        int(weapon_id),
        int(muzzle),
        int(barrel),
        int(magazine),
        int(gun_stock),
        int(telescope),
        int(hangdown),
    ) + tail


def safety_gear_item(item_id, durability=0):
    """BATTLE_GROUND_SAFETY_GEAR with itemID and durability set."""
    tail = bwdefs.encode_default(defs().resolve("BATTLE_GROUND_SAFETY_GEAR"), None)[8:]
    return struct.pack("<ii", int(item_id), int(durability)) + tail


def dts_weapon_magazine_bullets(mags):
    """Encode fixed-size ARRAY <of> INT32 </of> <size> 12 </size> (48 bytes)."""
    vals = [int(mags[i]) if i < len(mags) else 0 for i in range(12)]
    return struct.pack("<12i", *vals)


def dts_package_payload(items, capacity, layout_info=None):
    """Encode DTS_PACKAGE3 property update payload: itemList, layoutInfo, _packageCapacity.

    ``items`` is an iterable of ``(uuid_bytes, item_id, number)`` or
    ``(uuid_bytes, item_id, number, info_dict)``.
    """
    rows = []
    for row in items:
        if len(row) == 3:
            uid, iid, cnt = row
            info = {}
        else:
            uid, iid, cnt, info = row[0], row[1], row[2], row[3] or {}
        uid_b = bytes(uid) if not isinstance(uid, str) else uid.encode("utf-8")
        rows.append(
            bwdefs.blob(uid_b)
            + struct.pack("<ii", int(iid), int(cnt))
            + bwdefs.blob(pickle.dumps(info, protocol=2))
        )
    layout = layout_info if layout_info is not None else {}
    return (
        struct.pack("<I", len(rows))
        + b"".join(rows)
        + bwdefs.blob(pickle.dumps(layout, protocol=2))
        + struct.pack("<I", max(0, int(capacity)))
    )


def shoot_weapon_info(weapon_id, rail_id=0, hit_type=0, state_id=0):
    """Encode SHOOT_WEAPON_INFO (16 bytes)."""
    return struct.pack("<IIII", int(weapon_id) & 0xFFFFFFFF, int(rail_id) & 0xFFFFFFFF, int(hit_type), int(state_id))


def shoot_weapon_info_with_appearance(weapon_id, rail_id=0, hit_type=0, state_id=0, appearance_id=0, suit_id=0):
    """Encode SHOOT_WEAPON_INFO_WITH_APPEARANCE (24 bytes)."""
    return struct.pack(
        "<IIIIii",
        int(weapon_id) & 0xFFFFFFFF,
        int(rail_id) & 0xFFFFFFFF,
        int(hit_type),
        int(state_id),
        int(appearance_id),
        int(suit_id),
    )


def damage_source(damage, timestamp, kind, entity_id, name=""):
    """Encode DAMAGE_SOURCE struct."""
    return struct.pack("<iQii", int(damage), int(timestamp), int(kind), int(entity_id)) + bwdefs.blob(
        str(name).encode("utf-8")
    )

__all__ = [
    'HERE',
    'MSG_CREATE_ENTITY',
    'MSG_ENTER_AOI',
    'MSG_LEAVE_AOI',
    'MSG_FORCED_POSITION',
    'NO_ID_ALIAS',
    'CLIENT_FLAGS',
    'OTHER_CLIENT_FLAGS',
    '_DEFS',
    '_TYPES',
    'defs',
    'client_type',
    'client_props',
    'other_client_props',
    'prop_index',
    '_var16',
    'enter_aoi',
    'leave_aoi',
    '_direction',
    'prop_data',
    'create_entity',
    'i8',
    'i32',
    'f32',
    'vec2',
    'vec3',
    'arr_i32',
    'arr_vec3',
    'FLIGHT_START',
    'FLIGHT_ROUTE',
    'FLIGHT_SPEED',
    'FLIGHT_POS_EVERY',
    '_PLANE',
    'FLIGHT_STEPS',
    'SPACE_ID',
    'PLANE_ID',
    'debug_command',
    'PLANE_HEIGHT',
    'PLANE_SPEED',
    'plane_path',
    'CELL_SPACE_ID',
    'forced_position',
    'ZONE_INIT',
    'ZONE_STAGES',
    'ZONE_TIME_SCALE',
    'ZONE_DAMAGE',
    'MAX_HP',
    'STATE_DIED',
    'RESULT_GAME_TYPE',
    'RESULT_TOTAL',
    'die_call',
    'result_call',
    'hp_messages',
    'ZONE_AUTO',
    '_toward',
    'AUTO_BOARD',
    'BOARD_DELAY',
    'PARACHUTE_HEIGHT',
    'LAND_HEIGHT',
    'MSG_AVATAR_UPDATE',
    'MSG_DETAILED_POSITION',
    'detailed_position',
    'board_entities',
    'board_player',
    'board_messages',
    'AVATAR_ID',
    'CM_DELTAS',
    'PROP_BASE',
    '_CACHE',
    'entity_type_of',
    'exposed_cell',
    'client_methods',
    'client_call',
    'entity_method',
    'EXPOSED_SHIFT',
    'EXPOSED_SHIFT_FROM',
    'avatar_raw_index',
    'avatar_wire_index',
    'decode_request',
    '_PROP_TYPES',
    'PLAYER_POSES',
    'prop_type',
    '_BATTLE_PROP_ROWS',
    '_battle_prop_row',
    'PACKAGE_COMBAT_TYPES',
    'package_item_ok',
    'NOISY',
    'GUN_AMMO',
    'GUN_AMMO_GRANT',
    'GUN_MAG',
    'EX_MAG_BONUS',
    'WEAPON_COMBAT_SPECS',
    'weapon_combat_spec',
    'gun_mag_size',
    'gun_comp_field',
    'encode_on_reload_bullet',
    'encode_fill_gun_bullet',
    'encode_on_wear_gun_comp',
    '_adopt',
    'indexed_call',
    '_PF',
    'update_prop_list',
    'prop_update',
    'update_property',
    'weapon_item',
    'safety_gear_item',
    'dts_weapon_magazine_bullets',
    'dts_package_payload',
    'shoot_weapon_info',
    'shoot_weapon_info_with_appearance',
    'POSE_STAND',
    'POSE_FALL',
    'POSE_PARACHUTE',
    'FALL_NORMAL',
    'FALL_BEFORE',
    'FALL_CAN',
    'FALL_BEFORE_OPEN',
    'FALL_CAN_OPEN',
    'FALL_OPENED',
    'STATE_NORMAL',
    'STATE_PARACHUTE',
    'GS_READY',
    'GS_PREPARE',
    'GS_BEFORE_FIGHT',
    'GS_FIGHT',
    'GS_END',
    'BANNER_WIN_SINGLE',
    'BANNER_LOSE',
    'BANNER_LOSE_SINGLE_TOP10',
    'damage_source',
]

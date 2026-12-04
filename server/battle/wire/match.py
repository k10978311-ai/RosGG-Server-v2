"""Match state for one battle. Encoding helpers live in battle.wire.codec."""

import json
import math
import os
import pickle
import struct

import protocol.codecs.bwdefs as bwdefs
from core.paths import EXTRACT_DIR, SERVER_ROOT

from battle.wire.codec import (
    HERE,
    MSG_CREATE_ENTITY,
    MSG_ENTER_AOI,
    MSG_LEAVE_AOI,
    MSG_FORCED_POSITION,
    NO_ID_ALIAS,
    CLIENT_FLAGS,
    OTHER_CLIENT_FLAGS,
    _DEFS,
    _TYPES,
    defs,
    client_type,
    client_props,
    other_client_props,
    prop_index,
    _var16,
    enter_aoi,
    leave_aoi,
    _direction,
    prop_data,
    create_entity,
    i8,
    i32,
    f32,
    vec2,
    vec3,
    arr_i32,
    arr_vec3,
    FLIGHT_START,
    FLIGHT_ROUTE,
    FLIGHT_SPEED,
    FLIGHT_POS_EVERY,
    _PLANE,
    FLIGHT_STEPS,
    SPACE_ID,
    PLANE_ID,
    debug_command,
    PLANE_HEIGHT,
    PLANE_SPEED,
    plane_path,
    CELL_SPACE_ID,
    forced_position,
    ZONE_INIT,
    ZONE_STAGES,
    ZONE_TIME_SCALE,
    ZONE_DAMAGE,
    MAX_HP,
    STATE_DIED,
    RESULT_GAME_TYPE,
    RESULT_TOTAL,
    die_call,
    result_call,
    hp_messages,
    ZONE_AUTO,
    _toward,
    AUTO_BOARD,
    BOARD_DELAY,
    PARACHUTE_HEIGHT,
    LAND_HEIGHT,
    MSG_AVATAR_UPDATE,
    MSG_DETAILED_POSITION,
    detailed_position,
    board_entities,
    board_player,
    board_messages,
    AVATAR_ID,
    CM_DELTAS,
    PROP_BASE,
    _CACHE,
    entity_type_of,
    exposed_cell,
    client_methods,
    client_call,
    entity_method,
    EXPOSED_SHIFT,
    EXPOSED_SHIFT_FROM,
    avatar_raw_index,
    avatar_wire_index,
    decode_request,
    _PROP_TYPES,
    PLAYER_POSES,
    prop_type,
    _BATTLE_PROP_ROWS,
    _battle_prop_row,
    PACKAGE_COMBAT_TYPES,
    package_item_ok,
    NOISY,
    GUN_AMMO,
    GUN_AMMO_GRANT,
    GUN_MAG,
    EX_MAG_BONUS,
    WEAPON_COMBAT_SPECS,
    weapon_combat_spec,
    gun_mag_size,
    gun_comp_field,
    encode_on_reload_bullet,
    encode_fill_gun_bullet,
    encode_on_wear_gun_comp,
    _adopt,
    indexed_call,
    _PF,
    update_prop_list,
    prop_update,
    update_property,
    weapon_item,
    safety_gear_item,
    dts_weapon_magazine_bullets,
    dts_package_payload,
    shoot_weapon_info,
    shoot_weapon_info_with_appearance,
    POSE_STAND,
    POSE_FALL,
    POSE_PARACHUTE,
    FALL_NORMAL,
    FALL_BEFORE,
    FALL_CAN,
    FALL_BEFORE_OPEN,
    FALL_CAN_OPEN,
    FALL_OPENED,
    STATE_NORMAL,
    STATE_PARACHUTE,
    GS_READY,
    GS_PREPARE,
    GS_BEFORE_FIGHT,
    GS_FIGHT,
    GS_END,
    BANNER_WIN_SINGLE,
    BANNER_LOSE,
    BANNER_LOSE_SINGLE_TOP10,
    damage_source,
)

class Match:
    """Server-side state of the current in-match world (doors, loot)."""

    def __init__(self):
        self.doors = {}          # elemID -> state
        self.props = {}          # eid -> (propID, amount)
        self.next_prop = PROP_BASE
        self.seen = set()
        self.gun_slots = {1: 0, 2: 0}    # weapon slot -> weaponID
        self.leave = False               # set by Quit Game; the gateway returns the client to the lobby
        self.pos = None                  # last (x, y, z) from the client's position message (msg 3)
        self.max_y = None                # highest y seen, to tell a fall from standing still
        self.still_since = None
        self.landed = False
        self.on_plane = False
        self.stage = "ground"            # ground -> spawned -> plane -> falling -> parachute -> landed
        self.stage_time = 0.0
        self.ground_y = 0.0
        self.plane_pos = None
        self.map_id = int(os.environ.get("BATTLE_MAP", "700"))
        import time
        self.t_start = time.time()       # survival time (match_results.survival_seconds)

    def _set_stage(self, stage, log):
        import time
        log("      [BATTLE] stage %s -> %s (pos %s)" % (self.stage, stage, tuple(round(v, 1) for v in self.pos) if self.pos else None))
        self.stage, self.stage_time = stage, time.time()

    def plane_position(self, now):
        """(position, yaw, finished) of the plane on its route at time `now`."""
        import math
        fl = self.flight
        (x1, y, z1), (x2, _y, z2) = fl["start"], fl["end"]
        length = math.hypot(x2 - x1, z2 - z1)
        k = min((now - fl["t0"]) * FLIGHT_SPEED / max(length, 1.0), 1.0)
        return (x1 + (x2 - x1) * k, y, z1 + (z2 - z1) * k), math.atan2(x2 - x1, z2 - z1), k >= 1.0

    def release_from_plane(self, start, log=print):
        """Off the plane at `start`: planeID 0, forcedPosition, CAN_FALL; the fall phases follow
        (_parachute_phase) and on_position lands the player."""
        self.on_plane = False
        if getattr(self, "stage", None) in ("plane", "spawned"):
            self._set_stage("falling", log)
        self.jump_y, self.fall_phase, self.fall_started, self.chute_open = start[1], FALL_CAN, False, False
        log("      [BATTLE] jump: off the plane at (%.0f, %.0f, %.0f) -> CAN_FALL" % tuple(start))
        return (prop_update("BattleGroundAvatar", AVATAR_ID, "planeID", i32(0))
                + forced_position(AVATAR_ID, tuple(start))
                + prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(FALL_CAN)))

    def flight_tick(self, now, log=print):
        """Fly the plane along its route (detailedPosition every FLIGHT_POS_EVERY s); at the end of the
        route a player still aboard is released as if the Jump button was pressed."""
        fl = getattr(self, "flight", None)
        if not fl or fl["done"] or now - fl["last"] < FLIGHT_POS_EVERY:
            return b""
        fl["last"] = now
        pos, yaw, finished = self.plane_position(now)
        out = detailed_position(PLANE_ID, pos, (0.0, 0.0, yaw))
        if finished:
            fl["done"] = True
            log("      [BATTLE] plane reached the end of its route at (%.0f, %.0f, %.0f)" % pos)
            if getattr(self, "jump_y", None) is None:          # still aboard: forced jump
                out += self.release_from_plane(pos, log)
        return out

    def zone_start(self, now, scale=None, log=print, away=False):
        """Stage 1: FIGHT, the initial blue circle and the first white circle (toward the player, or to the
        far side of the blue circle with away=True, for damage tests)."""
        self.zone = {"stage": 0, "phase": "wait", "t0": now, "scale": ZONE_TIME_SCALE if scale is None else scale,
                     "blue": ZONE_INIT, "last_sent": 0.0, "away": away, "last_damage": now, "poison": False}
        log("      [BATTLE] zone start (time scale %.2f%s)" % (self.zone["scale"], ", away" if away else ""))
        out = b""
        if not getattr(self, "hp", None):
            self.hp = MAX_HP
            out += hp_messages(MAX_HP, MAX_HP)
        return (out + prop_update("BattleGroundSpace", SPACE_ID, "gameStatus", i32(GS_FIGHT))
                + self._zone_blue(ZONE_INIT) + self._zone_next_white(now, log))

    def _zone_blue(self, circle):
        (x, z), r = circle
        return (prop_update("BattleGroundSpace", SPACE_ID, "blueCircleCenter", vec2(x, z))
                + prop_update("BattleGroundSpace", SPACE_ID, "blueCircleRadius", i32(int(r))))

    def _zone_next_white(self, now, log):
        zs = self.zone
        wait, _scale_t, radius = ZONE_STAGES[zs["stage"]]
        (bx, bz), br = zs["blue"]
        player = (self.pos[0], self.pos[2]) if getattr(self, "pos", None) else (bx, bz)
        if zs.get("away"):                                   # opposite side of the blue circle
            player = (2 * bx - player[0], 2 * bz - player[1])
        cx, cz = _toward((bx, bz), player, max(br - radius, 0))
        zs.update(white=((cx, cz), radius), phase="wait", t0=now)
        secs = int(wait * zs["scale"])
        log("      [BATTLE] zone stage %d: white (%.0f, %.0f) r %d, shrink in %d s" % (zs["stage"] + 1, cx, cz, radius, secs))
        return (prop_update("BattleGroundSpace", SPACE_ID, "circleStage", i32(zs["stage"] + 1))
                + prop_update("BattleGroundSpace", SPACE_ID, "whiteCircleCenter", vec2(cx, cz))
                + prop_update("BattleGroundSpace", SPACE_ID, "whiteCircleRadius", i32(radius))
                + client_call("BattleGroundSpace", "updateCircleRestTime", SPACE_ID, i32(secs)))

    def zone_tick(self, now, log=print):
        """Advance the zone: wait -> shrink (blue interpolated toward white, ~1 s steps) -> next stage."""
        zs = getattr(self, "zone", None)
        if not zs:
            return b""
        dmg = self._zone_damage(now, log)
        if zs.get("done"):
            return dmg
        rest = self._zone_shrink(now, log)
        return dmg + rest

    def _zone_damage(self, now, log):
        """Outside the blue circle: -DAMAGE hp every INTERVAL s (stage values), isInPoisonArea on the edge
        crossing, showPoisonEffect on each hit; at 0 hp battleState Died."""
        import math
        zs = self.zone
        if not getattr(self, "pos", None) or getattr(self, "hp", 0) <= 0:
            return b""
        (bx, bz), br = zs["blue"]
        outside = math.hypot(self.pos[0] - bx, self.pos[2] - bz) > br
        out = b""
        if outside != zs["poison"]:
            zs["poison"] = outside
            log("      [BATTLE] %s the safe zone (hp %d)" % ("left" if outside else "back in", self.hp))
            out += prop_update("BattleGroundAvatar", AVATAR_ID, "isInPoisonArea", i8(1 if outside else 0))
        amount, every = ZONE_DAMAGE[min(zs["stage"], len(ZONE_DAMAGE) - 1)]
        if not outside or now - zs["last_damage"] < every:
            return out
        zs["last_damage"] = now
        self.hp = max(self.hp - amount, 0)
        out += hp_messages(self.hp) + client_call("BattleGroundAvatar", "showPoisonEffect", AVATAR_ID)
        if self.hp == 0:
            log("      [BATTLE] killed by the zone")
            out += prop_update("BattleGroundAvatar", AVATAR_ID, "battleState", i8(STATE_DIED))
            out += self.finish(RESULT_TOTAL, log)       # alone in the match: last place
        return out

    def finish(self, rank, log=print, total=None):
        """Result screen (once per match). Its Exit button returns the player to the lobby."""
        if getattr(self, "finished", False):
            return b""
        self.finished = True
        total = total or RESULT_TOTAL
        import infrastructure.api.account_link as account_link                  # the avatar's gid (ros_server sends account_link.current_gid())
        gid = account_link.current_gid()
        linked = account_link.current() or {}
        name = linked.get("nickname") or os.environ.get("TEST_ACCOUNT_NAME") or "Player"
        log("      [BATTLE] match result: rank %d / %d (gid %s)" % (rank, total, gid))
        import battle.results.store as match_results
        match_results.save(self, gid, name, rank, total, won=rank == 1, log=log)
        kills = int(getattr(self, "kills", 0) or 0)
        import battle.results.report as match_report
        exp = match_report.match_exp(gid, rank, total, kills, log=log)            # 21.07/21.08
        self._report_match(rank, kills, log)                                       # RO-070, non-blocking
        out = die_call() if getattr(self, "hp", 0) <= 0 else b""
        return out + result_call(rank, total, gid, name, kills=kills,
                                 collected=getattr(self, "collected", 0), exp=exp)

    def _report_match(self, rank, kills, log=print):
        """POST the result to RoS_Server (account_link.record_match); never raises into the match."""
        try:
            import time
            from battle.results.end_match import MatchCounters, build_match_report
            from battle.results.report import post_match
            counters = MatchCounters(kills=kills, collect_count=int(getattr(self, "collected", 0) or 0),
                                     fight_time_seconds=max(0, int(time.time() - self.t_start)))
            post_match(build_match_report(counters, placement=max(1, min(int(rank), 200))), log=log)
        except Exception as e:
            log("      [BATTLE] match report failed: %r" % (e,))

    def _zone_shrink(self, now, log):
        zs = self.zone
        wait, scale_t, _radius = ZONE_STAGES[zs["stage"]]
        if zs["phase"] == "wait":
            if now - zs["t0"] < wait * zs["scale"]:
                return b""
            zs.update(phase="shrink", t0=now, start=zs["blue"])
            secs = int(scale_t * zs["scale"])
            log("      [BATTLE] zone stage %d shrinking over %d s" % (zs["stage"] + 1, secs))
            (sx, sz), sr = zs["start"]
            return (prop_update("BattleGroundSpace", SPACE_ID, "blueCircleStartCenter", vec2(sx, sz))
                    + prop_update("BattleGroundSpace", SPACE_ID, "blueCircleStartRadius", i32(int(sr)))
                    + client_call("BattleGroundSpace", "updateCircleRestTime", SPACE_ID, i32(secs)))
        if now - zs.get("last_sent", 0) < 1.0:
            return b""
        zs["last_sent"] = now
        k = min((now - zs["t0"]) / max(scale_t * zs["scale"], 0.1), 1.0)
        (sx, sz), sr = zs["start"]
        (wx, wz), wr = zs["white"]
        zs["blue"] = ((sx + (wx - sx) * k, sz + (wz - sz) * k), sr + (wr - sr) * k)
        out = self._zone_blue(zs["blue"])
        if k >= 1.0:
            if zs["stage"] + 1 >= len(ZONE_STAGES):
                zs["done"] = True
                log("      [BATTLE] zone closed")
                if getattr(self, "hp", 0) > 0:             # survived the last circle: win
                    out += self.finish(1, log)
                return out
            zs["stage"] += 1
            out += self._zone_next_white(now, log)
        return out

    def on_message(self, msgid, payload, log=print):
        """Match timeline driven by client traffic: auto-boarding, then parachute / landing by height
        (freefall ignores terrain on this client, so the server must change fallPhase)."""
        _adopt(self)
        import time
        fl = self.flight_tick(time.time(), log)
        if fl:
            return fl
        zone = b""
        if getattr(self, "zone", None):
            zone = self.zone_tick(time.time(), log)
        elif ZONE_AUTO and getattr(self, "landed", False):
            zone = self.zone_start(time.time(), log=log)
        if zone:
            return zone
        if (wo := __import__("battle.world.service", fromlist=["service"]).hook_message(self, msgid, payload, log)): return wo   # lane 5: vehicles, airdrop
        if msgid == MSG_AVATAR_UPDATE and len(payload) >= 12:
            self.pos = struct.unpack_from("<3f", payload)
        if not getattr(self, "stage", None):
            self.stage, self.stage_time, self.pos = "ground", 0.0, getattr(self, "pos", None)
        if 0x80 <= msgid <= 0xBF and not getattr(self, "map_up", 0):
            self.map_up = time.time()        # first cell call = HUD up, player standing on the map
        if self.pos is None:
            return b""
        x, y, z = self.pos
        # Spawn the plane only once the player stands on the terrain: the avatar is created at exactly
        # (0, 0, 0) and the first different report is the client placing it on the ground. A plane
        # entering the world during the loading screen runs getOnPlane -> enterObserverMode too early
        # (script error, then the client hung - ANR - on 2026-11-21).
        settled = abs(x) + abs(y) + abs(z) > 0.01
        if (self.stage == "ground" and AUTO_BOARD and settled and getattr(self, "map_up", 0)
                and time.time() - self.map_up >= 2.0):
            self.ground_y = y
            data, self.plane_pos = board_entities(self.map_id, (x, z), y)
            self._set_stage("spawned", log)
            return data
        if self.stage == "spawned" and time.time() - self.stage_time >= BOARD_DELAY:
            self._set_stage("plane", log)
            self.board_try = time.time()
            return board_player()
        # set_planeID during the loading screen does not attach the player (getOnPlane needs the loaded
        # plane model): while position reports still show the ground, re-send planeID every 5 s.
        # The first reports can be the raw spawn point (0, 0, 0) before the player settles on the
        # terrain (ground was y -468 at map 700's spawn), so keep the ground height current until the
        # player is up on the plane.
        plane_y = self.plane_pos[1] if getattr(self, "plane_pos", None) else self.ground_y + PLANE_HEIGHT
        if self.stage in ("spawned", "plane") and y < plane_y - 100:
            self.ground_y = y
        if (self.stage == "plane" and y < plane_y - 100
                and time.time() - getattr(self, "board_try", 0) >= 5.0):
            self.board_try = time.time()
            log("      [BATTLE] not on the plane yet (y %.1f): re-sending planeID" % y)
            return prop_update("BattleGroundAvatar", AVATAR_ID, "planeID", i32(0)) + board_player()
        if self.stage == "falling" and y <= self.ground_y + PARACHUTE_HEIGHT:
            self._set_stage("parachute", log)
            if getattr(self, "chute_client", False) or getattr(self, "chute_open", False):
                return b""                   # the client opened it (button or its own height check)
            return (prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(FALL_CAN_OPEN))
                    + prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(FALL_OPENED)))
        if self.stage == "parachute" and y <= self.ground_y + LAND_HEIGHT:
            self._set_stage("landed", log)
            # back to the normal state a little above the ground; normal physics collides with the
            # real terrain, so uneven ground still ends with the player standing on it
            return (prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(FALL_NORMAL))
                    + prop_update("BattleGroundAvatar", AVATAR_ID, "battleState", i8(STATE_NORMAL))
                    + prop_update("BattleGroundAvatar", AVATAR_ID, "hasLanded", i8(1))
                    + forced_position(AVATAR_ID, (x, max(y, self.ground_y) + 2.0, z))
                    + prop_update("BattleGroundSpace", SPACE_ID, "gameStatus", i32(GS_FIGHT)))
        return b""

    def on_position(self, payload, now, log=print):
        """Client position message (msg 3: 8 header bytes, then x, y, z float32). Detects the end of the
        skydive (a long fall, then no vertical movement) and replies with fallPhase NORMAL / flightStage
        Ground so the client leaves the skydive pose. Measured: the client keeps its own physics, so it
        stops at the terrain by itself; the server only has to change state. Returns reply bytes."""
        _adopt(self)
        if len(payload) < 20 or self.landed:
            return b""
        x, y, z = struct.unpack_from("<3f", payload, 8)
        last = self.pos
        self.pos = (x, y, z)
        self.max_y = y if self.max_y is None else max(self.max_y, y)
        chute = self._parachute_phase(y, log)
        if chute:
            return chute
        if last is None or self.max_y - y < float(os.environ.get("LAND_MIN_FALL", "1000")):
            return b""
        if abs(y - last[1]) > 0.5:
            self.still_since = None
            return b""
        self.still_since = self.still_since or now
        if now - self.still_since < float(os.environ.get("LAND_STILL_SECS", "1.0")):
            return b""
        self.landed = True
        log("      [BATTLE] landed at (%.0f, %.0f, %.0f) -> fallPhase 0, flightStage 2" % (x, y, z))
        return (prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(0))
                + prop_update("BattleGroundAvatar", AVATAR_ID, "flightStage", i32(2))
                + prop_update("BattleGroundAvatar", AVATAR_ID, "battleState", i8(STATE_NORMAL))
                + prop_update("BattleGroundAvatar", AVATAR_ID, "hasLanded", i8(1)))

    def _parachute_phase(self, y, log):
        """Server-driven fall phases after the Jump button (the client does not always send fall()).
        Heights are fractions of the drop from the jump point to FLIGHT_GROUND (the measured terrain under
        FLIGHT_START), since the map's unit is not confirmed:
          falling        -> fallPhase BEFORE_OPEN_PARACHUTE + battleState Parachute (skydive HUD)
          CHUTE_BUTTON   -> CAN_OPEN_PARACHUTE (UIBattlegroundsFall shows the parachute button; the button
                            runs the client's own state machine, TRIGGER_OPEN_PARACHUTE)
          CHUTE_AUTO     -> PARACHUTE_OPENED if the player has not opened it."""
        jump_y = getattr(self, "jump_y", None)
        if jump_y is None or getattr(self, "chute_open", False):
            return b""
        ground = float(os.environ.get("FLIGHT_GROUND", "-677"))
        drop = max(jump_y - ground, 1.0)
        done = (jump_y - y) / drop                    # 0 at the jump point, 1 on the ground
        # Reports sent before the forcedPosition arrives still carry the old position (seen: a stale
        # -677 stepped all phases at once). Start once a report is near the jump height.
        if not getattr(self, "fall_started", False):
            if done > 0.05:
                return b""
            self.fall_started = True
        phase = getattr(self, "fall_phase", FALL_CAN)
        out = b""
        # The client has its own height check (helpers/move_unit.MoveUnit.checkBattleGroundHeight): at
        # heightCanOpenParachute it sends changeFallPhase(CAN_OPEN), at heightMustOpenParachute it fires
        # TRIGGER_OPEN_PARACHUTE itself (07.10). chute_client (trigger "chute client") leaves both to it.
        client_chute = getattr(self, "chute_client", os.environ.get("CHUTE_MODE", "server") == "client")
        if phase < FALL_BEFORE_OPEN and done >= 0.02:
            phase = FALL_BEFORE_OPEN
            out += prop_update("BattleGroundAvatar", AVATAR_ID, "battleState", i8(STATE_PARACHUTE))
        elif client_chute:
            pass
        elif phase == FALL_BEFORE_OPEN and done >= float(os.environ.get("CHUTE_BUTTON", "0.6")):
            phase = FALL_CAN_OPEN
        # fallPhase 5 sent by the server only changes the HUD icon (measured 2026-11-26: speed stayed 162
        # km/h); the canopy needs the client's own button (TRIGGER_OPEN_PARACHUTE). Late fallback only.
        elif phase == FALL_CAN_OPEN and done >= float(os.environ.get("CHUTE_AUTO", "0.95")):
            phase = FALL_OPENED
            self.chute_open = True
        if phase == getattr(self, "fall_phase", FALL_CAN):
            return b""
        self.fall_phase = phase
        log("      [BATTLE] fall %.0f%% (y %.0f) -> fallPhase %d" % (done * 100, y, phase))
        return out + prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(phase))

    def handle(self, msgid, payload, log=print):
        """Reply bytes (possibly empty) for one client message."""
        _adopt(self)
        req = decode_request(msgid, payload)
        if req is None:
            return b""
        eid, entity, name, args = req
        self.seen.add((entity, name))
        if name not in NOISY:
            log("      [BATTLE] <- %s(%s).%s args=%s" % (entity, eid, name, args.hex()))
        if (wr := __import__("battle.world.service", fromlist=["service"]).hook_handle(self, eid, entity, name, args, log)) is not None: return wr   # lane 5
        if entity == "BattleGroundAvatar" and name == "changePose" and args:
            pose = struct.unpack("<b", args[:1])[0]
            # const.PlayerPose (read on LDPlayer 2026-11-30): STAND 0, SQUAT 1, CRAWL 2, WOUNDED 3, FALL 5,
            # PARACHUTE 6, SWIM 7, STRETCH 8, DRIVE 9, HANG 10, EQUIP_VEHICLE 11, HIGH_SPEED_GLIDE 12,
            # LOW_SPEED_GLIDE 14, OPEN_PARAGLIDING 15. The camera follows the pose
            # (PlayerCameraController.onChangePose: FALL -> setToPreParachuteMode, PARACHUTE -> post-parachute);
            # answering only 0-2 left the freefall / parachute camera far away (2026-11-30).
            if pose in PLAYER_POSES:
                return prop_update("BattleGroundAvatar", AVATAR_ID, "pose", i8(pose))
            return b""
        # Skydive / parachute. The client sends fall() once it is free-falling (after fallPhase 2 CAN_FALL)
        # and drives later phases itself with changeFallPhase / changeGlidePhase; the server applies them
        # to the own-client properties. const.FallPhase: NORMAL 0, BEFORE_FALL 1, CAN_FALL 2,
        # BEFORE_OPEN_PARACHUTE 3, CAN_OPEN_PARACHUTE 4, PARACHUTE_OPENED 5.
        if entity == "BattleGroundAvatar" and name == "fall":
            if getattr(self, "chute_open", False):     # fall() again just before touchdown: keep the canopy
                return b""
            phase = int(os.environ.get("FALL_REPLY_PHASE", "3"))
            self.fall_phase = phase
            log("      [BATTLE] fall -> fallPhase %d" % phase)
            return prop_update("BattleGroundAvatar", AVATAR_ID, "fallPhase", i8(phase))
        if entity == "BattleGroundAvatar" and name in ("changeFallPhase", "changeGlidePhase") and args:
            phase = struct.unpack("<b", args[:1])[0]
            prop = "fallPhase" if name == "changeFallPhase" else "glidePhase"
            if prop == "fallPhase":
                self.fall_phase = phase
                if phase == FALL_OPENED:                 # the player opened the parachute (client button)
                    self.chute_open = True
            log("      [BATTLE] %s(%d) -> %s %d" % (name, phase, prop, phase))
            return prop_update("BattleGroundAvatar", AVATAR_ID, prop, i8(phase))
        # Jump button (UIBattlegroundsFall.doOnBtnJumpPlaneClick -> cell.requestGetOffPlane(), exposed
        # index 77; logged as stopHeal before the decoder's shift fix). Release as in FLIGHT_STEPS: off the
        # plane, lifted to the flight point, CAN_FALL; the client then free-falls on its own physics,
        # sends fall() (answered above with fallPhase 3) and on_position lands it.
        if entity == "BattleGroundAvatar" and name == "requestGetOffPlane":
            import time
            if getattr(self, "jump_y", None) is not None:      # already released (end of route / double tap)
                return b""
            if getattr(self, "flight", None):
                start = self.plane_position(time.time())[0]    # where the plane is now
            else:
                start = getattr(self, "jump_point", None) or FLIGHT_START
            return self.release_from_plane(start, log)
        if entity == "BattleGroundAvatar" and name == "doPutGun" and args:
            return prop_update("BattleGroundAvatar", AVATAR_ID, "isPutgun", args[:1])
        if entity == "BattleGroundAvatar" and name in ("requestLeaveSpaceBeforeWin", "suicideFromClient"):
            self.leave = True
            return b""
        if entity == "BattleGroundSpace" and name == "openElement":
            elem, state = struct.unpack("<ib", args[:5])
            self.doors[elem] = state
            return client_call("BattleGroundSpace", "onElementOpen", SPACE_ID, args[:5])
        if entity == "BattleGroundSpace" and name == "closeElement":
            elem = struct.unpack("<i", args[:4])[0]
            self.doors[elem] = 0
            return client_call("BattleGroundSpace", "onElementClose", SPACE_ID, args[:4])
        if entity == "DtsProp" and name == "tryPickUp" and eid in self.props:
            prop_id, amount = self.props.pop(eid)
            if not package_item_ok(prop_id):
                log("      [BATTLE] pickup rejected cosmetic prop %s (not for package)" % prop_id)
                return leave_aoi(eid)
            self.collected = getattr(self, "collected", 0) + 1
            log("      [BATTLE] pickup prop %s x%s (entity %s, %s)" % (prop_id, amount, eid, prop_type(prop_id)))
            if prop_type(prop_id) == "Gun":
                slot = next((s for s in (1, 2) if not self.gun_slots[s]), 1)
                self.gun_slots[slot] = prop_id
                return (leave_aoi(eid)
                        + prop_update("BattleGroundAvatar", AVATAR_ID, "dtsWeapon%d" % slot, weapon_item(prop_id))
                        + prop_update("BattleGroundAvatar", AVATAR_ID, "dtsCurWeapon", i32(slot))
                        + client_call("BattleGroundAvatar", "onWearDtsWeapon", AVATAR_ID, i32(slot))
                        + client_call("BattleGroundAvatar", "onPickUpPropEntity", AVATAR_ID))
            import pickle
            info = bwdefs.blob(pickle.dumps({"ex_tm": 0}, protocol=2))
            item = bwdefs.blob(os.urandom(16)) + i32(amount) + info + i32(0)
            add = i32(prop_id) + struct.pack("<I", 1) + item + i8(0) + i32(0)
            return (leave_aoi(eid) + client_call("BattleGroundAvatar", "onAddDtsItem", AVATAR_ID, add)
                    + client_call("BattleGroundAvatar", "onPickUpPropEntity", AVATAR_ID))
        return b""

"""Attach shared PlayerRuntimeState to MatchSession and drive lifecycle hooks (P0 player seam).

Echoes ``changePose`` and records sprint / swim / crouch / prone. Does **not** start its own MatchTimeline — hooks attach to
the space/plane timeline after other modules load (deferred register).
"""

from __future__ import annotations

import os
import struct

import battle.wire as bf
from battle import player_entity as pe
from battle import requests as reqs

_POSE_METHODS = frozenset({
    "changePose",
    "onTryingToRun",
    "jumpStart",
    "jumpEnd",
    "vault",
    "switchOperateMode",
    "skydive2MoveDir",
    "skydiveMoveDir",
})

# Change Angle cycles these third-person distances (game units, ~10 cm). 3 is first person.
_CAMERA_DISTANCE = {0: 20.0, 1: 40.0, 2: 70.0, 3: 0.0}
_GROUND_LIFECYCLES = frozenset({pe.LIFECYCLE_PREP, pe.LIFECYCLE_GROUND, pe.LIFECYCLE_VEHICLE})


def island_stand_bytes() -> bytes:
    """Prep-island corrections sent once the avatar exists.

    The HUD draws hp == 100 at 35% white, which looks empty. 99 of 100 is solid white.
    fallPhase normal, planeID 0 and a standing pose clear a stuck skydive on the island.
    flightStage is left alone: 2 means "landed" and would skip the aircraft.
    """
    return (
        bf.hp_messages(99, 100)
        + bf.update_property("BattleGroundAvatar", "battleState", bf.i8(bf.STATE_NORMAL))
        + bf.update_property("BattleGroundAvatar", "fallPhase", bf.i8(bf.FALL_NORMAL))
        + bf.update_property("BattleGroundAvatar", "planeID", bf.i32(0))
        + bf.update_property("BattleGroundAvatar", "pose", bf.i8(bf.POSE_STAND))
    )


def publish_island_stand(session) -> None:
    """Pin the joined player to the fixed island stand. Safe to call again; boarding replaces it."""
    if session is None or getattr(session, "closed", False):
        return
    from battle.world.space import prepare_island_position

    stand = prepare_island_position()
    player = getattr(session, "player", None)
    if player is not None and getattr(player, "alive", True):
        player.max_health = 100.0
        if float(player.health) >= 99.0:
            player.health = 99.0
        player.lifecycle = pe.LIFECYCLE_PREP
        player.stance = pe.STANCE_STANDING
        player.movement_state = pe.MOVEMENT_IDLE
        if hasattr(player, "sync_position"):
            player.sync_position(*stand)
    session.enqueue(island_stand_bytes() + bf.forced_position(bf.AVATAR_ID, stand))
    session._log(
        "      [BATTLE] island stand: fixed (%.0f, %.0f, %.0f), hp 99/100, waiting for the countdown"
        % stand
    )


class PlayerRuntimeModule:
    """Owns the human player record and combatant registry for one session."""

    def __init__(self, session):
        self.session = session
        if getattr(session, "player", None) is None:
            session.player = pe.new_human_player()
        if not hasattr(session, "combatants"):
            session.combatants = {}
        session.combatants[session.player.player_id] = session.player
        session.player.reset_battle_loadout()
        session.player.lifecycle = pe.LIFECYCLE_MATCH_LOADING
        self._hooks_attached = False
        session.on_inbound(self._is_movement, self._on_movement)
        flow = getattr(session, "flow", None)
        if flow is not None and hasattr(flow, "on_enter"):
            flow.on_enter("waiting", lambda _stage: publish_island_stand(session))

    def _is_movement(self, msgid, payload):
        if not (reqs.MSGID_MIN <= int(msgid) <= reqs.MSGID_MAX):
            return False
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        return call is not None and call.entity == "BattleGroundAvatar" and call.method in _POSE_METHODS

    def _on_movement(self, msgid, payload):
        """Record stance, jump, look direction, and camera angle. Echo the client methods the HUD waits on."""
        call = reqs.decode(int(msgid), payload or b"", log=self.session._log)
        if call is None or call.method not in _POSE_METHODS:
            return b""
        player = self.session.player
        if player is None:
            return b""
        if call.method == "onTryingToRun":
            return self._on_sprint(player, call.args)
        if call.method == "jumpStart":
            return self._on_jump_start(player, call.args)
        if call.method == "jumpEnd":
            return self._on_jump_end(player, call.args)
        if call.method == "vault":
            return self._on_vault(player, call.args)
        if call.method == "switchOperateMode":
            return self._on_camera(player, call.args)
        if call.method in ("skydive2MoveDir", "skydiveMoveDir"):
            return self._on_look(player, call.method, call.args)
        if not call.args:
            return b""
        pose = struct.unpack("<b", call.args[:1])[0]
        if pose not in bf.PLAYER_POSES:
            return b""
        if pose == 1:
            player.stance = pe.STANCE_CROUCH
            player.movement_state = pe.MOVEMENT_WALK
        elif pose == 2:
            player.stance = pe.STANCE_PRONE
            player.movement_state = pe.MOVEMENT_WALK
        elif pose == 7:
            player.stance = pe.STANCE_STANDING
            player.movement_state = pe.MOVEMENT_SWIM
        elif pose == 0:
            player.stance = pe.STANCE_STANDING
            if player.movement_state in (pe.MOVEMENT_SWIM, "JUMP"):
                player.movement_state = pe.MOVEMENT_IDLE
        self.session.enqueue(bf.update_property("BattleGroundAvatar", "pose", bf.i8(pose)))
        return b""

    def _on_ground(self, player) -> bool:
        if self._airborne(player):
            return False
        return player.lifecycle in _GROUND_LIFECYCLES

    def _airborne(self, player) -> bool:
        """True from the jump until the landing, including a lifecycle that is still the prep island."""
        jump = getattr(self.session, "jump_module", None)
        if jump is not None and getattr(jump, "off_plane", False) and not getattr(jump, "landed", False):
            return True
        return player.lifecycle in (pe.LIFECYCLE_AIRCRAFT, pe.LIFECYCLE_PARACHUTE)

    def _on_sprint(self, player, args: bytes) -> bytes:
        """onTryingToRun(BOOL). Empty args keep the old 'start sprinting' behavior."""
        running = True if not args else args[0] != 0
        if player.lifecycle == pe.LIFECYCLE_GROUND and player.stance == pe.STANCE_STANDING:
            player.movement_state = pe.MOVEMENT_SPRINT if running else pe.MOVEMENT_WALK
        return b""

    def _on_jump_start(self, player, args: bytes) -> bytes:
        if not self._on_ground(player):
            return b""
        if args and args[0] == 0:
            return b""
        player.movement_state = "JUMP"
        self.session.enqueue(bf.entity_method(bf.AVATAR_ID, "BattleGroundAvatar", "onJumpStart"))
        return b""

    def _on_jump_end(self, player, args: bytes) -> bytes:
        if not self._on_ground(player) and player.movement_state != "JUMP":
            return b""
        speed = struct.unpack_from("<f", args)[0] if len(args) >= 4 else 0.0
        if player.movement_state == "JUMP":
            player.movement_state = pe.MOVEMENT_IDLE
        if player.stance != pe.STANCE_STANDING:
            player.stance = pe.STANCE_STANDING
        self.session.enqueue(
            bf.entity_method(bf.AVATAR_ID, "BattleGroundAvatar", "onJumpEnd", struct.pack("<f", float(speed)))
        )
        self.session.enqueue(bf.update_property("BattleGroundAvatar", "pose", bf.i8(bf.POSE_STAND)))
        return b""

    def _on_vault(self, player, args: bytes) -> bytes:
        if not self._on_ground(player) or len(args) < 5:
            return b""
        kind = struct.unpack_from("<b", args)[0]
        dist = struct.unpack_from("<f", args, 1)[0]
        self.session.enqueue(
            bf.entity_method(
                bf.AVATAR_ID,
                "BattleGroundAvatar",
                "onVaultStart",
                struct.pack("<bf", int(kind), float(dist)),
            )
        )
        return b""

    def _on_camera(self, player, args: bytes) -> bytes:
        """switchOperateMode(INT32) is both the Change Angle button and a repeating state report.

        The phone sends the current mode on msgid 0xBC sub 0xFC with every position packet.
        Answering each one moves the third-person camera again. During the dive that pull
        leaves a solid blue view. A repeat of the mode already stored is ignored.

        flightStage 2 and hasLanded mean the player is already on the ground. Those are sent
        only after a real landing (lifecycle GROUND), and only when the mode actually changes.
        The prep island stays free of them so the plane and the parachute camera can start.
        """
        mode = int(struct.unpack_from("<i", args)[0]) if len(args) >= 4 else 0
        if getattr(self.session, "camera_mode", None) == mode:
            return b""
        self.session.camera_mode = mode
        # The first reports arrive on the prep island and again in the air. Pulling the
        # camera there detaches it from the character, so the body never appears.
        # A real Change Angle is a later mode change while already on the ground.
        if self._airborne(player) or player.lifecycle != pe.LIFECYCLE_GROUND:
            self.session._log("      [BATTLE] camera angle mode=%s stored" % mode)
            return b""
        self._send_camera(mode)
        if player.lifecycle == pe.LIFECYCLE_GROUND:
            # A stuck skydive camera ignores Change Angle once the player has landed.
            # Prep-island and the aircraft must not be marked landed.
            for name, value in (
                ("fallPhase", bf.i8(0)),
                ("flightStage", bf.i32(2)),
                ("battleState", bf.i8(0)),
                ("planeID", bf.i32(0)),
                ("hasLanded", bf.i8(1)),
            ):
                self.session.enqueue(bf.update_property("BattleGroundAvatar", name, value))
        self.session._log("      [BATTLE] camera angle mode=%s dist=%.1f" % (mode, self.session.camera_distance))
        return b""

    def attach_ground_camera(self):
        """Put the third-person camera on the body once, after the parachute camera ends.

        The prep island keeps the client's own follow camera. The dive replaces it.
        Landing has to send onSwitchOperateMode or the view stays far from the player.
        """
        if self.session.closed or getattr(self.session, "camera_attached", False):
            return
        player = self.session.player
        if player is None or player.lifecycle != pe.LIFECYCLE_GROUND:
            return
        mode = getattr(self.session, "camera_mode", None)
        if mode is None:
            mode = 1
            self.session.camera_mode = mode
        self._send_camera(int(mode))
        self.session.camera_attached = True
        self.session._log(
            "      [BATTLE] camera attach on land mode=%s dist=%.1f"
            % (mode, self.session.camera_distance)
        )

    def _send_camera(self, mode):
        mode = int(mode)
        if os.environ.get("BATTLE_CAMERA_PUSH", "on").strip().lower() in ("0", "off", "false", "no"):
            self.session.camera_distance = _CAMERA_DISTANCE.get(mode, _CAMERA_DISTANCE[1])
            return
        self.session.enqueue(
            bf.entity_method(bf.AVATAR_ID, "BattleGroundAvatar", "onSwitchOperateMode", bf.i32(mode))
        )
        if mode in _CAMERA_DISTANCE:
            dist = _CAMERA_DISTANCE[mode]
        elif mode > 3:
            dist = float(mode)
        else:
            dist = _CAMERA_DISTANCE[1]
        prev = float(getattr(self.session, "camera_distance", _CAMERA_DISTANCE[1]))
        push = 1 if dist >= prev else 0
        self.session.camera_distance = dist
        self.session.enqueue(
            bf.entity_method(
                bf.AVATAR_ID,
                "BattleGroundAvatar",
                "onPushOrPullCamera",
                struct.pack("<iff", int(push), float(dist), 8.0),
            )
        )

    def _on_look(self, player, method: str, args: bytes) -> bytes:
        """Parachute / freefall steering. skydive2MoveDir is one float; skydiveMoveDir is a vector."""
        if method == "skydive2MoveDir" and len(args) >= 4:
            player.rotation = float(struct.unpack_from("<f", args)[0])
        elif len(args) >= 12:
            _x, _y, z = struct.unpack_from("<3f", args)
            player.rotation = float(z)
        return b""

    def register_bot(self, runtime: pe.PlayerRuntimeState) -> None:
        self.session.combatants[runtime.player_id] = runtime

    def attach_timeline_hooks(self) -> None:
        if self._hooks_attached or self.session.closed:
            return
        timeline = self._shared_timeline()
        if timeline is None:
            return
        timeline.on_phase("boarding", self._on_boarding)
        timeline.on_phase("flight", self._on_flight)
        timeline.on_phase("play", self._on_play)
        self._hooks_attached = True
        self.session.player_runtime_module = self
        self.session._log(
            "      [BATTLE] player_runtime id=%s nick=%s (timeline hooks)"
            % (self.session.player.player_id, self.session.player.nickname)
        )

    def _shared_timeline(self):
        from battle.timeline import shared_timeline

        return shared_timeline(self.session, "space_module", "plane_module", "jump_module",
                               "zone_module", "props_module")

    def _on_boarding(self, _phase):
        if self.session.closed:
            return
        self.session.player.lifecycle = pe.LIFECYCLE_PREP

    def _on_flight(self, _phase):
        if self.session.closed:
            return
        self.session.player.lifecycle = pe.LIFECYCLE_AIRCRAFT

    def _on_play(self, _phase):
        if self.session.closed:
            return
        jump = getattr(self.session, "jump_module", None)
        if jump is not None and getattr(jump, "landed", False):
            self.session.player.lifecycle = pe.LIFECYCLE_GROUND
        elif jump is not None and getattr(jump, "off_plane", False):
            self.session.player.lifecycle = pe.LIFECYCLE_PARACHUTE
        else:
            self.session.player.lifecycle = pe.LIFECYCLE_GROUND


def register(session):
    mod = PlayerRuntimeModule(session)
    session.schedule(0.0, _deferred_attach, mod)
    session.schedule(0.05, _deferred_attach, mod)
    return mod


def _deferred_attach(mod):
    if mod.session.closed or mod._hooks_attached:
        return
    mod.attach_timeline_hooks()
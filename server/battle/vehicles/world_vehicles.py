"""Spawn driveable LandCar after landing (modules path skips Match.on_message).

Uses ``battle_world.spawn_vehicle`` with vehicle ``characterType`` from the
player's equipped / hall vehicle skin when present.
"""

from __future__ import annotations

import os

from battle import skins as battle_skins


def _env_on(key, default="off"):
    return os.environ.get(key, default).strip().lower() in ("1", "on", "true", "yes")


class WorldVehiclesModule:
    def __init__(self, session):
        self.session = session
        self._spawned = False

    def start(self):
        if self.session.closed:
            return
        if not _env_on("WORLD_VEHICLES", "off"):
            self.session._log("      [BATTLE] world_vehicles off (WORLD_VEHICLES!=on)")
            return
        delay = float(os.environ.get("VEHICLE_SPAWN_DELAY", "3"))
        self.session.schedule(max(0.0, delay), self._spawn)
        self.session._log("      [BATTLE] world_vehicles: spawn in %.1fs" % delay)

    def _outfit(self):
        return getattr(self.session, "outfit", None)

    def _spawn(self):
        if self._spawned or self.session.closed:
            return
        import battle.world.service as bw

        player = getattr(self.session, "player", None)
        pos = getattr(player, "position", None) if player is not None else None
        if not pos or len(pos) < 3:
            jump = getattr(self.session, "jump_module", None)
            pos = getattr(jump, "land_pos", None) if jump is not None else None
        if not pos or len(pos) < 3:
            self.session._log("      [BATTLE] world_vehicles: no land pos, skip spawn")
            return
        offset = tuple(
            float(v) for v in os.environ.get("VEHICLE_OFFSET", "60,0,60").split(",")
        )
        while len(offset) < 3:
            offset = offset + (0.0,)
        x, y, z = float(pos[0]), float(pos[1]), float(pos[2])
        spawn_at = (x + offset[0], y + offset[1] + 2.0, z + offset[2])
        outfit = self._outfit()
        char = battle_skins.vehicle_character_type(
            outfit, default=int(os.environ.get("VEHICLE_CHAR", "1"))
        )
        # tpsVehicleID 1 is not a getVehicleData id. Creating that LandCar makes the client
        # throw prerequisiteReady every frame and the player can no longer move or loot.
        tps = int(os.environ.get("VEHICLE_TPS", "1"))
        if tps < 100 and os.environ.get("VEHICLE_ALLOW_PLACEHOLDER", "off") != "on":
            self.session._log(
                "      [BATTLE] world_vehicles skipped (VEHICLE_TPS=%s would soft-lock movement)" % tps
            )
            return
        match = getattr(self.session, "legacy_match", None)
        if match is None:
            import battle.wire as bf

            match = bf.Match()
            match.map_id = int(os.environ.get("BATTLE_MAP", "700"))
            self.session.legacy_match = match
        match.pos = (x, y, z)
        match.stage = "landed"
        body = bw.spawn_vehicle(
            match, spawn_at, log=self.session._log, character_type=char, tps_vehicle_id=tps
        )
        if body:
            self.session.enqueue(body)
            self._spawned = True
            self.session._log(
                "      [BATTLE] world_vehicles spawned charType=%s at (%.0f, %.0f, %.0f)"
                % (char, spawn_at[0], spawn_at[1], spawn_at[2])
            )


def register(session):
    mod = WorldVehiclesModule(session)
    flow = getattr(session, "flow", None)
    if flow is not None:
        flow.on_enter("ground", lambda _s: mod.start())
    else:
        session.schedule(0.0, mod.start)
    session.world_vehicles_module = mod
    return mod

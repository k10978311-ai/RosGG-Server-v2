"""BattleGroundSpace entity + pre-start countdown (RO-061).

Creates Globals.spaceEntity when MatchSession starts and removes it on session end.
Uses RO-059 encoders in battle_flow (create_entity / leave_aoi / update_property).
Timeline lengths and aliveNum are gateway parameters, not original RoS values.

When this module is loaded, set BATTLE_SPACE=off so the legacy ros_server delayed
spacet path does not create a second entity with the same id.
"""

from __future__ import annotations

import json
import os
import pickle
from pathlib import Path

import battle.wire as bf
import protocol.codecs.bwdefs as bwdefs
from battle.timeline import MatchTimeline, load_phase_durations, shared_timeline

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_SPACE_PATH = DATA_DIR / "space.json"

# BattleGroundGameStatusEnum (Frida / AutoRoyaleSpace): PREPARE shows the HUD countdown.
GAME_STATUS_PREPARE = 1
GAME_STATUS_BEFORE_FIGHT = 2


def _load_space_defaults(path=None):
    root = Path(path) if path is not None else DEFAULT_SPACE_PATH
    defaults = {
        "mapID": 700,
        "gameStartTime": 0,
        "gameStatus": GAME_STATUS_PREPARE,
        "clientStatus": None,
        "weatherID": 0,
        "aliveNum": 60,
        # No zone before the fight: zone.py sends the circles with gameStatus FIGHT on landing.
        "circleStage": 0,
        "whiteCircleCenter": [845.0, -2467.0],
        "whiteCircleRadius": 0,
        "blueCircleCenter": [845.0, -2467.0],
        "blueCircleRadius": 0,
        "blueCircleStartCenter": [845.0, -2467.0],
        "blueCircleStartRadius": 0,
    }
    if root.is_file():
        raw = json.loads(root.read_text(encoding="utf-8"))
        for key in defaults:
            if key in raw:
                defaults[key] = raw[key]
    if "BATTLE_MAP" in os.environ:
        defaults["mapID"] = int(os.environ["BATTLE_MAP"])
    if "SPACE_ALIVE_NUM" in os.environ:
        defaults["aliveNum"] = int(os.environ["SPACE_ALIVE_NUM"])
    if "SPACE_WEATHER_ID" in os.environ:
        defaults["weatherID"] = int(os.environ["SPACE_WEATHER_ID"])
    return defaults


def _alive_num_for_session(session, defaults):
    """Prefer Solo fill (1+59=60) so the prep HUD shows the real lobby size from create."""
    if "SPACE_ALIVE_NUM" in os.environ:
        return int(os.environ["SPACE_ALIVE_NUM"])
    fill = getattr(session, "solo_fill", None)
    if fill is not None and hasattr(fill, "alive_num"):
        return int(fill.alive_num)
    return int(defaults.get("aliveNum", 60))


def prepare_island_position(path=None):
    """Fixed warm-up stand (x, y, z).

    AVATAR_POS overrides it. Otherwise this is space.json prepareIsland.position:
    the island XZ, with Y above the ground so the map can finish loading. The
    waiting stage sends the same point once the player has joined.
    """
    env = os.environ.get("AVATAR_POS")
    if env:
        return tuple(float(v) for v in env.split(","))
    root = Path(path) if path is not None else DEFAULT_SPACE_PATH
    try:
        pos = json.loads(root.read_text(encoding="utf-8"))["prepareIsland"]["position"]
        return tuple(float(v) for v in pos)
    except (OSError, KeyError, TypeError, ValueError):
        return (0.0, 0.0, 0.0)


def _py(value):
    """PYTHON property bytes (pickle protocol 2 + blob length). None -> 80024e2e."""
    return bwdefs.blob(pickle.dumps(value, protocol=2))


def build_space_values(defaults, *, stage_start, plane_id):
    """Encode BattleGroundSpace createEntity property map via RO-059 helpers."""
    wx, wz = defaults["whiteCircleCenter"]
    bx, bz = defaults["blueCircleCenter"]
    sx, sz = defaults["blueCircleStartCenter"]
    return {
        "mapID": bf.i32(int(defaults["mapID"])),
        "gameStartTime": bf.i32(int(defaults["gameStartTime"])),
        "gameStatus": bf.i32(int(defaults["gameStatus"])),
        "clientStatus": _py(defaults["clientStatus"]),
        "weatherID": bf.i32(int(defaults["weatherID"])),
        "aliveNum": bf.i32(int(defaults["aliveNum"])),
        "gameStageStartTime": bf.f32(float(stage_start)),
        "circleStage": bf.i32(int(defaults["circleStage"])),
        "whiteCircleCenter": bf.vec2(float(wx), float(wz)),
        "whiteCircleRadius": bf.i32(int(defaults["whiteCircleRadius"])),
        "blueCircleCenter": bf.vec2(float(bx), float(bz)),
        "blueCircleRadius": bf.i32(int(defaults["blueCircleRadius"])),
        "blueCircleStartCenter": bf.vec2(float(sx), float(sz)),
        "blueCircleStartRadius": bf.i32(int(defaults["blueCircleStartRadius"])),
        # Empty until the Plane entity exists. A listed id with no entity makes the
        # client leave the island into an empty sky when the countdown ends.
        "planeEntityIDs": bf.arr_i32([int(plane_id)] if int(plane_id) else []),
    }


# The client counts "Starting in N s" down from its own mapData PREPARE_TIME (80 s, LOBBY_FINDINGS)
# measured from gameStageStartTime in serverTime. To show exactly the waiting length W, the stage
# start is placed PREPARE_TIME - W seconds before now. SPACE_PREPARE_TIME overrides 80.
PREPARE_TIME = float(os.environ.get("SPACE_PREPARE_TIME", "80"))


def countdown_stage_start(session, timeline):
    """Place gameStageStartTime so the client's countdown hits 0 when planeID is sent.

    The plane entity is created at the end of warmup. planeID follows BOARD_DELAY
    seconds later. The on-screen "Starting in N s" must cover both, or the client
    leaves the island while planeID is still 0 and falls in an empty sky.
    """
    now = session.server_time() if hasattr(session, "server_time") else 1.0
    warmup = float(timeline.durations.get("warmup", 0.0)) if timeline is not None else 0.0
    board_delay = float(getattr(bf, "BOARD_DELAY", 3.0))
    wait = warmup + board_delay
    return now - max(0.0, PREPARE_TIME - wait)


class SpaceModule:
    """Owns the BattleGroundSpace entity for one MatchSession."""

    def __init__(self, session, *, space_data_path=None, timeline=None, stage_start=None):
        self.session = session
        self.space_id = session.alloc_space_id()
        self.plane_id = session.alloc_plane_id()
        self.defaults = _load_space_defaults(space_data_path)
        self.defaults["aliveNum"] = _alive_num_for_session(session, self.defaults)
        self.timeline = timeline if timeline is not None else (
            shared_timeline(session) or MatchTimeline(load_phase_durations()))
        # Keep island wait in sync with solo_fill warmup when that module already attached.
        fill = getattr(session, "solo_fill", None)
        if fill is not None and hasattr(fill, "warmup_seconds"):
            self.timeline.durations["warmup"] = float(fill.warmup_seconds)
        self.created = False
        self.removed = False
        # None: computed at create from the session clock (client countdown = waiting length).
        self.stage_start = None if stage_start is None else float(stage_start)
        self._orig_close = session.close

    def start(self):
        if self.created or self.session.closed:
            return
        # Re-read fill in case solo_fill attached after SpaceModule.__init__.
        self.defaults["aliveNum"] = _alive_num_for_session(self.session, self.defaults)
        fill = getattr(self.session, "solo_fill", None)
        if fill is not None and hasattr(fill, "warmup_seconds"):
            self.timeline.durations["warmup"] = float(fill.warmup_seconds)
        if self.stage_start is None:
            self.stage_start = countdown_stage_start(self.session, self.timeline)
        values = build_space_values(
            self.defaults, stage_start=self.stage_start, plane_id=0
        )
        body = bf.create_entity(self.space_id, "BattleGroundSpace", values=values)
        self.session.enqueue(body)
        self.created = True
        self.session.space_module = self
        self.session._log(
            "      [BATTLE] space module create eid=%s mapID=%s gameStatus=%s aliveNum=%s weatherID=%s (%dB)"
            % (
                self.space_id,
                self.defaults["mapID"],
                self.defaults["gameStatus"],
                self.defaults["aliveNum"],
                self.defaults["weatherID"],
                len(body),
            )
        )
        self.timeline.on_phase("boarding", self._on_boarding)
        self.timeline.start(self.session)
        self.session.on_close(self.remove)

    def _on_boarding(self, _phase):
        """Countdown stays up until the plane module assigns planeID.

        BEFORE_FIGHT here, before the aircraft exists, drops the island HUD and
        the client falls in an empty sky."""
        return

    def mark_before_fight(self):
        """Drop the preparation banner once the player is being put on the plane."""
        if self.session.closed or self.removed or not self.created:
            return
        if int(self.defaults.get("gameStatus", 0)) == GAME_STATUS_BEFORE_FIGHT:
            return
        self.session.enqueue(
            bf.update_property(
                "BattleGroundSpace",
                "gameStatus",
                bf.i32(GAME_STATUS_BEFORE_FIGHT),
                eid=self.space_id,
            )
        )
        self.defaults["gameStatus"] = GAME_STATUS_BEFORE_FIGHT
        self.session._log(
            "      [DEBUG] gameStatus %s, aliveNum stays %s (not sent again with this update)"
            % (GAME_STATUS_BEFORE_FIGHT, self.defaults.get("aliveNum"))
        )

    def remove(self):
        if self.removed or not self.created:
            self.removed = True
            return
        if not self.session.closed:
            self.session.enqueue(bf.leave_aoi(self.space_id))
        self.removed = True

    def _close_with_cleanup(self):
        try:
            self.remove()
        finally:
            self._orig_close()


def register(session):
    """MatchSession module entry point (GATEWAY_BATTLE_SESSION.md). The space entity (countdown,
    player count, circle) is created when the waiting stage starts, i.e. once the client is in the
    world; the module is attached at once so other modules can find it."""
    mod = SpaceModule(session)
    session.space_module = mod
    flow = getattr(session, "flow", None)
    if flow is not None:
        flow.on_enter("waiting", lambda _stage: mod.start(), first=True)
    else:
        mod.start()
    return mod

"""Battle maps whose identifiers were read from client build 1.610637.617289.

Map 700 is the only map this server loads into a match. Its safe-zone box, circle
table and preparation island were measured on that map. Other battle-param ids
answer ``getBattleGroundParamData`` but their names, terrain and spawn tables
were not extracted, so they stay unloaded. "Fearless Fiord" is lobby theme prop
270000, not a verified battle map id. "Ghillie Island" is the name used in
repository notes for map 700; the client checklist still marks that name unverified.
"""

from __future__ import annotations

from dataclasses import dataclass

from gameplay.evidence import PARTIAL, UNVERIFIED, VERIFIED

# maps_utils.getBattleGroundParamData answered for these ids (LOBBY_FINDINGS update 14).
PARAM_TABLE_IDS = (700, 701, 702, 703, 722, 800)
AUTO_ROYALE_PARAM_ID = 710

# Map 700, read from the client and from a landed avatar. Not reused for other ids.
MAP_700_BOUND_BOX = (-22429.98, -20648.09, 8450.52, 10375.44)
MAP_700_BLUE_CIRCLE = ((-7507.0, -4674.0), 32000.0)
MAP_700_WHITE_RADIUS = 38000.0
MAP_700_PREPARE_SECONDS = 80
MAP_700_FIRST_WHITE_SECONDS = 90
MAP_700_PREPARE_ISLAND = (10813.0, -950.0, -2095.0)
MAP_700_PLANE_START = (-16000.0, 19300.0, -14000.0)
MAP_700_PLANE_END = (7000.0, 19300.0, 6000.0)
MAP_700_MAP_GROUP = 1  # const.DtsMapBaseType.MAP_4K


@dataclass(frozen=True)
class BattleMap:
    map_id: int
    status: str
    playable: bool
    display_name: str | None
    reason: str
    evidence: tuple[str, ...]


def _unverified(map_id: int, reason: str) -> BattleMap:
    return BattleMap(
        map_id=map_id,
        status=UNVERIFIED,
        playable=False,
        display_name=None,
        reason=reason,
        evidence=("docs/LOBBY_FINDINGS.md map table, update 2026-11-20 (14)",),
    )


MAPS: dict[int, BattleMap] = {
    700: BattleMap(
        map_id=700,
        status=VERIFIED,
        playable=True,
        display_name=None,
        reason=(
            "Battle param table, circle, preparation island and aircraft height were measured for id 700. "
            "The display name Ghillie Island is not confirmed by a client map-name field in this tree."
        ),
        evidence=(
            "battle/data/space.json",
            "battle/wire/codec.py ZONE_INIT and ZONE_STAGES",
            "docs/PLAYER_COORDINATE_SYSTEM.md",
            "docs/LOBBY_FINDINGS.md map group 1 -> map 700",
        ),
    ),
    701: _unverified(701, "Param table exists. Name, terrain, spawns and routes were not extracted. Not loaded."),
    702: _unverified(702, "Param table exists. Name, terrain, spawns and routes were not extracted. Not loaded."),
    703: _unverified(
        703,
        "Param table exists and FIRST_WHITE_CIRCLE_TIME is 5. The rest of the quick-mode table was not extracted. Not loaded.",
    ),
    722: _unverified(722, "Param table exists. Name, terrain, spawns and routes were not extracted. Not loaded."),
    800: _unverified(800, "Param table exists. Name, terrain, spawns and routes were not extracted. Not loaded."),
    710: _unverified(710, "AutoRoyaleParam id. Not a classic battle-royale map in this server. Not loaded."),
}


# Names that appear in client data but are not battle map ids.
NAMED_FEATURES = (
    {
        "name": "Ghillie Island",
        "status": PARTIAL,
        "reason": "Repository measurements call map 700 by this name. No client string in the extracted tables binds the name to id 700.",
    },
    {
        "name": "Fearless Fiord",
        "status": UNVERIFIED,
        "reason": "Lobby theme prop 270000 is named Fearless Fiord (mall / original_lobby). No battle map id uses that name in the extracted tables.",
    },
)


def get_map(map_id: int) -> BattleMap | None:
    return MAPS.get(int(map_id))


def resolve_playable_map(map_id: int | None) -> int:
    """Return 700 when ``map_id`` is missing or not a playable verified map.

    Callers that already set ``BATTLE_MAP`` keep that value themselves. This
    helper is for tickets that ask for a map by the client id.
    """
    if map_id is None:
        return 700
    found = get_map(int(map_id))
    if found is not None and found.playable:
        return int(found.map_id)
    return 700


def world_snapshot(map_id: int = 700) -> dict:
    """Geometry this process is allowed to load. Other ids raise KeyError."""
    if int(map_id) != 700:
        raise KeyError(int(map_id))
    return {
        "map_id": 700,
        "map_group": MAP_700_MAP_GROUP,
        "bound_box": MAP_700_BOUND_BOX,
        "blue_circle": MAP_700_BLUE_CIRCLE,
        "initial_white_radius": MAP_700_WHITE_RADIUS,
        "prepare_seconds": MAP_700_PREPARE_SECONDS,
        "first_white_seconds": MAP_700_FIRST_WHITE_SECONDS,
        "prepare_island": MAP_700_PREPARE_ISLAND,
        "plane_start": MAP_700_PLANE_START,
        "plane_end": MAP_700_PLANE_END,
        "loot": "gateway-generated clusters; the client ships no map 700 loot table",
        "loot_status": PARTIAL,
        "vehicles": "no extracted original vehicle point list for map 700",
        "vehicles_status": UNVERIFIED,
    }

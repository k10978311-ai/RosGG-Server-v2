"""Canonical mode and map list. Unverified rows stay disabled."""

from dataclasses import dataclass

from gameplay.capabilities import PARTIAL, UNVERIFIED, VERIFIED
from gameplay.ruleset import (
    CLASSIC_DUO,
    CLASSIC_FIRETEAM,
    CLASSIC_PARTY,
    CLASSIC_SOLO,
    CUSTOM_ROOM,
    ROSTOPIA,
    Ruleset,
)

# Client map group 1 is DtsMapBaseType.MAP_4K and loads map 700.
# Docs: LOBBY_FINDINGS, maps_utils.getBattleGroundParamData(700).
GHILLIE_MAP_ID = 700
HALL_TEAM_MAP_GROUP = 1


@dataclass(frozen=True)
class MapDef:
    id: str
    display_name: str
    client_map_id: int | None
    status: str
    enabled: bool
    reason: str


@dataclass(frozen=True)
class ModeDef:
    id: str
    display_name: str
    status: str
    enabled: bool
    rules: Ruleset
    maps: tuple[str, ...]
    client_calls: tuple[str, ...]
    reason: str


MAPS: dict[str, MapDef] = {
    "ghillie_island": MapDef(
        id="ghillie_island",
        display_name="Ghillie Island",
        client_map_id=GHILLIE_MAP_ID,
        status=VERIFIED,
        enabled=True,
        reason="Map 700 loads in the existing battle space. Terrain files for a second copy were not added.",
    ),
    "fearless_fiord": MapDef(
        id="fearless_fiord",
        display_name="Fearless Fiord",
        client_map_id=None,
        status=UNVERIFIED,
        enabled=False,
        reason="Notices name the map. No map id or coordinate table was verified, so 700 is not reused.",
    ),
}

MODES: dict[str, ModeDef] = {
    "classic_solo": ModeDef(
        id="classic_solo",
        display_name="Classic Solo",
        status=VERIFIED,
        enabled=True,
        rules=CLASSIC_SOLO,
        maps=("ghillie_island",),
        client_calls=("createHallTeam", "getReadyForBattleGround", "matchBattleGround"),
        reason="START enters map 700 through battle.session.HallMatchSession.",
    ),
    "classic_duo": ModeDef(
        id="classic_duo",
        display_name="Classic Duo",
        status=PARTIAL,
        enabled=False,
        rules=CLASSIC_DUO,
        maps=("ghillie_island",),
        client_calls=("inviteHallTeamPlayer", "acceptHallTeamInvitation"),
        reason="Hall invites work. Inside a match the members are still separate solo players.",
    ),
    "classic_squad": ModeDef(
        id="classic_squad",
        display_name="Classic Squad",
        status=PARTIAL,
        enabled=True,
        rules=CLASSIC_PARTY,
        maps=("ghillie_island",),
        client_calls=("inviteHallTeamPlayer", "acceptHallTeamInvitation"),
        reason="Hall team size is 4. Knockdown, revive, markers, and team victory are not in the match.",
    ),
    "classic_fireteam": ModeDef(
        id="classic_fireteam",
        display_name="Fireteam",
        status=UNVERIFIED,
        enabled=False,
        rules=CLASSIC_FIRETEAM,
        maps=(),
        client_calls=(),
        reason="No client mode id for a fireteam size was found.",
    ),
    "custom_room": ModeDef(
        id="custom_room",
        display_name="Custom Room",
        status=PARTIAL,
        enabled=True,
        rules=CUSTOM_ROOM,
        maps=("ghillie_island",),
        client_calls=("createDtsCustomGame", "joinDtsCustomGame", "enterDtsCustomGame", "removeDtsCustomRoom"),
        reason="Create, join, enter, and remove exist on the Athlete. Ranked rewards stay off.",
    ),
    "rostopia": ModeDef(
        id="rostopia",
        display_name="ROStopia",
        status=UNVERIFIED,
        enabled=False,
        rules=ROSTOPIA,
        maps=(),
        client_calls=("inviteFriendsJoinFreeParadise",),
        reason="The client has FreeParadise entities. That was not confirmed to be ROStopia, so no world is started.",
    ),
}


def mode(mode_id: str) -> ModeDef | None:
    return MODES.get(mode_id)


def map_by_id(map_key: str) -> MapDef | None:
    return MAPS.get(map_key)


def map_by_client_id(client_map_id: int) -> MapDef | None:
    for item in MAPS.values():
        if item.enabled and item.client_map_id == int(client_map_id):
            return item
    return None


def party_allowed(mode_id: str, party_size: int) -> bool:
    item = MODES.get(mode_id)
    if item is None or not item.enabled:
        return False
    return 1 <= int(party_size) <= item.rules.team_size


def compatible(mode_id: str, map_key: str) -> bool:
    item = MODES.get(mode_id)
    terrain = MAPS.get(map_key)
    if item is None or terrain is None or not item.enabled or not terrain.enabled:
        return False
    return map_key in item.maps


def resolve_enter_map(requested: int) -> MapDef:
    """Client setCurGameEnterMapType value. Unknown ids stay on map 700."""
    found = map_by_client_id(requested)
    if found is not None:
        return found
    return MAPS["ghillie_island"]

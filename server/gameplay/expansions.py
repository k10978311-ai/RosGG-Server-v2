"""Versioned expansion manifests. Only an expansion whose maps and modes are playable is enabled."""

from __future__ import annotations

from dataclasses import dataclass

from gameplay.evidence import CLIENT_BUILD, PARTIAL, UNVERIFIED, VERIFIED


@dataclass(frozen=True)
class Expansion:
    code: str
    version: str
    client_build: str
    status: str
    enabled: bool
    modes: tuple[str, ...]
    maps: tuple[int, ...]
    assets: tuple[str, ...]
    dependencies: tuple[str, ...]
    lifecycle: str
    reason: str


EXPANSIONS: dict[str, Expansion] = {
    "classic-br": Expansion(
        code="classic-br",
        version="1",
        client_build=CLIENT_BUILD,
        status=VERIFIED,
        enabled=True,
        modes=("solo", "squad"),
        maps=(700,),
        assets=(
            "BattleGroundAvatar",
            "BattleGroundSpace",
            "Plane",
            "scene loaded by PlayerAvatar from currentMapID 700",
        ),
        dependencies=(),
        lifecycle="hall matchmaking -> preparation island -> aircraft -> battle -> result -> lobby",
        reason="This is the Solo path already running on map 700. Squad parties reuse that battle and share a team id.",
    ),
    "duo-party": Expansion(
        code="duo-party",
        version="1",
        client_build=CLIENT_BUILD,
        status=PARTIAL,
        enabled=False,
        modes=("duo",),
        maps=(700,),
        assets=("same battle entities as classic-br",),
        dependencies=("classic-br",),
        lifecycle="not started from the public hall until a Duo mode integer is captured",
        reason="Team size 2 is a record category. The hall does not yet receive a verified Duo selector.",
    ),
    "fireteam-party": Expansion(
        code="fireteam-party",
        version="1",
        client_build=CLIENT_BUILD,
        status=PARTIAL,
        enabled=False,
        modes=("fireteam",),
        maps=(700,),
        assets=("same battle entities as classic-br",),
        dependencies=("classic-br",),
        lifecycle="hall capacity stays 4 while this expansion is disabled",
        reason="Record category five has no captured hall selector.",
    ),
    "fearless-fiord": Expansion(
        code="fearless-fiord",
        version="0",
        client_build=CLIENT_BUILD,
        status=UNVERIFIED,
        enabled=False,
        modes=(),
        maps=(),
        assets=("lobby theme prop 270000 named Fearless Fiord",),
        dependencies=(),
        lifecycle="not a battle lifecycle",
        reason="No battle map id, terrain, spawn table or aircraft route is tied to this name.",
    ),
    "rostopia": Expansion(
        code="rostopia",
        version="0",
        client_build=CLIENT_BUILD,
        status=PARTIAL,
        enabled=False,
        modes=(),
        maps=(),
        assets=("BattleGroundFreeParadiseSpace", "AvatarFreeParadise"),
        dependencies=(),
        lifecycle="separate from battle royale; world entry reply was not captured",
        reason="See gameplay/rostopia.py. The paradise entities exist. The call that loads that world was not captured.",
    ),
}


def enabled_expansions() -> tuple[Expansion, ...]:
    return tuple(item for item in EXPANSIONS.values() if item.enabled)


def get_expansion(code: str) -> Expansion:
    if code not in EXPANSIONS:
        raise KeyError(code)
    return EXPANSIONS[code]

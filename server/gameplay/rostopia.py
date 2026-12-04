"""ROStopia, as far as client build 1.610637.617289 actually describes it.

The client entities are ``BattleGroundFreeParadiseSpace`` and ``AvatarFreeParadise``.
Athlete exposes ``requestEnterWorldOpenUI`` with no arguments, plus
``inviteFriendsJoinFreeParadise``. The paradise avatar exposes
``createFreeParadiseDisplayRobot``. No captured reply loads that space, so this
session never calls the battle-royale handoff and never grants rewards.
"""

from __future__ import annotations

import time

from gameplay.evidence import PARTIAL, UNVERIFIED

REQUESTS = frozenset((
    "requestEnterWorldOpenUI",
    "inviteFriendsJoinFreeParadise",
    "onInviteEnterOtherFreeParadiseSpace",
    "onRefusedJoinFreeParadiseSpace",
))

ENTRY = {
    "status": PARTIAL,
    "world_entity": "BattleGroundFreeParadiseSpace",
    "avatar_entity": "AvatarFreeParadise",
    "entry_request": "requestEnterWorldOpenUI",
    "entry_args": (),
    "activities": (),
    "persistence": UNVERIFIED,
    "reason": (
        "The entity defs name the paradise space and avatar. "
        "requestEnterWorldOpenUI has no arguments and no captured client reply, "
        "so the server records the request and stays out of the battle lifecycle."
    ),
}

_SESSIONS: dict[int, dict] = {}


def reset() -> None:
    _SESSIONS.clear()


def handle(name: str, gid: int, raw: bytes = b"") -> dict:
    """Record the request. The reply is empty: no world is created."""
    session = _SESSIONS.setdefault(int(gid), {
        "gid": int(gid),
        "state": "blocked",
        "world": ENTRY["world_entity"],
        "avatar": ENTRY["avatar_entity"],
        "requests": [],
        "rewards": [],
    })
    session["requests"].append({
        "name": name,
        "at": time.time(),
        "arg_bytes": len(raw or b""),
    })
    session["state"] = "blocked"
    session["reason"] = ENTRY["reason"]
    return session


def snapshot() -> list[dict]:
    return [dict(row) for row in _SESSIONS.values()]

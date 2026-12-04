"""Canonical game modes for client build 1.610637.617289.

Hall ``createHallTeam`` carries one INT32. The only captured value is 4, sent by
the Ranked START button, and that match entered as a solo team (team size byte 1).
That integer is not a team size. Team sizes that the client result and record
tables can name are 1, 2, 4 and 5 (record categories solo, dual, quad, five in
``lobby/profile_screens.py``). The dict ``teamSizeToModeName`` was not captured,
so the result packet keeps team size 1.
"""

from __future__ import annotations

from dataclasses import dataclass

from gameplay.evidence import PARTIAL, VERIFIED


@dataclass(frozen=True)
class GameMode:
    code: str
    name: str
    team_size: int
    status: str
    public: bool
    reason: str
    evidence: tuple[str, ...]


MODES: dict[str, GameMode] = {
    "solo": GameMode(
        code="solo",
        name="Solo",
        team_size=1,
        status=VERIFIED,
        public=True,
        reason="Ranked START sends createHallTeam(4) and onEnterHallTeam team size 1, then map group 1 loads battle map 700.",
        evidence=(
            "docs/LOBBY_FINDINGS.md update 2026-11-19 (3) and (4)",
            "battle/session.py HallMatchSession",
            "lobby/profile_screens.py TEAM_MODES solo",
        ),
    ),
    "duo": GameMode(
        code="duo",
        name="Duo",
        team_size=2,
        status=PARTIAL,
        public=False,
        reason="Record category dual and team size 2 exist. No captured hall mode integer selects Duo, so public matchmaking does not advertise it.",
        evidence=("lobby/profile_screens.py TEAM_MODES dual",),
    ),
    "squad": GameMode(
        code="squad",
        name="Squad",
        team_size=4,
        status=PARTIAL,
        public=True,
        reason="A hall party of more than one player is already sent with team size 4. The mode integer that means Squad was not captured. Party members share one battle team id.",
        evidence=(
            "modules/teams/service.py onEnterHallTeam size byte",
            "lobby/profile_screens.py TEAM_MODES quad",
        ),
    ),
    "fireteam": GameMode(
        code="fireteam",
        name="Fireteam",
        team_size=5,
        status=PARTIAL,
        public=False,
        reason="Record category five exists. The hall party cap stays 4 until an operator enables this mode. No hall mode integer for Fireteam was captured.",
        evidence=("lobby/profile_screens.py TEAM_MODES five",),
    ),
}


def get_mode(code: str) -> GameMode:
    key = str(code).strip().lower()
    if key not in MODES:
        raise KeyError(key)
    return MODES[key]


def public_modes() -> tuple[GameMode, ...]:
    return tuple(mode for mode in MODES.values() if mode.public)

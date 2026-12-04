"""Rules that sit on top of the existing battle engine.

Solo elimination is unchanged: a player at 0 health is eliminated. Knockdown is
not applied. ``onPlayerWounded`` is a cell method in the entity defs, the revive
request was not captured, and ``teamSizeToModeName`` was not captured, so a
guessed downed state would either stick the player or break the result screen.
"""

from __future__ import annotations

from gameplay.evidence import PARTIAL, UNVERIFIED, VERIFIED

# Result wire team-size byte. Only 1 is known not to crash the result screen.
RESULT_TEAM_SIZE_BYTE = 1

KNOCKDOWN = {
    "status": UNVERIFIED,
    "enabled": False,
    "reason": (
        "PlayerState.Wounded is 1 and onPlayerWounded exists as a cell method. "
        "No captured client request starts or finishes a revive, and no bleed time was read from a table."
    ),
}

REVIVE = {
    "status": UNVERIFIED,
    "enabled": False,
    "reason": "No exposed revive or help-up method was tied to a captured call.",
}

SPECTATE = {
    "status": PARTIAL,
    "enabled": True,
    "reason": (
        "onBattleGroundDie is documented to open the squad spectate panel. "
        "It is sent only after a team member is eliminated while registered teammates are still in the match. "
        "Solo deaths do not send it."
    ),
}

TEAM_MARKERS = {
    "status": PARTIAL,
    "enabled": True,
    "reason": "Other players already carry battleGroundTeamID and campType.teamID. Party members share that id. A separate marker opcode was not captured.",
}

RANKED_REWARDS = {
    "public_solo": VERIFIED,
    "custom_room": False,
    "reason": "Public solo keeps record_match. Custom rooms set grant_ranked false. No custom-room reward rule was captured.",
}


def assign_team_ids(
    bot_count: int,
    team_size: int,
    *,
    human_count: int = 1,
    human_team_id: int = 1,
    fill_humans: bool = False,
) -> list[int]:
    """Team id per bot.

    Size 1, and any match that is not filling a human team, gives each bot its own id starting at 2.
    When ``fill_humans`` is set, the first bots take the open seats on ``human_team_id`` and the rest
    form later teams. The list stays in server memory. Solo bot create packets do not gain a team field.
    """
    count = max(0, int(bot_count))
    if count == 0:
        return []
    size = int(team_size)
    if size <= 1 or not fill_humans:
        return list(range(2, count + 2))
    humans = max(1, int(human_count))
    anchor = int(human_team_id)
    open_slots = max(0, size - humans)
    ids: list[int] = []
    team = anchor
    room_left = open_slots
    next_team = anchor + 1
    for _ in range(count):
        if room_left <= 0:
            team = next_team
            next_team += 1
            room_left = size
        ids.append(team)
        room_left -= 1
    return ids


def advertised_hall_size(member_count: int, *, capacity: int = 4) -> int:
    """Team-size byte in onEnterHallTeam.

    One player stays 1. A party stays 4, which is the byte this server already sends.
    A fifth member is advertised only when the hall capacity has been raised to 5.
    """
    count = int(member_count)
    cap = 5 if int(capacity) >= 5 else 4
    if count <= 1:
        return 1
    if count >= 5 and cap >= 5:
        return 5
    return 4


def winning_side(alive_by_team: dict[int, int]) -> int | None:
    """The only team id that still has living members, or None when several teams remain."""
    living = [team for team, alive in alive_by_team.items() if int(alive) > 0]
    if len(living) == 1:
        return int(living[0])
    return None

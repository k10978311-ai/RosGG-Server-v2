"""One battle engine. A plan only names the existing session entry."""

from dataclasses import dataclass

from gameplay.registry import compatible, mode


@dataclass(frozen=True)
class SessionPlan:
    mode_id: str
    map_key: str
    map_id: int
    lifecycle: str
    engine: str
    ranked_rewards: bool
    team_size: int


def plan_for(mode_id: str, map_key: str = "ghillie_island") -> SessionPlan | None:
    item = mode(mode_id)
    if item is None or not compatible(mode_id, map_key):
        return None
    from gameplay.registry import map_by_id

    terrain = map_by_id(map_key)
    return SessionPlan(
        mode_id=item.id,
        map_key=map_key,
        map_id=int(terrain.client_map_id),
        lifecycle=item.rules.lifecycle,
        engine="battle.session.HallMatchSession",
        ranked_rewards=item.rules.ranked_rewards,
        team_size=item.rules.team_size,
    )

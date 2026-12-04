"""Classic hall modes from ``gameplay.modes``. Public matchmaking stays in ``battle.session``."""

from gameplay.modes import get_mode, public_modes


def accepts(mode_id: str, party_size: int) -> bool:
    try:
        item = get_mode(mode_id)
    except KeyError:
        return False
    return item.public and 1 <= int(party_size) <= item.team_size


__all__ = ["accepts", "public_modes"]

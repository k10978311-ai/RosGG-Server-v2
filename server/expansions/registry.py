"""Enabled expansions. An unverified row cannot be switched on from here."""

from gameplay.expansions import enabled_expansions


def enabled_ids() -> list[str]:
    return [item.code for item in enabled_expansions()]

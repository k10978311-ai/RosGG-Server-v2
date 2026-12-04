"""Rules that do not create a second battle loop."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Ruleset:
    id: str
    team_size: int
    bot_fill: bool
    ranked_rewards: bool
    lifecycle: str


CLASSIC_SOLO = Ruleset(
    id="classic_solo",
    team_size=1,
    bot_fill=True,
    ranked_rewards=True,
    lifecycle="battle_royale",
)
CLASSIC_PARTY = Ruleset(
    id="classic_party",
    team_size=4,
    bot_fill=True,
    ranked_rewards=False,
    lifecycle="battle_royale",
)
CLASSIC_DUO = Ruleset(
    id="classic_duo",
    team_size=2,
    bot_fill=True,
    ranked_rewards=False,
    lifecycle="battle_royale",
)
CLASSIC_FIRETEAM = Ruleset(
    id="classic_fireteam",
    team_size=5,
    bot_fill=True,
    ranked_rewards=False,
    lifecycle="battle_royale",
)
CUSTOM_ROOM = Ruleset(
    id="custom_room",
    team_size=4,
    bot_fill=False,
    ranked_rewards=False,
    lifecycle="battle_royale",
)
ROSTOPIA = Ruleset(
    id="free_paradise",
    team_size=1,
    bot_fill=False,
    ranked_rewards=False,
    lifecycle="free_paradise",
)

"""Canonical in-match modules loaded by MatchSession.

Stem names are the old battle/modules filenames. The values are the modules
that define register().
"""

FEATURES = (
    ("bots", "battle.bots.controller"),
    ("combat", "battle.combat.fire"),
    ("discard", "battle.inventory.discard"),
    ("doors", "battle.world.doors"),
    ("equip", "battle.inventory.equip"),
    ("fall_damage", "battle.physics.fall_damage"),
    ("heal", "battle.combat.heal"),
    ("items", "battle.inventory.items"),
    ("jump", "battle.aircraft.jump"),
    ("latency", "battle.physics.latency"),
    ("marker", "battle.events.marker"),
    ("plane", "battle.aircraft.plane"),
    ("player_runtime", "battle.player.runtime"),
    ("props", "battle.loot.props"),
    ("reload", "battle.weapons.reload"),
    ("results", "battle.results.end_match"),
    ("solo_fill", "battle.bots.fill"),
    ("space", "battle.world.space"),
    ("world_vehicles", "battle.vehicles.world_vehicles"),
    ("zone", "battle.zone.safe_zone"),
)

BY_STEM = dict(FEATURES)

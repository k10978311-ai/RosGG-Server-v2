"""Offline solo simulator names, kept apart from the Android wire match.

``solo_engine`` is generated from ``app/game/solo``. The live client uses
``battle.flow`` and ``battle.modules``. This package only maps those two
lifecycles so a test can say which wire stage a simulator phase corresponds to.
"""

from battle.simulation.phases import SOLO_LIFE_TO_WIRE, SOLO_PHASE_TO_WIRE, wire_stage

__all__ = ["SOLO_LIFE_TO_WIRE", "SOLO_PHASE_TO_WIRE", "wire_stage"]

"""Athlete lobby dispatch.

Routing still runs inside ``GateUDP`` until a later phase. This module
does not import ``ros_server``.
"""

# FROZEN lobby method names (gateway memory; do not extend here):
# queryAvailableSupplement
# openSupplyBox
# openMultipleSupplyBox
# openSupplyBoxFree
# buyMallGood
# buyMultipleMallGood
# queryAvailableMallGoods
_FROZEN_LOBBY_METHODS = (
    "queryAvailableSupplement",
    "openSupplyBox",
    "openMultipleSupplyBox",
    "openSupplyBoxFree",
    "buyMallGood",
    "buyMultipleMallGood",
    "queryAvailableMallGoods",
)


class AthleteDispatcher:
    """Routing still inside GateUDP until a later phase."""

    def names(self):
        return tuple(sorted(_FROZEN_LOBBY_METHODS))

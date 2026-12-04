"""Stage names shared by the wire match and the offline solo simulator.

Values are labels for tests and analytics. They are not client message ids.
``None`` means the simulator is still loading and the wire flow has not started.
"""

SOLO_PHASE_TO_WIRE = {
    "loading": None,
    "preparation": "waiting",
    "aircraft": "aircraft",
    "playing": "ground",
    "ended": "results",
    "closed": "lobby",
}

SOLO_LIFE_TO_WIRE = {
    "waiting": "waiting",
    "on_aircraft": "aircraft",
    "freefall": "parachute",
    "parachute": "parachute",
    "grounded": "ground",
    "in_vehicle": "ground",
    "eliminated": "results",
}


def wire_stage(phase=None, life=None):
    """Return the wire stage for a solo phase and, when given, a life state.

    Life wins when both are passed, because free fall and parachute share the
    wire ``parachute`` stage while the simulator phase is already ``playing``
    or still ``aircraft``.
    """
    if life is not None:
        key = str(getattr(life, "value", life))
        if key not in SOLO_LIFE_TO_WIRE:
            raise KeyError(key)
        return SOLO_LIFE_TO_WIRE[key]
    key = str(getattr(phase, "value", phase))
    if key not in SOLO_PHASE_TO_WIRE:
        raise KeyError(key)
    return SOLO_PHASE_TO_WIRE[key]

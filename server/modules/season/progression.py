"""Season progression stubs (Spec Train / Brave Book levels live on TrainingState)."""

from __future__ import annotations

from ._training_impl import TrainingState


def bump_experience(state: TrainingState, amount: int) -> TrainingState:
    state.experience = int(state.experience) + int(amount)
    return state

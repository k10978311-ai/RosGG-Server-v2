"""Season reward claim helpers (v1: empty reward lists from training handler)."""

from __future__ import annotations

from ._training_impl import TrainingState


def mark_received(state: TrainingState, key, value) -> None:
    state.received_rewards[key] = value

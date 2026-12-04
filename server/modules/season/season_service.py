"""Season / Brave Book / Spec Train service facade."""

from __future__ import annotations

from ._training_impl import (
    TRAINING_METHODS,
    TrainingState,
    handle_training,
    lobby_sync_calls,
)

__all__ = [
    "TRAINING_METHODS",
    "TrainingState",
    "handle_training",
    "lobby_sync_calls",
]

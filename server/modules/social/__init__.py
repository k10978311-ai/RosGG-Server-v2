"""Friends lobby API. Re-exports modules.social.service."""

from .service import (
    in_team,
    register,
    abstract,
    abstracts,
    status,
    state,
    push,
    handle,
)

__all__ = [
    "in_team",
    "register",
    "abstract",
    "abstracts",
    "status",
    "state",
    "push",
    "handle",
]

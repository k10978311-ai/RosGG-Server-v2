"""Hall teams. Re-exports modules.teams.service."""

from .service import handle, leave, team_of

__all__ = ["team_of", "leave", "handle"]

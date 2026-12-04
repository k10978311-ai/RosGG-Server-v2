"""Last client position report. Compared later with the server copy. No correction is sent."""

from __future__ import annotations


class SyncValidator:
    def __init__(self):
        self.last_client = None

    def note(self, x, y, z):
        self.last_client = (float(x), float(y), float(z))

    def drift(self, session):
        player = getattr(session, "player", None)
        server = getattr(player, "position", None) if player is not None else None
        if self.last_client is None or not server or len(server) < 3:
            return None
        dx = float(server[0]) - self.last_client[0]
        dz = float(server[2]) - self.last_client[2]
        return (dx * dx + dz * dz) ** 0.5

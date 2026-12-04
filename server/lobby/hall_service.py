"""enterHall scheduling.

After the onLogin, switch, and lobby-data bundle, ros_server schedules
Athlete.enterHall (HallGate while the client thread is busy, or a short
delay when that gate is off).
"""

OWNER = "ros_server"

__all__ = ["OWNER"]

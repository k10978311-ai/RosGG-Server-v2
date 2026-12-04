"""Short samples belong on ``Monitor.measure``. This module does not start a profiler."""

from infrastructure.monitoring.perf_monitor import MONITOR

__all__ = ["MONITOR"]

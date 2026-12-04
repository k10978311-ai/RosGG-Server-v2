"""Optional trace events. The battle tick does not call this."""

from analytics.collector import collect

__all__ = ["collect"]

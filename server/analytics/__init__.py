"""In-memory gameplay events. Recording does not write disks or open sockets."""

from analytics.collector import collect, snapshot, reset
from analytics.integrity import audit

__all__ = ["audit", "collect", "reset", "snapshot"]

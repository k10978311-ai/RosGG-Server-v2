"""FreeParadise is recorded and not started. See ``gameplay.rostopia``."""

from gameplay.evidence import PARTIAL
from gameplay.rostopia import ENTRY

STATUS = PARTIAL


def enabled() -> bool:
    return False


__all__ = ["ENTRY", "STATUS", "enabled"]

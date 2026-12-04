"""Put the server package on sys.path for unittest discovery."""

import sys
from pathlib import Path

_SERVER = Path(__file__).resolve().parents[1] / "server"
_entry = str(_SERVER)
if _entry not in sys.path:
    sys.path.insert(0, _entry)

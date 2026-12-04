"""``python -m server`` from the gateway directory."""

import sys
from pathlib import Path

_SERVER = Path(__file__).resolve().parent
if str(_SERVER) not in sys.path:
    sys.path.insert(0, str(_SERVER))

from core.bootstrap import main


if __name__ == "__main__":
    main()

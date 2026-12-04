"""Run the DNS process from the gateway root. Does not start the game gate."""

import sys
from pathlib import Path

_SERVER = Path(__file__).resolve().parents[1] / "server"
if str(_SERVER) not in sys.path:
    sys.path.insert(0, str(_SERVER))

from network.dns.server import main


if __name__ == "__main__":
    main()

"""Gateway entry point. ``python main.py`` and ``python -m server`` share one start function."""

import sys
from pathlib import Path


def _import_root() -> None:
    server = Path(__file__).resolve().parent / "server"
    entry = str(server)
    if entry not in sys.path:
        sys.path.insert(0, entry)


def main() -> None:
    _import_root()
    from core.bootstrap import main as start_gateway

    start_gateway()


if __name__ == "__main__":
    main()

"""Player-data maintenance. Dry-run unless --confirm is passed.

Does not run at server start. Refuses to delete account records: saved keys are
not labeled as fixtures, so they cannot be separated from real players here.

Examples:
  python scripts/maintain_player_data.py validate-defaults
  python scripts/maintain_player_data.py list-keys
  python scripts/maintain_player_data.py backup
  python scripts/maintain_player_data.py clear-cache
  python scripts/maintain_player_data.py clear-cache --confirm
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

from core.config import (  # noqa: E402
    ros_env,
    seed_currency_spec,
    seed_ticket_count,
)
from core.paths import CACHE_DIR, DATA_DIR, RUNTIME_DIR  # noqa: E402


def _data_files():
    return sorted(p for p in DATA_DIR.glob("*") if p.is_file() and p.name != ".gitkeep")


def cmd_validate(_args) -> int:
    import os

    print(f"ROS_ENV={ros_env()}")
    print(f"ATHLETE_SEED_CURRENCY={seed_currency_spec()!r} (unset default is gold only)")
    print(f"ATHLETE_SEED_TICKETS={seed_ticket_count()}")
    print(f"GATEWAY_FREE_BRAVE_BOOK_PASS={os.environ.get('GATEWAY_FREE_BRAVE_BOOK_PASS', 'off')}")
    print(f"GATEWAY_PRIVATE_TOPUP={os.environ.get('GATEWAY_PRIVATE_TOPUP', 'off')}")
    print(f"UNLOCK_ALL={os.environ.get('UNLOCK_ALL', 'off')}")
    print(f"TEST_ACCOUNT_NAME={'(set)' if os.environ.get('TEST_ACCOUNT_NAME') else '(empty)'}")
    return 0


def cmd_list_keys(_args) -> int:
    path = DATA_DIR / "saved_accounts.json"
    if not path.is_file():
        print("saved_accounts.json is absent")
        return 0
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        print(f"saved_accounts.json is {type(data).__name__}, not an object")
        return 1
    print(f"keys={len(data)} bytes={path.stat().st_size}")
    for key in data:
        print(key)
    return 0


def cmd_backup(_args) -> int:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = RUNTIME_DIR / "backups" / stamp
    dest.mkdir(parents=True, exist_ok=False)
    copied = 0
    for path in _data_files():
        shutil.copy2(path, dest / path.name)
        copied += 1
    print(f"backup={dest} files={copied}")
    return 0


def cmd_clear_cache(args) -> int:
    if ros_env() != "testing":
        print("clear-cache refused: set ROS_ENV=testing. Normal play does not wipe caches from this tool.")
        return 2
    targets = [p for p in CACHE_DIR.glob("*") if p.is_file() and p.name != ".gitkeep"] if CACHE_DIR.is_dir() else []
    if not args.confirm:
        print(f"dry-run clear-cache files={len(targets)}")
        for path in targets:
            print(path.name)
        return 0
    for path in targets:
        path.unlink()
    print(f"cleared files={len(targets)}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="RoS player-data maintenance")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate-defaults")
    sub.add_parser("list-keys")
    sub.add_parser("backup")
    cache = sub.add_parser("clear-cache")
    cache.add_argument("--confirm", action="store_true")
    args = parser.parse_args(argv)
    return {
        "validate-defaults": cmd_validate,
        "list-keys": cmd_list_keys,
        "backup": cmd_backup,
        "clear-cache": cmd_clear_cache,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

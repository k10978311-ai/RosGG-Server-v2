"""Filesystem roots for the gateway process.

Every path is derived from this file, not from the process working directory.
Static client tables live in ``resources/``. Account JSON, captures and logs
live in ``runtime/``. Certificates and private keys live in ``secrets/``.
``resolve`` keeps a legacy file in use until the new copy exists, so a move
cannot hide account data.
"""

from __future__ import annotations

import os
from pathlib import Path

SERVER_ROOT = Path(__file__).resolve().parents[1]
GATEWAY_ROOT = SERVER_ROOT.parent

RESOURCE_DIR = GATEWAY_ROOT / "resources"
RUNTIME_DIR = GATEWAY_ROOT / "runtime"
SECRETS_DIR = GATEWAY_ROOT / "secrets"
CONFIG_DIR = GATEWAY_ROOT / "configs"
DATA_DIR = RUNTIME_DIR / "data"
CACHE_DIR = RUNTIME_DIR / "cache"
CAPTURE_DIR = RUNTIME_DIR / "captures"
TRIGGER_DIR = RUNTIME_DIR / "triggers"
LOGS_DIR = RUNTIME_DIR / "logs"

EXTRACT_DIR = RESOURCE_DIR / "extract"
REAL_DIR = RESOURCE_DIR / "real"
PORTRAITS_DIR = RESOURCE_DIR / "portraits"


def resolve(preferred: Path, legacy: Path) -> Path:
    """Use ``preferred`` once it exists, otherwise a legacy file that is still present."""
    if preferred.exists():
        return preferred
    if legacy.exists():
        return legacy
    return preferred


def control_path(name: str) -> str:
    """Dev trigger or sweep file. An existing legacy file in ``server/`` still wins."""
    preferred = TRIGGER_DIR / name
    legacy = SERVER_ROOT / name
    chosen = resolve(preferred, legacy)
    if chosen == preferred:
        preferred.parent.mkdir(parents=True, exist_ok=True)
    return os.fspath(chosen)


def capture_path(name: str) -> str:
    """Append-only packet capture under ``runtime/captures``."""
    CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
    return os.fspath(CAPTURE_DIR / name)


CERTS_DIR = resolve(SECRETS_DIR / "certs", SERVER_ROOT / "certs")
KEYS_DIR = resolve(SECRETS_DIR / "server_keys", SERVER_ROOT / "server_keys")
ACCOUNTS_FILE = resolve(DATA_DIR / "saved_accounts.json", SERVER_ROOT / "saved_accounts.json")
SOCIAL_FILE = resolve(DATA_DIR / "social.json", SERVER_ROOT / "social.json")
MAIL_FILE = resolve(DATA_DIR / "lobby_mail.json", SERVER_ROOT / "lobby_mail.json")
MATCH_RESULTS_FILE = resolve(DATA_DIR / "match_results.jsonl", SERVER_ROOT / "match_results.jsonl")
BF_KEY_FILE = resolve(SECRETS_DIR / "latest_bf_key.bin", SERVER_ROOT / "latest_bf_key.bin")
TCP_CAPTURE_FILE = resolve(CAPTURE_DIR / "tcp_gate_capture.bin", SERVER_ROOT / "tcp_gate_capture.bin")


def prefer(new: Path, legacy: Path) -> Path:
    """Return ``new`` when it already exists, otherwise ``legacy``."""
    return new if new.exists() else legacy


def as_str(path: Path) -> str:
    """Path string for ``open`` and ``os.path`` (no working-directory prefix)."""
    return os.fspath(path)

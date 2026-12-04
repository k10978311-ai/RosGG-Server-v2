"""Cheap health facts. Does not open a socket."""

from core.lifecycle import describe_ports
from core.paths import ACCOUNTS_FILE, CERTS_DIR, EXTRACT_DIR


def status() -> dict:
    return {
        "ports": describe_ports(),
        "accounts_file": ACCOUNTS_FILE.is_file(),
        "certs": (CERTS_DIR / "server_chain.crt").is_file(),
        "extract": (EXTRACT_DIR / "client_entity_types.json").is_file(),
    }

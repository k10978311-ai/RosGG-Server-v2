"""Static data directories. Importing this package does not read the files."""

from core.paths import CONFIG_DIR, EXTRACT_DIR

CONFIGS_DIR = CONFIG_DIR

__all__ = ["EXTRACT_DIR", "CONFIGS_DIR"]

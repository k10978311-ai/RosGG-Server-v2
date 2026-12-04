"""Process settings read from the environment.

Does not load .env files (account_link already does) and does not print secrets.
"""

from __future__ import annotations

import os

from .exceptions import ConfigError

ROS_PC_IP_DEFAULT = "192.168.1.18"
UNLOCK_ALL_DEFAULT = "off"
APPEARANCE_LOGIN_SEED_DEFAULT = 128
SOLO_BOT_COUNT_DEFAULT = 9
# Normal play: starting gold only. Diamonds stay 0 unless ATHLETE_SEED_CURRENCY sets them.
SEED_CURRENCY_DEFAULT = "1:10000"
SEED_TICKETS_DEFAULT = 0
ROS_ENVS = ("normal", "development", "testing")


def _int_setting(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer") from exc


def ros_pc_ip() -> str:
    raw = os.environ.get("ROS_PC_IP")
    if raw is None:
        return ROS_PC_IP_DEFAULT
    text = raw.strip()
    return text or ROS_PC_IP_DEFAULT


def api_linked() -> bool:
    return bool(os.environ.get("GATEWAY_API_KEY"))


def unlock_all() -> str:
    raw = os.environ.get("UNLOCK_ALL")
    if raw is None:
        return UNLOCK_ALL_DEFAULT
    return raw


def appearance_login_seed() -> int:
    return _int_setting("APPEARANCE_LOGIN_SEED", APPEARANCE_LOGIN_SEED_DEFAULT)


def solo_bot_count() -> int:
    return _int_setting("SOLO_BOT_COUNT", SOLO_BOT_COUNT_DEFAULT)


def ros_env() -> str:
    """normal (default), development, or testing. Invalid values fail validation."""
    raw = (os.environ.get("ROS_ENV") or "normal").strip().lower()
    if raw not in ROS_ENVS:
        raise ConfigError("ROS_ENV must be normal, development, or testing")
    return raw


def seed_currency_spec() -> str:
    """Currency seeded for an account with no saved balance. Explicit env wins."""
    raw = os.environ.get("ATHLETE_SEED_CURRENCY")
    if raw is None:
        return SEED_CURRENCY_DEFAULT
    return raw.strip()


def seed_ticket_count() -> int:
    """Supply tickets granted when the account has no saved ticket balance. Default 0."""
    return max(0, _int_setting("ATHLETE_SEED_TICKETS", SEED_TICKETS_DEFAULT))


def validate_settings() -> None:
    """Reject settings that cannot be used. Does not open sockets or print secrets."""
    ip = ros_pc_ip()
    if any(char.isspace() for char in ip):
        raise ConfigError("ROS_PC_IP must not contain spaces")
    if appearance_login_seed() < 0:
        raise ConfigError("APPEARANCE_LOGIN_SEED must be >= 0")
    if solo_bot_count() < 0:
        raise ConfigError("SOLO_BOT_COUNT must be >= 0")
    ros_env()
    seed_ticket_count()


"""Lobby mailbox. Public API comes from mailbox.py."""

from .mailbox import (
    HERE,
    MAIL_FILE,
    TXT,
    PROPS,
    DEFAULT_MAILS,
    award_result,
    load_mails,
    Mailbox,
)

__all__ = [
    "HERE",
    "MAIL_FILE",
    "TXT",
    "PROPS",
    "DEFAULT_MAILS",
    "award_result",
    "load_mails",
    "Mailbox",
]

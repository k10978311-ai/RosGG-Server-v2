"""Fields that must never be stored on an analytics event."""

FORBIDDEN = frozenset({
    "password",
    "token",
    "secret",
    "key",
    "bf",
    "bf_key",
    "private_key",
    "authorization",
    "cookie",
})


def clean(fields: dict) -> dict:
    """Copy fields, dropping credential-like names and non-scalars."""
    out = {}
    for name, value in fields.items():
        if str(name).lower() in FORBIDDEN:
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            text = value if not isinstance(value, str) else value[:200]
            out[str(name)[:64]] = text
    return out

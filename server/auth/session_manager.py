"""Per-address session dicts still live on ros_server.GateUDP (_stash/_activate)."""


class SessionKeys:
    """Names of the login globals a per-address session swaps in and out."""

    LOGIN_STATE = "LOGIN_STATE"
    CURRENT_BF_KEY = "CURRENT_BF_KEY"


__all__ = ["SessionKeys"]

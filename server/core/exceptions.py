"""Gateway core errors."""


class GatewayError(Exception):
    """Base error raised by gateway core."""


class ConfigError(GatewayError):
    """A process setting is missing or not usable."""

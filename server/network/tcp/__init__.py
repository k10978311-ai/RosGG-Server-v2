"""TCP gate connection log. The listener is started with the UDP gate."""

from network.tcp.gate import handle_gate_client

__all__ = ["handle_gate_client"]

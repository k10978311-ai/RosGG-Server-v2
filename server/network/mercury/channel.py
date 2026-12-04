"""Reliable Mercury channel state.

Sequence numbers, unacked packets and keepalive timers still live on
``GateUDP``. Fragment boundaries are ``network.mercury.fragment``.
"""

OWNER = "ros_server.GateUDP"

__all__ = ["OWNER"]

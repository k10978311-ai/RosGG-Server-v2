"""Mercury UDP socket.

``GateUDP`` in ``ros_server`` still binds the port and reads datagrams.
This module does not open a socket.
"""

OWNER = "ros_server.GateUDP"

__all__ = ["OWNER"]

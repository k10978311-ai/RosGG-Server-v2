"""One Mercury datagram: header, encrypted body, sequence and ack footer.

``GateUDP._send_bundle`` still builds the bytes. This module does not
encode a packet.
"""

OWNER = "ros_server.GateUDP._send_bundle"

__all__ = ["OWNER"]

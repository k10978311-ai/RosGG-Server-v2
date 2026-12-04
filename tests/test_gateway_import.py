import threading
import unittest

import tests  # noqa: F401


class ImportTests(unittest.TestCase):
    def test_gateway_import_does_not_bind_or_start_listeners(self):
        before = {thread.name for thread in threading.enumerate()}
        import network.udp.gateway as gateway
        import network.dns.server as dns

        after = {thread.name for thread in threading.enumerate()}
        self.assertTrue(callable(gateway.start_tcp_gate))
        self.assertTrue(callable(dns.main))
        started = after - before
        self.assertFalse(any(name in {"http", "https", "tcp", "udp", "tcp-udp"} for name in started))

    def test_room_count_reply_uses_the_handler(self):
        import network.udp.gateway as gateway

        gate = gateway.GateUDP.__new__(gateway.GateUDP)
        gateway.GateUDP.__init__(gate, 0)
        body = gate._athlete_request(("trace", 1), "requestRoomCountInfo", b"")
        self.assertIsInstance(body, bytes)
        self.assertGreater(len(body), 0)
        self.assertIs(gate._athlete_handlers._gate, gate)


if __name__ == "__main__":
    unittest.main()

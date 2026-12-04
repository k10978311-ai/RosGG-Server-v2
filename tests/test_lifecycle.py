import asyncio
import unittest

import tests  # noqa: F401


class _Fake(object):
    def __init__(self, name, fail=False):
        self.name = name
        self.fail = fail
        self.started = False
        self.stopped = False
        self.task = None

    async def start(self):
        if self.fail:
            raise RuntimeError("boom")
        self.started = True

    async def stop(self):
        self.stopped = True


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_failure_stops_what_started(self):
        from services.manager import ServiceManager

        first = _Fake("http")
        second = _Fake("tcp", fail=True)
        manager = ServiceManager()
        manager.register(first)
        manager.register(second)
        with self.assertRaises(RuntimeError):
            await manager.start_all()
        self.assertTrue(first.started)
        self.assertTrue(first.stopped)
        self.assertFalse(second.started)

    async def test_shared_listeners_bind_once(self):
        from services.gate_listeners import SharedListeners
        from services.tcp_service import TCPService
        from services.udp_service import UDPService

        calls = {"n": 0}

        async def start_gates():
            calls["n"] += 1
            await asyncio.Event().wait()

        listeners = SharedListeners(start_gates)
        tcp = TCPService(listeners)
        udp = UDPService(listeners)
        await tcp.start()
        await udp.start()
        self.assertEqual(calls["n"], 1)
        self.assertIs(tcp.task, udp.listeners.task)
        await udp.stop()
        await tcp.stop()
        self.assertEqual(calls["n"], 1)


if __name__ == "__main__":
    unittest.main()

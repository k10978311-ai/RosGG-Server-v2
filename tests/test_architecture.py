import unittest

import tests  # noqa: F401


class ArchitectureTests(unittest.TestCase):
    def test_entry_points_share_bootstrap(self):
        import inspect

        import main
        import server.__main__ as server_main
        from core.bootstrap import main as start

        self.assertIs(server_main.main, start)
        self.assertIn("start_gateway", inspect.getsource(main.main))

    def test_required_modules_import(self):
        modules = (
            "core.bootstrap",
            "core.paths",
            "lobby.runtime",
            "network.udp.gateway",
            "network.dns.server",
            "network.tcp.gate",
            "battle.wire",
            "battle.flow",
            "sessions.state",
            "analytics.collector",
            "infrastructure.monitoring.health",
        )
        import importlib

        for name in modules:
            importlib.import_module(name)

    def test_ros_server_file_is_gone(self):
        from pathlib import Path

        from core.paths import SERVER_ROOT

        self.assertFalse((SERVER_ROOT / "ros_server.py").exists())
        self.assertFalse(Path(SERVER_ROOT).joinpath("run_configured.py").exists())

    def test_health_sees_resources(self):
        from infrastructure.monitoring.health import status

        report = status()
        self.assertTrue(report["accounts_file"])
        self.assertTrue(report["certs"])
        self.assertTrue(report["extract"])
        self.assertEqual(report["ports"]["dns"], 53)


if __name__ == "__main__":
    unittest.main()

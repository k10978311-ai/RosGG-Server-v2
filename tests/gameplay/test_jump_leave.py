import unittest

import tests  # noqa: F401


class _Clock:
    def time(self):
        return 0.0


class _Session:
    closed = False

    def __init__(self):
        from battle.flow import MatchFlow

        self.flow = MatchFlow(self, clock=_Clock())
        self.sent = []
        self.logs = []

    def _now(self):
        return 10.0

    def _log(self, msg):
        self.logs.append(msg)

    def enqueue(self, body):
        self.sent.append(body)

    def schedule(self, delay, fn, *args):
        return None

    def on_inbound(self, *args):
        return None


class JumpLifecycleTests(unittest.TestCase):
    def test_force_drop_enters_parachute_and_sets_fall_phase(self):
        from battle.aircraft.jump import FALL_CAN_FALL, JumpModule

        session = _Session()
        jump = JumpModule(session)
        jump._force_drop_if_needed()
        self.assertTrue(jump.force_dropped)
        self.assertTrue(jump.off_plane)
        self.assertEqual(session.flow.stage, "parachute")
        self.assertEqual(jump.fall_phase, FALL_CAN_FALL)
        self.assertGreaterEqual(len(session.sent), 4)
        sent = len(session.sent)
        jump._force_drop_if_needed()
        self.assertEqual(len(session.sent), sent)

    def test_timed_landing_enters_ground(self):
        from battle.aircraft.jump import JumpModule

        session = _Session()
        jump = JumpModule(session)
        jump._force_drop_if_needed()
        before = len(session.sent)
        jump._land(force=True)
        self.assertTrue(jump.landed)
        self.assertEqual(jump.landed_by, "fallback")
        self.assertEqual(session.flow.stage, "ground")
        self.assertGreater(len(session.sent), before)
        jump._land(force=True)
        self.assertEqual(session.flow.stage, "ground")


if __name__ == "__main__":
    unittest.main()

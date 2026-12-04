import unittest

import tests  # noqa: F401


class _Clock:
    def __init__(self):
        self.t = 0.0

    def time(self):
        return self.t


class _Session:
    def __init__(self):
        self.closed = False
        self.client_ready = True
        self._queue = []
        self.logs = []
        self.jump_module = self

    def schedule(self, delay, fn, *args):
        self.pending = (delay, fn, args)

    def _log(self, msg):
        self.logs.append(msg)

    def _force_drop_if_needed(self):
        self.forced = True


class MatchFlowTests(unittest.TestCase):
    def test_stages_only_move_forward(self):
        from analytics.collector import reset
        from battle.flow import STAGES, MatchFlow

        reset()
        session = _Session()
        flow = MatchFlow(session, clock=_Clock())
        for stage in STAGES:
            self.assertTrue(flow.enter(stage, "test"))
        self.assertFalse(flow.enter("aircraft", "late"))
        self.assertEqual(flow.stage, "lobby")
        self.assertEqual([item[0] for item in flow.history], list(STAGES))

    def test_aircraft_timeout_does_not_skip_to_ground(self):
        from battle.flow import MatchFlow

        session = _Session()
        flow = MatchFlow(session, clock=_Clock())
        flow.enter("waiting", "start")
        flow.enter("aircraft", "board")
        delay, fn, args = session.pending
        self.assertGreater(delay, 0)
        fn(*args)
        self.assertTrue(session.forced)
        self.assertEqual(flow.stage, "aircraft")
        self.assertTrue(flow.timeouts)
        self.assertEqual(flow.timeouts[0]["recovery"], "jump force-drop")


if __name__ == "__main__":
    unittest.main()

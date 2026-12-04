"""Lane 3: match exp on the result screen (21.07/21.08), the RoS_Server match report (RO-070) and
cancel matchmaking (05.10). Unit level only; nothing here was seen on a device."""

import os
import pickle
import struct
import threading
import time
import unittest
from unittest import mock

import tests  # noqa: F401


def _result_row(body, gid):
    """The {gid: row} pickle of onBattleGroundResult (a die call before it carries its own pickle)."""
    start = body.find(b"\x80\x02")
    while start >= 0:
        try:
            obj = pickle.loads(body[start:])
        except Exception:
            obj = None
        if isinstance(obj, dict) and gid in obj:
            return obj[gid]
        start = body.find(b"\x80\x02", start + 1)
    raise KeyError(gid)


class _Env(unittest.TestCase):
    def setUp(self):
        env = {"MATCH_REPORT_ASYNC": "off", "MATCH_REPORT_DEDUPE_SECS": "0"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        import battle.results.report as report
        report.reset()
        self.report = report


class ResultExpTests(_Env):
    def test_result_call_carries_exp(self):
        import battle.wire as bf

        self.assertEqual(_result_row(bf.result_call(3, 10, 77, "QA", kills=2, exp=56), 77)["exp"], 56)
        self.assertEqual(_result_row(bf.result_call(3, 10, 77, "QA"), 77)["exp"], 0)

    def test_match_finish_grants_exp_and_reports(self):
        import battle.wire as bf
        import infrastructure.api.account_link as account_link
        import lobby.profile_screens as profile_screens
        from battle.wire.match import Match

        sent = []
        tmp = os.path.join(os.path.dirname(__file__), "_tmp_match_results.jsonl")
        self.addCleanup(lambda: os.path.exists(tmp) and os.remove(tmp))
        with mock.patch.dict(os.environ, {"MATCH_RESULTS_FILE": tmp}), \
                mock.patch.object(account_link, "current_gid", return_value=5151), \
                mock.patch.object(account_link, "current", return_value={"external_uid": "5151", "nickname": "QA"}), \
                mock.patch.object(account_link, "record_match", side_effect=lambda r: sent.append(r) or {"rank_score": 1}):
            profile_screens.PENDING_EXP.pop("5151", None)
            m = Match()
            m.kills, m.collected, m.hp = 2, 4, 0
            body = m.finish(4, log=lambda *_: None, total=10)
            again = m.finish(1, log=lambda *_: None, total=10)

        want = profile_screens.match_exp(4, 10, 2)
        self.assertEqual(again, b"")                                   # once per match
        self.assertEqual(_result_row(body, 5151)["exp"], want)
        self.assertEqual(_result_row(body, 5151)["kill"], 2)
        self.assertTrue(body.startswith(bf.die_call()))                # 19.07: died -> die call first
        self.assertEqual(profile_screens.PENDING_EXP.pop("5151"), want)
        self.assertEqual(len(sent), 1)
        self.assertEqual((sent[0]["placement"], sent[0]["kills"], sent[0]["collect_count"], sent[0]["deaths"]),
                         (4, 2, 4, 1))

    def test_win_has_no_die_call(self):
        import battle.wire as bf
        import infrastructure.api.account_link as account_link
        from battle.wire.match import Match

        tmp = os.path.join(os.path.dirname(__file__), "_tmp_match_results2.jsonl")
        self.addCleanup(lambda: os.path.exists(tmp) and os.remove(tmp))
        with mock.patch.dict(os.environ, {"MATCH_RESULTS_FILE": tmp}), \
                mock.patch.object(account_link, "record_match", return_value=None):
            m = Match()
            m.hp = 50
            body = m.finish(1, log=lambda *_: None, total=10)
        self.assertFalse(body.startswith(bf.die_call()))
        self.assertEqual(_result_row(body, account_link.current_gid())["exp"], 20 + 9 + 50)


class MatchReportTests(_Env):
    def test_unlinked_call_is_inline_and_reports_none(self):
        import infrastructure.api.account_link as account_link

        got = []
        with mock.patch.dict(os.environ, {"MATCH_REPORT_ASYNC": "auto", "GATEWAY_API_KEY": ""}), \
                mock.patch.object(account_link, "_setting", return_value=""):
            self.assertFalse(account_link.enabled())
            result = self.report.post_match({"placement": 3}, log=lambda *_: None, on_result=got.append)
        self.assertIs(result, True)
        self.assertEqual(got, [None])                     # link off: record_match returns None, no I/O

    def test_linked_call_runs_off_the_match_thread(self):
        import infrastructure.api.account_link as account_link

        release, got = threading.Event(), []

        def slow(report):
            release.wait(5)
            return {"rank_score": 9}

        with mock.patch.dict(os.environ, {"MATCH_REPORT_ASYNC": "auto"}), \
                mock.patch.object(account_link, "enabled", return_value=True), \
                mock.patch.object(account_link, "record_match", side_effect=slow):
            t0 = time.monotonic()
            thread = self.report.post_match({"placement": 1}, log=lambda *_: None, on_result=got.append)
            self.assertLess(time.monotonic() - t0, 1.0)  # the caller does not wait for RoS_Server
            self.assertIsInstance(thread, threading.Thread)
            self.assertTrue(thread.daemon)
            release.set()
            thread.join(5)
        self.assertEqual(got, [{"rank_score": 9}])

    def test_second_report_for_the_same_uid_is_dropped(self):
        import infrastructure.api.account_link as account_link

        sent = []
        with mock.patch.dict(os.environ, {"MATCH_REPORT_DEDUPE_SECS": "30"}), \
                mock.patch.object(account_link, "current", return_value={"external_uid": "42"}), \
                mock.patch.object(account_link, "record_match", side_effect=lambda r: sent.append(r)):
            self.assertIs(self.report.post_match({"placement": 2}, log=lambda *_: None, now=100.0), True)
            self.assertIs(self.report.post_match({"placement": 2}, log=lambda *_: None, now=110.0), False)
            self.assertIs(self.report.post_match({"placement": 2}, log=lambda *_: None, now=200.0), True)
        self.assertEqual(len(sent), 2)

    def test_record_match_errors_do_not_escape(self):
        import infrastructure.api.account_link as account_link

        got = []
        with mock.patch.object(account_link, "record_match", side_effect=RuntimeError("boom")):
            self.report.post_match({"placement": 2}, log=lambda *_: None, on_result=got.append)
        self.assertEqual(got, [None])

    def test_api_client_bounds_a_post(self):
        """The thread is bounded: POST gets one attempt with the api_client timeouts."""
        import infrastructure.api.api_client as api_client

        self.assertNotIn("POST", api_client.RETRY_METHODS)
        self.assertGreater(api_client.DEFAULT_TIMEOUT, 0)


class CancelMatchmakingTests(unittest.TestCase):
    """05.10: Cancel after START stops the pending match entry and answers not ready + NONE."""

    def test_cancel_stops_the_pending_entry(self):
        from battle.session import HallMatchSession

        class Handle:
            cancelled = False

            def cancel(self):
                self.cancelled = True

        handle, addr = Handle(), ("127.0.0.1", 1)
        hall = HallMatchSession(gate=object())
        hall._pending[addr] = handle
        calls = []

        def athlete_method(name, args):
            calls.append((name, args))
            return b"<" + name.encode() + b">"

        for name in ("cancelMatchBattleGround", "notReadyForBattleGround"):
            calls.clear()
            out = hall.handle(name, None, addr, athlete_method=athlete_method,
                              py=lambda v: pickle.dumps(v, protocol=2), hall_team_member=None)
            self.assertIn(b"<syncMatchState>", out)
            state = dict(calls)["syncMatchState"]
            self.assertEqual(struct.unpack_from("<h", state)[0], 0)        # MatchState NONE
            self.assertEqual(struct.unpack_from("<QBB", dict(calls)["syncReadyState"])[1], 0)
        self.assertTrue(handle.cancelled)
        self.assertNotIn(addr, hall._pending)


if __name__ == "__main__":
    unittest.main()

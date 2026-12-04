"""Daily sign-in popup (UIDtsSign) once per day: modules/events/_events_impl.py.

Client rule (LOBBY_FINDINGS 5, signcheck_probe.py): iDtsSignin.checkDtsSigninNotSameDay opens the
popup when the calendar day of signAwardTime differs from the server time (syncServerTime =
game_now). Athlete.def (entities_out/553_cd793623.bin): onSetSignAwardTime(INT32),
onSetSignAwardLevel(INT32), onRequestDtsSignInAward(ARRAY<INT32>, INT32).

The game clock restarts at GAME_DATE with every gateway start, so the real day decides too."""
import calendar
import struct
import time
import unittest

import tests  # noqa: F401  (puts bigworld_gateway/server on sys.path)

GAME = calendar.timegm(time.strptime("2022-04-20 12:00:00", "%Y-%m-%d %H:%M:%S"))
REAL = calendar.timegm(time.strptime("2026-12-02 08:00:00", "%Y-%m-%d %H:%M:%S"))
DAY = 86400


def i32(v):
    return struct.pack("<i", v)


def sent_time(calls):
    return struct.unpack("<i", dict(calls)["onSetSignAwardTime"])[0]


class SigninDayTests(unittest.TestCase):
    def setUp(self):
        import modules.events._events_impl as le
        self.le = le

    def claim(self, state, game, real):
        return self.le.signin_claim(state, game, real)

    def test_claim_stores_game_and_real_day(self):
        st, award, calls = self.claim(None, GAME, REAL)
        self.assertEqual(award, self.le.SIGNIN_AWARDS[0])
        self.assertEqual(st, {"level": 1, "day": "2022-04-20", "ts": GAME, "real_day": "2026-12-02"})
        self.assertEqual([n for n, _a in calls], ["onSetSignAwardTime", "onRequestDtsSignInAward"])

    def test_second_claim_same_day_is_refused(self):
        st, _award, _calls = self.claim(None, GAME, REAL)
        st2, award, calls = self.claim(st, GAME + 600, REAL + 600)
        self.assertIsNone(award)
        self.assertEqual(st2["level"], 1)
        self.assertEqual(calls, [("onSetSignAwardTime", i32(GAME)), ("onSetSignAwardLevel", i32(1))])

    def test_gateway_restart_next_real_day_allows_next_claim(self):
        # Restart: the game clock is back at GAME_DATE (same game day), the real day moved on.
        st, _a, _c = self.claim(None, GAME + 1800, REAL)
        st2, award, _calls = self.claim(st, GAME + 60, REAL + DAY)
        self.assertEqual(award, self.le.SIGNIN_AWARDS[1])
        self.assertEqual(st2["level"], 2)

    def test_login_after_claim_today_keeps_popup_closed(self):
        st, _a, _c = self.claim(None, GAME + 1800, REAL)
        # Restarted gateway, same real day: game time is earlier than the stored claim, same day.
        calls = self.le.signin_login_calls(st, GAME + 60, REAL + 3600)
        self.assertTrue(self.le.signed_today(st, GAME + 60, REAL + 3600))
        self.assertEqual(self.le.day_of(sent_time(calls)), self.le.day_of(GAME + 60))
        self.assertEqual(dict(calls)["onSetSignAwardLevel"], i32(1))

    def test_login_on_a_new_real_day_opens_popup(self):
        st, _a, _c = self.claim(None, GAME + 1800, REAL)
        calls = self.le.signin_login_calls(st, GAME + 60, REAL + DAY)
        self.assertFalse(self.le.signed_today(st, GAME + 60, REAL + DAY))
        self.assertNotEqual(self.le.day_of(sent_time(calls)), self.le.day_of(GAME + 60))
        self.assertEqual(sent_time(calls), GAME + 60 - DAY)

    def test_new_game_day_same_real_day_is_claimable_and_opens_popup(self):
        # The game day moved on (gateway up past game midnight), the real day is the same:
        # claim and popup agree (both say "new day"), as before the real-day rule.
        st = {"level": 2, "day": "2022-04-20", "ts": GAME, "real_day": "2026-12-02"}
        now = GAME + 13 * 3600                       # 2022-04-21 01:00 game time
        self.assertFalse(self.le.signed_today(st, now, REAL))   # claimable on the new game day
        calls = self.le.signin_login_calls(st, now, REAL)
        self.assertNotEqual(self.le.day_of(sent_time(calls)), self.le.day_of(now))

    def test_legacy_state_without_real_day_is_an_earlier_day(self):
        st = {"level": 3, "day": "2022-04-20", "ts": GAME}
        self.assertFalse(self.le.signed_today(st, GAME + 60, REAL))
        calls = self.le.signin_login_calls(st, GAME + 60, REAL)
        self.assertEqual(sent_time(calls), GAME + 60 - DAY)
        st2, award, _c = self.claim(st, GAME + 60, REAL)
        self.assertEqual((st2["level"], award), (4, self.le.SIGNIN_AWARDS[3]))

    def test_never_claimed_sends_nothing(self):
        self.assertEqual(self.le.signin_login_calls(None, GAME, REAL), [])
        self.assertEqual(self.le.signin_login_calls({}, GAME, REAL), [])

    def test_without_now_the_stored_time_is_sent(self):
        st = {"level": 2, "day": "2022-04-19", "ts": GAME - DAY, "real_day": "2026-12-01"}
        self.assertEqual(self.le.signin_login_calls(st),
                         [("onSetSignAwardTime", i32(GAME - DAY)), ("onSetSignAwardLevel", i32(2))])

    def test_sign_in_method_shapes_match_athlete_def(self):
        from protocol.codecs import bwdefs
        cm = {m[0]: m[1] for m in bwdefs.shared().methods("Athlete", "ClientMethods")}
        self.assertEqual(len(cm["onSetSignAwardTime"]), 1)
        self.assertEqual(len(cm["onSetSignAwardLevel"]), 1)
        self.assertEqual(len(cm["onRequestDtsSignInAward"]), 2)


class MonthlySupremeCatalogTests(unittest.TestCase):
    """The monthly Supreme page picks its box (9782 "The Dead", the last monthly box) from the
    client's own dated table; the gateway catalogue must still offer that box (supply.py filter)."""

    def test_current_monthly_box_is_in_the_client_catalogue(self):
        from modules.catalog.supply import supplement_info_client
        info = supplement_info_client()
        self.assertIn(9782, info)
        self.assertEqual(info[9782]["KIND"], 7)
        self.assertTrue(info[9782]["IS_IN_SALE"])


if __name__ == "__main__":
    unittest.main()

import unittest

import tests  # noqa: F401


class AnalyticsTests(unittest.TestCase):
    def test_buffer_drops_oldest_and_strips_secrets(self):
        from analytics.buffer import EventBuffer
        from analytics.collector import collect, reset, snapshot
        from analytics.reports.match_report import summarize
        from analytics.schemas import clean

        self.assertNotIn("token", clean({"token": "secret", "stage": "waiting"}))
        reset()
        self.assertTrue(collect("match.stage", stage="waiting", token="nope", password="nope"))
        self.assertNotIn("token", snapshot()[-1]["fields"])
        self.assertEqual(summarize()["stages"].get("waiting"), 1)
        buf = EventBuffer(maxlen=2)
        buf.append({"n": 1})
        buf.append({"n": 2})
        buf.append({"n": 3})
        self.assertEqual([row["n"] for row in buf.items()], [2, 3])
        self.assertEqual(buf.dropped, 1)


if __name__ == "__main__":
    unittest.main()

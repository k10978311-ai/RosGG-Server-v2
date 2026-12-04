import os
import struct
import unittest

import tests  # noqa: F401


class IslandStand(unittest.TestCase):
    def test_the_waiting_place_is_the_measured_ground(self):
        from battle.world.space import prepare_island_position
        from gameplay.maps import MAP_700_PREPARE_ISLAND

        previous = os.environ.pop("AVATAR_POS", None)
        try:
            stand = prepare_island_position()
        finally:
            if previous is not None:
                os.environ["AVATAR_POS"] = previous
        self.assertEqual(stand, (10813.0, -950.0, -2095.0))
        self.assertEqual(stand, MAP_700_PREPARE_ISLAND)
        self.assertGreater(stand[1], -973.0)

    def test_joining_the_island_pins_that_place(self):
        from battle.player.runtime import publish_island_stand
        from battle.wire import codec as bf

        class Session:
            closed = False

            def __init__(self):
                self.sent = b""
                self.lines = []

            def enqueue(self, body):
                self.sent += body

            def _log(self, line):
                self.lines.append(line)

        previous = os.environ.pop("AVATAR_POS", None)
        try:
            session = Session()
            publish_island_stand(session)
        finally:
            if previous is not None:
                os.environ["AVATAR_POS"] = previous
        marker = bytes([bf.MSG_FORCED_POSITION])
        self.assertIn(marker, session.sent)
        packed = struct.pack("<3f", 10813.0, -950.0, -2095.0)
        self.assertIn(packed, session.sent)
        self.assertTrue(session.lines)

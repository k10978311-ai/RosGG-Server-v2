"""Lane 5: the LandCar stays off by default (2026-12-02 phone soft-lock, docs/LOBBY_FINDINGS.md).

On the Note10+ the LandCar create made the client log "'LandCar' object has no attribute
'prerequisiteReady'" every frame and the player could no longer move. Until that is understood,
neither config.cmd nor the module may spawn a vehicle unless WORLD_VEHICLES=on is set explicitly.
"""
import os
import struct
import unittest
from pathlib import Path

import tests  # noqa: F401

CONFIG = Path(__file__).resolve().parents[2] / "config.cmd"


class _Session:
    closed = False

    def __init__(self):
        self.logs, self.scheduled = [], []

    def _log(self, line):
        self.logs.append(line)

    def schedule(self, delay, fn):
        self.scheduled.append((delay, fn))


class WorldVehiclesDefault(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop("WORLD_VEHICLES", None)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("WORLD_VEHICLES", None)
        else:
            os.environ["WORLD_VEHICLES"] = self._saved

    def test_config_cmd_default_is_off(self):
        lines = CONFIG.read_text(encoding="utf-8", errors="replace").splitlines()
        sets = [ln.split("set WORLD_VEHICLES=", 1)[1].strip() for ln in lines
                if 'if "%WORLD_VEHICLES%"==""' in ln]
        self.assertEqual(sets, ["off"])

    def test_module_does_not_schedule_a_spawn_when_unset(self):
        from battle.vehicles.world_vehicles import WorldVehiclesModule

        s = _Session()
        WorldVehiclesModule(s).start()
        self.assertEqual(s.scheduled, [])
        self.assertTrue(any("world_vehicles off" in ln for ln in s.logs))

    def test_explicit_on_still_schedules(self):
        from battle.vehicles.world_vehicles import WorldVehiclesModule

        os.environ["WORLD_VEHICLES"] = "on"
        s = _Session()
        WorldVehiclesModule(s).start()
        self.assertEqual(len(s.scheduled), 1)


class LandCarCreateLayout(unittest.TestCase):
    """The create that was sent on the phone: type 121, 73-entry list, 10-byte mask, 16 values."""

    def test_create_header_and_mask(self):
        import battle.wire as bf
        import battle.world.service as bw

        class M:
            map_id = 700

        body = bw.spawn_vehicle(M(), (2669.0, 168.0, -8602.0), log=lambda *_: None,
                                character_type=115501, tps_vehicle_id=1)
        self.assertEqual(body[:6], bf.enter_aoi(26000))
        ce = body[6:]
        self.assertEqual(ce[0], bf.MSG_CREATE_ENTITY)
        payload = ce[3:]
        eid, etype = struct.unpack_from("<IH", payload)
        self.assertEqual((eid, etype), (26000, bf.client_type("LandCar")))
        self.assertEqual(etype, 121)
        props = bf.other_client_props("LandCar")
        self.assertEqual(len(props), 73)
        head = payload[6 + 12 + 3:]
        self.assertEqual(head[:3], bytes([0, 0, 1]))
        mask = head[3:3 + 10]
        sent = [props[i][0] for i in range(73) if not (mask[i >> 3] >> (i & 7)) & 1]
        self.assertEqual(len(sent), 16)
        self.assertEqual(sent[:3], ["mapID", "characterType", "hp"])
        self.assertIn("tpsVehicleID", sent)


if __name__ == "__main__":
    unittest.main()

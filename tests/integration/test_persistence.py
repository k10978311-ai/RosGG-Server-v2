import os
import tempfile
import unittest

import tests  # noqa: F401


class PersistenceTests(unittest.TestCase):
    def test_local_store_roundtrip(self):
        from infrastructure.persistence.local_store import load, save

        handle = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        handle.close()
        try:
            save(handle.name, "qa", {"name": "qa-player", "char_type": 20001})
            blob = load(handle.name)
            self.assertEqual(blob["qa"]["name"], "qa-player")
            save(handle.name, "other", {"name": "second"})
            blob = load(handle.name)
            self.assertEqual(blob["qa"]["char_type"], 20001)
            self.assertEqual(blob["other"]["name"], "second")
        finally:
            os.remove(handle.name)

    def test_live_accounts_file_is_json_object(self):
        import json

        from core.paths import ACCOUNTS_FILE

        blob = json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8-sig"))
        self.assertIsInstance(blob, dict)
        self.assertTrue(blob)


if __name__ == "__main__":
    unittest.main()

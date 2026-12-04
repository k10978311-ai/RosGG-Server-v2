import hashlib
import json
import unittest
from pathlib import Path

import tests  # noqa: F401


class PathTests(unittest.TestCase):
    def test_accounts_follow_the_runtime_copy(self):
        from core.paths import ACCOUNTS_FILE, DATA_DIR, SERVER_ROOT

        self.assertEqual(ACCOUNTS_FILE.parent, DATA_DIR)
        legacy = SERVER_ROOT / "saved_accounts.json"
        runtime_bytes = ACCOUNTS_FILE.read_bytes()
        self.assertGreater(len(runtime_bytes), 2)
        parsed = json.loads(runtime_bytes.decode("utf-8-sig"))
        self.assertIsInstance(parsed, dict)
        if legacy.exists():
            self.assertEqual(
                hashlib.sha256(legacy.read_bytes()).hexdigest(),
                hashlib.sha256(runtime_bytes).hexdigest(),
            )

    def test_keys_and_certs_prefer_secrets(self):
        from core.paths import CERTS_DIR, KEYS_DIR, SECRETS_DIR

        self.assertEqual(CERTS_DIR.parent, SECRETS_DIR)
        self.assertEqual(KEYS_DIR.parent, SECRETS_DIR)
        self.assertTrue((CERTS_DIR / "server_chain.crt").is_file())
        self.assertTrue((CERTS_DIR / "server.key").is_file())
        self.assertTrue((KEYS_DIR / "loginapp_priv.pem").is_file())

    def test_extract_is_outside_the_package(self):
        from core.paths import EXTRACT_DIR, RESOURCE_DIR, SERVER_ROOT

        self.assertEqual(EXTRACT_DIR.parent, RESOURCE_DIR)
        self.assertFalse(str(EXTRACT_DIR).startswith(str(SERVER_ROOT)))
        self.assertTrue((EXTRACT_DIR / "client_entity_types.json").is_file())


if __name__ == "__main__":
    unittest.main()

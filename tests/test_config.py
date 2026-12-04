import os
import unittest

import tests  # noqa: F401  (server package on sys.path)


class ConfigTests(unittest.TestCase):
    def test_rejects_non_integer_bot_count(self):
        from core.config import validate_settings
        from core.exceptions import ConfigError

        previous = os.environ.get("SOLO_BOT_COUNT")
        os.environ["SOLO_BOT_COUNT"] = "many"
        try:
            with self.assertRaises(ConfigError):
                validate_settings()
        finally:
            if previous is None:
                os.environ.pop("SOLO_BOT_COUNT", None)
            else:
                os.environ["SOLO_BOT_COUNT"] = previous

    def test_default_settings_validate(self):
        from core.config import validate_settings

        previous = os.environ.pop("SOLO_BOT_COUNT", None)
        try:
            validate_settings()
        finally:
            if previous is not None:
                os.environ["SOLO_BOT_COUNT"] = previous


if __name__ == "__main__":
    unittest.main()

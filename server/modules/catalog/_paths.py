"""Client extract tables still live in server/extract."""
from core.paths import EXTRACT_DIR, SERVER_ROOT, as_str

# Same directory athlete_requests.py uses. convert.py walks up from _SERVER.
_SERVER = as_str(SERVER_ROOT)
_EXTRACT = as_str(EXTRACT_DIR)

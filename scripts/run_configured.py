"""Load config.cmd into the environment, then start the gateway."""

import os
import subprocess
import sys
from pathlib import Path

_GATEWAY = Path(__file__).resolve().parents[1]
_SERVER = _GATEWAY / "server"
if str(_SERVER) not in sys.path:
    sys.path.insert(0, str(_SERVER))

from core.paths import as_str

cfg_cmd = os.path.join(as_str(_GATEWAY), "config.cmd")
lines = subprocess.check_output(f'cmd.exe /c "call {cfg_cmd} && set"', text=True).splitlines()
for line in lines:
    if "=" in line:
        key, value = line.split("=", 1)
        os.environ[key] = value

print(
    "[*] Starting gateway with config: "
    f"METHOD_BASE={os.environ.get('METHOD_BASE')} SWITCH_TO={os.environ.get('SWITCH_TO')}"
)

from core.bootstrap import main

main()

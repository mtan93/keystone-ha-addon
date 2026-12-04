"""Build-time patch: let the add-on set Keystone's time limit for live events.

Keystone gives each live event (Protect's recognizeKeyFrames request) a fixed 120 seconds,
from Protect's request to Keystone's answer, with the event description included. A slow
Ollama server needs longer. After this patch, the limit comes from KEYSTONE_LIVE_EVENT_BUDGET,
and stays 120 seconds when that is unset. The build fails if the code it changes isn't found,
so a Keystone update can't silently drop the setting.
"""

import importlib.util
import py_compile
import sys
from pathlib import Path

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(importlib.util.find_spec("keystone.worker").origin)
source = path.read_text(encoding="utf-8")

edits = [
    ("import math\n", "import math\nimport os\n"),
    (
        "_RETRO_EXEC_BUDGET_S = 300.0\n",
        "_RETRO_EXEC_BUDGET_S = 300.0\n"
        "# Time limit for one live event, from admission. Set by the Home Assistant add-on.\n"
        '_LIVE_EVENT_BUDGET_S = float(os.environ.get("KEYSTONE_LIVE_EVENT_BUDGET") or 120.0)\n',
    ),
    (
        '                op = "recognizeKeyFrames"\n                budget = 120.0\n',
        '                op = "recognizeKeyFrames"\n                budget = _LIVE_EVENT_BUDGET_S\n',
    ),
    (
        '                op = "describeImage"\n                budget = 120.0\n',
        '                op = "describeImage"\n                budget = _LIVE_EVENT_BUDGET_S\n',
    ),
]
for old, new in edits:
    count = source.count(old)
    if count != 1:
        sys.exit(f"patch-keystone: expected {old.strip()!r} once in {path}, found it {count} times")
    source = source.replace(old, new)

path.write_text(source, encoding="utf-8")
py_compile.compile(str(path), doraise=True)
print(f"patch-keystone: live event time limit is now configurable in {path}")

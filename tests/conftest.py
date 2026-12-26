"""Let the suite run from a fresh clone, without installing VOKADRA first.

`src/` goes on this process's path, and into PYTHONPATH so that the CLI tests --
which start `python -m vokadra` as a subprocess -- find the package too.
"""

import os
import sys
from pathlib import Path

_SRC = str(Path(__file__).parent.parent / "src")
sys.path.insert(0, _SRC)
_existing = os.environ.get("PYTHONPATH")
os.environ["PYTHONPATH"] = _SRC if not _existing else _SRC + os.pathsep + _existing

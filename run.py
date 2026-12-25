"""Times the programs in this folder: python benchmarks/run.py [how many times each]

Each program is timed after it has been read, so only the running counts. The best time is
the fairest one, because everything else on the computer can only make a program slower.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from vokadra.session import Session  # noqa: E402

times = int(sys.argv[1]) if len(sys.argv) > 1 else 5
for path in sorted(Path(__file__).parent.glob("*.vkd")):
    best = None
    for _ in range(times):
        output = []
        session = Session(write=output.append)
        program, errors = session.check(path.read_text(encoding="utf-8"), path.name)
        if errors:
            sys.exit(errors[0].render())
        began = time.perf_counter()
        session.interpreter.run(program)
        took = time.perf_counter() - began
        best = took if best is None else min(best, took)
    print(f"{path.stem:10} {best * 1000:7.0f} ms   {''.join(output).strip()}")

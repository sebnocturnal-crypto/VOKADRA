"""The interactive shell."""

import sys

from . import __version__
from .session import Session
from .values import to_source


def repl():
    try:
        import readline  # noqa: F401  (adds line editing where the platform has it)
    except ImportError:
        pass
    print(f"VOKADRA Interactive Shell {__version__}")
    print("Type exit to leave.\n")
    session = Session()
    entry = 0
    while True:
        try:
            text = input(">>> ")
            if text.strip() in ("exit", "quit"):
                return
            if not text.strip():
                continue
            entry += 1
            value, errors = _run_entry(session, text, f"<entry {entry}>")
        except EOFError:
            print()
            return
        except KeyboardInterrupt:
            print("\nInterrupted.")
            continue
        for error in errors:
            print(error.render(), file=sys.stderr, flush=True)
        if value is not None:
            print(to_source(value))


def _run_entry(session, text, name):
    """Run an entry, asking for more lines while it is unfinished."""
    while True:
        value, errors = session.enter(text + "\n", name)
        if not (errors and errors[0].incomplete):
            return value, errors
        text += "\n" + input("... ")

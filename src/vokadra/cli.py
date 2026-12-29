"""The `vokadra` terminal command."""

import argparse
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from . import __version__
from .ai_setup import setup
from .build import build_executable
from .modules import decode
from .native import core, why_not
from .reload import FileWatcher
from .repl import repl
from .session import Session
from .teach_setup import setup as set_up_teaching
from .windows import name_terminal

OK, PROGRAM_ERROR, USAGE_ERROR, INTERRUPTED = 0, 1, 2, 130


def main(argv=None):
    parser = argparse.ArgumentParser(prog="vokadra", description="VOKADRA: Command the Machine")
    commands = parser.add_subparsers(dest="command", metavar="command")
    run = commands.add_parser("run", help="run a program")
    run.add_argument("file")
    run.add_argument("--watch", action="store_true", help="re-run whenever a .vkd file changes")
    check = commands.add_parser("check", help="look for errors without running")
    check.add_argument("file")
    open_ = commands.add_parser("open", help="run a program and keep its results on screen (used for double-clicks)")
    open_.add_argument("file")
    build = commands.add_parser("build", help="bundle a program into one executable file")
    build.add_argument("file")
    build.add_argument("-o", "--output", help="where to put the executable (default: program name here)")
    commands.add_parser("repl", help="open the interactive shell")
    commands.add_parser("ai", help="choose the AI that ask() uses")
    commands.add_parser("teach", help="get what teach() needs to make your own AI")
    commands.add_parser("version", help="show the version")
    args = parser.parse_args(argv)

    _use_utf8()
    try:
        if args.command == "run":
            return _watch(args.file) if args.watch else _run(args.file)
        if args.command == "open":
            return _open(args.file)
        if args.command == "check":
            return _check(args.file)
        if args.command == "build":
            _path, problem = build_executable(args.file, args.output)
            if problem:
                print(f"vokadra: {problem}", file=sys.stderr)
                return PROGRAM_ERROR
            return OK
        if args.command == "repl":
            repl()
        elif args.command == "ai":
            return OK if setup() else PROGRAM_ERROR
        elif args.command == "teach":
            return OK if set_up_teaching() else PROGRAM_ERROR
        elif args.command == "version":
            print(f"VOKADRA {__version__} ({'compiled core' if core else 'plain Python: ' + why_not()})")
        else:
            parser.print_help()
        return OK
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return INTERRUPTED
    except BrokenPipeError:
        # Whatever was reading our output has closed. Stop without a traceback.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return PROGRAM_ERROR


def _use_utf8():
    """Windows may default to an older encoding that cannot print every character."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _read(path):
    """Returns (text, exit code or None)."""
    try:
        with open(path, "rb") as file:
            data = file.read()
    except OSError as error:
        print(f"vokadra: cannot read '{path}': {error.strerror}", file=sys.stderr)
        return None, USAGE_ERROR
    source, error = decode(path, data)
    if error:
        _report([error])
        return None, PROGRAM_ERROR
    return source.text, None


def _session(path):
    return Session(folder=Path(path).resolve().parent)


ZIP_ADVICE = """
THIS PROGRAM IS STILL INSIDE A ZIP FILE, so it cannot see the files that belong to it. To fix that:

  1. Close this window and find the zip file.
  2. Right-click it, choose "Extract All", then "Extract".
  3. Open the program from the new folder."""


def _run(path, session=None):
    text, failure = _read(path)
    if failure is not None:
        return failure
    errors = (session or _session(path)).run(text, path)
    sys.stdout.flush()
    if core is None and not os.environ.get("VOKADRA_QUIET"):
        print(f"note: this ran in plain Python, which is several times slower. {why_not()}.",
              file=sys.stderr)
    _report(errors)
    if any(error.code in ("VKI001", "VKR019") for error in errors) and _is_inside_zip(path):
        print(ZIP_ADVICE, file=sys.stderr)
    return PROGRAM_ERROR if errors else OK


def _watch(path, poll=0.25):
    """Run `path`, then re-run whenever it or any .vkd file in its folder changes."""
    root = Path(path).resolve().parent
    watcher = FileWatcher(root.rglob("*.vkd"))
    watcher.watch(Path(path).resolve())
    print(f"[watch] Running {path} (Ctrl+C to stop)...", file=sys.stderr)
    _run(path)
    while True:
        time.sleep(poll)
        for vkd in root.rglob("*.vkd"):
            if vkd not in watcher.paths:
                watcher.watch(vkd)
        changed = watcher.changed()
        if changed:
            names = ", ".join(str(p.relative_to(root)) if p.is_relative_to(root) else str(p) for p in changed)
            print(f"\n[watch] Reloading ({names})...", file=sys.stderr)
            _run(path)


def _open(path):
    """Like _run, but for a terminal window that closes as soon as we finish."""
    if os.name == "nt":
        name_terminal(f"VOKADRA {__version__} - {Path(path).name}")
    session = _session(path)
    try:
        result = _run(path, session)
    except KeyboardInterrupt:
        return INTERRUPTED
    if result != OK or not session.graphics.was_opened:
        _wait_for_enter()
    return result


def _wait_for_enter():
    try:
        input("\nPress Enter to close this window.")
    except EOFError:
        pass


def _is_inside_zip(path):
    """Opening a file inside a zip makes Windows copy only that file to a folder named after the zip."""
    temporary = Path(tempfile.gettempdir()).resolve()
    path = Path(path).resolve()
    return path.is_relative_to(temporary) and any(
        re.search(r"\.zip(\.|$)", part, re.IGNORECASE) for part in path.relative_to(temporary).parts[:-1])


def _check(path):
    text, failure = _read(path)
    if failure is not None:
        return failure
    _, errors = _session(path).check(text, path)
    _report(errors)
    if errors:
        return PROGRAM_ERROR
    print(f"{path}: no errors found")
    return OK


def _report(errors):
    print("\n\n".join(error.render() for error in errors), end="\n" if errors else "", file=sys.stderr)

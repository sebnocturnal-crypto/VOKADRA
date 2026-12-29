"""`vokadra build game.vkd` — bundle a program into one executable file.

The executable carries the VOKADRA interpreter and the program's folder
inside it, so double-clicking runs the game with no Python installed.
Honest label: it is a bundled interpreter, not native machine code
compiled from VOKADRA. PyInstaller does the bundling; it is an optional
tool, installed only by people who build executables.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ENTRY = '''"""Entry point baked into a built VOKADRA executable."""
import os
import sys
from pathlib import Path

os.environ.setdefault("VOKADRA_QUIET", "1")


def main():
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    folder = base / "program"
    main_file = folder / {main_name!r}
    from vokadra.session import Session

    text = main_file.read_text(encoding="utf-8-sig")
    errors = Session(folder=folder).run(text, main_file.name)
    for error in errors:
        print(error.render(), file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

SKIP_DIRS = {"__pycache__", ".git", "build", "dist"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def program_files(folder, output):
    """Files to bundle: the program folder, minus caches and the output itself."""
    folder, output = Path(folder).resolve(), Path(output).resolve()
    found = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.resolve() == output:
            continue
        relative = path.relative_to(folder)
        if any(part in SKIP_DIRS or part.startswith(".") for part in relative.parts):
            continue
        if path.suffix in SKIP_SUFFIXES:
            continue
        found.append(path)
    return found


def build_executable(program, output=None, say=print, run=subprocess.run):
    """Bundle `program` (.vkd) into one executable. Returns (path, None) or (None, problem)."""
    program = Path(program).resolve()
    if program.suffix != ".vkd":
        return None, f"'{program.name}' is not a .vkd program."
    if not program.is_file():
        return None, f"There is no file called '{program}' to build."
    if shutil.which("pyinstaller") is None and _pyinstaller_missing():
        return None, ("Building an executable needs PyInstaller, which is not installed. "
                      "Install it once with:  pip install pyinstaller")
    name = program.stem
    output = Path(output).resolve() if output else Path.cwd() / (name + (".exe" if os.name == "nt" else ""))
    if output.suffix != ".exe" and os.name == "nt":
        output = output.with_suffix(".exe")
    folder = program.parent
    files = program_files(folder, output)
    say(f"Building {output.name} from {program.name} "
        f"({len(files)} file{'s' if len(files) != 1 else ''} from its folder) ...")
    with tempfile.TemporaryDirectory(prefix="vokadra-build-") as work:
        work = Path(work)
        entry = work / "entry.py"
        entry.write_text(ENTRY.format(main_name=program.name), encoding="utf-8")
        command = [sys.executable, "-m", "PyInstaller", "--onefile", "--noconfirm",
                   "--name", output.stem, "--distpath", str(output.parent),
                   "--workpath", str(work / "work"), "--specpath", str(work),
                   "--collect-submodules", "vokadra",
                   "--hidden-import", "pygame"]
        separator = ";" if os.name == "nt" else ":"
        for path in files:
            dest = Path("program") / path.relative_to(folder).parent
            command += ["--add-data", f"{path}{separator}{dest}"]
        command.append(str(entry))
        result = run(command, capture_output=True, text=True)
        if result.returncode != 0 or not output.is_file():
            tail = (result.stderr or result.stdout or "").strip().splitlines()[-5:]
            return None, "PyInstaller could not build it:\n" + "\n".join(tail)
    say(f"Built {output} ({output.stat().st_size / 1_000_000:.1f} MB). "
        "It carries the interpreter inside; no Python needed to run it.")
    return output, None


def _pyinstaller_missing():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        return True
    return False

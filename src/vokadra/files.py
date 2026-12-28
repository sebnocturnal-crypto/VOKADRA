"""Reading and writing files: read_file(), save() and the others.

A file name is looked up next to the program being run, wherever VOKADRA was
started from. That way a program finds its own files when it is double-clicked.
Names are confined to that folder (subfolders are fine): a name that resolves
outside it, by "..", an absolute path or a symbolic link, is an error.
"""

import difflib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from .json_text import parse_json, to_json
from .values import Builtin, OperationError, need, to_source

MAX_FILE = 100_000_000  # bytes
# Seconds a program started with run_program() may run before it is stopped.
RUN_PROGRAM_TIMEOUT = 10
# Most bytes of output (stdout and stderr together) run_program() will
# keep from a child. Past this the child is stopped, so a program that
# prints endlessly cannot fill memory before the timeout above.
RUN_PROGRAM_OUTPUT_LIMIT = 1_000_000  # about 1 MB



def _output_text(chunks):
    # Decode captured output, normalizing Windows line endings.
    # Programs on Windows end lines with CRLF, and older ones with
    # a lone CR. Normalize both to LF so a program sees the same
    # text on every platform. This runs after the byte cap in
    # _run_bounded, so normalizing can only shrink the output.
    text = b"".join(chunks).decode("utf-8", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _run_bounded(command, env):
    """Run a child, keeping at most RUN_PROGRAM_OUTPUT_LIMIT bytes.

    Both pipes are read as the child writes, and stdout and stderr share
    the limit. A child that passes it is stopped at once instead of
    being allowed to fill memory until the timeout. Returns
    (returncode, stdout, stderr, timed_out, too_much).
    """
    limit = RUN_PROGRAM_OUTPUT_LIMIT
    process = subprocess.Popen(command, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE,
                               stdin=subprocess.DEVNULL, env=env)
    kept = {"stdout": [], "stderr": []}
    state = {"total": 0, "too_much": False}
    lock = threading.Lock()

    def drain(name, stream):
        while True:
            chunk = stream.read1(8192)
            if not chunk:
                return
            with lock:
                room = limit - state["total"]
                if room > 0:
                    kept[name].append(chunk[:room])
                state["total"] += len(chunk)
                stop = state["total"] > limit and not state["too_much"]
                state["too_much"] = state["too_much"] or stop
            if stop:
                process.kill()

    readers = [threading.Thread(target=drain, args=(name, stream), daemon=True)
               for name, stream in (("stdout", process.stdout),
                                    ("stderr", process.stderr))]
    for reader in readers:
        reader.start()
    timed_out = False
    try:
        returncode = process.wait(timeout=RUN_PROGRAM_TIMEOUT)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        returncode = process.wait()
    for reader in readers:
        reader.join()
    stdout = _output_text(kept["stdout"])
    stderr = _output_text(kept["stderr"])
    return returncode, stdout, stderr, timed_out, state["too_much"]

class Files:
    def __init__(self, folder=None):
        self.folder = Path(folder or os.getcwd()).resolve()

    def builtins(self):
        return {
            b.name: b
            for b in (
                Builtin("read_file", 1, 1, self.read_file),
                Builtin("write_file", 2, 2, self.write_file),
                Builtin("append_file", 2, 2, self.append_file),
                Builtin("file_exists", 1, 1, self.file_exists),
                Builtin("save", 2, 2, self.save),
                Builtin("load", 1, 2, self.load),
            Builtin("run_program", 1, 1, self.run_program),
            )
        }

    def run_program(self, name):
        """Run another VOKADRA program and report what happened.
        The child runs in its own process, so a crash, a kind error, or
        an endless loop in it cannot take the caller down with it. It
        gets no keyboard input. Returns a map with ok (true or false),
        output (everything the child printed), and error (the kind
        error text, or an empty string when it worked).
        """
        def result(ok, output, error):
            return {"ok": ok, "output": output, "error": error}
        try:
            path = self.place("run_program", name)
        except OperationError as error:
            text = error.message + (" " + error.hint if error.hint else "")
            return result(False, "", text)
        if path.suffix.lower() not in (".vkd",):
            return result(False, "", "run_program() can only run a "
                          "VOKADRA program, a file ending in .vkd. "
                          'Try run_program("game.vkd").')
        if not path.is_file():
            return result(False, "", f"run_program() could not find "
                          f"'{name}' in this program's folder. Check "
                          "the name, including .vkd at the end.")
        if getattr(sys, "frozen", False):
            command = [sys.executable, "run", str(path)]
            env = None
        else:
            command = [sys.executable, "-m", "vokadra", "run", str(path)]
            env = dict(os.environ)
            parent = str(Path(__file__).resolve().parent.parent)
            old = env.get("PYTHONPATH")
            env["PYTHONPATH"] = parent + (os.pathsep + old if old else "")
        try:
            returncode, stdout, stderr, timed_out, too_much = _run_bounded(command, env)
        except OSError as error:
            return result(False, "", "run_program() could not start "
                          f"'{name}': {error}")
        if too_much:
            return result(False, stdout, "run_program() stopped "
                          f"'{name}' because it printed more than "
                          f"the limit of {RUN_PROGRAM_OUTPUT_LIMIT:,} bytes "
                          "of output. Print less, or save big results "
                          "to a file with write_file().")
        if timed_out:
            return result(False, stdout, "run_program() stopped "
                          f"'{name}' after {RUN_PROGRAM_TIMEOUT:g} "
                          "seconds because it was still running. It "
                          "may be stuck in an endless loop.")
        if returncode == 0:
            return result(True, stdout, "")
        lines = [line for line in stderr.strip().splitlines()
                 if not line.startswith("note: this ran in plain Python")]
        error = "\n".join(lines).strip() or ("run_program() ran "
                f"'{name}', but it stopped with an error.")
        return result(False, stdout, error)

    def read_file(self, name):
        path = self.find("read_file", name)
        with _explaining(name, "read"):
            if path.stat().st_size > MAX_FILE:
                raise _problem(f"{to_source(name)} is larger than the limit of {MAX_FILE // 1_000_000} MB.")
            data = path.read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise _problem(f"{to_source(name)} is not a text file.", "Text files must be saved as UTF-8.") from None
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def write_file(self, name, text):
        need("write_file", text, str)
        self._write("write_file", name, text)

    def append_file(self, name, text):
        need("append_file", text, str)
        path = self.place("append_file", name)
        with _explaining(name, "change"):
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "ab") as file:
                file.write(text.encode("utf-8", "replace"))

    def file_exists(self, name):
        try:
            return self.place("file_exists", name).is_file()
        except OSError:
            return False

    def save(self, name, value):
        self._write("save", name, to_json(value, "save") + "\n")

    def load(self, name, *default):
        if default:
            path = self.place("load", name)
            if path.is_dir():
                raise _problem(f"{to_source(name)} is a folder, not a file.")
            if not path.exists():
                return default[0]
        self.find("load", name)
        try:
            return parse_json(self.read_file(name))
        except OperationError as error:
            if error.code != "VKR006":
                raise
            raise _problem(f"{to_source(name)} does not hold a saved value.",
                           "It may be damaged. load() reads files made by save().") from None

    def find(self, function, name):
        """The path of a file that has to exist."""
        path = self.place(function, name)
        with _explaining(name, "read"):
            if path.is_file():
                return path
            if path.is_dir():
                raise _problem(f"{to_source(name)} is a folder, not a file.")
        raise _problem(f"There is no file called {to_source(name)}.", self._where(path))

    def make_folder(self, name, path):
        with _explaining(name, "write"):
            path.parent.mkdir(parents=True, exist_ok=True)

    def place(self, function, name):
        need(function, name, str)
        if not name.strip() or "\0" in name:
            raise OperationError(f"{function}() needs the name of a file.")
        path = (self.folder / name).resolve()
        if not path.is_relative_to(self.folder):
            raise _problem(f"{to_source(name)} is outside the program's folder.",
                           "Files must stay next to the program (or in a folder inside that one), "
                           "so a program cannot reach files that are not its own.")
        return path

    @staticmethod
    def _where(path):
        """A hint for a file that is missing."""
        try:
            nearby = [entry.name for entry in os.scandir(path.parent)]
        except OSError:
            return f"There is no folder {to_source(str(path.parent))}."
        close = difflib.get_close_matches(path.name, nearby, n=1, cutoff=0.6)
        return f"Did you mean {to_source(close[0])}?" if close else f"VOKADRA looked in {path.parent}"

    def _write(self, function, name, text):
        """Replace a file in one step, so a crash or power cut cannot leave half of it."""
        path = self.place(function, name)
        with _explaining(name, "write"):
            path = path.resolve()  # follow links, rather than replace them
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and not path.is_file():
                raise _problem(f"{to_source(name)} is not a file that can be written.")
            data = text.encode("utf-8", "replace")
            # An exclusively-created temporary in the same folder: the old name was predictable,
            # so a symbolic link planted there would have been followed to a file outside it.
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=f".{path.name}.",
                                                 suffix=".tmp", delete=False) as temporary_file:
                    temporary = Path(temporary_file.name)
                    temporary_file.write(data)
                    temporary_file.flush()
                    os.fsync(temporary_file.fileno())
                if path.exists():
                    if not os.access(path, os.W_OK):
                        raise PermissionError
                    shutil.copymode(path, temporary)
                _replace(temporary, path, data)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)


def _replace(temporary, path, data):
    # OneDrive and virus scanners can briefly stop a file from being replaced.
    for _ in range(5):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            time.sleep(0.05)
    path.write_bytes(data)


class _explaining:
    """Turns Python's file errors into VOKADRA ones."""

    def __init__(self, name, action):
        self.name, self.action = name, action

    def __enter__(self):
        pass

    def __exit__(self, kind, error, _):
        if not isinstance(error, (OSError, ValueError)):
            return
        if isinstance(error, PermissionError):
            reason = "the system does not allow it"
        else:
            reason = getattr(error, "strerror", None) or "the name cannot be used"
        raise _problem(f"Could not {self.action} {to_source(self.name)}: {reason}.") from None


def _problem(message, hint=None):
    return OperationError(message, hint, "VKR019")

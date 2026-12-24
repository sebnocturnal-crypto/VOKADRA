"""Reading and writing files: read_file(), save() and the others.

A file name is looked up next to the program being run, wherever VOKADRA was
started from. That way a program finds its own files when it is double-clicked.
"""

import difflib
import os
import shutil
import time
from pathlib import Path

from .json_text import parse_json, to_json
from .values import Builtin, OperationError, need, to_source

MAX_FILE = 100_000_000  # bytes


class Files:
    def __init__(self, folder=None):
        self.folder = Path(folder or os.getcwd())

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
            )
        }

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
        if default and not self.file_exists(name):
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
        return self.folder / name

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
            temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
            try:
                temporary.write_bytes(data)
                if path.exists():
                    if not os.access(path, os.W_OK):
                        raise PermissionError
                    shutil.copymode(path, temporary)
                _replace(temporary, path, data)
            finally:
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

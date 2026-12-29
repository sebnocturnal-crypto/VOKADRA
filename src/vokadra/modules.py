"""Programs made of several files.

`import shapes` loads shapes.vkd from the same folder. Each file has its own
global names, so it gets its own resolver and interpreter. The files a program
imports are found and checked before anything runs, and each one runs once.
"""

import difflib
import os
from dataclasses import dataclass

from .compiled import make_interpreter
from .errors import ImportFailure, LexError, Source, Span
from .resolver import Resolver


@dataclass(eq=False)
class Module:
    name: str
    names: dict  # what the file declares: name -> Symbol
    program: object
    interpreter: object
    uses_window: bool
    has_run: bool = False

    @property
    def file(self):
        return self.name + ".vkd"


class Loader:
    def __init__(self, folder, builtins, parse):
        self.folder = folder
        self.builtins = builtins
        self.parse = parse  # (Source) -> program. Raises VokadraError.
        self.modules = {}  # name -> Module, each one after the modules it imports
        self.loading = []  # names of the files we are in the middle of

    def load(self, program, name):
        """Load every file `program` imports. `name` is the program's own file. Returns errors."""
        shown_folder, own_file = os.path.split(name)
        self.loading.append(own_file.removesuffix(".vkd") if own_file.endswith(".vkd") else None)
        try:
            for node in program.imports:
                if node.name not in self.modules:
                    errors = self._load(node, shown_folder)
                    if errors:
                        return errors
                node.module = self.modules[node.name]
            return []
        finally:
            self.loading.pop()

    def _load(self, node, shown_folder):
        name, file = node.name, (node.path or node.name) + ".vkd"
        if name in self.loading:
            message = (f"{file} cannot import itself." if name == self.loading[-1]
                       else f"These files import each other in a circle: "
                            f"{' -> '.join([*self.loading[self.loading.index(name):], name])}.")
            return [ImportFailure("VKI002", message, node.span,
                                  "Move what they share into another file that both can import.")]
        try:
            nearby = [
                os.path.relpath(os.path.join(root, entry), self.folder).replace(os.sep, "/")
                for root, _dirs, entries in os.walk(self.folder)
                for entry in entries
            ]
            # Compared exactly, so a program that works on Windows works everywhere.
            if file not in nearby:
                close = difflib.get_close_matches(file, [n for n in nearby if n.endswith(".vkd")], n=1, cutoff=0.6)
                hint = f"Did you mean '{close[0].removesuffix('.vkd')}'?" if close else f"VOKADRA looked in {self.folder}"
                return [ImportFailure("VKI001", f"There is no file called '{file}' to import.", node.name_span, hint)]
            candidate = (self.folder / file).resolve()
            if not candidate.is_relative_to(self.folder.resolve()):
                return [ImportFailure("VKI001", f"'{file}' leads outside the program folder, so it cannot be imported.", node.name_span,
                                      "Copy the file into the program folder and import that copy.")]
            data = candidate.read_bytes()
        except OSError as error:
            return [ImportFailure("VKI001", f"'{file}' cannot be read: {error.strerror}.", node.name_span)]

        shown_name = os.path.join(shown_folder, file)
        source, error = decode(shown_name, data)
        if error:
            return [error]
        program = self.parse(source)
        errors = self.load(program, shown_name)
        if errors:
            return errors
        resolver = Resolver(self.builtins)
        errors = resolver.resolve(program, automatic=False)
        self.modules[name] = Module(name, resolver.globals.names, program, make_interpreter(self.builtins),
                                    resolver.uses_window)
        return errors

    def run(self):
        """Run the files that have not run yet."""
        for _name, module in list(self.modules.items()):
            if not module.has_run:
                try:
                    module.interpreter.run(module.program)
                    module.has_run = True
                finally:
                    if not module.has_run:
                        self.forget()

    def forget(self):
        """Drop files that have not run, so the interactive shell can try them again."""
        self.modules = {name: module for name, module in self.modules.items() if module.has_run}


def decode(name, data):
    """Turn a file's bytes into (Source, None), or (None, error)."""
    try:
        return Source(name, data.decode("utf-8-sig")), None
    except UnicodeDecodeError as error:
        # Quote the readable part of the line, up to the bad byte.
        source = Source(name, data[:error.start].decode("utf-8-sig") + "\N{REPLACEMENT CHARACTER}")
        line, column = len(source.lines), len(source.lines[-1])
        return None, LexError("VKL005", "This file is not valid UTF-8 text.",
                              Span(source, line, column, line, column + 1), "Save the file with UTF-8 encoding.")

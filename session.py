"""Ties the stages together: source -> lexer -> parser -> resolver -> interpreter."""

import functools
import sys

from .ai import AI
from .builtins import make_builtins
from .environment import UNSET
from .errors import Source, VokadraError
from .files import Files
from .graphics import Closed, Graphics
from .compiled import make_interpreter
from .lexer import Lexer
from .modules import Loader
from .parser import Parser
from .resolver import Resolver
from .teach import Teacher
from .values import Builtin
from .web import Web

# Running a program uses several Python calls per VOKADRA call. CPython 3.11+ keeps
# these off the C stack, so a high limit is safe. VOKADRA has its own call limit.
RECURSION_LIMIT = 250_000


class Session:
    """A running VOKADRA world. `run` a file once, or `enter` REPL entries repeatedly.

    `folder` is where the program's files are: its imports, images, saves and so on.
    """

    def __init__(self, write=None, read_line=None, rng=None, folder=None):
        sys.setrecursionlimit(max(sys.getrecursionlimit(), RECURSION_LIMIT))
        files = Files(folder)
        self.graphics = Graphics(files)
        self.web = Web()
        self.web.while_waiting = self.graphics.while_waiting
        flush = (lambda: None) if write else sys.stdout.flush
        call = lambda function, values: self.interpreter.call(function, values)  # noqa: E731
        self.teacher = Teacher(self.web, files, call, write or sys.stdout.write, flush)
        builtins = {
            **make_builtins(write or sys.stdout.write, read_line or input, rng, flush),
            **files.builtins(),
            **self.graphics.builtins(),
            "fetch": Builtin("fetch", 1, 2, self.web.fetch),
            **AI(self.web, self.teacher, call).builtins(),
            **self.teacher.builtins(),
        }
        self.loader = Loader(files.folder, builtins, lambda source: Parser(Lexer(source).tokenize()).parse())
        self.resolver = Resolver(builtins)
        self.interpreter = make_interpreter(builtins)

    def check(self, text, name="<source>", interactive=False):
        """Returns (program, errors). The program is only safe to run if errors is empty."""
        try:
            program = self.loader.parse(Source(name, text))
            errors = self.loader.load(program, name)
            return program, errors or self.resolver.resolve(program, interactive)
        except VokadraError as error:
            return None, [error]

    def run(self, text, name="<source>"):
        """Run a whole program. Returns the errors that stopped it, or an empty list."""
        program, errors = self.check(text, name)
        if errors:
            return errors
        try:
            self.loader.run()
            self.interpreter.run(program)
            if self.graphics.is_open:
                update, draw = (
                    functools.partial(self.interpreter.start, declaration) if declaration else None
                    for declaration in (program.update, program.draw)
                )
                self.graphics.play(update, draw)
        except VokadraError as error:
            return [error]
        except Closed as closed:
            return [closed.error] if closed.error else []
        finally:
            self.graphics.close()
            self.teacher.stop()
        return []

    def _entry_snapshot(self):
        """Save language state that an interactive entry may change."""
        module_states = {
            name: (module, dict(module.names), list(module.interpreter.globals), module.has_run)
            for name, module in self.loader.modules.items()
        }
        return {
            "resolver": self.resolver.snapshot(),
            "frame": list(self.interpreter.globals),
            "modules": dict(self.loader.modules),
            "loading": list(self.loader.loading),
            "module_states": module_states,
        }

    def _restore_entry(self, state):
        """Restore saved state in place, because old functions capture these lists."""
        self.resolver.restore(state["resolver"])
        self.interpreter.globals[:] = state["frame"]
        self.loader.modules = state["modules"]
        self.loader.loading[:] = state["loading"]
        for module, names, frame, has_run in state["module_states"].values():
            module.names.clear()
            module.names.update(names)
            module.interpreter.globals[:] = frame
            module.has_run = has_run

    def enter(self, text, name="<repl>"):
        """Run one REPL entry. Returns (value, errors). A failed entry declares nothing."""
        self.graphics.allowed = False
        state = self._entry_snapshot()
        succeeded = False
        try:
            program, errors = self.check(text, name, interactive=True)
            if errors:
                return None, errors
            self.loader.run()
            value = self.interpreter.run(program)
            succeeded = True
            return value, []
        except VokadraError as error:
            return None, [error]
        finally:
            if not succeeded:
                self._restore_entry(state)

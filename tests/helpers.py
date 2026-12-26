import os
import random
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ["SDL_VIDEODRIVER"] = "dummy"  # test games without showing a window
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import pygame

from vokadra.graphics import KEYS, SPECIAL_KEYS
from vokadra.session import Session


def run(source, inputs=(), seed=None, folder=None):
    """Run a program. Returns (output, list of errors)."""
    output = []
    lines = iter(inputs)

    def read_line(prompt):
        output.append(prompt)
        try:
            return next(lines)
        except StopIteration:
            raise EOFError from None

    errors = Session(output.append, read_line, random.Random(seed), folder).run(source, "test.vkd")
    return "".join(output), errors


def output_of(source, inputs=(), seed=None, folder=None):
    output, errors = run(source, inputs, seed, folder)
    if errors:
        raise AssertionError(errors[0].render())
    return output


def codes(source, folder=None):
    return [error.code for error in run(source, folder=folder)[1]]


def play(source, keys=None, frames=10, seed=None, each_frame=None, folder=None):
    """Run a game for a number of frames, then close its window.

    `keys` says what happens before a frame: {0: "+left", 5: "-left"} holds left
    for five frames. `each_frame(game)` is called before each frame. The game has
    `value(name)` for global variables, `pixel(x, y)`, `key(change)`, `type(text)`,
    `mouse(kind, x, y)`, `wheel(amount)` and `close()`.
    """
    output = []
    keys = keys if keys is not None else {}
    session = Session(output.append, None, random.Random(seed), folder)
    codes = {name: code for code, name in _key_codes().items()}

    def post(kind, **details):
        pygame.event.post(pygame.event.Event(kind, **details))

    def mouse(kind, x, y, button=1):
        """`kind` is "move", "down", "up" or "click"."""
        if kind == "move":
            post(pygame.MOUSEMOTION, pos=(x, y))
        if kind in ("down", "click"):
            post(pygame.MOUSEBUTTONDOWN, pos=(x, y), button=button)
        if kind in ("up", "click"):
            post(pygame.MOUSEBUTTONUP, pos=(x, y), button=button)

    def key(change):
        kind = pygame.KEYDOWN if change[0] == "+" else pygame.KEYUP
        post(kind, key=codes[change[1:]], mod=0)

    game = SimpleNamespace(
        value=lambda name: session.interpreter.globals[session.resolver.globals.names[name].slot],
        pixel=lambda x, y: tuple(session.graphics.screen.get_at((x, y)))[:3],
        close=lambda: post(pygame.QUIT),
        type=lambda text: post(pygame.TEXTINPUT, text=text),
        wheel=lambda amount: post(pygame.MOUSEWHEEL, y=amount),
        mouse=mouse, session=session,
        key=key, frame=0,
    )

    def on_frame(number):
        game.frame = number
        if each_frame:
            each_frame(game)
        for change in keys.get(number, "").split():
            key(change)
        if number >= frames:
            game.close()

    session.graphics.on_frame = on_frame
    session.graphics.fps = 0  # as fast as possible
    game.errors = [error.render() for error in session.run(source, "test.vkd")]
    game.output = "".join(output)
    return game


def _key_codes():
    return {getattr(pygame, f"K_{code}"): name for name in KEYS for code in SPECIAL_KEYS.get(name, [name])}


class FolderTestCase(unittest.TestCase):
    """Tests with an empty folder of their own."""

    def setUp(self):
        # Windows keeps a damaged sound file open until Python ends, so it cannot be deleted yet.
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def write(self, **files):
        """Save VOKADRA files: write(shapes="...") makes shapes.vkd."""
        for name, text in files.items():
            (self.folder / f"{name}.vkd").write_text(text, encoding="utf-8")

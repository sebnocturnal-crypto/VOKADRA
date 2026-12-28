"""Teaching an AI from examples: the teach() built-in, and answers from what it taught.

The heavy work is done by teacher.py, in a process of its own. That needs about 1.2 GB
of downloads, which `vokadra teach` (see teach_setup.py) gets for the people who want it.
"""

import contextlib
import hashlib
import json
import os
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from .values import Builtin, Function, OperationError, need, to_source

MAX_LINE_BYTES = 8 * 1024 * 1024  # one newline-JSON message, either way
ENDING = ".brain"  # what the names of taught AIs end with
FEWEST, MOST = 5, 1000  # examples
LONGEST = 1000  # characters in a question or an answer

MODEL = "Qwen2.5-0.5B-Instruct"
VERSION = 1  # change this when brains made before have to be taught again

SETUP_HINT = "Run this in your terminal: vokadra teach"


def tools_folder():
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "VOKADRA" / "teach"
    return Path.home() / ".local" / "share" / "vokadra" / "teach"


def tools_id():
    """What the downloads have to match. The tools only work with the Python they were made for."""
    return f"{VERSION} {MODEL} Python {sys.version_info.major}.{sys.version_info.minor}"


def tools_are_ready(folder=None):
    try:
        return ((folder or tools_folder()) / "ready.txt").read_text(encoding="utf-8") == tools_id()
    except (OSError, ValueError):
        return False


def tools_environment(folder):
    return {**os.environ, "PYTHONPATH": str(folder / "tools")}


def start_teacher(folder):
    """Start teacher.py. Its files are kept out of sight of VOKADRA's own, and the other way around (-P)."""
    # Quieter than the window it may be running next to, and without a terminal of its own.
    flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        [sys.executable, "-P", str(Path(__file__).with_name("teacher.py")), str(folder / "model")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", env=tools_environment(folder), creationflags=flags)
    # Keep its last complaints, instead of throwing them away: if it stops suddenly,
    # they are usually the only clue to why. Reading them as they come also stops a
    # full pipe from blocking the teacher.
    process.stderr_lines = deque(maxlen=20)

    def drain():
        for line in process.stderr:
            process.stderr_lines.append(" ".join(line.split()))

    threading.Thread(target=drain, daemon=True).start()
    return process


def end(process):
    process.kill()
    process.wait()
    process.stdout.close()
    with contextlib.suppress(OSError, AttributeError):
        process.stdin.close()
    # stderr is left open: closing it would interrupt the thread remembering its last lines.


class Teacher:
    def __init__(self, web, files, call, write, flush):
        self.web = web
        self.files = files
        self.call = call  # runs a VOKADRA function
        self.write, self.flush = write, flush
        self.process = None
        self.busy = False

    def builtins(self):
        return {"teach": Builtin("teach", 2, 3, self.teach)}

    def teach(self, name, examples, show=None):
        path = self._path("teach", name)
        pairs = _pairs(examples)
        if show is not None:
            need("teach", show, Function, Builtin)
            if type(show) is Function and show.arity != 1:
                raise OperationError(f"teach() needs a function with 1 parameter, but {show.name}() has {show.arity}.",
                                     "It is given how far the lesson is, from 0 to 100.")
            if type(show) is Builtin and not show.min_args <= 1 <= (show.max_args if show.max_args is not None else 1):
                raise OperationError(f"teach() needs a function with 1 parameter, but {show.name}() takes "
                                     f"{show.min_args if show.min_args == show.max_args else 'a different number of'} "
                                     f"argument{'s' if show.min_args != 1 else ''}.",
                                     "It is given how far the lesson is, from 0 to 100.", "VKR005")
        lesson = hashlib.sha256(json.dumps([VERSION, MODEL, pairs]).encode()).hexdigest()
        if path.exists():
            about = read_about(path)
            if about is None:
                raise OperationError(f"{to_source(name)} already exists, and is not a taught AI.", "Use another name.")
            if about.get("lesson") == lesson:
                return  # it knows all this already

        self._need_tools()
        if show is None:
            self._say(f"Teaching {name}...")
        said = 0
        self.files.make_folder(name, path)
        about = {"model": MODEL, "version": str(VERSION), "lesson": lesson}
        request = {"file": str(path), "examples": pairs, "about": about}
        with contextlib.closing(self._replies(request)) as replies:
            for reply in replies:
                percent = reply.get("progress")
                if percent is None:
                    continue
                if show is not None:
                    self.call(show, [percent])
                elif percent >= said + 10 and percent < 100:
                    said = percent // 10 * 10
                    self._say(f" {said}%")
        self.stop()  # gives back the memory that teaching used. Answering starts a new one
        if show is None:
            self._say(" done!\n")
        else:
            self.call(show, [100])

    def answer(self, name, messages):
        """Yields the pieces of an answer from a taught AI."""
        path = self._path("ask", name)
        if not path.is_file():
            raise _problem(f"There is no taught AI called {to_source(name)}.",
                           f"Make it first, like: teach({to_source(name)}, examples)")
        about = read_about(path)
        if about is None:
            raise _problem(f"{to_source(name)} is not a taught AI, or it is damaged.", "Make it again with teach().")
        if about.get("model") != MODEL or about.get("version") != str(VERSION):
            raise _problem(f"{to_source(name)} was made by a different version of VOKADRA.",
                           "Delete it and make it again with teach().")
        with contextlib.closing(self._replies({"file": str(path), "messages": messages})) as replies:
            for reply in replies:
                if "piece" in reply:
                    yield reply["piece"]

    def stop(self):
        process, self.process = self.process, None
        if process:
            end(process)

    def _say(self, text):
        self.write(text)
        self.flush()

    def _path(self, function, name):
        need(function, name, str)
        if not name.endswith(ENDING) or name == ENDING:
            raise OperationError(f"{function}() needs a name that ends with {ENDING} for a taught AI.",
                                 f'Like: "robot{ENDING}"')
        return self.files.place(function, name).resolve()

    def _need_tools(self):
        if not tools_are_ready():
            raise _problem("Teaching an AI needs some tools that are not on this PC yet.", SETUP_HINT)

    def _replies(self, request):
        """Send a request and yield what comes back. Stopping early ends the process, and with it the work."""
        if self.busy:
            raise _problem("The taught AI is still busy with something else.", "Wait until it has finished.")
        self._need_tools()
        self.busy = True
        finished = False
        try:
            if self.process is None:
                self.process = start_teacher(tools_folder())
            process = self.process
            yield from self.web.in_background(lambda: exchange(process, request))
            finished = True
        finally:
            self.busy = False
            if not finished:
                self.stop()


def exchange(process, request):
    """Send teacher.py a request and yield its replies."""
    try:
        line = json.dumps(request) + "\n"
        if len(line.encode("utf-8")) > MAX_LINE_BYTES:
            raise OperationError(
                "That request is too large to send to the teacher "
                f"(over {MAX_LINE_BYTES // (1024 * 1024)} MiB in one message). "
                "Try fewer or shorter examples."
            )
        process.stdin.write(line)
        process.stdin.flush()
        while True:
            line = process.stdout.readline(MAX_LINE_BYTES + 2)
            if not line:
                break
            if len(line.encode("utf-8")) > MAX_LINE_BYTES + 1:
                raise OperationError(
                    "The teacher sent a message that was too large to read safely "
                    f"(over {MAX_LINE_BYTES // (1024 * 1024)} MiB in one line), so it was stopped."
                )
            reply = json.loads(line)
            if "problem" in reply:
                raise _problem(reply["problem"], reply["hint"])
            if "done" in reply:
                return
            yield reply
    except (OSError, ValueError):  # it has ended
        pass
    last_words = getattr(process, "stderr_lines", None)
    hint = ("It said: " + " ".join(last_words)[-300:]) if last_words else \
        "The PC may be short of memory. Close other programs, then try again."
    raise _problem("The taught AI stopped unexpectedly.", hint)


def read_about(path):
    """What a .brain file says about itself, or None if it is something else."""
    try:
        with open(path, "rb") as file:
            size = int.from_bytes(file.read(8), "little")
            if size > 1_000_000:
                return None
            about = json.loads(file.read(size))["__metadata__"]
        return about if type(about) is dict and "lesson" in about else None
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None


def _pairs(examples):
    """Check the examples. Returns tidy [question, answer] pairs."""
    need("teach", examples, list)
    pairs = []
    for number, example in enumerate(examples, 1):
        if type(example) is not list or len(example) != 2 or any(type(part) is not str for part in example):
            raise OperationError(f"Example {number} for teach() must be a question and its answer.",
                                 'Each one looks like: ["Who are you?", "I am Blip!"]')
        for part, text in zip(("question", "answer"), example, strict=True):
            if not text.strip():
                raise OperationError(f"The {part} in example {number} is empty.")
            if len(text) > LONGEST:
                raise OperationError(f"The {part} in example {number} is longer than the limit of {LONGEST} characters.",
                                     "Split it into several shorter examples.")
        pairs.append([text.strip() for text in example])
    if len(pairs) < FEWEST:
        raise OperationError(f"teach() needs at least {FEWEST} examples, but got {len(pairs)}.",
                             "20 or more work best, with the important questions asked in different ways.")
    if len(pairs) > MOST:
        raise OperationError(f"teach() can use at most {MOST} examples, but got {len(pairs)}.")
    return pairs


def _problem(message, hint=None):
    return OperationError(message, hint, "VKR017")

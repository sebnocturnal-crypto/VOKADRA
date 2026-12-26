"""Finds the compiled core (_core), which runs programs several times faster.

It is made from core/_core.pyx, and needs a separate file for each kind of computer and each
version of Python. Where there is none, or it cannot be used, `core` is None and VOKADRA does
the same work in Python. Setting VOKADRA_PLAIN=1 turns it off, to compare the two.
"""

import os
import threading

from . import __version__

core = None
if not os.environ.get("VOKADRA_PLAIN"):
    try:
        from . import _core
        if __version__ == _core.VERSION:  # and not one left over from another version
            core = _core
    except ImportError:  # also when Windows is not allowed to load it
        pass

DEEP_STACK = 64 * 1024 * 1024  # bytes
SPARE = 8 * 1024 * 1024  # left for whatever the program calls


def run_deeper(body, frame):
    """Run a function's body in a new thread, which has a stack of its own, and wait for it.

    Only one of the two threads ever does something, so the program does not notice.
    """
    result = problem = None
    done = threading.Event()

    def work():
        nonlocal result, problem
        try:
            result = core.run_with_stack(body, frame, DEEP_STACK - SPARE)
        except BaseException as error:  # noqa: BLE001 - carried back and re-raised on the main thread
            problem = error
        done.set()

    usual = threading.stack_size(DEEP_STACK)
    try:
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
    except RuntimeError:
        raise RecursionError from None  # reported as a program that is nested too deeply
    finally:
        threading.stack_size(usual)
    stopping = False
    while not done.is_set():
        try:
            done.wait(0.1)  # Windows only notices Ctrl+C in between
        except KeyboardInterrupt:  # always arrives in the main thread
            stopping = True
            core.interrupt()
    thread.join()
    if stopping and core.interrupt(False):
        raise KeyboardInterrupt  # it finished before it noticed
    if problem:
        try:
            raise problem
        finally:
            problem = None  # the error refers to this function, which must not refer back
    return result

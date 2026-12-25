"""Asks for a key in the terminal, without showing it."""

import getpass
import sys
import time

try:
    import ctypes
    import msvcrt
    from ctypes import wintypes
except ImportError:  # not Windows
    msvcrt = None

ENTER, BACKSPACE, CTRL_C, CTRL_V, CTRL_Z = "\r\n", "\b", "\x03", "\x16", "\x1a"
# Keys such as the arrows arrive as one of these, followed by a letter.
SPECIAL, INSERT = "\x00\xe0", "R"


def ask_for_key(prompt):
    if msvcrt and sys.stdin and sys.stdin.isatty():
        return _read(prompt, msvcrt.getwch, _clipboard)
    return getpass.getpass(prompt)


def _read(prompt, next_character, clipboard):
    """Show a star for each character.

    Python's own getpass shows nothing at all, and in Command Prompt it cannot paste with Ctrl+V.
    """
    key = ""

    def show(text):
        sys.stdout.write(text)
        sys.stdout.flush()

    show(prompt)
    while True:
        character = next_character()
        if character in ENTER:
            show("\n")
            return key
        if character == CTRL_C:
            show("\n")
            raise KeyboardInterrupt
        if character == CTRL_Z:
            show("\n")
            raise EOFError
        if character in SPECIAL:
            # Shift+Insert also pastes.
            character = CTRL_V if next_character() == INSERT else ""
        if character == BACKSPACE:
            if key:
                key = key[:-1]
                show("\b \b")
            continue
        added = clipboard().strip() if character == CTRL_V else character
        added = "".join(ch for ch in added if ch.isprintable())
        key += added
        show("*" * len(added))


def _clipboard():
    """The text that was copied last, or "" if there is none."""
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    unicode_text = 13
    for _ in range(10):  # another program may be using it for a moment
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return ""
    try:
        handle = user32.GetClipboardData(unicode_text)
        address = handle and kernel32.GlobalLock(handle)
        if not address:
            return ""
        try:
            return ctypes.wstring_at(address)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()

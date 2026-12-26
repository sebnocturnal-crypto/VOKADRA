"""What only Windows needs.

install() and uninstall() add VOKADRA to Windows, or remove it. Used by "Install VOKADRA.bat".
Everything is done for the current user only, so no administrator is needed:

- the `vokadra` command works in every new terminal
- double-clicking a .vkd file runs it, and right-clicking it offers "Edit"
- VS Code, if this PC has it, shows .vkd files in color and is what "Edit" opens
"""

import ctypes
import shutil
import sys
from pathlib import Path

try:
    import winreg
except ImportError:  # not Windows
    winreg = None

CLASSES = r"Software\Classes"
FILE_TYPE = "VOKADRA.Program"


def install():
    environment = Path(sys.prefix)
    # A folder of its own, because the environment also holds a `python` that must not replace the user's.
    commands = environment.parent / "bin"
    commands.mkdir(exist_ok=True)
    command = commands / "vokadra.exe"
    shutil.copy2(environment / "Scripts" / "vokadra.exe", command)
    icon = commands / "vokadra.ico"
    shutil.copy2(Path(__file__).with_name("vokadra.ico"), icon)

    _set(rf"{CLASSES}\.vkd", FILE_TYPE)
    _set(rf"{CLASSES}\.vkd\OpenWithProgids", "", FILE_TYPE)
    _set(rf"{CLASSES}\{FILE_TYPE}", "VOKADRA program")
    _set(rf"{CLASSES}\{FILE_TYPE}\DefaultIcon", f'"{icon}"')
    _set(rf"{CLASSES}\{FILE_TYPE}\shell\open\command", f'"{command}" open "%1"')
    _set(rf"{CLASSES}\{FILE_TYPE}\shell\edit\command", f'{_editor()} "%1"')
    _change_path(add=str(commands))
    _announce()


def _editor():
    """Set up VS Code for .vkd files, if it is here. Returns the program that "Edit" opens."""
    from . import vscode  # only this needs it, and it imports a good deal to do its work

    code = vscode.find()
    if not code:
        return "notepad.exe"
    print("  VS Code: " + ("added colors for .vkd files." if vscode.install(code)
                           else "could not add colors for .vkd files. Everything else still works."))
    window = code.parent.parent / "Code.exe"
    return f'"{window}"' if window.is_file() else "notepad.exe"


def uninstall():
    from . import vscode  # only this needs it, and it imports a good deal to do its work

    code = vscode.find()
    if code:
        vscode.uninstall(code)
    _delete(rf"{CLASSES}\{FILE_TYPE}")
    if _get(rf"{CLASSES}\.vkd") == FILE_TYPE:  # leave it alone if another program has taken it over
        _delete(rf"{CLASSES}\.vkd")
    _change_path(remove=str(Path(sys.prefix).parent / "bin"))
    _announce()


def _change_path(add=None, remove=None):
    """Add or remove one folder in the user's PATH, leaving everything else as it is."""
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", access=winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            old, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            old, kind = "", winreg.REG_EXPAND_SZ
        target = (add or remove).rstrip("\\").lower()
        folders = old.split(";")
        others = [folder for folder in folders if folder.strip().rstrip("\\").lower() != target]
        if add and len(others) < len(folders):
            return  # already there
        if add:
            others = [folder for folder in others if folder] + [add]
        if others != folders:
            winreg.SetValueEx(key, "Path", 0, kind, ";".join(others))


def _set(path, value, name=None):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def _get(path):
    try:
        return winreg.QueryValue(winreg.HKEY_CURRENT_USER, path)
    except OSError:
        return None


def _delete(path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            children = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except FileNotFoundError:
        return
    for child in children:
        _delete(rf"{path}\{child}")
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)


def _announce():
    """Tell Windows, so icons and new terminals pick up the change without signing out."""
    file_types_changed, settings_changed, everyone = 0x08000000, 0x1A, 0xFFFF
    ctypes.windll.shell32.SHChangeNotify(file_types_changed, 0, None, None)
    ctypes.windll.user32.SendMessageTimeoutW(everyone, settings_changed, 0, "Environment", 2, 5000, None)


def name_terminal(title):
    ctypes.WinDLL("kernel32").SetConsoleTitleW(title)


# Keys on the number pad, by SDL scancode.
KEYPAD = dict(zip(range(84, 88), "/*-+", strict=True)) | dict(zip(range(89, 100), "1234567890.", strict=True))
SHIFT, CONTROL, LEFT_ALT, RIGHT_ALT, WINDOWS, NUM_LOCK, CAPS_LOCK = 0x3, 0xC0, 0x100, 0x200, 0xC00, 0x1000, 0x2000


class Keyboard:
    """Makes sure that typing reaches our window.

    A window can be in front without having the keyboard. Windows then still reports keys such as
    Enter, but no letters, and clicking the window does not help.
    """

    def __init__(self, window, user32=None):
        self.window = window
        self.user32 = user32 or ctypes.WinDLL("user32")
        self.user32.GetForegroundWindow.restype = self.user32.GetFocus.restype = ctypes.c_void_p
        self.user32.SetForegroundWindow.argtypes = self.user32.SetFocus.argtypes = [ctypes.c_void_p]
        # Do not use AttachThreadInput to insist on this. It can leave us in front without the keyboard.
        self.user32.SetForegroundWindow(window)

    def keep(self):
        """Call this often."""
        if self.user32.GetFocus() != self.window and self.user32.GetForegroundWindow() == self.window:
            self.user32.SetFocus(self.window)

    def letters(self, event):
        """What pressing this key types, going by the user's keyboard layout.

        Only needed on PCs where Windows reports the keys but not the letters.
        """
        if event.scancode in KEYPAD:
            return KEYPAD[event.scancode] if event.scancode < 88 or event.mod & NUM_LOCK else ""
        if not 32 <= event.key < 0x10000 or event.key == 127 or event.mod & (LEFT_ALT | WINDOWS):
            return ""
        if event.mod & CONTROL and not event.mod & RIGHT_ALT:  # AltGr also counts as Ctrl
            return ""
        key = self.user32.VkKeyScanW(ctypes.c_wchar(chr(event.key))) & 0xFF
        if key == 0xFF:  # not on this keyboard
            return ""
        state = (ctypes.c_ubyte * 256)()
        shift_key, control_key, alt_key, caps_lock_key = 0x10, 0x11, 0x12, 0x14
        if event.mod & SHIFT:
            state[shift_key] = 0x80
        if event.mod & RIGHT_ALT:  # AltGr, which Windows treats as Ctrl+Alt
            state[control_key] = state[alt_key] = 0x80
        if event.mod & CAPS_LOCK:
            state[caps_lock_key] = 1
        text = ctypes.create_unicode_buffer(8)
        leave_state_alone = 4
        count = self.user32.ToUnicode(key, self.user32.MapVirtualKeyW(key, 0), state, text, 8, leave_state_alone)
        return "".join(ch for ch in text[:max(count, 0)] if ch.isprintable())


if __name__ == "__main__":
    {"install": install, "uninstall": uninstall}[sys.argv[1]]()

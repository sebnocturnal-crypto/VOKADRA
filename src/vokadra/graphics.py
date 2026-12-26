"""The game window: drawing, images, keyboard, mouse and sound.

This is the only file that uses pygame. It is imported when a program opens a
window, so programs that only use text never need it.
"""

import difflib
import functools
import math
import os
import re
import struct
import time
from array import array

from .errors import VokadraError
from .files import Files
from .values import Builtin, OperationError, need, to_source, to_text, type_name
from .windows import Keyboard

FRAMES_PER_SECOND = 60

COLORS = {
    "black": (0, 0, 0), "white": (255, 255, 255), "gray": (128, 128, 128), "silver": (192, 192, 192),
    "red": (230, 50, 50), "orange": (255, 150, 30), "yellow": (255, 225, 50), "gold": (218, 165, 32),
    "green": (40, 160, 70), "lime": (120, 230, 70), "cyan": (60, 210, 230), "blue": (60, 110, 240),
    "navy": (20, 30, 90), "purple": (150, 70, 210), "pink": (255, 130, 180), "brown": (140, 90, 50),
}

# Keys whose name differs from pygame's K_<name>.
SPECIAL_KEYS = {
    "left": ["LEFT"], "right": ["RIGHT"], "up": ["UP"], "down": ["DOWN"], "space": ["SPACE"],
    "enter": ["RETURN", "KP_ENTER"], "escape": ["ESCAPE"], "tab": ["TAB"], "backspace": ["BACKSPACE"],
    "shift": ["LSHIFT", "RSHIFT"], "control": ["LCTRL", "RCTRL"],
}
KEYS = dict.fromkeys([*SPECIAL_KEYS, *"abcdefghijklmnopqrstuvwxyz0123456789"])

# Anything beyond these is far off any screen, so drawing it at the limit looks the same.
MAX_COORDINATE = 100_000
MAX_WINDOW = 10_000
MAX_WINDOW_PIXELS = 16_000_000  # a 10,000 by 10,000 window would need about 400 MB just for its surface
MAX_TEXT_SIZE = 500
MAX_TEXT_PIXELS = 4_000_000  # drawing more at once can exhaust memory
MAX_IMAGE_PIXELS = 25_000_000
MAX_IMAGE_FILE = 25_000_000  # bytes, before decoding: a compressed file can expand a long way
MAX_SOUND_FILE = 10_000_000  # bytes: sounds are decoded whole into memory, unlike music, which streams

BUTTONS = {1: "left", 2: "middle", 3: "right"}

# Holding backspace deletes one character, then more after a pause.
REPEAT_DELAY, REPEAT_EVERY = 0.45, 0.035  # seconds
BACKSPACE = "\b"

SAMPLE_RATE = 44_100
TONE_RATE = SAMPLE_RATE // 2  # plenty for a beep, and quicker to make
VOLUME = 5_000  # out of 32,767


class Closed(BaseException):
    """Ends the program from inside a function that is waiting.

    The window was closed, or draw() had an error. Not an Exception, because a
    program's own `try` should not stop either.
    """

    def __init__(self, error=None):
        super().__init__()
        self.error = error


class Graphics:
    """At most one window, and everything that can be done with it."""

    def __init__(self, files=None):
        self.files = files or Files()
        self.was_opened = False
        self.allowed = True  # the interactive shell turns this off
        self.fps = FRAMES_PER_SECOND
        self.on_frame = None  # called with the frame number before each frame; used by tests
        self.pygame = None
        self.screen = None
        self.background_color = COLORS["black"]
        self.keyboard = None  # only on Windows
        self.key_names = {}
        self.held = set()
        self.pressed = set()
        self.typed = []  # characters and BACKSPACE, in order. edit_text() takes them
        self.typed_waiting = []  # the same, from during a wait
        self.deleting = False  # backspace is held
        self.letters_arrive = None  # whether Windows sends letters as well as keys. None until we know
        self.unread_keys = []  # keys whose letters have not arrived
        self.next_repeat = 0  # when a held backspace deletes again
        self.mouse = (0, 0)
        self.buttons_held = set()
        self.buttons_pressed = set()
        self.wheel = 0
        self.waiting_events = []  # what happened during a wait, for the next frame
        self.draw = None  # draws one frame. Only set while the game loop is running
        self.drawing = False
        self.last_frame = 0
        self.images = _Cache(50_000_000)  # pixels
        self.turned = _Cache(8_000_000)  # pixels. Separate, because one picture can fill it with its 360 angles
        self.sounds = _Cache(100_000_000)  # bytes
        self.music = None  # the file that is playing

    @property
    def is_open(self):
        return self.screen is not None

    def builtins(self):
        return {
            b.name: b
            for b in (
                Builtin("window", 2, 3, self.window),
                Builtin("background", 1, 1, self.background),
                Builtin("rect", 5, 5, self.rect),
                Builtin("circle", 4, 4, self.circle),
                Builtin("line", 5, 6, self.line),
                Builtin("text", 5, 5, self.text),
                Builtin("text_width", 2, 2, self.text_width),
                Builtin("text_height", 2, 2, self.text_height),
                Builtin("wrap_text", 3, 3, self.wrap_text),
                Builtin("image", 3, 7, self.image),
                Builtin("sprite", 5, 9, self.sprite),
                Builtin("image_width", 1, 1, self.image_width),
                Builtin("image_height", 1, 1, self.image_height),
                Builtin("key_down", 1, 1, self.key_down),
                Builtin("key_pressed", 1, 1, self.key_pressed),
                Builtin("edit_text", 1, 1, self.edit_text),
                Builtin("mouse_x", 0, 0, self.mouse_x),
                Builtin("mouse_y", 0, 0, self.mouse_y),
                Builtin("mouse_in", 4, 4, self.mouse_in),
                Builtin("mouse_down", 0, 1, self.mouse_down),
                Builtin("mouse_pressed", 0, 1, self.mouse_pressed),
                Builtin("mouse_wheel", 0, 0, self.mouse_wheel),
                Builtin("beep", 2, 2, self.beep),
                Builtin("play_sound", 1, 2, self.play_sound),
                Builtin("play_music", 1, 2, self.play_music),
                Builtin("stop_music", 0, 0, self.stop_music),
            )
        }

    # The window

    def window(self, width, height, title="VOKADRA"):
        need("window", width, int)
        need("window", height, int)
        need("window", title, str)
        if not (1 <= width <= MAX_WINDOW and 1 <= height <= MAX_WINDOW):
            raise OperationError(f"window() needs a width and height from 1 to {MAX_WINDOW}.")
        if width * height > MAX_WINDOW_PIXELS:
            raise OperationError(f"window() cannot be bigger than {MAX_WINDOW_PIXELS} pixels in total.", code="VKR019")
        if not self.allowed:
            raise OperationError("A window cannot be opened from the interactive shell.",
                                 "Save the program in a file and use: vokadra run file.vkd", "VKR015")
        if self.is_open:
            raise OperationError("This program already has a window.", code="VKR015")
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        try:
            import pygame
        except ImportError:
            raise OperationError("Games need the pygame-ce package, which is not installed.",
                                 "Run this in your terminal: py -m pip install pygame-ce", "VKR015") from None
        self.pygame = pygame
        try:
            pygame.display.init()
            pygame.font.init()
            self.screen = pygame.display.set_mode((width, height))
        except pygame.error as error:
            pygame.quit()
            raise OperationError(f"The window could not be opened: {error}.", code="VKR015") from None
        self.was_opened = True
        pygame.display.set_caption(title.replace("\0", ""))
        if pygame.display.get_driver() == "windows":
            self.keyboard = Keyboard(pygame.display.get_wm_info()["window"])
        self.key_names = {
            getattr(pygame, f"K_{key}"): name for name in KEYS for key in SPECIAL_KEYS.get(name, [name])
        }
        try:
            pygame.mixer.init(SAMPLE_RATE, -16, 2, 1024, allowedchanges=0)
            pygame.mixer.set_num_channels(16)
        except pygame.error:
            pass  # no speakers: the game runs silently
        self._font = functools.lru_cache(maxsize=32)(lambda size: pygame.font.Font(None, size))
        self._label = functools.lru_cache(maxsize=64)(
            lambda value, font, color: font.render(value, True, color))
        self._tone = functools.lru_cache(maxsize=64)(self._make_tone)
        self._wrapped = functools.lru_cache(maxsize=512)(_wrap)

    def close(self):
        if self.is_open:
            self.screen = None
            for cache in (self.images, self.turned, self.sounds):
                cache.clear()
            self.pygame.quit()

    def play(self, update, draw):
        """Run the game until its window is closed. Either function may be None."""
        clock = self.pygame.time.Clock()
        frame = 0

        def draw_frame():
            self.drawing = True
            self.last_frame = time.monotonic()
            if draw:
                self.screen.fill(self.background_color)
                draw()
            self.pygame.display.flip()
            self.drawing = False

        self.draw = draw_frame
        while True:
            if self.on_frame:
                self.on_frame(frame)
            if not self._read_events():
                return
            if update:
                update()
            draw_frame()
            clock.tick(self.fps)
            frame += 1

    def while_waiting(self):
        """Keep the window alive while the program waits for something, such as an answer from an AI.

        The game keeps drawing. Keys and clicks are kept for the next update(), so draw() sees none,
        but it can use edit_text() to show what is being typed.
        """
        if not self.is_open:
            return
        for event in self._new_events(self.typed_waiting):
            if event.type == self.pygame.QUIT:
                raise Closed
            if event.type == self.pygame.MOUSEMOTION:
                self.mouse = event.pos
            else:
                self.waiting_events.append(event)
        if self.draw and not self.drawing and time.monotonic() - self.last_frame >= 1 / FRAMES_PER_SECOND:
            just_now = self.pressed, self.buttons_pressed, self.typed, self.wheel
            self.pressed, self.buttons_pressed, self.typed, self.wheel = set(), set(), self.typed_waiting, 0
            try:
                self.draw()
            except VokadraError as error:
                raise Closed(error) from None
            self.pressed, self.buttons_pressed, self.typed, self.wheel = just_now

    def _new_events(self, typed):
        """What happened since the last time. Whatever was typed is also added to `typed`."""
        pygame = self.pygame
        if self.keyboard:
            self.keyboard.keep()
        events = pygame.event.get()
        # Windows also sends empty ones, which say nothing.
        got_letters = any(event.type in (pygame.TEXTINPUT, pygame.TEXTEDITING) and event.text for event in events)
        if got_letters:
            self.letters_arrive = True
            self.unread_keys.clear()
        elif len(self.unread_keys) >= (3 if self.letters_arrive else 1):  # they had a whole frame to arrive
            self.letters_arrive = False
            for event in self.unread_keys:
                typed.extend(self.keyboard.letters(event))
            self.unread_keys.clear()
        for event in events:
            self._type(event, typed)
            if self.keyboard and event.type == pygame.KEYDOWN and not got_letters and self.keyboard.letters(event):
                if self.letters_arrive is False:
                    typed.extend(self.keyboard.letters(event))
                else:
                    self.unread_keys.append(event)
        if self.deleting and time.monotonic() >= self.next_repeat:
            typed.append(BACKSPACE)
            self.next_repeat = time.monotonic() + REPEAT_EVERY
        return events

    def _read_events(self):
        """Update the keyboard and mouse. Returns False once the window has been closed."""
        pygame = self.pygame
        self.pressed.clear()
        self.buttons_pressed.clear()
        self.typed, self.typed_waiting = self.typed_waiting, []
        self.wheel = 0
        events = [*self.waiting_events, *self._new_events(self.typed)]
        self.waiting_events.clear()
        for event in events:
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN:
                name = self.key_names.get(event.key)
                if name:
                    self.held.add(name)
                    self.pressed.add(name)
            elif event.type == pygame.KEYUP:
                self.held.discard(self.key_names.get(event.key))
            elif event.type == pygame.MOUSEMOTION:
                self.mouse = event.pos
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button in BUTTONS:
                self.mouse = event.pos
                self.buttons_held.add(BUTTONS[event.button])
                self.buttons_pressed.add(BUTTONS[event.button])
            elif event.type == pygame.MOUSEBUTTONUP:
                self.mouse = event.pos
                self.buttons_held.discard(BUTTONS.get(event.button))
            elif event.type == pygame.MOUSEWHEEL:
                self.wheel += event.y
            elif event.type == pygame.WINDOWFOCUSLOST:
                self.held.clear()  # we will not hear about keys released elsewhere
                self.buttons_held.clear()
        return True

    def _type(self, event, typed):
        """If this event is typing, add what was typed to `typed`."""
        pygame = self.pygame
        if event.type == pygame.TEXTINPUT:
            typed.extend(event.text)
        elif event.type == pygame.WINDOWFOCUSLOST or (event.type == pygame.KEYUP and event.key == pygame.K_BACKSPACE):
            self.deleting = False
        elif event.type != pygame.KEYDOWN:
            return
        elif event.key == pygame.K_BACKSPACE:
            typed.append(BACKSPACE)
            self.deleting = True
            self.next_repeat = time.monotonic() + REPEAT_DELAY
        elif event.key == pygame.K_v and event.mod & (pygame.KMOD_CTRL | pygame.KMOD_META):
            try:
                pasted = pygame.scrap.get_text()
            except pygame.error:
                return
            # edit_text() holds a single line, so line breaks become spaces.
            typed.extend(ch for ch in " ".join(pasted.split()) if ch.isprintable())

    def _need_window(self, function):
        if not self.is_open:
            raise OperationError(f"{function}() needs a window.", "Open one first, like: window(800, 600)", "VKR015")

    # Drawing

    def background(self, color):
        self._need_window("background")
        self.background_color = _color(color)
        self.screen.fill(self.background_color)

    def rect(self, x, y, width, height, color):
        self._need_window("rect")
        x, y = _pixels("rect", x), _pixels("rect", y)
        # A size may need to reach from one limit to the other.
        width = _pixels("rect", width, 2 * MAX_COORDINATE)
        height = _pixels("rect", height, 2 * MAX_COORDINATE)
        color = _color(color)
        if width > 0 and height > 0:
            self.screen.fill(color, (x, y, width, height))

    def circle(self, x, y, radius, color):
        self._need_window("circle")
        x, y, radius = _pixels("circle", x), _pixels("circle", y), _pixels("circle", radius)
        color = _color(color)
        if radius > 0:
            self.pygame.draw.aacircle(self.screen, color, (x, y), radius)

    def line(self, x1, y1, x2, y2, color, thickness=1):
        self._need_window("line")
        x1, y1, x2, y2, thickness = (_pixels("line", v) for v in (x1, y1, x2, y2, thickness))
        color = _color(color)
        if thickness > 0:
            self.pygame.draw.line(self.screen, color, (x1, y1), (x2, y2), thickness)

    def text(self, value, x, y, size, color):
        self._need_window("text")
        x, y = _pixels("text", x), _pixels("text", y)
        value, font = self._words("text", value, size)
        color = _color(color)
        lines = value.split("\n")
        if self._width(font, lines) * font.get_linesize() * len(lines) > MAX_TEXT_PIXELS:
            raise OperationError("This text is too big to draw.", "Make it shorter, or use a smaller size.")
        self.screen.blit(self._label(value, font, color), (x, y))

    def text_width(self, value, size):
        self._need_window("text_width")
        value, font = self._words("text_width", value, size)
        return self._width(font, value.split("\n"))

    @staticmethod
    def _width(font, lines):
        return max(font.size(line)[0] for line in lines)

    def _words(self, function, value, size):
        """The text and font to use for any value and size."""
        size = _pixels(function, size)
        if not 1 <= size <= MAX_TEXT_SIZE:
            raise OperationError(f"{function}() needs a text size from 1 to {MAX_TEXT_SIZE}.")
        return to_text(value).replace("\0", ""), self._font(size)

    def text_height(self, value, size):
        self._need_window("text_height")
        value, font = self._words("text_height", value, size)
        return font.get_linesize() * (value.count("\n") + 1)

    def wrap_text(self, value, size, width):
        self._need_window("wrap_text")
        value, font = self._words("wrap_text", value, size)
        width = _pixels("wrap_text", width)
        if width < 1:
            raise OperationError("wrap_text() needs a width of at least 1.")
        return [line for paragraph in value.split("\n") for line in self._wrapped(paragraph, font, width)]

    # Images

    def image(self, file, x, y, width=None, height=None, angle=0, flip=False):
        self._draw_picture("image", (file,), x, y, width, height, angle, flip)

    def sprite(self, file, count, number, x, y, width=None, height=None, angle=0, flip=False):
        """One of `count` pictures that are side by side in a file."""
        self._need_window("sprite")
        need("sprite", count, int)
        need("sprite", number, int, float)
        if not math.isfinite(number):
            raise OperationError("sprite() needs an ordinary number for which picture to draw.")
        if count < 1:
            raise OperationError("sprite() needs a file with at least 1 picture in it.")
        self._draw_picture("sprite", (file, count, math.floor(number) % count), x, y, width, height, angle, flip)

    def image_width(self, file):
        self._need_window("image_width")
        need("image_width", file, str)
        return self._picture((file,)).get_width()

    def image_height(self, file):
        self._need_window("image_height")
        need("image_height", file, str)
        return self._picture((file,)).get_height()

    def _draw_picture(self, function, which, x, y, width, height, angle, flip):
        self._need_window(function)
        file = which[0]
        need(function, file, str)
        x, y = _pixels(function, x), _pixels(function, y)
        need(function, angle, int, float)
        need(function, flip, bool)
        if not math.isfinite(angle):
            raise OperationError(f"{function}() needs an ordinary number for the angle.")
        if width is None:
            size = None
        else:
            if height is None:
                raise OperationError(f"{function}() needs both a width and a height, or neither.",
                                     'Like: image("cat.png", 10, 10, 64, 64)', "VKR005")
            size = _pixels(function, width), _pixels(function, height)
            if size[0] <= 0 or size[1] <= 0:
                self.files.find(function, file)
                return
            if size[0] * size[1] > MAX_IMAGE_PIXELS:
                raise OperationError("This image is too big to draw.", "Use a smaller width and height.")
        angle = round(angle) % 360  # whole degrees, so that a turning picture can be remembered
        picture = self._picture(which, size, angle, flip)
        if angle:
            # A turned picture takes up more room. Keep its middle where it was.
            width, height = size or self._picture(which).get_size()
            x += (width - picture.get_width()) // 2
            y += (height - picture.get_height()) // 2
        self.screen.blit(picture, (x, y))

    def _picture(self, which, size=None, angle=0, flip=False):
        """A picture from a file, cut out, resized, flipped and turned. Each step is remembered.

        `which` is (file,), or (file, count, number) for one of several side by side.
        """
        def make():
            transform = self.pygame.transform
            if angle:
                picture = self._picture(which, size, 0, flip)
                width, height = picture.get_size()
                across, down = abs(math.cos(math.radians(angle))), abs(math.sin(math.radians(angle)))
                if (width * across + height * down) * (width * down + height * across) > MAX_IMAGE_PIXELS:
                    raise OperationError("This image is too big to turn.", "Use a smaller width and height.")
                if angle % 90 == 0:
                    picture = transform.rotate(picture, -angle)
                else:
                    picture = transform.rotozoom(picture.convert_alpha(), -angle, 1)  # smooth edges
            elif flip:
                picture = transform.flip(self._picture(which, size), True, False)
            elif size:
                picture = self._resize(self._picture(which), *size)
            elif len(which) > 1:
                picture = self._cut_out(*which)
            else:
                return self._load_image(which[0])
            return picture, picture.get_width() * picture.get_height()
        return (self.turned if angle else self.images).get((which, size, angle, flip), make)

    def _cut_out(self, file, count, number):
        whole = self._picture((file,))
        width, height = whole.get_size()
        if width % count:
            raise OperationError(f"{to_source(file)} is {width} pixels wide, which cannot be split into {count} equal "
                                 "pictures.", "Check how many pictures are side by side in it.")
        return whole.subsurface((width // count * number, 0, width // count, height)).copy()

    def _load_image(self, file):
        path = self.files.find("image", file)
        try:
            # Check the size before decoding: a tiny file can claim enormous dimensions and
            # expand to gigabytes while it is read (a "decompression bomb"). The header of the
            # usual formats says the size up front; the check after loading is a backstop.
            declared = _declared_image_size(path)
            if path.stat().st_size > MAX_IMAGE_FILE or (declared and declared[0] * declared[1] > MAX_IMAGE_PIXELS):
                raise OperationError(f"{to_source(file)} is too big.", "Shrink it in an image editor first.", "VKR019")
            picture = self.pygame.image.load(path)
            if picture.get_width() * picture.get_height() > MAX_IMAGE_PIXELS:
                raise OperationError(f"{to_source(file)} is too big.", "Shrink it in an image editor first.", "VKR019")
            see_through = picture.get_flags() & self.pygame.SRCALPHA or picture.get_colorkey() is not None
            picture = picture.convert_alpha() if see_through else picture.convert()
        except OperationError:
            raise
        except (self.pygame.error, OSError):
            raise OperationError(f"{to_source(file)} is not an image VOKADRA can read.",
                                 "Use a PNG or JPG file.", "VKR019") from None
        return picture, picture.get_width() * picture.get_height()

    def _resize(self, original, width, height):
        # Smooth when shrinking, but keep the pixels of small pictures crisp when enlarging.
        shrinking = width < original.get_width() or height < original.get_height()
        transform = self.pygame.transform
        scale = transform.smoothscale if shrinking else transform.scale
        return scale(original, (width, height))

    # Keyboard

    def key_down(self, name):
        self._need_window("key_down")
        return _key("key_down", name) in self.held

    def key_pressed(self, name):
        self._need_window("key_pressed")
        return _key("key_pressed", name) in self.pressed

    def edit_text(self, text):
        self._need_window("edit_text")
        need("edit_text", text, str)
        for typed in self.typed:
            text = text[:-1] if typed is BACKSPACE else text + typed
        self.typed.clear()
        return text

    # Mouse

    def mouse_x(self):
        self._need_window("mouse_x")
        return self.mouse[0]

    def mouse_y(self):
        self._need_window("mouse_y")
        return self.mouse[1]

    def mouse_in(self, x, y, width, height):
        self._need_window("mouse_in")
        for value in (x, y, width, height):
            need("mouse_in", value, int, float)
        return x <= self.mouse[0] < x + width and y <= self.mouse[1] < y + height

    def mouse_down(self, button="left"):
        self._need_window("mouse_down")
        return _button("mouse_down", button) in self.buttons_held

    def mouse_pressed(self, button="left"):
        self._need_window("mouse_pressed")
        return _button("mouse_pressed", button) in self.buttons_pressed

    def mouse_wheel(self):
        self._need_window("mouse_wheel")
        return self.wheel

    # Sound

    def play_sound(self, file, volume=1):
        self._need_window("play_sound")
        _check_volume("play_sound", volume)
        path = self.files.find("play_sound", file)
        if self.pygame.mixer.get_init():
            channel = self.sounds.get(file, lambda: self._load_sound(path, file)).play()
            if channel:  # None if too many are playing already
                channel.set_volume(volume)

    def _load_sound(self, path, file):
        try:
            too_big = path.stat().st_size > MAX_SOUND_FILE
        except OSError:
            too_big = False
        if too_big:
            raise OperationError(f"{to_source(file)} is too big.", "Use a shorter sound first.", "VKR019")
        try:
            sound = self.pygame.mixer.Sound(path)
        except (self.pygame.error, OSError):
            raise _not_a_sound(file) from None
        return sound, int(sound.get_length() * SAMPLE_RATE * 4)

    def play_music(self, file, volume=1):
        """Repeat a file until told otherwise. Asking for the one already playing lets it carry on."""
        self._need_window("play_music")
        _check_volume("play_music", volume)
        path = self.files.find("play_music", file)
        if not self.pygame.mixer.get_init():
            return
        music = self.pygame.mixer.music
        if file != self.music or not music.get_busy():
            self.music = None
            try:
                music.load(path)
                music.play(-1)
            except (self.pygame.error, OSError):
                raise _not_a_sound(file) from None
            self.music = file
        music.set_volume(volume)

    def stop_music(self):
        self._need_window("stop_music")
        self.music = None
        if self.pygame.mixer.get_init():
            self.pygame.mixer.music.stop()

    def beep(self, pitch, seconds):
        self._need_window("beep")
        need("beep", pitch, int, float)
        need("beep", seconds, int, float)
        if not 20 <= pitch <= 10_000:
            raise OperationError("beep() needs a pitch from 20 to 10000.", "Middle C is 262. Higher numbers sound higher.")
        if not 0 < seconds <= 5:
            raise OperationError("beep() needs a length of more than 0 and at most 5 seconds.")
        if self.pygame.mixer.get_init():
            self._tone(pitch, seconds).play()

    def _make_tone(self, pitch, seconds):
        """A square wave, the classic arcade sound, fading out so it does not click."""
        count = max(1, int(TONE_RATE * seconds))
        half_wave = TONE_RATE / pitch / 2
        samples = array("h", (
            int(VOLUME * (1 - i / count)) * (1 if int(i / half_wave) % 2 == 0 else -1) for i in range(count)
        ))
        # Each sample is used twice for the rate, and again for the left and right speakers.
        output = array("h", bytes(count * 8))
        for i in range(4):
            output[i::4] = samples
        return self.pygame.mixer.Sound(buffer=output.tobytes())


class _Cache:
    """Keeps loaded files ready for use, dropping the least recently used ones over a total size."""

    def __init__(self, limit):
        self.limit = limit
        self.size = 0
        self.items = {}  # key -> (value, size), most recently used last

    def get(self, key, make):
        """The value for `key`, using `make()` to get (value, size) if it is not here."""
        item = self.items.pop(key, None)
        if not item:
            value, size = make()
            item = value, size + 1000  # counts for something even if it is tiny
            self.size += item[1]
        self.items[key] = item
        while self.size > self.limit and len(self.items) > 1:
            self.size -= self.items.pop(next(iter(self.items)))[1]
        return item[0]

    def clear(self):
        self.items.clear()
        self.size = 0


def _wrap(paragraph, font, width):
    """Split one line of text into lines that fit, between words where possible."""
    lines, line = [], ""
    for word in re.findall(" *[^ ]+| +$", paragraph):
        if line and font.size(line + word)[0] > width:
            lines.append(line)
            line = word.lstrip(" ")
        else:
            line += word
        while len(line) > 1 and font.size(line)[0] > width:  # a word longer than a whole line
            low, high = 1, len(line) - 1
            while low < high:
                middle = (low + high + 1) // 2
                if font.size(line[:middle])[0] <= width:
                    low = middle
                else:
                    high = middle - 1
            lines.append(line[:low])
            line = line[low:]
    return (*lines, line)


def _pixels(function, value, limit=MAX_COORDINATE):
    # Games call this thousands of times a second, almost always with an ordinary number.
    if type(value) is int and -limit <= value <= limit:
        return value
    if type(value) is float and -limit <= value <= limit:
        return round(value)
    need(function, value, int, float)
    if type(value) is float and math.isnan(value):
        raise OperationError(f"{function}() was given nan, which is not a usable number.")
    return round(max(-limit, min(limit, value)))


@functools.lru_cache(maxsize=1024)
def _parse_color(name):
    if name in COLORS:
        return COLORS[name]
    if len(name) == 7 and name[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in name[1:]):
        return tuple(int(name[i:i + 2], 16) for i in (1, 3, 5))
    return None


def _color(name):
    if type(name) is not str:
        raise OperationError(f"A color must be a string, not {type_name(name)}.")
    color = _parse_color(name)
    if color is None:
        raise OperationError(f"{to_source(name)} is not a color VOKADRA knows.",
                             _suggest(name, COLORS) or 'Use a name like "red", or a code like "#ff8800".')
    return color


def _key(function, name):
    need(function, name, str)
    if name not in KEYS:
        raise OperationError(f"{to_source(name)} is not a key VOKADRA knows.",
                             _suggest(name, KEYS) or 'Use a letter, a digit, or a name like "left" or "space".')
    return name


def _button(function, name):
    need(function, name, str)
    if name not in BUTTONS.values():
        raise OperationError(f"{to_source(name)} is not a mouse button.", 'Use "left", "middle" or "right".')
    return name


def _check_volume(function, volume):
    need(function, volume, int, float)
    if not 0 <= volume <= 1:
        raise OperationError(f"{function}() needs a volume from 0 to 1.", "0.5 is half as loud.")


def _not_a_sound(file):
    return OperationError(f"{to_source(file)} is not a sound VOKADRA can read.", "Use a WAV, OGG or MP3 file.", "VKR019")


def _declared_image_size(path):
    """The (width, height) a PNG, JPEG, GIF, BMP or WebP header claims, or None if it cannot be told.

    This reads only the header, so a file that claims to be enormous is refused before
    anything tries to decode it. Anything unrecognized returns None and the size is
    checked after loading instead, as before.
    """
    try:
        with open(path, "rb") as file:
            head = file.read(30)
            if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24:
                return struct.unpack(">II", head[16:24])
            if head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
                return struct.unpack("<HH", head[6:10])
            if head.startswith(b"BM") and len(head) >= 26:
                width, height = struct.unpack("<ii", head[18:26])
                return width, abs(height)
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP" and len(head) >= 30:
                width, height = _webp_size(head)
                if width and height:
                    return width, height
            if head.startswith(b"\xff\xd8"):
                return _jpeg_size(file)
    except (OSError, struct.error, ValueError):
        return None
    return None


def _webp_size(head):
    kind = head[12:16]
    if kind == b"VP8X":  # width and height are stored less one, in 24 bits each
        return int.from_bytes(head[24:27], "little") + 1, int.from_bytes(head[27:30], "little") + 1
    if kind == b"VP8 " and head[23:26] == b"\x9d\x01\x2a":  # the top two bits of each size are a scaling factor
        return struct.unpack("<H", head[26:28])[0] & 0x3FFF, struct.unpack("<H", head[28:30])[0] & 0x3FFF
    if kind == b"VP8L" and head[20] == 0x2F:  # 14 bits for each size, less one
        sizes = int.from_bytes(head[21:25], "little")
        return (sizes & 0x3FFF) + 1, ((sizes >> 14) & 0x3FFF) + 1
    return None, None


def _jpeg_size(file):
    """Walk the JPEG markers to the first frame header, which states the size."""
    file.seek(2)  # past the start marker, already seen
    while True:
        if file.read(1) != b"\xff":
            return None
        marker = file.read(1)
        while marker == b"\xff":  # padding between the marker prefix and the marker itself
            marker = file.read(1)
        if not marker:
            return None
        code = marker[0]
        if code == 0xD9 or code == 0xDA:  # the end, or the compressed data itself: no frame header was found
            return None
        if code == 0x01 or 0xD0 <= code <= 0xD8:  # markers with no length or payload
            continue
        length = int.from_bytes(file.read(2), "big")
        if length < 2:
            return None
        if code in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            size = file.read(5)  # sample precision, then height and width
            if len(size) < 5:
                return None
            height, width = struct.unpack(">HH", size[1:5])
            return width, height
        file.seek(length - 2, os.SEEK_CUR)


def _suggest(name, known):
    close = difflib.get_close_matches(name.lower(), known, n=1, cutoff=0.6)
    return f"Did you mean {to_source(close[0])}?" if close else None

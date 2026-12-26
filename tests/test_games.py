"""The game window, its built-ins, and the example games."""

import shutil
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from helpers import FolderTestCase, codes, output_of, play, pygame, run

from vokadra.graphics import _Cache, _declared_image_size
from vokadra.session import Session
from vokadra.windows import Keyboard

EXAMPLES = Path(__file__).parent.parent / "examples"
WINDOW = "window(100, 80)\n"
RED, BLACK = (230, 50, 50), (0, 0, 0)
RED2 = (255, 0, 0)  # pygame's own idea of red


def example(name):
    return (EXAMPLES / name).read_text(encoding="utf-8")


class WindowTests(unittest.TestCase):
    def test_order(self):
        game = play(WINDOW + """
            echo("top")
            fn main() { echo("main") }
            fn update() { echo("update") }
            fn draw() { echo("draw") }
        """, frames=2)
        self.assertEqual(game.errors, [])
        self.assertEqual(game.output, "top\nmain\n" + "update\ndraw\n" * 2)

    def test_update_and_draw_are_optional(self):
        self.assertEqual(play(WINDOW).errors, [])

    def test_ordinary_functions_without_a_window(self):
        self.assertEqual(output_of("fn draw(what) { echo(what) }\ndraw(1)"), "1\n")

    def test_automatic_functions_have_no_parameters(self):
        self.assertEqual(codes(WINDOW + "fn update(time) {}"), ["VKS008"])
        self.assertEqual(codes(WINDOW + "fn draw(screen) {}"), ["VKS008"])

    def test_errors(self):
        for source, code in {
            'circle(1, 1, 1, "red")': "VKR015",
            'key_down("a")': "VKR015",
            "beep(440, 1)": "VKR015",
            WINDOW + WINDOW: "VKR015",
            "window(0, 10)": "VKR006", "window(5000, 5000)": "VKR019",  # 25 million pixels is more than the limit
            "window(10.5, 10)": "VKR006",
            "window(10, 10, 5)": "VKR006",
            WINDOW + 'circle(1, 1, 1, "rad")': "VKR006",
            WINDOW + 'circle(1, 1, 1, "#12345")': "VKR006",
            WINDOW + "circle(1, 1, 1, [1])": "VKR006",
            WINDOW + 'rect("1", 1, 1, 1, "red")': "VKR006",
            WINDOW + 'circle(1e308 * 10 - 1e308 * 10, 1, 1, "red")': "VKR006",
            WINDOW + 'text("hi", 1, 1, 501, "red")': "VKR006",
            WINDOW + 'let s = "x"\nfor i in range(12) { s += s }\ntext(s, 0, 0, 500, "red")': "VKR006",
            WINDOW + 'key_down("Left")': "VKR006",
            WINDOW + "beep(5, 1)": "VKR006",
            WINDOW + "beep(440, 6)": "VKR006",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(codes(source), [code])

    def test_suggestions(self):
        self.assertIn('Did you mean "orange"?', run(WINDOW + 'background("ornage")')[1][0].render())
        self.assertIn('Did you mean "left"?', run(WINDOW + 'key_down("Left")')[1][0].render())

    def test_error_during_the_game(self):
        game = play(WINDOW + "let n = 2\nfn update() {\n n -= 1\n echo(1 / n)\n}", frames=5)
        self.assertEqual(game.output, "1.0\n")
        self.assertIn("VKR001", game.errors[0])
        self.assertIn("Line: 5", game.errors[0])

    def test_window_can_open_again_after_a_game(self):
        self.assertEqual(play(WINDOW).errors + play(WINDOW).errors, [])

    def test_not_in_the_shell(self):
        _, errors = Session().enter("window(10, 10)\n")
        self.assertEqual(errors[0].code, "VKR015")


class DrawingTests(unittest.TestCase):
    def pixels(self, drawing, *places):
        found = []
        game = play(f"{WINDOW}fn draw() {{\n{drawing}\n}}", frames=1,
                    each_frame=lambda g: found.append([g.pixel(*p) for p in places]))
        self.assertEqual(game.errors, [])
        return found[1]

    def test_shapes(self):
        for drawing, inside, outside in [
            ('rect(10, 10, 20, 10, "red")', (10, 10), (30, 10)),
            ('rect(-10, 10, 20, 10, "red")', (9, 19), (10, 10)),
            ('rect(9.6, 10, 5, 5, "red")', (10, 10), (9, 10)),
            ('circle(50, 40, 10, "red")', (50, 45), (58, 48)),
            ('line(0, 5, 99, 5, "red")', (50, 5), (50, 6)),
            ('line(0, 5, 99, 5, "red", 5)', (50, 7), (50, 8)),
            ('rect(-1e300, -1e300, 1e308 * 10, 1e308 * 10, "red")\nrect(0, 0, 9, 9, "#000000")', (99, 79), (1, 1)),
        ]:
            with self.subTest(drawing=drawing):
                self.assertEqual(self.pixels(drawing, inside, outside), [RED, BLACK])

    def test_nothing_to_draw(self):
        drawing = 'rect(0, 0, 0, 9, "red")\nrect(9, 9, -9, -9, "red")\ncircle(1, 1, 0, "red")\ntext("", 0, 0, 9, "red")'
        self.assertEqual(self.pixels(drawing, (0, 0), (1, 1), (5, 5)), [BLACK] * 3)

    def test_colors(self):
        self.assertEqual(self.pixels('rect(0, 0, 9, 9, "#Ff8800")', (0, 0)), [(255, 136, 0)])

    def test_text(self):
        places = [(x, y) for x in range(100) for y in range(80)]
        self.assertIn(RED, self.pixels('text(42, 10, 10, 40, "red")', *places))
        game = play(WINDOW + 'echo(text_width("", 20), text_width("wide", 20) > text_width("i", 20))')
        self.assertEqual((game.output, game.errors), ("0 true\n", []))

    def test_background_clears_each_frame(self):
        found = []
        game = play(WINDOW + 'background("red")\nlet x = 0\nfn draw() {\n rect(x, 0, 5, 5, "white")\n x += 10\n}',
                    frames=2, each_frame=lambda g: found.append((g.pixel(0, 0), g.pixel(10, 0))))
        self.assertEqual(game.errors, [])
        white = (255, 255, 255)
        self.assertEqual(found, [(RED, RED), (white, RED), (RED, white)])


class KeyboardTests(unittest.TestCase):
    def test_down_and_pressed(self):
        game = play(WINDOW + 'fn update() { echo(key_down("left"), key_pressed("left"), key_down("a")) }',
                    {1: "+left", 3: "-left", 4: "+left -left"}, frames=6)
        self.assertEqual(game.errors, [])
        self.assertEqual(game.output.splitlines(), [
            "false false false", "true true false", "true false false",
            "false false false", "false true false", "false false false"])


class SoundTests(unittest.TestCase):
    def test_beep(self):
        self.assertEqual(play(WINDOW + "beep(440, 0.05)\nbeep(20, 5)\nbeep(10000, 0.0001)", frames=2).errors, [])


class ImageTests(FolderTestCase):
    def setUp(self):
        super().setUp()
        picture = pygame.Surface((4, 2), pygame.SRCALPHA)
        picture.fill("red", (0, 0, 2, 2))
        pygame.image.save(picture, self.folder / "half.png")

    def test_drawing(self):
        found = []
        game = play(WINDOW + """
            fn draw() {
                image("half.png", 10, 10)
                image("half.png", 40.4, 40, 40, 20)
                image("half.png", 0, 0, 0, 5)
                image("half.png", 0, 0, 5, -5)
            }
        """, frames=2, folder=self.folder, each_frame=lambda g: found.append(
            [g.pixel(*p) for p in ((10, 10), (11, 11), (12, 10), (0, 0), (40, 40), (59, 59), (60, 40), (40, 60))]))
        self.assertEqual(game.errors, [])
        self.assertEqual(found[1], [RED2, RED2, BLACK, BLACK, RED2, RED2, BLACK, BLACK])

    def test_errors(self):
        (self.folder / "fake.png").write_text("not a picture")
        for source, code in {
            'image("haf.png", 0, 0)': "VKR019", 'image("fake.png", 0, 0)': "VKR019", 'image("half.png", 0, 0, 5)': "VKR005",
            'image("half.png", 0, 0, 9000, 9000)': "VKR006", "image([1], 0, 0)": "VKR006", 'image("half.png", "0", 0)': "VKR006",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(codes(WINDOW + source, self.folder), [code])
        error = run(WINDOW + 'image("haf.png", 0, 0)', folder=self.folder)[1][0]
        self.assertEqual(error.hint, 'Did you mean "half.png"?')
        self.assertEqual(codes('image("half.png", 0, 0)', self.folder), ["VKR015"])

    def test_a_picture_that_claims_to_be_huge_is_refused_before_reading(self):
        header = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" + (100_000).to_bytes(4, "big") * 2
                  + b"\x08\x06\x00\x00\x00\x00\x00\x00\x00")
        (self.folder / "huge.png").write_bytes(header)
        error = run(WINDOW + 'image("huge.png", 0, 0)', folder=self.folder)[1][0]
        self.assertEqual((error.code, "too big" in error.message), ("VKR019", True))

    def test_sizes_read_from_headers(self):
        self.assertEqual(_declared_image_size(self.folder / "half.png"), (4, 2))
        jpeg = b"\xff\xd8\xff\xc0\x00\x11\x08" + (480).to_bytes(2, "big") + (640).to_bytes(2, "big") + b"\x03" + b"\x00" * 9
        (self.folder / "fake.jpg").write_bytes(jpeg)
        self.assertEqual(_declared_image_size(self.folder / "fake.jpg"), (640, 480))
        webp = (b"RIFF\x16\x00\x00\x00WEBPVP8X\x0a\x00\x00\x00\x00\x00\x00\x00"
                + (639).to_bytes(3, "little") + (479).to_bytes(3, "little"))
        (self.folder / "fake.webp").write_bytes(webp)
        self.assertEqual(_declared_image_size(self.folder / "fake.webp"), (640, 480))
        (self.folder / "mystery.bin").write_bytes(b"not a picture header")
        self.assertIsNone(_declared_image_size(self.folder / "mystery.bin"))

    def picture(self, *points):
        """The pixels of one frame that shows the drawing in self.source."""
        found = []
        game = play(WINDOW + f"fn draw() {{\n{self.source}\n}}", frames=2, folder=self.folder,
                    each_frame=lambda g: found.append([g.pixel(*p) for p in points]))
        self.assertEqual(game.errors, [])
        return found[1]

    def test_turning_and_flipping(self):
        """The left half of the picture is red. Its middle stays at 40, 30."""
        left, right, up, down = (32, 30), (48, 30), (40, 23), (40, 37)
        for more, red in {"": left, ", 0, true": right, ", 180": right, ", 90": up, ", -90": down,
                          ", 450": up, ", 90, true": down, ", 45": (36, 26), ", 0, false": left}.items():
            with self.subTest(more=more):
                self.source = f'image("half.png", 20, 20, 40, 20{more})'
                points = [left, right, up, down] if red in (left, right) else [up, down] if red in (up, down) else [red]
                expected = [RED2 if p == red or (red in (left, right) and p in (up, down)) else BLACK for p in points]
                got = self.picture(*points)
                for point, want, have in zip(points, expected, got, strict=True):
                    if point not in (up, down) or red in (up, down):  # those are on the line between the halves
                        self.assertEqual(have, want, point)

    def test_sprite(self):
        strip = pygame.Surface((9, 3))
        for i, color in enumerate(("red", "green", "blue")):
            strip.fill(color, (i * 3, 0, 3, 3))
        pygame.image.save(strip, self.folder / "strip.png")
        colors = [tuple(pygame.Color(c))[:3] for c in ("red", "green", "blue")]
        for number, color in {"0": 0, "1": 1, "2.9": 2, "3": 0, "-1": 2, "-0.5": 2, "7": 1}.items():
            with self.subTest(number=number):
                self.source = f'sprite("strip.png", 3, {number}, 10, 10)\nsprite("strip.png", 3, {number}, 30, 30, 12, 12, 90, true)'
                self.assertEqual(self.picture((10, 10), (12, 12), (13, 10), (31, 31), (41, 41)),
                                 [colors[color]] * 2 + [BLACK] + [colors[color]] * 2)
        for source in ('sprite("strip.png", 2, 0, 0, 0)', 'sprite("strip.png", 0, 0, 0, 0)', 'sprite("strip.png", 3, "1", 0, 0)',
                       'sprite("strip.png", 3.0, 1, 0, 0)', 'image("strip.png", 0, 0, 5, 5, "1")',
                       'image("strip.png", 0, 0, 5, 5, 1, 1)', 'image("strip.png", 0, 0, 5000, 5000, 45)',
                       'image("strip.png", 0, 0, 5, 5, 1e308 * 10)'):
            with self.subTest(source=source):
                self.assertEqual(codes(WINDOW + source, self.folder), ["VKR006"])

    def test_size(self):
        self.assertEqual(play(WINDOW + 'echo(image_width("half.png"), image_height("half.png"))', frames=1,
                              folder=self.folder).output, "4 2\n")

    def test_turned_pictures_do_not_fill_memory(self):
        found = []
        play(WINDOW + """
            let i = 0
            fn draw() {
                i += 1
                image("half.png", 0, 0, 400 + i, 400, i)
            }""", frames=120, folder=self.folder, each_frame=lambda g: found.append(g.session.graphics.turned.size))
        self.assertGreater(max(found), 7_000_000)
        self.assertLessEqual(max(found), 8_000_000)

    def test_cache_stays_within_its_limit(self):
        cache = _Cache(5000)
        made = []

        def get(key):
            return cache.get(key, lambda: (made.append(key) or key.upper(), 1000))

        self.assertEqual([get(k) for k in "abaca"], ["A", "B", "A", "C", "A"])
        self.assertEqual(made, ["a", "b", "c"])  # b was dropped to make room for c
        get("b")
        self.assertEqual((made[-1], cache.size), ("b", 4000))


class TextTests(unittest.TestCase):
    def test_wrapping(self):
        game = play("""
            window(300, 100)
            let words = "The quick  brown fox\\n\\n  jumps over a_very_long_word_that_does_not_fit_on_one_line ok"
            let lines = wrap_text(words, 24, 120)
            let widest = 0
            for line in lines { widest = max(widest, text_width(line, 24)) }
            let empty = wrap_text("", 24, 50)
            let narrow = wrap_text("abc", 24, 1)
            let heights = [text_height("a", 24), text_height("a\\nb", 24)]
        """)
        self.assertEqual(game.errors, [])
        lines = game.value("lines")
        self.assertLessEqual(game.value("widest"), 120)
        self.assertEqual(lines[0], "The quick")
        self.assertIn("", lines)
        self.assertEqual("".join(lines).replace(" ", ""), "Thequickbrownfoxjumpsovera_very_long_word_that_does_not_fit_on_one_lineok")
        self.assertEqual((game.value("empty"), game.value("narrow")), ([""], ["a", "b", "c"]))
        one, two = game.value("heights")
        self.assertEqual(two, one * 2)

    def test_changing_the_result_does_not_change_later_ones(self):
        game = play(WINDOW + 'push(wrap_text("a", 20, 50), "b")\nlet again = wrap_text("a", 20, 50)')
        self.assertEqual(game.value("again"), ["a"])


class TypingTests(unittest.TestCase):
    SOURCE = WINDOW + 'let words = ""\nlet sent = ""\nfn update() {\n words = edit_text(words)\n' \
                      ' if key_pressed("enter") {\n sent = words\n words = ""\n }\n}'

    def test_typing(self):
        def each_frame(game):
            if game.frame == 0:
                game.type("H")
                game.type("é")
                game.key("+backspace")
                game.key("-backspace")
                game.type("i!")
            if game.frame == 2:
                self.assertEqual(game.value("words"), "Hi!")
                game.type("?")
                game.key("+enter")

        game = play(self.SOURCE, frames=4, each_frame=each_frame)
        self.assertEqual((game.errors, game.value("sent"), game.value("words")), ([], "Hi!?", ""))

    def test_holding_backspace(self):
        def each_frame(game):
            if game.frame == 0:
                game.type("abcdef")
                game.key("+backspace")
            if game.frame == 2:
                self.assertEqual(game.value("words"), "abcde")
                game.session.graphics.next_repeat = 0

        self.assertEqual(play(self.SOURCE, frames=4, each_frame=each_frame).value("words"), "abcd")

    def test_paste(self):
        def each_frame(game):
            if game.frame == 0:
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=pygame.KMOD_LCTRL))

        with mock.patch("pygame.scrap.get_text", return_value="two\r\nlines\x07"):
            self.assertEqual(play(self.SOURCE, frames=2, each_frame=each_frame).value("words"), "two lines")


class WindowsKeyboardTests(unittest.TestCase):
    def test_keeping_the_keyboard(self):
        user32 = mock.MagicMock()
        keyboard = Keyboard(7, user32)
        for focus, front, taken in ((7, 7, False), (None, 7, True), (None, 9, False), (8, 7, True)):
            with self.subTest(focus=focus, front=front):
                user32.SetFocus.reset_mock()
                user32.GetFocus.return_value, user32.GetForegroundWindow.return_value = focus, front
                keyboard.keep()
                self.assertEqual(user32.SetFocus.called, taken)


    def type(self, *frames, letters_arrive=()):
        """Press keys, some in each frame. Returns what the program has afterwards."""
        def each_frame(game):
            game.session.graphics.keyboard = SimpleNamespace(
                keep=lambda: None, letters=lambda event: chr(event.key) if 31 < event.key < 127 else "")
            if game.frame == 0:
                pygame.event.post(pygame.event.Event(pygame.TEXTEDITING, text="", start=0, length=0))
            for name in frames[game.frame] if game.frame < len(frames) else ():
                game.key("+" + name)
                if game.frame in letters_arrive:
                    game.type(name)

        game = play(TypingTests.SOURCE, frames=len(frames) + 2, each_frame=each_frame)
        self.assertEqual(game.errors, [])
        return game.value("sent") or game.value("words")

    def test_letters_that_never_arrive(self):
        self.assertEqual(self.type(["a"], ["b", "backspace"], ["c", "d"], [], ["e"]), "acde")
        self.assertEqual(self.type(["a"], ["b"], ["c", "enter"]), "abc")

    def test_letters_are_never_doubled(self):
        self.assertEqual(self.type(["a"], ["b"], ["c"], letters_arrive=(0, 1, 2)), "abc")
        self.assertEqual(self.type(["a", "b", "c", "d"], [], [], ["e"], letters_arrive=(0, 3)), "abcde")

    def test_letters_that_stop_arriving(self):
        self.assertEqual(self.type(["a"], ["b"], ["c"], ["d"], ["e"], letters_arrive=(0,)), "abcde")

    @unittest.skipUnless(sys.platform == "win32", "needs Windows")
    def test_reading_keys(self):
        keyboard = Keyboard(0)
        for key, mod, expected in (("a", 0, "a"), ("a", 1, "A"), ("a", 0x2000, "A"), ("a", 0x40, ""), (" ", 0, " "),
                                   ("\r", 0, ""), ("7", 0, "7")):
            with self.subTest(key=key, mod=mod):
                self.assertEqual(keyboard.letters(SimpleNamespace(key=ord(key), mod=mod, scancode=4)), expected)
        self.assertEqual(keyboard.letters(SimpleNamespace(key=1 << 30, mod=0x1000, scancode=98)), "0")
        self.assertEqual(keyboard.letters(SimpleNamespace(key=1 << 30, mod=0, scancode=98)), "")


class MouseTests(unittest.TestCase):
    def test_everything(self):
        def each_frame(game):
            if game.frame == 1:
                game.mouse("down", 30, 40)
            if game.frame == 2:
                game.mouse("move", 31, 41)
                game.wheel(2)
                game.wheel(-1)
            if game.frame == 3:
                game.mouse("up", 31, 41)
                game.mouse("click", 5, 5, 3)

        game = play(WINDOW + """
            fn update() {
                echo(mouse_x(), mouse_y(), mouse_down(), mouse_pressed(), mouse_pressed("right"), mouse_wheel(),
                     mouse_in(30, 40, 1, 1))
            }
        """, frames=5, each_frame=each_frame)
        self.assertEqual(game.errors, [])
        self.assertEqual(game.output.splitlines(), [
            "0 0 false false false 0 false", "30 40 true true false 0 true", "31 41 true false false 1 false",
            "5 5 false false true 0 false", "5 5 false false false 0 false"])

    def test_errors(self):
        self.assertEqual(codes(WINDOW + 'mouse_down("Left")'), ["VKR006"])
        self.assertEqual(codes("mouse_x()"), ["VKR015"])


class SoundFileTests(FolderTestCase):
    def test_sound_and_music(self):
        folder = EXAMPLES / "coin_catcher"
        game = play(WINDOW + """
            play_music("music.ogg", 0.5)
            fn update() {
                play_music("music.ogg")
                play_sound("coin.wav", 0.2)
                if key_pressed("a") { stop_music() }
            }
        """, {3: "+a"}, frames=40, folder=folder)
        self.assertEqual(game.errors, [])

    def test_errors(self):
        (self.folder / "fake.wav").write_text("not a sound")
        with open(self.folder / "big.wav", "wb") as big:
            big.truncate(10_000_001)  # over the limit for a sound, which is decoded whole
        for source, code in {
            'play_sound("nope.wav")': "VKR019", 'play_sound("fake.wav")': "VKR019", 'play_music("fake.wav")': "VKR019",
            'play_sound("fake.wav", 2)': "VKR006", "play_music(1)": "VKR006", 'play_sound("big.wav")': "VKR019",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(codes(WINDOW + source, self.folder), [code])


class ExampleTests(FolderTestCase):
    def test_pong_can_be_lost_and_restarted(self):
        seen = []

        def lose(game):
            if game.value("message") and not seen:
                seen.append((game.value("message"), game.value("computer")["score"]))
                game.key("+space")
            elif seen and not game.value("message"):
                game.close()

        game = play(example("pong.vkd"), frames=20_000, seed=1, each_frame=lose)
        self.assertEqual(game.errors, [])
        self.assertEqual(seen, [("The computer wins", 5)])
        self.assertEqual(game.value("computer")["score"], 0)

    def test_pong_paddle_moves_and_stops_at_the_edge(self):
        game = play(example("pong.vkd"), {0: "+w"}, frames=40)
        self.assertEqual(game.value("player")["y"], 0)

    def test_snake_eats_and_crashes(self):
        def steer(game):
            head, food = game.value("snake")[-1], game.value("food")
            if game.value("score") < 3 and not game.value("turns"):
                if head["y"] != food["y"]:
                    game.key("+down" if head["y"] < food["y"] else "+up")
                elif head["x"] != food["x"]:
                    game.key("+right" if head["x"] < food["x"] else "+left")
            if game.value("crashed"):
                game.close()

        game = play(example("snake.vkd"), frames=20_000, seed=3, each_frame=steer, folder=self.folder)
        self.assertEqual(game.errors, [])
        self.assertTrue(game.value("crashed"))
        self.assertGreaterEqual(game.value("best"), 1)
        again = play(example("snake.vkd"), frames=1, folder=self.folder)
        self.assertEqual(again.value("best"), game.value("best"))

    def play_space_battle(self, each_frame, frames, seed=2):
        shutil.copytree(EXAMPLES / "space_battle", self.folder, dirs_exist_ok=True)
        source = (self.folder / "space_battle.vkd").read_text(encoding="utf-8")
        game = play(source, {0: "+enter", 1: "-enter +space"}, frames=frames, seed=seed, each_frame=each_frame,
                    folder=self.folder)
        self.assertEqual(game.errors, [])
        return game

    def test_space_battle_can_be_won(self):
        seen = set()

        def fight(game):
            ship, enemies = game.value("ship").fields, game.value("enemies")
            seen.update(thing.made_by.name for name in ("enemies", "power_ups", "enemy_shots") for thing in game.value(name))
            if enemies:
                ship["x"] = enemies[0].fields["x"]
            ship["safe"] = 50  # nothing can hurt it
            if game.frame > 5 and game.value("screen") != "playing":
                game.close()

        game = self.play_space_battle(fight, 20_000)
        self.assertEqual((game.value("screen"), game.value("level")), ("won", 4))
        self.assertLessEqual({"Scout", "Diver", "Tank", "Boss", "EnemyShot", "TripleShot", "Shield"}, seen)
        self.assertEqual((self.folder / "space_battle.save").read_text(), f"{game.value('score')}\n")

    def test_space_battle_can_be_lost_and_paused(self):
        def watch(game):
            if game.frame in (200, 300):
                game.key("+p")
            if game.frame in (201, 301):
                game.key("-p")
                times.append(game.value("level_time"))
            if game.frame == 299:
                times.append(game.value("level_time"))
            if game.frame > 5 and game.value("screen") == "lost":
                game.close()

        times = []
        game = self.play_space_battle(watch, 20_000)
        self.assertEqual(game.value("screen"), "lost")
        self.assertEqual(times[0], times[1])
        self.assertEqual(game.value("ship").fields["lives"], 0)

    def test_snake_cannot_reverse(self):
        game = play(example("snake.vkd"), {0: "+left"}, frames=20, folder=self.folder)
        self.assertFalse(game.value("crashed"))
        self.assertEqual(game.value("direction"), {"x": 1, "y": 0})

    def test_coin_catcher(self):
        shutil.copytree(EXAMPLES / "coin_catcher", self.folder, dirs_exist_ok=True)
        source = (self.folder / "coin_catcher.vkd").read_text(encoding="utf-8")

        def follow(game):
            if not game.value("playing"):
                if game.value("lives") == 0:
                    game.close()
                game.mouse("click", 400, 300)
                return
            # Catch five coins, then nothing but bombs.
            wanted = "coin.png" if game.value("score") < 5 else "bomb.png"
            items = [item for item in game.value("falling") if item["file"] == wanted]
            if items:
                game.mouse("move", max(items, key=lambda item: item["y"])["x"] + 28, 300)

        game = play(source, frames=20_000, seed=2, each_frame=follow, folder=self.folder)
        self.assertEqual((game.errors, game.value("lives")), ([], 0))
        self.assertGreaterEqual(game.value("best"), 5)
        self.assertEqual((self.folder / "coin_catcher.save").read_text(), f"{game.value('best')}\n")


if __name__ == "__main__":
    unittest.main()

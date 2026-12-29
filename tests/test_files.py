"""Saving, loading and importing files."""

import json
import os
import re
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

from helpers import FolderTestCase, codes, output_of, play, run

from vokadra import __version__, vscode, windows
from vokadra.session import Session
from vokadra.tokens import KEYWORDS


class FileTests(FolderTestCase):
    def output_of(self, source):
        return output_of(source, folder=self.folder)

    def test_text(self):
        self.assertEqual(self.output_of(r"""
            echo(file_exists("notes/a.txt"))
            write_file("notes/a.txt", "one\ntwo é\n")
            append_file("notes/a.txt", "three")
            append_file("new.txt", "x")
            echo(split(read_file("notes/a.txt"), "\n"), read_file("new.txt"), file_exists("notes/a.txt"))
            write_file("new.txt", "")
            echo(len(read_file("new.txt")), file_exists("notes"))
        """), 'false\n["one", "two é", "three"] x true\n0 false\n')
        self.assertEqual((self.folder / "notes" / "a.txt").read_bytes(), "one\ntwo é\nthree".encode())
        self.assertEqual(sorted(os.listdir(self.folder)), ["new.txt", "notes"])  # nothing left over

    def test_windows_text(self):
        (self.folder / "a.txt").write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\n")
        self.assertEqual(self.output_of(r'echo(split(read_file("a.txt"), "\n"))'), '["one", "two", ""]\n')

    def test_save_and_load(self):
        self.assertEqual(self.output_of("""
            echo(load("game.save", "nothing"))
            let game = {"level": 3, "items": ["key", null, 1.5, true]}
            save("game.save", game)
            echo(load("game.save") == game, load("game.save", 0).level)
        """), "nothing\ntrue 3\n")

    def test_a_failed_save_keeps_the_old_file(self):
        self.assertEqual(self.output_of("""
            save("a", 1)
            try { save("a", [echo]) } catch e { echo(e.message) }
            echo(load("a"))
        """), "save() cannot store a function.\n1\n")
        with mock.patch("os.fsync", side_effect=OSError(28, "No space left")):
            self.assertEqual(codes('save("a", 2)', self.folder), ["VKR019"])
        self.assertEqual(self.output_of('echo(load("a"))'), "1\n")

    def test_replacing_a_file_that_is_briefly_locked(self):
        with mock.patch("os.replace", side_effect=PermissionError):
            self.output_of('save("a", 1)\nsave("a", 2)')
        self.assertEqual(self.output_of('echo(load("a"))'), "2\n")
        self.assertEqual(os.listdir(self.folder), ["a"])

    def test_errors(self):
        (self.folder / "folder").mkdir()
        (self.folder / "picture.png").write_bytes(b"\x89PNG\xff")
        (self.folder / "broken.save").write_text('{"a": ')
        for source, code in {
            'read_file("nope.txt")': "VKR019", 'read_file("no/pe.txt")': "VKR019", 'read_file("folder")': "VKR019",
            'read_file("picture.png")': "VKR019", 'write_file("folder", "x")': "VKR019",
            'write_file("picture.png/x", "x")': "VKR019", 'load("nope")': "VKR019", 'load("broken.save", 1)': "VKR019",
            'read_file("")': "VKR006", 'read_file("a\\u{0}b")': "VKR006", "read_file(1)": "VKR006",
            'write_file("a", 1)': "VKR006", 'save("a", save)': "VKR006",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(codes(source, self.folder), [code])

    def test_files_stay_in_the_folder(self):
        program = self.folder / "program"
        program.mkdir()
        secret = self.folder / "secret.txt"
        secret.write_text("secret")
        absolute = secret.as_posix()
        for source in (
            'read_file("../secret.txt")', f'read_file("{absolute}")', 'write_file("../evil.txt", "x")',
            'append_file("../evil.txt", "x")', 'save("../evil.save", 1)', 'load("../secret.txt", 1)',
            'file_exists("../secret.txt")', f'write_file("{absolute}", "x")',
        ):
            with self.subTest(source=source):
                self.assertEqual(codes(source, program), ["VKR019"])
        self.assertFalse((self.folder / "evil.txt").exists())
        self.assertEqual(secret.read_text(), "secret")
        # ".." that stays inside the folder is fine.
        self.assertEqual(output_of('write_file("sub/../ok.txt", "x")\necho(read_file("ok.txt"))', folder=program), "x\n")
        # A symbolic link inside the folder that points outside it is not followed.
        try:
            (program / "link.txt").symlink_to(secret)
        except OSError:
            self.skipTest("symbolic links are not available here")
        self.assertEqual(codes('read_file("link.txt")', program), ["VKR019"])
        # load() with a default still rejects a folder, but gives the default for a missing file.
        (program / "folder").mkdir()
        self.assertEqual(codes('load("folder", 1)', program), ["VKR019"])
        self.assertEqual(output_of('echo(load("missing", 42))', folder=program), "42\n")

    def test_suggestion(self):
        (self.folder / "scores.txt").write_text("1")
        self.assertEqual(run('read_file("score.txt")', folder=self.folder)[1][0].hint, 'Did you mean "scores.txt"?')

    def test_programs_can_reuse_the_names(self):
        self.assertEqual(self.output_of("fn save(x) { echo(x) }\nlet load = 2\nsave(load)"), "2\n")


class ImportTests(FolderTestCase):
    def test_using_a_file(self):
        self.write(shapes="""
            const SIDES = {"square": 4}
            let calls = 0
            fn area(width, height) {
                calls += 1
                return multiply(width, height)
            }
            fn multiply(a, b) { return a * b }
            fn main() { echo("never") }
            echo("loading")
        """)
        self.assertEqual(output_of("""
            import shapes
            let calls = "mine"
            echo(shapes.area(2, 3), shapes.area(1, 1), shapes.calls, calls)
            shapes.SIDES.triangle = 3
            echo(shapes.SIDES)
            let area = shapes.area
            fn main() { echo(area(4, 4)) }
        """, folder=self.folder), 'loading\n6 1 2 mine\n{"square": 4, "triangle": 3}\n16\n')

    def test_each_file_runs_once(self):
        self.write(a="import c\necho(\"a\")", b="import c\nimport a\necho(\"b\", c.n)", c="let n = 7\necho(\"c\")")
        self.assertEqual(output_of('import a\nimport b\necho("main")', folder=self.folder), "c\na\nb 7\nmain\n")

    def test_errors(self):
        self.write(ok="let a = 1\nfn f() {}", outer="import ok\nlet b = 1", bad="let x = ", wrong="echo(y)",
                   one="import two", two="import one", me="import test", crash="echo(1 / 0)")
        for source, code in {
            "import nope": "VKI001", "import OK": "VKI001", "import test": "VKI002", "import one": "VKI002",
            "import me": "VKI002", "let a = 1\nimport ok": "VKI003", "fn f() {\nimport ok\n}": "VKI003",
            "import ok\necho(ok.b)": "VKI004", "import outer\necho(outer.ok)": "VKI004", "import ok\nok.g()": "VKI004",
            "import ok\necho(ok)": "VKI005", "import ok\nok()": "VKI005", "import ok\nok = 1": "VKI005",
            "import ok\nok.a = 2": "VKI005", "import ok\nok.a += 2": "VKI005", 'import ok\necho(ok["a"])': "VKI005",
            "import ok\nimport ok": "VKS002", "import ok\nlet ok = 1": "VKS002",
            'import "ok"': "VKP002", "import ok.vkd": "VKP002", "import": "VKP002", "import class": "VKP002",
            "import bad": "VKP001", "import wrong": "VKS001", "import crash": "VKR001",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(codes(source, self.folder), [code])

    def test_errors_name_the_file(self):
        self.write(tools="fn half(n) {\n    return n / 0\n}")
        error = run("import tools\n\ntools.half(1)", folder=self.folder)[1][0].render()
        self.assertIn("File: tools.vkd\nLine: 2", error)
        self.assertIn("half() called at test.vkd:3", error)
        self.assertEqual(output_of("import tools\ntry { tools.half(1) } catch e { echo(e.file, e.line) }",
                                   folder=self.folder), "tools.vkd 2\n")

    def test_the_name_can_be_replaced_in_an_inner_scope(self):
        self.write(ok="let a = 1")
        self.assertEqual(output_of('import ok\nfn f(ok) { return ok.a }\necho(f({"a": 5}), ok.a)', folder=self.folder),
                         "5 1\n")

    def test_window_opened_by_an_imported_file(self):
        self.write(screen="window(50, 50)\nfn draw(x) { background(x) }")
        game = play('import screen\nlet n = 0\nfn update() { n += 1 }\nfn draw() { screen.draw("red") }',
                    frames=3, folder=self.folder)
        self.assertEqual((game.errors, game.value("n")), ([], 3))
        self.assertEqual(codes("import screen\nfn draw(x) {}", self.folder), ["VKS008"])

    def test_in_the_shell(self):
        output = []
        session = Session(output.append, folder=self.folder)
        self.write(tools="fail(\"not yet\")")
        self.assertEqual(session.enter("import tools\n")[1][0].code, "VKR018")
        self.assertEqual(session.enter("tools\n")[1][0].code, "VKS001")
        self.write(tools="let n = 3")
        self.assertEqual(session.enter("import tools\n")[1], [])
        self.assertEqual(session.enter("tools.n\n"), (3, []))
        self.assertEqual(session.enter("let tools = 1 / 0\n")[1][0].code, "VKR001")
        self.assertEqual(session.enter("tools.n\n"), (3, []))
        self.assertEqual(session.enter("let tools = 1\n")[1], [])
        self.assertEqual(session.enter("tools\n"), (1, []))

    def test_subdirectory_imports(self):
        enemies = self.folder / "enemies"
        enemies.mkdir()
        (enemies / "boss.vkd").write_text('fn roar() { return "ROAR" }\n', encoding="utf-8")
        (enemies / "loop.vkd").write_text("import enemies/loop\n", encoding="utf-8")
        nested = self.folder / "world" / "levels"
        nested.mkdir(parents=True)
        (nested / "one.vkd").write_text('let title = "Forest"\n', encoding="utf-8")
        self.assertEqual(
            output_of("import enemies/boss\nimport world/levels/one\necho(boss.roar(), one.title)", folder=self.folder),
            "ROAR Forest\n",
        )
        for source, code in {
            "import missing/boss": "VKI001",
            "import Enemies/boss": "VKI001",
            "import enemies/Boss": "VKI001",
            "import enemies/loop": "VKI002",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(codes(source, self.folder), [code])
        typo = run("import enemies/bos", folder=self.folder)[1][0]
        self.assertEqual(typo.code, "VKI001")
        self.assertIn("enemies/boss", typo.hint)
        other = self.folder / "allies"
        other.mkdir()
        (other / "boss.vkd").write_text("let hp = 10\n", encoding="utf-8")
        self.assertEqual(codes("import enemies/boss\nimport allies/boss", self.folder), ["VKS002"])

    def test_symlink_leading_outside_is_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as outside:
            secret = Path(outside) / "peek.vkd"
            secret.write_text('let n = 99\n', encoding="utf-8")
            try:
                (self.folder / "peek.vkd").symlink_to(secret)
                (self.folder / "real.vkd").write_text('let n = 3\n', encoding="utf-8")
                (self.folder / "alias.vkd").symlink_to(self.folder / "real.vkd")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            self.assertEqual(codes("import peek", self.folder), ["VKI001"])
            self.assertEqual(output_of("import alias\necho(alias.n)", folder=self.folder), "3\n")


class VSCodeTests(FolderTestCase):
    def test_package(self):
        path = Path(self.folder) / "vokadra.vsix"
        vscode.pack(path)
        with zipfile.ZipFile(path) as file:
            package = json.loads(file.read("extension/package.json"))
            for name in ("[Content_Types].xml", "extension.vsixmanifest"):
                ElementTree.fromstring(file.read(name))
            self.assertIn("extension/icon.png", file.namelist())
        self.assertEqual(package["version"], __version__)

    def test_colors_know_every_word(self):
        rules = json.loads((vscode.EXTENSION / "vokadra.tmLanguage.json").read_text())["repository"]
        words = {word for rule in rules.values() for part in rule.get("patterns", [rule])
                 for word in re.findall(r"\w+", re.sub(r"\\\w", " ", part.get("match", "")))}
        self.assertLessEqual({*KEYWORDS, *Session().loader.builtins}, words)

    def test_failed_install_is_not_an_error(self):
        self.assertFalse(vscode.install(Path(self.folder) / "missing"))


class FakeRegistry:
    """Just enough of winreg to hold one value."""
    HKEY_CURRENT_USER = KEY_READ = KEY_WRITE = 0
    REG_EXPAND_SZ, REG_SZ = 2, 1

    def __init__(self, path):
        self.value = path

    def CreateKeyEx(self, *_, **__):
        return mock.MagicMock()

    def QueryValueEx(self, key, name):
        if self.value is None:
            raise FileNotFoundError
        return self.value, self.REG_EXPAND_SZ

    def SetValueEx(self, key, name, _, kind, value):
        assert kind == self.REG_EXPAND_SZ
        self.value = value


class WindowsPathTests(unittest.TestCase):
    BIN = r"C:\Users\Me\VOKADRA\bin"

    def change(self, old, **change):
        with mock.patch.object(windows, "winreg", FakeRegistry(old)) as registry:
            windows._change_path(**change)
            return registry.value

    def test_adding(self):
        self.assertEqual(self.change(None, add=self.BIN), self.BIN)
        self.assertEqual(self.change("", add=self.BIN), self.BIN)
        self.assertEqual(self.change(r"%A%\x;C:\b;", add=self.BIN), rf"%A%\x;C:\b;{self.BIN}")
        for already in (rf"C:\b;{self.BIN};C:\c;", rf"{self.BIN.upper()}\;C:\b"):
            self.assertEqual(self.change(already, add=self.BIN), already)

    def test_removing(self):
        self.assertEqual(self.change(rf"C:\b;{self.BIN};C:\c;", remove=self.BIN), r"C:\b;C:\c;")
        self.assertEqual(self.change(r"C:\b;;C:\c", remove=self.BIN), r"C:\b;;C:\c")



class WindowsLineEndingTests(unittest.TestCase):
    def test_windows_line_endings_are_normalized_to_lf(self):
        import os
        import sys

        from vokadra import files

        script = (
            "import sys; "
            "sys.stdout.buffer.write(b'one\\r\\ntwo\\rthree\\n'); "
            "sys.stderr.buffer.write(b'bad\\r\\nnews\\r')"
        )
        code, stdout, stderr, timed_out, too_much = files._run_bounded(
            [sys.executable, "-c", script], dict(os.environ)
        )
        self.assertEqual(code, 0)
        self.assertFalse(too_much)
        self.assertFalse(timed_out)
        self.assertEqual(stdout, "one\ntwo\nthree\n")
        self.assertEqual(stderr, "bad\nnews\n")
        self.assertNotIn("\r", stdout)
        self.assertNotIn("\r", stderr)

if __name__ == "__main__":
    unittest.main()


class RunProgramTests(FolderTestCase):
    def write_child(self, name, source):
        (Path(self.folder) / name).write_text(source, encoding="utf-8")

    def output_of(self, source):
        return output_of(source, folder=self.folder)

    def test_runs_a_good_program_and_returns_its_output(self):
        self.write_child("child.vkd", 'echo("hi from child")\necho(6 * 7)\n')
        out = self.output_of('let result = run_program("child.vkd")\n'
                             'echo(result.ok)\necho(result.output)\n'
                             'echo(result.error == "")')
        self.assertEqual(out, "true\nhi from child\n42\n\ntrue\n")

    def test_broken_program_returns_ok_false_with_error_text(self):
        self.write_child("broken.vkd", 'echo("before")\necho(missing_name)\n')
        out = self.output_of('let result = run_program("broken.vkd")\n'
                             'echo(result.ok)\necho(result.error)\n'
                             'echo("caller still alive")')
        self.assertTrue(out.startswith("false\n"), out)
        self.assertIn("missing_name", out)
        self.assertTrue(out.endswith("caller still alive\n"), out)

    def test_path_escape_is_refused(self):
        outside = Path(self.folder).parent / "outside.vkd"
        outside.write_text('echo("secret")\n', encoding="utf-8")
        self.addCleanup(outside.unlink, missing_ok=True)
        for name in ("../outside.vkd", str(outside).replace(chr(92), "/")):
            with self.subTest(name=name):
                source = f'let r = run_program("{name}")\n'
                out = self.output_of(source + 'echo(r.ok)\necho(r.output)\necho(r.error)')
                self.assertTrue(out.startswith("false\n\n"), out)
                self.assertNotIn("secret", out)
                self.assertIn("outside", out)

    def test_output_limit_stops_a_loud_program_with_kind_error(self):
        from vokadra import files

        self.write_child("loud.vkd", 'echo("0123456789")\n' * 20)
        old = files.RUN_PROGRAM_OUTPUT_LIMIT
        files.RUN_PROGRAM_OUTPUT_LIMIT = 64
        try:
            out = self.output_of('let r = run_program("loud.vkd")\n'
                                 'echo(r.ok)\necho(r.output)\necho(r.error)')
        finally:
            files.RUN_PROGRAM_OUTPUT_LIMIT = old
        self.assertTrue(out.startswith("false\n"), out)
        self.assertIn("printed more than the limit of 64 bytes", out)
        self.assertIn("write_file()", out)
        # Kept output is bounded too: all 20 lines would be 220 characters.
        self.assertLess(len(out), 400)

    def test_endless_loop_is_stopped_by_the_timeout(self):
        from vokadra import files
        self.write_child("loop.vkd", "while true { }\n")
        old = files.RUN_PROGRAM_TIMEOUT
        files.RUN_PROGRAM_TIMEOUT = 1
        try:
            out = self.output_of('let r = run_program("loop.vkd")\n'
                                 'echo(r.ok)\necho(r.error)')
        finally:
            files.RUN_PROGRAM_TIMEOUT = old
        self.assertTrue(out.startswith("false\n"), out)
        self.assertIn("endless loop", out)

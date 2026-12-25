import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from vokadra.native import core

EXAMPLES = Path(__file__).parent.parent / "examples"


def vokadra(*args, stdin=""):
    return subprocess.run([sys.executable, "-m", "vokadra", *map(str, args)], input=stdin,
                          capture_output=True, encoding="utf-8", timeout=60,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


class CliTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def write(self, content):
        path = self.folder / "main.vkd"
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def test_run(self):
        result = vokadra("run", EXAMPLES / "hello.vkd")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "VOKADRA ONLINE\n30\n", ""))

    def test_error_layout(self):
        path = self.write("let result = 10 / 0\n")
        result = vokadra("run", path)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, f"""\
VOKADRA Runtime Error [VKR001]

Division by zero.

File: {path}
Line: 1
Column: 14

1 | let result = 10 / 0
                 ^^^^^^

Execution terminated.
""")

    def test_check_does_not_run(self):
        result = vokadra("check", self.write('echo("ran")'))
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("ran", result.stdout.replace("main.vkd", ""))
        self.assertEqual(vokadra("check", self.write("echo(x)")).returncode, 1)

    def test_files_are_beside_the_program_not_the_terminal(self):
        (self.folder / "tool.vkd").write_text("let n = 5")
        path = self.write('import tool\nsave("n.save", tool.n)\necho(load("n.save"))')
        self.assertEqual(vokadra("run", path).stdout, "5\n")
        self.assertEqual((self.folder / "n.save").read_text(), "5\n")
        self.assertEqual(vokadra("check", path).returncode, 0)
        self.write("import nope")
        self.assertEqual(vokadra("check", path).returncode, 1)

    def test_open(self):
        result = vokadra("open", self.write('echo("hi")'), stdin="\n")
        self.assertEqual((result.returncode, result.stdout), (0, "hi\n\nPress Enter to close this window."))
        result = vokadra("open", self.write("echo(1 / 0)"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Press Enter", result.stdout)
        self.assertIn("VKR001", result.stderr)

    def test_open_inside_a_zip(self):
        for name, inside in (("e45-1_game.zip.6f3/VOKADRA", True), ("game.ZIP", True), ("my.zipper", False)):
            folder = Path(tempfile.gettempdir()) / name
            self.addCleanup(shutil.rmtree, Path(tempfile.gettempdir()) / name.split("/")[0], True)
            folder.mkdir(parents=True)
            program = folder / "game.vkd"
            for source, advice in (("import buttons", inside), ('echo(read_file("a.txt"))', inside),
                                   ('echo("ran")', False), ("echo(1 / 0)", False)):
                program.write_text(source)
                result = vokadra("open", str(program), stdin="\n")
                self.assertEqual("Extract All" in result.stderr, advice, (name, source))

    def test_version(self):
        self.assertEqual(vokadra("version").stdout, f"VOKADRA 0.10.0 ({'compiled core' if core else 'plain Python'})\n")

    def test_missing_file(self):
        result = vokadra("run", self.folder / "nope.vkd")
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)

    def test_encodings(self):
        self.assertEqual(vokadra("run", self.write(b'\xef\xbb\xbfecho("caf\xc3\xa9")\r\n')).stdout, "café\n")
        result = vokadra("run", self.write(b'// fine\necho("\xff")'))
        self.assertEqual(result.returncode, 1)
        self.assertIn("VKL005", result.stderr)
        self.assertIn("Line: 2\nColumn: 7", result.stderr)

    def test_guessing_game(self):
        result = vokadra("run", EXAMPLES / "guess.vkd", stdin="50\n20\n37\n")
        self.assertIn("Got it in 3 tries", result.stdout)


class ReplTests(unittest.TestCase):
    def repl(self, *lines):
        result = vokadra("repl", stdin="\n".join((*lines, "exit")) + "\n")
        self.assertEqual(result.returncode, 0)
        shown = result.stdout.split("Type exit to leave.\n\n")[1]
        return shown.replace(">>> ", "").replace("... ", "").splitlines(), result.stderr

    def test_values_and_state(self):
        self.assertEqual(self.repl("let x = 10", "echo(x * 2)", "x + 1", '"hi"'), (["20", "11", '"hi"'], ""))

    def test_collections(self):
        self.assertEqual(self.repl("let a = [", "1,", '"x"]', "a", '{"k": a}', "a[0]"),
                         (['[1, "x"]', '{"k": [1, "x"]}', "1"], ""))

    def test_multiline_function(self):
        self.assertEqual(self.repl("fn twice(n) {", "", "  return n * 2", "}", "twice(4)"), (["8"], ""))

    def test_failed_entries_leave_state_alone(self):
        output, errors = self.repl("let x = 5", "let x = 1 / 0", "x", "let y = 1 / 0", "y", "let y = 2", "y")
        self.assertEqual(output, ["5", "2"])
        self.assertIn("'y' is not defined", errors)

    def test_failed_multiline_entry_leaves_state_alone(self):
        output, errors = self.repl(
            "let x = 5", "try {", "x = 1", "echo(1 / 0)", "} catch e {", 'fail("boom")', "}", "x")
        self.assertEqual(output, ["5"])
        self.assertIn("VKR018", errors)

    def test_failed_window_does_not_change_following_entries(self):
        output, errors = self.repl("window(10, 10)", "fn draw(x) { echo(x) }")
        self.assertEqual(output, [])
        self.assertIn("VKR015", errors)
        self.assertNotIn("VKS008", errors)

    def test_error_quotes_the_entry_that_defined_the_function(self):
        _, errors = self.repl("fn f() { return 1 / 0 }", "f()")
        self.assertIn("1 | fn f() { return 1 / 0 }", errors)
        self.assertIn("f() called at <entry 2>:1", errors)

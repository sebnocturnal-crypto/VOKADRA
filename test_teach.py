"""teach(), taught AIs and `vokadra teach`, without the real downloads."""

import contextlib
import hashlib
import io
import subprocess
import sys
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from vokadra import teach, teach_setup
from vokadra.session import Session

from helpers import FolderTestCase, play

EXAMPLES = '[["a", "1"], ["b", "2"], ["c", "3"], ["d", "4"], ["e", "5"]]'
TEACH = f'teach("bot.brain", {EXAMPLES})\n'


def start_fake(folder):
    return subprocess.Popen([sys.executable, str(Path(__file__).with_name("fake_teacher.py"))],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")


class TeachTests(FolderTestCase):
    def setUp(self):
        super().setUp()
        self.started = mock.Mock(side_effect=start_fake)
        for name, value in {"start_teacher": self.started, "tools_are_ready": lambda: True}.items():
            patch = mock.patch.object(teach, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_here(self, source):
        output = []
        errors = Session(output.append, folder=self.folder).run(source)
        return "".join(output), errors

    def error(self, source):
        output, errors = self.run_here(source)
        self.assertEqual(len(errors), 1, output)
        return errors[0]

    def test_teach_and_ask(self):
        output, errors = self.run_here(TEACH + '''
            let chat = new_chat("Be kind", "bot.brain")
            echo(ask(chat, "hello"))
            ask(chat, "again", write)
            echo()
            echo(len(chat.messages))''')
        self.assertEqual(errors, [])
        self.assertEqual(output, "Teaching bot.brain... 10% 20% 30% 40% 50% 60% done!\n2 hello\n4 again\n4\n")

    def test_same_examples_are_not_taught_again(self):
        self.assertIn("done!", self.run_here(TEACH)[0])
        self.assertEqual(self.run_here(TEACH), ("", []))
        self.assertEqual(self.started.call_count, 1)
        self.assertIn("done!", self.run_here(TEACH.replace("1", "one"))[0])

    def test_progress(self):
        output, errors = self.run_here(f'let all = []\nfn show(n) {{ push(all, n) }}\n'
                                       f'teach("sub/bot.brain", {EXAMPLES}, show)\necho(all[0], all[1], all[len(all) - 1])')
        self.assertEqual((output, errors), ("0 5 100\n", []))

    def test_draw_keeps_running(self):
        game = play(f'''
            window(100, 100)
            let last = -1
            let busy = ""
            fn show(n) {{ last = n }}
            fn update() {{ if last < 0 {{ teach("{(self.folder / "bot.brain").as_posix()}", {EXAMPLES}, show) }} }}
            fn draw() {{
                if last == -1 {{
                    try {{ teach("{(self.folder / "other.brain").as_posix()}", {EXAMPLES}) }} catch e {{ busy = e.message }}
                }}
            }}''', {}, frames=3)
        self.assertEqual((game.errors, game.value("last")), ([], 100))
        self.assertIn("busy", game.value("busy"))

    def test_bad_examples(self):
        for examples, message in {
            '"x"': "array", "[]": "at least 5", "[5]": "Example 1", '[["a"]]': "Example 1", '[["a", "b"], ["c", 5]]': "Example 2",
            '[["a", " "]]': "The answer in example 1 is empty", f'[["{"x" * 1001}", "b"]]': "The question in example 1 is longer",
        }.items():
            with self.subTest(examples=examples):
                self.assertIn(message, self.error(f'teach("bot.brain", {examples})').message)
        self.assertIn("1 parameter", self.error(f'fn f() {{}}\nteach("bot.brain", {EXAMPLES}, f)').message)
        self.assertFalse(self.started.called)

    def test_names(self):
        self.assertIn(".brain", self.error(f'teach("bot", {EXAMPLES})').message)
        (self.folder / "mine.brain").write_text("my diary")
        self.assertIn("not a taught AI", self.error(f'teach("mine.brain", {EXAMPLES})').message)
        self.assertEqual((self.folder / "mine.brain").read_text(), "my diary")
        self.assertIn("not a taught AI", self.error('ask(new_chat("", "mine.brain"), "x")').message)
        self.assertIn("no taught AI", self.error('ask(new_chat("", "none.brain"), "x")').message)

    def test_made_by_another_version(self):
        self.run_here(TEACH)
        with mock.patch.object(teach, "VERSION", 2):
            self.assertIn("different version", self.error('ask(new_chat("", "bot.brain"), "x")').message)
            self.assertIn("done!", self.run_here(TEACH)[0])

    def test_problems(self):
        output, errors = self.run_here(TEACH + '''
            let chat = new_chat("", "bot.brain")
            fn say(word) {
                try { echo(ask(chat, word)) } catch e { echo(e.code, e.message) }
            }
            say("problem")
            say("crash")
            say("fine")''')
        self.assertEqual(errors, [])
        self.assertIn("VKR017 It broke.\nVKR017 The taught AI stopped unexpectedly.\n1 fine\n", output)

    def test_error_while_teaching_stops_the_work(self):
        source = f'fn show(n) {{ fail("enough") }}\nteach("bot.brain", {EXAMPLES.replace(chr(34) + "a", chr(34) + "slow")}, show)'
        self.assertEqual(self.error(source).code, "VKR018")
        self.assertFalse((self.folder / "bot.brain").exists())

    def test_not_set_up(self):
        with mock.patch.object(teach, "tools_are_ready", lambda: False):
            output, [error] = self.run_here(TEACH)
        self.assertEqual(output, "")
        self.assertEqual((error.code, error.hint), ("VKR017", teach.SETUP_HINT))


DATA = bytes(range(256)) * 4000


class Handler(BaseHTTPRequestHandler):
    drops = 0
    ranges = []

    def do_GET(self):
        wanted = self.headers.get("Range")
        self.ranges.append(wanted)
        if self.path == "/moved/model":  # like the real site, which sends downloads to another one
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/model")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        start = int(wanted[6:-1]) if wanted else 0
        self.send_response(206 if wanted else 200)
        self.send_header("Content-Length", str(len(DATA) - start))
        self.end_headers()
        data = DATA[start:]
        if Handler.drops:
            Handler.drops -= 1
            data = data[:300_000]
        self.wfile.write(data)

    def log_message(self, *_):
        pass


class SetupTests(FolderTestCase):
    def setUp(self):
        super().setUp()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Handler.drops, Handler.ranges = 0, []
        self.files = {"model": (len(DATA), hashlib.sha256(DATA).hexdigest())}
        for name, value in {"MODEL_ADDRESS": f"http://127.0.0.1:{server.server_port}/moved/", "MODEL_FILES": self.files,
                            "tools_folder": lambda: self.folder / "teach", "_get_tools": lambda folder: None,
                            "start_teacher": start_fake, "SPACE": 1}.items():
            patch = mock.patch.object(teach_setup, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(teach_setup.time, "sleep")
        patch.start()
        self.addCleanup(patch.stop)

    def set_up(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            worked = teach_setup.setup()
        return worked, output.getvalue()

    def test_downloads_once_and_continues_after_drops(self):
        Handler.drops = 2
        worked, output = self.set_up()
        self.assertTrue(worked, output)
        self.assertIn("The small AI says: 1 Say hello", output)
        self.assertEqual((self.folder / "teach" / "model" / "model").read_bytes(), DATA)
        self.assertEqual(Handler.ranges, [None, None, *["bytes=300000-"] * 2, *["bytes=600000-"] * 2])
        self.assertIn("ready to teach", self.set_up()[1])
        self.assertEqual(len(Handler.ranges), 6)

    def test_damaged_download(self):
        self.files["model"] = (len(DATA), "0" * 64)
        worked, output = self.set_up()
        self.assertFalse(worked)
        self.assertIn("damaged", output)
        self.assertEqual(list((self.folder / "teach" / "model").iterdir()), [])

    def test_same_size_model_damage_is_detected(self):
        folder = self.folder / "model"
        folder.mkdir()
        path = folder / "model"
        path.write_bytes(DATA)
        with mock.patch.object(teach_setup, "MODEL_FILES", {"model": (len(DATA), hashlib.sha256(DATA).hexdigest())}):
            self.assertTrue(teach_setup._model_is_complete(folder))
            path.write_bytes(b"x" * len(DATA))
            self.assertFalse(teach_setup._model_is_complete(folder))

    def test_tool_marker_does_not_hide_missing_packages(self):
        folder = self.folder / "teach"
        tools = folder / "tools"
        tools.mkdir(parents=True)
        wanted = " ".join((*teach_setup.PACKAGES, teach_setup.WINDOWS_PARTS_FILE[1], teach.tools_id()))
        (tools / "complete.txt").write_text(wanted, encoding="utf-8")
        self.assertFalse(teach_setup._tools_are_complete(folder))
        for name in teach_setup.TOOL_DIRECTORIES:
            (tools / name).mkdir()
        self.assertTrue(teach_setup._tools_are_complete(folder))

    def test_ready_marker_is_smoke_tested(self):
        folder = self.folder / "teach"
        (folder / "model").mkdir(parents=True)
        (folder / "model" / "model").write_bytes(DATA)
        (folder / "ready.txt").write_text(teach.tools_id(), encoding="utf-8")
        with mock.patch.object(teach_setup, "_try", side_effect=teach_setup.Stop("missing tools")):
            worked, output = self.set_up()
        self.assertFalse(worked)
        self.assertIn("Getting PyTorch", output)

    def test_no_connection(self):
        with mock.patch.object(teach_setup, "MODEL_ADDRESS", "http://127.0.0.1:9/"):
            worked, output = self.set_up()
        self.assertFalse(worked)
        self.assertIn("connection", output)

    def test_windows_parts(self):
        package = io.BytesIO()
        with zipfile.ZipFile(package, "w") as files:
            for name in ("a.dll", "data/a.dll", "x/data/Scripts/a.dll", "data/Scripts/b.dll"):
                files.writestr(name, name)
        data = package.getvalue()
        with (mock.patch(f"{__name__}.DATA", data), mock.patch.multiple(
                teach_setup, WINDOWS_PARTS=("a.dll",), WINDOWS_PARTS_ADDRESS=teach_setup.MODEL_ADDRESS + "model",
                WINDOWS_PARTS_FILE=(len(data), hashlib.sha256(data).hexdigest()))):
            teach_setup._add_windows_parts(self.folder)
        self.assertEqual({p.name: p.read_text() for p in self.folder.iterdir()}, {"a.dll": "x/data/Scripts/a.dll"})

    def test_no_space(self):
        with mock.patch.object(teach_setup, "SPACE", 10**18):
            self.assertIn("not enough free space", self.set_up()[1])

    def test_new_python_needs_new_tools(self):
        self.assertTrue(self.set_up()[0])
        self.assertTrue(teach.tools_are_ready(self.folder / "teach"))
        with mock.patch.object(teach, "tools_id", lambda: "other"):
            self.assertFalse(teach.tools_are_ready(self.folder / "teach"))


if __name__ == "__main__":
    unittest.main()

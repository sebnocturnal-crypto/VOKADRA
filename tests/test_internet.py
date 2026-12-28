"""fetch(), JSON, ask() and `vokadra ai`, tried against a small server on this computer."""

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar
from unittest import mock

from helpers import codes, output_of, play, run

from vokadra import ai, ai_setup
from vokadra import web as web_module
from vokadra.web import Web

EXAMPLES = Path(__file__).parent.parent / "examples"


class Handler(BaseHTTPRequestHandler):
    requests: ClassVar[list] = []  # (method, path, headers, body)
    replies: ClassVar[list] = []  # what the AI says next: a list of pieces, or (status, body)

    def handle_request(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
        self.requests.append((self.command, self.path, dict(self.headers.items()), body))
        path = self.path.partition("?")[0]
        if path == "/v1/chat/completions":
            reply = self.replies.pop(0)
            if type(reply) is tuple:
                self.send(*reply)
            else:
                parts = [json.dumps({"choices": [{"delta": {"content": piece}}]}) for piece in reply]
                if None in reply:  # the connection drops
                    parts = parts[:reply.index(None)]
                lines = [": comment", 'data: {"choices": []}', *("data: " + part for part in parts),
                         *(("",) if None in reply else ('data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}', "data: [DONE]"))]
                self.send(200, "\n\n".join(lines) + "\n\n", "text/event-stream")
        elif path == "/v1/models":
            self.send(200, '{"data": [{"id": "models/small"}, {"id": "big"}]}')
        elif path == "/echo":
            self.send(200, body)
        elif path == "/latin":
            self.send(200, "caf\u00e9".encode("latin-1"), "text/plain; charset=latin-1")
        elif path == "/moved":
            self.send(302, "", location=f"http://localhost:{self.server.server_port}/there")
        elif path == "/to-file":
            self.send(302, "", location="file:///etc/passwd")
        elif path == "/big":
            self.send(200, "x" * 10_000_001)
        elif path == "/broken":
            self.send(200, "x", length=100)
        elif path == "/missing":
            self.send(404, '{"error": {"message": "No such thing"}}')
        else:
            self.send(200, "hello")

    do_GET = do_POST = do_DELETE = handle_request

    def send(self, status, body, kind="application/json", location=None, length=None):
        body = body if type(body) is bytes else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length or len(body)))
        if location:
            self.send_header("Location", location)
        self.end_headers()
        try:
            self.wfile.write(body)
        except ConnectionError:
            pass

    def log_message(self, *_):
        pass


class ServerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.requests.clear()
        Handler.replies.clear()
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        settings = {"HOME": home.name, "USERPROFILE": home.name, "APPDATA": home.name,
                    "VOKADRA_AI_URL": self.url + "/v1", "VOKADRA_AI_KEY": "secret-key", "VOKADRA_AI_MODEL": "small"}
        patch = mock.patch.dict(os.environ, settings)
        patch.start()
        self.addCleanup(patch.stop)

    def error_of(self, source):
        _, errors = run(source)
        self.assertEqual(len(errors), 1)
        return errors[0]


class FetchTests(ServerTestCase):
    def test_reading(self):
        self.assertEqual(output_of(f'echo(fetch("{self.url}/"))'), "hello\n")
        self.assertEqual(output_of(f'echo(fetch("{self.url}/latin"))'), "caf\u00e9\n")

    def test_options(self):
        output = output_of(f"""
            echo(fetch("{self.url}/echo", {{
                "query": {{"city": "New York & more", "n": 5}},
                "headers": {{"X-Test": "yes"}},
                "body": {{"name": "Zoë"}}
            }}))
        """)
        self.assertEqual(output, '{"name": "Zoë"}\n')
        method, path, headers, _ = Handler.requests[0]
        self.assertEqual((method, path), ("POST", "/echo?city=New+York+%26+more&n=5"))
        self.assertEqual((headers["X-Test"], headers["Content-Type"]), ("yes", "application/json"))

    def test_method(self):
        output_of(f'fetch("{self.url}/", {{"method": "DELETE"}})')
        self.assertEqual(Handler.requests[0][0], "DELETE")

    def test_spaces_and_accents_in_the_address(self):
        output_of(f'fetch("{self.url}/a b/é%20")')
        self.assertEqual(Handler.requests[0][1], "/a%20b/%C3%A9%20")

    def test_keys_are_not_sent_on_to_another_site(self):
        output_of(f'fetch("{self.url}/moved", {{"headers": {{"Authorization": "secret", "X-Key": "secret"}}}})')
        self.assertEqual([request[1] for request in Handler.requests], ["/moved", "/there"])
        self.assertIn("secret", str(Handler.requests[0][2]))
        self.assertNotIn("secret", str(Handler.requests[1][2]))

    def test_only_web_handlers_are_installed(self):
        # The opener must not gain file/FTP/data handlers that could turn a
        # redirect (or a future code path) into a local file read.
        handlers = {type(handler).__name__ for handler in web_module._opener().handlers}
        self.assertNotIn("FileHandler", handlers)
        self.assertNotIn("FTPHandler", handlers)
        self.assertNotIn("DataHandler", handlers)

    def test_errors(self):
        error = self.error_of(f'fetch("{self.url}/missing")')
        self.assertEqual((error.code, error.hint), ("VKR016", "It said: No such thing"))
        self.assertIn("404 Not Found", error.message)
        for source, code in {
            f'fetch("{self.url}/big")': "VKR016",
            f'fetch("{self.url}/broken")': "VKR016",
            f'fetch("{self.url}/to-file")': "VKR016",
            'fetch("http://127.0.0.1:1/")': "VKR016",
            'fetch("file:///etc/passwd")': "VKR006",
            'fetch("example.com")': "VKR006",
            'fetch("http://[bad")': "VKR006", 'fetch("http://127.0.0.1:0/")': "VKR006",
            "fetch(5)": "VKR006",
            f'fetch("{self.url}", {{"metod": "GET"}})': "VKR006",
            f'fetch("{self.url}", {{"method": "TRACE"}})': "VKR006",
            f'fetch("{self.url}", {{"method": []}})': "VKR006",
            f'fetch("{self.url}", {{"body": 5}})': "VKR006",
            f'fetch("{self.url}", {{"query": {{"a": []}}}})': "VKR006",
            f'fetch("{self.url}", {{"headers": {{"A": "x\\ny: z"}}}})': "VKR006",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(codes(source), [code])


class JsonTests(unittest.TestCase):
    def test_both_ways(self):
        source = r'''
            let data = parse_json(" {\"a\": [1, 2.5, true, null, \"\\u00e9\\n\"], \"b\": {}} ")
            echo(data.a[1] + 1, type(data.a[0]), data.b)
            echo(to_json(data))
            echo(parse_json(to_json(data)) == data)
        '''
        self.assertEqual(output_of(source), '3.5 integer {}\n{"a": [1, 2.5, true, null, "é\\n"], "b": {}}\ntrue\n')

    def test_half_characters_become_valid_text(self):
        self.assertEqual(output_of(r'echo(parse_json("[\"\\ud83d\\ude00 \\ud83d\"]"))'), '["\U0001f600 \ufffd"]\n')

    def test_errors(self):
        for source in ("parse_json(5)", 'parse_json("")', "parse_json(\"{'a': 1}\")", 'parse_json("NaN")',
                       "to_json(echo)", "to_json([1e308 * 10])", "let a = []\npush(a, a)\nto_json(a)",
                       'let s = "["\nfor i in range(20) {\n s += s\n}\nparse_json(s)'):
            with self.subTest(source=source):
                self.assertEqual(codes(source), ["VKR006"])


class AskTests(ServerTestCase):
    def sent(self):
        return json.loads(Handler.requests[-1][3])

    def test_one_question(self):
        Handler.replies.append(["Hel", "lo!"])
        self.assertEqual(output_of('echo(ask("Hi"))'), "Hello!\n")
        self.assertEqual(Handler.requests[0][2]["Authorization"], "Bearer secret-key")
        self.assertEqual(self.sent(), {"model": "small", "stream": True, "messages": [{"role": "user", "content": "Hi"}]})

    def test_a_chat_is_remembered(self):
        Handler.replies.extend([["Hello Seb"], ["Seb"]])
        output = output_of("""
            let chat = new_chat("Be kind.", "big")
            ask(chat, "I am Seb")
            echo(ask(chat, "Who am I?"))
            echo(len(chat.messages), chat.messages[3])
        """)
        self.assertEqual(output, 'Seb\n4 {"role": "assistant", "content": "Seb"}\n')
        self.assertEqual(self.sent()["model"], "big")
        self.assertEqual([(m["role"], m["content"]) for m in self.sent()["messages"]], [
            ("system", "Be kind."), ("user", "I am Seb"), ("assistant", "Hello Seb"), ("user", "Who am I?")])

    def test_callback_builtin_needs_one_parameter(self):
        # Checked before anything is sent, instead of crashing inside the host
        # when the first piece of the answer arrives.
        error = self.error_of('ask("Hi", push)')
        self.assertEqual(error.code, "VKR005")
        self.assertEqual(Handler.requests, [])

    def test_showing_the_answer_as_it_arrives(self):
        Handler.replies.extend([["a", "b", "c"]] * 2)
        self.assertEqual(output_of('fn show(piece) {\n echo(piece)\n}\nask(new_chat(), "x", show)\nask("x", write)'),
                         "a\nb\nc\nabc")

    def test_reply_sent_in_one_part(self):
        Handler.replies.append((200, '{"choices": [{"message": {"content": "all"}}]}'))
        self.assertEqual(output_of('echo(ask("x"))'), "all\n")

    def test_failed_questions_are_not_remembered(self):
        Handler.replies.extend([(500, ""), ["ok"]])
        self.assertEqual(output_of("""
            let chat = new_chat()
            try {
                ask(chat, "x")
            } catch error {
                echo(error.code, len(chat.messages))
            }
            echo(ask(chat, "x"), len(chat.messages))
        """), "VKR017 0\nok 2\n")

    def test_service_errors(self):
        said = '{"error": {"message": "Because. secret-key"}}'
        for reply, message in {
            (401, said): "did not accept your key",
            (400, "[" + said.replace("Because", "Bad API key") + "]"): "did not accept your key",
            (402, said): "more credit",
            (404, said): "refused the request (404)",
            (429, said): "limit for now",
            (503, "<html>"): "having trouble",
            (200, "<html>"): "does not understand",
            (200, '{"choices": [{"message": 5}]}'): "does not understand",
            (200, said): "stopped with an error",
            (200, '{"choices": [{"message": {"content": null}}]}'): "empty answer",
        }.items():
            with self.subTest(reply=reply):
                Handler.replies.append(reply)
                error = self.error_of('ask("x")')
                self.assertEqual(error.code, "VKR017")
                self.assertIn(message, error.message)
                self.assertNotIn("secret-key", str(error.hint))

    def test_answer_cut_short(self):
        Handler.replies.append(["Once upon", None])
        output, errors = run('ask("x", write)')
        self.assertEqual((output, errors[0].code), ("Once upon", "VKR017"))
        self.assertIn("lost partway", errors[0].message)

    def test_answer_that_ends_without_a_done_line(self):
        last = {"choices": [{"delta": {"content": "Hi"}, "finish_reason": "stop"}]}
        Handler.replies.append((200, f"data:{json.dumps(last)}\n\n", "text/event-stream"))
        self.assertEqual(output_of('echo(ask("x"))'), "Hi\n")

    def test_waiting_in_a_game(self):
        Handler.replies.append(["Go ", "left"])
        game = play("""
            window(100, 100)
            let advice = ""
            fn update() {
                if key_pressed("space") { advice = ask("What now?") }
            }
        """, {1: "+space"}, frames=4)
        self.assertEqual((game.errors, game.value("advice")), ([], "Go left"))

    WAITING = """
        window(100, 100)
        let shown = ""
        let drawn = []
        fn update() {
            if key_pressed("space") {
                try { ask("x", add) } catch { echo("caught") }
                echo(key_pressed("space"))
                shown += "."
            }
            if key_pressed("a") { shown += "a" }
        }
        fn add(piece) { shown += piece }
        fn draw() {
            if not contains(drawn, shown) { push(drawn, shown) }
            if shown == "bad" { echo(1 / 0) }
            if shown != "" and key_pressed("space") and not contains(shown, ".") { fail("draw saw a key") }
        }
    """

    def wait_in_a_game(self, during):
        """Run WAITING, doing `during(game)` just before the second piece of the answer arrives."""
        def slow(web, settings, messages, model):
            yield from (messages[0]["content"] and pieces[:1])
            time.sleep(0.08)
            during(playing[0])
            time.sleep(0.08)
            yield from pieces[1:]

        playing, pieces = [], self.pieces
        with mock.patch("vokadra.ai.stream_reply", slow):
            return play(self.WAITING, {1: "+space"}, frames=4,
                        each_frame=lambda game: playing.append(game) if not playing else None)

    pieces: ClassVar[list] = ["one", " two"]

    def test_the_window_keeps_drawing(self):
        game = self.wait_in_a_game(lambda game: game.key("+a"))
        self.assertEqual((game.errors, game.output), ([], "true\n"))
        # Depending on frame timing, draw() may also catch the last piece during the wait,
        # before update() gets back and adds ".".
        self.assertIn(game.value("drawn"), (
            ["", "one", "one two.", "one two.a"],
            ["", "one", "one two", "one two.", "one two.a"],
        ))

    def test_typing_while_waiting(self):
        self.pieces = ["one", " two"]
        source = """
            window(100, 100)
            let words = ""
            let seen = []
            fn update() {
                words = edit_text(words)
                if key_pressed("space") { ask("x") }
            }
            fn draw() {
                WORDS
                push(seen, words)
            }
        """
        def during(game):
            game.type("abd")
            game.key("+backspace")
            game.key("-backspace")
            game.type("c")

        # Typing in draw() shows at once. A program that only types in update() gets it afterwards.
        with mock.patch.object(self, "WAITING", source.replace("WORDS", "words = edit_text(words)")):
            game = self.wait_in_a_game(during)
        self.assertEqual((game.errors, game.value("words")), ([], "abc"))
        self.assertGreater(game.value("seen").count("abc"), 4)
        with mock.patch.object(self, "WAITING", source.replace("WORDS", "")):
            game = self.wait_in_a_game(during)
        self.assertEqual((game.errors, game.value("words")), ([], "abc"))

    def test_closing_the_window_while_waiting(self):
        game = self.wait_in_a_game(lambda game: game.close())
        self.assertEqual((game.errors, game.output, game.value("shown")), ([], "", "one"))

    def test_an_error_in_draw_while_waiting(self):
        self.pieces = ["bad", " two"]
        game = self.wait_in_a_game(lambda game: None)
        self.assertEqual(game.output, "")
        self.assertIn("Division by zero", game.errors[0])

    def test_misuse(self):
        for source in ("ask()", "ask(echo)", "ask(5)", 'ask("  ")', 'ask({"a": 1}, "x")', "ask(new_chat())",
                       'fn f() {}\nask("x", f)', "new_chat(5)",
                       'let c = new_chat()\npush(c.messages, "x")\nask(c, "x")'):
            with self.subTest(source=source):
                self.assertIn(codes(source), (["VKR006"], ["VKR005"]))
        self.assertEqual(Handler.requests, [])

    def test_error_in_the_function_given(self):
        Handler.replies.append(["a", "b"])
        error = self.error_of('fn f(piece) {\n echo(1 / 0)\n}\nask("x", f)')
        self.assertEqual((error.code, error.span.line), ("VKR001", 2))

    def test_not_set_up(self):
        del os.environ["VOKADRA_AI_URL"]
        error = self.error_of('ask("x")')
        self.assertEqual((error.code, error.hint), ("VKR017", "Run this in your terminal: vokadra ai"))


class SetupTests(ServerTestCase):
    def setUp(self):
        super().setUp()
        del os.environ["VOKADRA_AI_URL"]

    def set_up(self, *answers, keys=("new-key",)):
        """Go through `vokadra ai`. Returns (whether it worked, what it printed)."""
        printed = []
        with (mock.patch("builtins.input", side_effect=answers), mock.patch("vokadra.ai_setup.ask_for_key", side_effect=keys),
              mock.patch("builtins.print", side_effect=lambda *a, **_: printed.append(" ".join(map(str, a))))):
            return ai_setup.setup(), "\n".join(printed)

    def test_another_service(self):
        Handler.replies.extend([["Hi!"], ["Yes"]])
        worked, printed = self.set_up("oops", "4", self.url + "/v1/", "2", keys=["\x16", "two words", " new-key "])
        self.assertTrue(worked, printed)
        self.assertNotIn("new-key", printed)
        self.assertEqual(ai.load_settings(), {"url": self.url + "/v1", "key": "new-key", "model": "big"})
        self.assertEqual(output_of('echo(ask("Works?"))'), "Yes\n")
        if os.name != "nt":
            self.assertEqual(ai.settings_path().stat().st_mode & 0o777, 0o600)

    def test_a_suggested_model(self):
        service = ai_setup.Service("Test", "", self.url + "/v1", "https://keys", "small")
        with mock.patch.object(ai_setup, "SERVICES", (service,)):
            Handler.replies.append(["Hi!"])
            self.assertTrue(self.set_up("1", "")[0])
            self.assertEqual(ai.load_settings()["model"], "small")
            Handler.replies.append(["Hi!"])
            self.assertTrue(self.set_up("1", "?", "2")[0])
            self.assertEqual(ai.load_settings()["model"], "big")

    def test_failure_keeps_the_old_settings(self):
        old = {"url": "https://old", "key": "k", "model": "m"}
        ai.save_settings(old)
        Handler.replies.append((401, ""))
        worked, printed = self.set_up("4", self.url + "/v1", "1")
        self.assertFalse(worked)
        self.assertIn("did not accept your key", printed)
        self.assertEqual(ai.load_settings(), old)

    def test_keys_need_a_secure_address(self):
        worked, printed = self.set_up("4", "http://example.com/v1")
        self.assertFalse(worked)
        self.assertIn("https://", printed)

    def test_damaged_settings(self):
        ai.save_settings({"url": 5})
        self.assertIn("cannot be read", self.error_of('ask("x")').message)


class ExampleTests(ServerTestCase):
    def test_chatbot(self):
        Handler.replies.extend([["Hey", " there"], (429, "")])
        output = output_of((EXAMPLES / "chatbot.vkd").read_text(encoding="utf-8"), ["hello", "", "again", "BYE"])
        self.assertIn("Vok: Hey there\n", output)
        self.assertIn("(I could not answer. You have reached the AI service's limit", output)
        self.assertTrue(output.endswith("Vok: See you next time!\n"))

    def test_chat_app(self):
        shutil.copytree(EXAMPLES / "chat_app", self.home, dirs_exist_ok=True)
        source = (self.home / "chat_app.vkd").read_text(encoding="utf-8")
        Handler.replies.extend([["Hi ", "Seb"], (500, ""), ["Two"]])

        def use(game):
            if game.frame == 1:
                game.type("I am Seb")
                game.key("+enter")
            if game.frame == 3:
                game.type("Again")
                game.mouse("click", 850, 585)  # Send
            if game.frame == 5:
                self.assertIn("having trouble", game.value("problem"))
                self.assertEqual(game.value("message"), "Again")
                game.mouse("click", 60, 30)  # New chat
            if game.frame == 7:
                self.assertEqual((len(game.value("chats")), game.value("open"), game.value("problem")), (2, 0, ""))
                game.key("+enter")
            if game.frame == 9:
                game.mouse("click", 60, 140)  # the first chat
                game.wheel(9)
            if game.frame == 11:
                self.assertEqual((game.value("open"), game.value("scroll")), (1, 0))

        game = play(source, frames=12, each_frame=use, folder=self.home)
        self.assertEqual(game.errors, [])
        saved = json.loads((self.home / "chats.save").read_text(encoding="utf-8"))
        self.assertEqual([[m["content"] for m in chat["messages"]] for chat in saved],
                         [["Again", "Two"], ["I am Seb", "Hi Seb"]])
        self.assertEqual(play(source, frames=1, folder=self.home).value("chats"), saved)

    def test_writing_the_next_message_during_an_answer(self):
        shutil.copytree(EXAMPLES / "chat_app", self.home, dirs_exist_ok=True)
        playing, asked, shown = [], [], []

        def slow(web, settings, messages, model):
            asked.append(messages[-1]["content"])
            yield "Hi"
            time.sleep(0.08)
            playing[0].type("next")
            playing[0].key("+enter")  # too early
            playing[0].mouse("click", 60, 30)  # New chat
            time.sleep(0.08)
            shown.append(playing[0].value("message"))

        def use(game):
            playing.append(game)
            if game.frame == 1:
                game.type("first")
                game.key("+enter")

        source = (self.home / "chat_app.vkd").read_text(encoding="utf-8")
        with mock.patch("vokadra.ai.stream_reply", slow):
            game = play(source, frames=6, each_frame=use, folder=self.home)
        self.assertEqual((game.errors, asked, shown), ([], ["first"], ["next"]))
        self.assertEqual((game.value("message"), len(game.value("chats"))), ("next", 2))

    def test_weather(self):
        places = [{"name": "Here", "admin1": "Ohio", "country": "USA", "latitude": 1.5, "longitude": -2},
                  {"name": "Here", "country": "Peru", "latitude": 3, "longitude": 4}]
        report = {"current": {"temperature_2m": 70.5, "wind_speed_10m": 3}}

        def fetch(_, address, options):
            if "geocoding" in address:
                return json.dumps({"results": places} if options["query"]["name"] == "Here" else {})
            self.assertEqual(options["query"]["latitude"], 3)
            return json.dumps(report)

        weather = (EXAMPLES / "weather.vkd").read_text(encoding="utf-8")
        with mock.patch.object(Web, "fetch", fetch):
            self.assertIn("In Here, Peru it is 70.5 F.", output_of(weather, ["Here", "2"]))
            self.assertIn("There is no place called 'Nowhere'.", output_of(weather, ["Nowhere"]))
            self.assertIn("not one of the choices", output_of(weather, ["Here", "3"]))


if __name__ == "__main__":
    unittest.main()

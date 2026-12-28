"""The shape of what ask() sends and understands, pinned against recorded answers.

`ask()` talks to services it does not control (Google Gemini's OpenAI-compatible
address, a local Ollama, OpenAI, or anything similar). If one of them changes its
answers, VOKADRA should fail here, in a test, and not in somebody's program.

The files in fixtures/ai/ are known-good answers, one per endpoint shape: a streamed
chat completion, the same answer sent in one part, the model list, and the error
object a service sends inside a 200. They are the contract. Updating one means the
service really changed shape, and the change should be made on purpose.
"""

import json
import unittest
from pathlib import Path

from vokadra import ai
from vokadra.values import OperationError
from vokadra.web import ServerRefused

FIXTURES = Path(__file__).parent / "fixtures" / "ai"
SETTINGS = {"url": "https://example.test/v1/", "key": "secret-key", "model": "small"}
MESSAGES = [{"role": "system", "content": "Be kind."}, {"role": "user", "content": "Hi"}]


class Headers(dict):
    def get_content_charset(self):
        return None


class Response:
    """Just enough of a web response for ai.py and web.read_text."""

    def __init__(self, body, content_type):
        self.body = body if type(body) is bytes else body.encode("utf-8")
        self.headers = Headers({"Content-Type": content_type})
        self.url = "https://example.test/v1/chat/completions"
        self.length = 0

    def __enter__(self):
        return self

    def __exit__(self, *where):
        return False

    def read(self, size=-1):
        return self.body

    def __iter__(self):
        return iter(self.body.splitlines(keepends=True))


class FakeWeb:
    """Records what was asked for, and answers with a recorded response or an error."""

    def __init__(self, response=None, error=None):
        self.response, self.error = response, error
        self.calls = []

    def open(self, address, method, headers, body, timeout):
        self.calls.append((address, method, dict(headers), body, timeout))
        if self.error is not None:
            raise self.error
        return self.response


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


class RequestShapeTests(unittest.TestCase):
    def test_a_chat_completion_request_is_exactly_this(self):
        web = FakeWeb(Response(fixture("streaming_chat.txt"), "text/event-stream"))
        "".join(ai.stream_reply(web, SETTINGS, MESSAGES, "small"))
        address, method, headers, body, timeout = web.calls[0]
        self.assertEqual(address, "https://example.test/v1/chat/completions")  # no doubled slash
        self.assertEqual(method, "POST")
        self.assertEqual(headers, {"Content-Type": "application/json",
                                   "Authorization": "Bearer secret-key"})
        self.assertEqual(json.loads(body), {"model": "small", "messages": MESSAGES, "stream": True})
        self.assertEqual(timeout, ai.TIMEOUT)

    def test_without_a_key_no_key_is_sent(self):
        web = FakeWeb(Response(fixture("streaming_chat.txt"), "text/event-stream"))
        "".join(ai.stream_reply(web, {**SETTINGS, "key": ""}, MESSAGES, "small"))
        self.assertEqual(web.calls[0][2], {"Content-Type": "application/json"})

    def test_a_model_list_request_sends_no_body(self):
        web = FakeWeb(Response(fixture("models_list.json"), "application/json"))
        ai.list_models(web, SETTINGS)
        address, method, headers, body, _ = web.calls[0]
        self.assertEqual((address, method, body), ("https://example.test/v1/models", "GET", None))
        self.assertEqual(headers, {"Authorization": "Bearer secret-key"})  # but no Content-Type: no body


class RecordedAnswerTests(unittest.TestCase):
    def test_a_streamed_answer(self):
        web = FakeWeb(Response(fixture("streaming_chat.txt"), "text/event-stream; charset=utf-8"))
        pieces = list(ai.stream_reply(web, SETTINGS, MESSAGES, "small"))
        self.assertEqual(pieces, ["Hello", " there"])  # the statistics-only part holds nothing

    def test_the_same_answer_in_one_part(self):
        web = FakeWeb(Response(fixture("nonstreaming_chat.json"), "application/json"))
        self.assertEqual("".join(ai.stream_reply(web, SETTINGS, MESSAGES, "small")), "all at once")

    def test_a_model_list(self):
        web = FakeWeb(Response(fixture("models_list.json"), "application/json"))
        self.assertEqual(ai.list_models(web, SETTINGS), ["small", "big"])  # the prefix is not kept

    def test_an_empty_model_list_is_empty(self):
        web = FakeWeb(Response('{"data": null}', "application/json"))
        self.assertEqual(ai.list_models(web, SETTINGS), [])

    def test_an_error_inside_a_200(self):
        web = FakeWeb(Response(fixture("error_payload.json"), "application/json"))
        with self.assertRaises(OperationError) as caught:
            "".join(ai.stream_reply(web, SETTINGS, MESSAGES, "small"))
        self.assertEqual(caught.exception.code, "VKR017")
        self.assertIn("stopped with an error", caught.exception.message)
        self.assertNotIn("secret-key", caught.exception.hint)  # the service echoed it; we take it out

    def test_an_error_partway_through_a_stream(self):
        web = FakeWeb(Response(fixture("error_mid_stream.txt"), "text/event-stream"))
        pieces = []
        with self.assertRaises(OperationError) as caught:
            for piece in ai.stream_reply(web, SETTINGS, MESSAGES, "small"):
                pieces.append(piece)
        self.assertEqual(pieces, ["Half"])
        self.assertIn("stopped with an error", caught.exception.message)

    def test_words_that_are_not_an_answer(self):
        web = FakeWeb(Response("<html>not json</html>", "text/html"))
        with self.assertRaises(OperationError) as caught:
            "".join(ai.stream_reply(web, SETTINGS, MESSAGES, "small"))
        self.assertIn("does not understand", caught.exception.message)

    def test_a_stream_that_never_finishes(self):
        body = 'data: {"choices": [{"delta": {"content": "Half"}}]}\n\n'
        web = FakeWeb(Response(body, "text/event-stream"))
        with self.assertRaises(OperationError) as caught:
            "".join(ai.stream_reply(web, SETTINGS, MESSAGES, "small"))
        self.assertIn("lost partway", caught.exception.message)


class RefusedTests(unittest.TestCase):
    def test_each_refusal_says_what_to_do(self):
        for status, words in ((401, "did not accept your key"), (402, "more credit"),
                              (429, "limit for now"), (503, "having trouble")):
            with self.subTest(status=status):
                error = ServerRefused("example.test", status, "Because secret-key")
                web = FakeWeb(error=error)
                with self.assertRaises(OperationError) as caught:
                    "".join(ai.stream_reply(web, SETTINGS, MESSAGES, "small"))
                self.assertEqual(caught.exception.code, "VKR017")
                self.assertIn(words, caught.exception.message)
                self.assertNotIn("secret-key", str(caught.exception.hint))



class StreamingCompletionTests(unittest.TestCase):
    # [DONE] alone is not completion; only a successful finish
    # reason is. Pieces shown through a callback as they arrive
    # are provisional until the stream completes, and history is
    # appended only after the whole stream succeeds, as in ask().

    def _event(self, payload):
        return "data: " + json.dumps(payload) + "\n\n"

    def _chunk(self, text, finish_reason=None):
        return self._event(
            {
                "choices": [
                    {
                        "delta": {"content": text},
                        "finish_reason": finish_reason,
                    }
                ]
            }
        )

    def _consume(self, body, shown, history):
        web = FakeWeb(Response(body, "text/event-stream"))
        pieces = []
        for piece in ai.stream_reply(web, SETTINGS, MESSAGES, "small"):
            shown.append(piece)
            pieces.append(piece)
        history.append(
            {"role": "assistant", "content": "".join(pieces)}
        )

    def test_normal_completion_is_returned_and_remembered(self):
        body = (
            self._chunk("Hel")
            + self._chunk("lo", "stop")
            + "data: [DONE]\n\n"
        )
        shown, history = [], []
        self._consume(body, shown, history)
        self.assertEqual(shown, ["Hel", "lo"])
        self.assertEqual(
            history, [{"role": "assistant", "content": "Hello"}]
        )

    def test_done_without_finish_reason_is_a_failure(self):
        body = self._chunk("partial") + "data: [DONE]\n\n"
        shown, history = [], []
        with self.assertRaises(OperationError) as caught:
            self._consume(body, shown, history)
        self.assertIn("lost partway", str(caught.exception))
        # Callback saw provisional text; nothing is remembered.
        self.assertEqual(shown, ["partial"])
        self.assertEqual(history, [])

    def test_unsuccessful_finish_reason_is_a_failure(self):
        for reason in ("length", "content_filter"):
            with self.subTest(finish_reason=reason):
                body = (
                    self._chunk("cut off", reason)
                    + "data: [DONE]\n\n"
                )
                shown, history = [], []
                with self.assertRaises(OperationError):
                    self._consume(body, shown, history)
                self.assertEqual(history, [])

    def test_interrupted_stream_is_a_failure(self):
        # Connection ends: no finish reason and no [DONE].
        body = self._chunk("partial")
        shown, history = [], []
        with self.assertRaises(OperationError) as caught:
            self._consume(body, shown, history)
        self.assertIn("lost partway", str(caught.exception))
        self.assertEqual(shown, ["partial"])
        self.assertEqual(history, [])

    def test_provider_error_is_a_failure(self):
        body = self._chunk("partial") + self._event(
            {"error": {"message": "provider exploded"}}
        )
        shown, history = [], []
        with self.assertRaises(OperationError) as caught:
            self._consume(body, shown, history)
        self.assertIn("stopped with an error", str(caught.exception))
        self.assertEqual(shown, ["partial"])
        self.assertEqual(history, [])

if __name__ == "__main__":
    unittest.main()

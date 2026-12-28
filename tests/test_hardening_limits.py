"""Size limits: ask() requests, the background queue, teacher lines."""
import io
import time
import types

import pytest

from vokadra import ai, teach, web
from vokadra.values import OperationError


def _history(*contents):
    return [{"role": "user", "content": content} for content in contents]


def test_ask_message_cap_is_separate(monkeypatch):
    monkeypatch.setattr(ai, "MAX_MESSAGE_BYTES", 10)
    monkeypatch.setattr(ai, "MAX_HISTORY_BYTES", 10_000)
    monkeypatch.setattr(ai, "MAX_REQUEST_BYTES", 10_000)
    monkeypatch.setattr(ai, "MAX_REPLY", 1)  # reply cap must not matter here
    ai._check_request_size(_history("hi"), "x" * 10)  # at the cap is fine
    with pytest.raises(OperationError, match="message that's too long"):
        ai._check_request_size(_history("hi"), "x" * 11)
    with pytest.raises(OperationError, match="message that's too long"):
        ai._check_request_size(_history("x" * 11), "hi")


def test_ask_history_cap_is_separate(monkeypatch):
    monkeypatch.setattr(ai, "MAX_MESSAGE_BYTES", 10_000)
    monkeypatch.setattr(ai, "MAX_HISTORY_BYTES", 25)
    monkeypatch.setattr(ai, "MAX_REQUEST_BYTES", 10_000)
    ai._check_request_size(_history("x" * 10, "y" * 10), "hi")
    with pytest.raises(OperationError, match="history is too long"):
        ai._check_request_size(_history("x" * 10, "y" * 10, "z" * 10), "hi")


def test_ask_total_request_cap_is_separate(monkeypatch):
    monkeypatch.setattr(ai, "MAX_MESSAGE_BYTES", 10_000)
    monkeypatch.setattr(ai, "MAX_HISTORY_BYTES", 10_000)
    monkeypatch.setattr(ai, "MAX_REQUEST_BYTES", 120)
    ai._check_request_size(_history("hi"), "hello")
    with pytest.raises(OperationError, match="request that.*too large"):
        ai._check_request_size(_history("x" * 40), "y" * 40)


def test_background_queue_applies_backpressure(monkeypatch):
    monkeypatch.setattr(web, "MAX_BACKGROUND_QUEUE", 2)
    produced = []
    def work():
        for number in range(20):
            produced.append(number)
            yield number
    pieces = web.Web().in_background(work)
    assert next(pieces) == 0
    time.sleep(0.4)
    # The producer may run a little ahead, but must not race to the end.
    assert len(produced) < 20
    assert [0] + list(pieces) == list(range(20))


def test_background_queue_stops_when_consumer_leaves(monkeypatch):
    monkeypatch.setattr(web, "MAX_BACKGROUND_QUEUE", 2)
    produced = []
    def work():
        for number in range(1000):
            produced.append(number)
            yield number
    pieces = web.Web().in_background(work)
    assert next(pieces) == 0
    pieces.close()
    time.sleep(0.4)
    stopped_at = len(produced)
    time.sleep(0.3)
    assert len(produced) == stopped_at < 1000


def _fake_process(reply):
    return types.SimpleNamespace(stdin=io.StringIO(), stdout=io.StringIO(reply))


def test_teacher_line_cap_on_the_way_out(monkeypatch):
    monkeypatch.setattr(teach, "MAX_LINE_BYTES", 64)
    process = _fake_process('{"done": true}\n')
    with pytest.raises(OperationError, match="too large to send to the teacher"):
        list(teach.exchange(process, {"examples": ["x" * 100]}))
    assert process.stdin.getvalue() == ""


def test_teacher_line_cap_on_the_way_in(monkeypatch):
    monkeypatch.setattr(teach, "MAX_LINE_BYTES", 64)
    process = _fake_process('{"piece": "' + "x" * 100 + '"}\n')
    with pytest.raises(OperationError, match="too large to read safely"):
        list(teach.exchange(process, {"ask": "hi"}))


def test_teacher_exchange_still_works_under_the_cap(monkeypatch):
    monkeypatch.setattr(teach, "MAX_LINE_BYTES", 64)
    process = _fake_process('{"piece": "hi"}\n{"done": true}\n')
    assert list(teach.exchange(process, {"ask": "hi"})) == [{"piece": "hi"}]
    assert process.stdin.getvalue() == '{"ask": "hi"}\n'

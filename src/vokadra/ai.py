"""Chatting with AI models: new_chat() and ask().

Most AI services, and programs like Ollama that run models on your own computer,
understand the same "chat completions" requests, so one implementation covers
them all. `vokadra ai` (see ai_setup.py) stores which service to use.
"""

import http.client
import json
import os
import sys
from pathlib import Path

from .teach import ENDING
from .values import Builtin, Function, OperationError, need
from .web import ServerRefused, error_text, explain, read_text

TIMEOUT = 300  # seconds of silence before giving up. A model on a home computer can be slow to start.
MAX_MESSAGE_BYTES = 128 * 1024  # one message sent to the AI
MAX_HISTORY_BYTES = 768 * 1024  # all earlier messages in the chat
MAX_REQUEST_BYTES = 1024 * 1024  # the whole serialized request
MAX_REPLY = 1_000_000  # characters: a streamed answer is built up in memory, so it needs a limit of its own

SETUP_HINT = "Run this in your terminal: vokadra ai"


class AI:
    def __init__(self, web, teacher, call):
        self.web = web
        self.teacher = teacher  # answers for AIs made with teach()
        self.call = call  # runs a VOKADRA function

    def builtins(self):
        return {b.name: b for b in (Builtin("new_chat", 0, 2, self.new_chat), Builtin("ask", 1, 3, self.ask))}

    def new_chat(self, instructions="", model=None):
        need("new_chat", instructions, str)
        need("new_chat", model, str, type(None))
        chat = {"instructions": instructions, "messages": []}
        if model:
            chat["model"] = model
        return chat

    def ask(self, *values):
        """ask(message), ask(chat, message), and either one followed by a function."""
        values = list(values)
        show = values.pop() if type(values[-1]) in (Function, Builtin) else None
        chat = values.pop(0) if values and type(values[0]) is dict else self.new_chat()
        if len(values) != 1:
            raise OperationError("ask() needs a message, or a chat and a message.",
                                 'Like: ask(chat, "Hello!")')
        message = values[0]
        need("ask", message, str)
        if not message.strip():
            raise OperationError("ask() needs a message that is not empty.")
        if type(show) is Function and show.arity != 1:
            raise OperationError(f"ask() needs a function with 1 parameter, but {show.name}() has {show.arity}.",
                                 "It is given each piece of the answer as it arrives.")
        if type(show) is Builtin and not show.min_args <= 1 <= (show.max_args if show.max_args is not None else 1):
            raise OperationError(f"ask() needs a function with 1 parameter, but {show.name}() takes "
                                 f"{show.min_args if show.min_args == show.max_args else 'a different number of'} "
                                 f"argument{'s' if show.min_args != 1 else ''}.",
                                 "It is given each piece of the answer as it arrives.", "VKR005")

        messages = _messages(chat)
        _check_request_size(messages, message)
        messages.append({"role": "user", "content": message})
        model = chat.get("model", "")
        if model.endswith(ENDING):
            answer = self.teacher.answer(model, messages)
        else:
            settings = load_settings()
            answer = self.web.in_background(
                lambda: stream_reply(self.web, settings, messages, model or settings["model"]))
        pieces = []
        for piece in answer:
            pieces.append(piece)
            if show:
                self.call(show, [piece])
        reply = "".join(pieces)
        if not reply.strip():
            raise _problem("The AI gave an empty answer.", "Try asking again, or in a different way.")
        # Only remembered once it has worked, so a failed question can simply be asked again.
        chat["messages"].append({"role": "user", "content": message})
        chat["messages"].append({"role": "assistant", "content": reply})
        return reply


def _check_request_size(messages, message):
    """Stop an oversized ask() before anything is sent."""
    sizes = [len(item["content"].encode("utf-8")) for item in messages]
    if sizes and max(sizes) > MAX_MESSAGE_BYTES or len(message.encode("utf-8")) > MAX_MESSAGE_BYTES:
        raise OperationError(
            f"ask() got a message that's too long to send (over {MAX_MESSAGE_BYTES // 1024} KiB). "
            "Try a shorter message, or split it into smaller pieces."
        )
    if sum(sizes) > MAX_HISTORY_BYTES:
        raise OperationError(
            f"This chat's history is too long to send again (over {MAX_HISTORY_BYTES // 1024} KiB). "
            "Start a fresh chat with new_chat() and ask there."
        )
    request = json.dumps({"messages": messages + [{"role": "user", "content": message}]})
    if len(request.encode("utf-8")) > MAX_REQUEST_BYTES:
        raise OperationError(
            f"ask() would send a request that's too large (over {MAX_REQUEST_BYTES // 1024} KiB). "
            "Try a shorter message, or start a fresh chat with new_chat()."
        )

def _messages(chat):
    """What to send for a chat so far. Programs can edit chats, so nothing is taken for granted."""
    instructions, history = chat.get("instructions", ""), chat.get("messages")
    if type(instructions) is not str or type(history) is not list or type(chat.get("model", "")) is not str:
        raise OperationError("ask() was given a dictionary that is not a chat.", "Make one with new_chat().")
    messages = [{"role": "system", "content": instructions}] if instructions.strip() else []
    for item in history:
        if (type(item) is not dict or item.get("role") not in ("user", "assistant")
                or type(item.get("content")) is not str):
            raise OperationError("This chat has a message that ask() cannot use.",
                                 'Each one looks like: {"role": "user", "content": "Hello!"}')
        messages.append({"role": item["role"], "content": item["content"]})
    return messages


# Talking to the service

def stream_reply(web, settings, messages, model):
    """Send a conversation and yield the reply piece by piece."""
    body = json.dumps({"model": model, "messages": messages, "stream": True})
    if len(body.encode("utf-8")) > MAX_REQUEST_BYTES:
        raise OperationError(
            f"ask() would send a request that is too large (over {MAX_REQUEST_BYTES // 1024} KiB). "
            "Try a shorter message, or start a fresh chat with new_chat()."
        )
    with _open(web, settings, "/chat/completions", "POST", body) as response:
        if "event-stream" not in response.headers.get("Content-Type", ""):
            piece = _piece(settings, _json(read_text(response)), "message")[0]
            if len(piece) > MAX_REPLY:
                raise _too_long()
            yield piece
            return
        finished = False
        total = 0
        try:
            for line in response:
                if len(line) > MAX_REPLY:  # one endless line is checked before it is decoded and kept
                    raise _too_long()
                line = line.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    # [DONE] only ends the transport; it does not prove
                    # the provider finished the reply. Without a
                    # successful finish reason first, the stream was cut
                    # off, so pieces shown so far are provisional only
                    # and must not be treated (or remembered) as the
                    # answer.
                    if not finished:
                        raise _problem(
                            "The connection to the AI service was lost "
                            "partway through its answer.", "Try again.",
                        )
                    return
                piece, last = _piece(settings, _json(data), "delta")
                finished = finished or last
                total += len(piece)
                if total > MAX_REPLY:
                    raise _too_long()
                if piece:
                    yield piece
        except (OSError, http.client.HTTPException) as error:
            raise _problem("The connection to the AI service failed.", explain(error, "The AI service").hint) from None
        if not finished:
            raise _problem("The connection to the AI service was lost partway through its answer.", "Try again.")


def list_models(web, settings):
    with _open(web, settings, "/models", "GET", None) as response:
        data = _json(read_text(response))
    try:
        return [item["id"].removeprefix("models/") for item in data["data"] or []]
    except (KeyError, TypeError, AttributeError):
        raise _unexpected() from None


def _open(web, settings, path, method, body):
    headers = {"Content-Type": "application/json"} if body else {}
    if settings["key"]:
        headers["Authorization"] = "Bearer " + settings["key"]
    try:
        return web.open(settings["url"].rstrip("/") + path, method, headers, body, TIMEOUT)
    except ServerRefused as error:
        details = _without_key(settings, error.details)
        said = f"The service said: {details}" if details else None
        if error.status in (401, 403) or "api key" in details.lower():
            raise _problem("The AI service did not accept your key.", said or "To enter a new key, run: vokadra ai") from None
        if error.status == 402:
            raise _problem("Your AI account needs more credit.", said) from None
        if error.status == 429:
            raise _problem("You have reached the AI service's limit for now. Wait a while, then try again.", said) from None
        if error.status >= 500:
            raise _problem("The AI service is having trouble right now. Try again in a moment.", said) from None
        raise _problem(f"The AI service refused the request ({error.status}).", said) from None


def _without_key(settings, text):
    return text.replace(settings["key"], "(your key)") if settings["key"] else text


def _piece(settings, data, part):
    """One part of a reply: (its text, whether the service says it is the last)."""
    if type(data) is dict and data.get("error"):
        raise _problem("The AI service stopped with an error.", _without_key(settings, error_text(json.dumps(data))))
    try:
        choices = data.get("choices")
        if not choices:
            return "", False  # some services add parts that only hold statistics
        content = (choices[0].get(part) or {}).get("content") or ""
        # Only stop means the reply finished successfully.
        # Other reasons (length, content_filter, ...) mean it
        # was cut off, so they do not mark the stream complete.
        if type(content) is str:
            return content.encode("utf-8", "replace").decode("utf-8"), choices[0].get("finish_reason") == "stop"
    except (AttributeError, KeyError, IndexError, TypeError):
        pass
    raise _unexpected()


def _json(text):
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        raise _unexpected() from None


def _unexpected():
    return _problem("The AI service sent an answer VOKADRA does not understand.",
                    "Check the address by running: vokadra ai")


def _problem(message, hint=None):
    return OperationError(message, hint, "VKR017")


def _too_long():
    return _problem("The AI's answer was too long.",
                    f"Answers are limited to {MAX_REPLY} characters. Try asking for something shorter.")


# Settings

def settings_path():
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "vokadra" / "ai.json"
    return Path.home() / ".config" / "vokadra" / "ai.json"


def load_settings():
    """{"url", "key", "model"}, from VOKADRA_AI_... environment variables or from `vokadra ai`."""
    if os.environ.get("VOKADRA_AI_URL"):
        # All three come from the same place, so a saved key is never sent to another address.
        return {name: os.environ.get(f"VOKADRA_AI_{name.upper()}", "") for name in ("url", "key", "model")}
    try:
        settings = json.loads(settings_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        raise _problem("No AI has been set up yet.", SETUP_HINT) from None
    except (OSError, ValueError):
        settings = None
    if type(settings) is not dict or any(type(settings.get(name)) is not str for name in ("url", "key", "model")):
        raise _problem("The saved AI settings cannot be read.", SETUP_HINT)
    return settings


def save_settings(settings):
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    # Readable only by this user, because it holds a private key.
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump(settings, file, indent=2)
    return path

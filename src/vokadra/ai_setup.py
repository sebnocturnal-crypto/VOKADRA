"""`vokadra ai`: choose which AI service ask() uses."""

import urllib.parse
from dataclasses import dataclass

from .secret import ask_for_key
from .values import OperationError


def _ai():
    """The AI modules, imported when `vokadra ai` actually runs. They are most of the
    start-up time, and nothing else about the command line needs them."""
    from .ai import list_models, load_settings, save_settings, stream_reply
    from .web import Web
    return list_models, load_settings, save_settings, stream_reply, Web


@dataclass
class Service:
    name: str
    about: str
    url: str
    key_page: str = ""
    model: str = ""  # suggested


SERVICES = (
    Service("Google Gemini", "free with daily limits, needs a Google account",
            "https://generativelanguage.googleapis.com/v1beta/openai", "https://aistudio.google.com/apikey",
            "gemini-3.5-flash-lite"),
    # Not "localhost": Windows can take seconds to try that name.
    Service("Ollama", "free and private, runs on this computer", "http://127.0.0.1:11434/v1"),
    Service("OpenAI", "the company behind ChatGPT, paid", "https://api.openai.com/v1",
            "https://platform.openai.com/api-keys", "gpt-6-luna"),
    Service("Another service", "anything that works like OpenAI's API", ""),
)


class Stop(Exception):
    """Setup cannot continue. Holds what to tell the user."""


def setup():
    """Ask the user which AI to use, try it, and save the answers. Returns whether it worked."""
    *_, Web = _ai()
    web = Web()
    _, load_settings, save_settings, stream_reply, _ = _ai()
    try:
        print("Which AI should your VOKADRA programs use?\n")
        for number, service in enumerate(SERVICES, 1):
            print(f"  {number}. {service.name}: {service.about}")
        try:
            print(f"\nIn use now: {load_settings()['model']}")
        except OperationError:
            pass
        service = SERVICES[_choose(f"\nType a number from 1 to {len(SERVICES)}: ", len(SERVICES))]
        settings = {"url": service.url or _address(), "key": "", "model": ""}
        if service.name != "Ollama":
            settings["key"] = _key(service, settings["url"])
        settings["model"] = _model(web, service, settings)

        print(f"\nAsking {settings['model']} to say hello...")
        hello = [{"role": "user", "content": "Say hello in one short, friendly sentence."}]
        reply = "".join(web.in_background(lambda: stream_reply(web, settings, hello, settings["model"])))
        if not reply.strip():
            raise Stop("It gave an empty answer. Try a different model.")
        print(f"\n  {reply.strip()}\n")
        print(f"It works. Your settings are saved in {save_settings(settings)}")
        if settings["key"]:
            print("That file holds your key, so do not share it.")
        print("Now try chat_app.vkd in the folder examples/chat_app.")
        return True
    except OperationError as error:
        print(f"\n{error.message}" + (f"\n{error.hint}" if error.hint else ""))
    except Stop as error:
        print(f"\n{error}")
    except EOFError:
        print()
    except OSError as error:
        print(f"\nThe settings could not be saved: {error.strerror}.")
    print("\nNothing was changed. Run vokadra ai to try again.")
    return False


def _choose(prompt, count):
    while True:
        answer = input(prompt).strip()
        if answer.isascii() and answer.isdigit() and 1 <= int(answer) <= count:
            return int(answer) - 1


def _address():
    address = input('\nThe address of its API, which usually ends in "/v1": ').strip()
    if not address.startswith(("http://", "https://")):
        raise Stop("The address must start with https://")
    return address.rstrip("/").removesuffix("/chat/completions")


def _key(service, url):
    if service.key_page:
        print(f"\nYou need a key from {service.name}. Make one here:\n  {service.key_page}")
    if service.name == "Google Gemini":
        print("On the free plan, Google may use what you send to improve its products, so keep it free of secrets.")
    print("\nPaste your key with Ctrl+V or a right-click, then press Enter. It stays hidden.")
    while True:
        key = ask_for_key("Key: " if service.key_page else "Key (leave empty if it needs none): ").strip()
        if not key and service.key_page:
            print("\nNo key arrived. Copy it from the page above and try again, or press Ctrl+C to stop.")
        elif not key.isascii() or not key.isprintable() or " " in key:
            print("\nThat does not look like a key. Copy only the key itself and try again, or press Ctrl+C to stop.")
        else:
            break
    parts = urllib.parse.urlsplit(url)
    if key and parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise Stop("That address starts with http://, so others could read your key. Use an https:// address.")
    return key


def _model(web, service, settings):
    try:
        models = list_in_background(web, settings)
    except OperationError as error:
        if service.name == "Ollama":
            raise Stop("Ollama is not running on this computer.\n"
                       "Install it from https://ollama.com/download, open it, then run this again.") from None
        if service.key_page:
            raise
        print(f"\nIt did not give a list of its models. ({error.message})")
        models = []
    if service.name == "Ollama" and not models:
        raise Stop("Ollama is running, but has no models yet. To download a small one, run this in your terminal:\n"
                   "  ollama pull gemma3:1b\nThen run vokadra ai again.")
    if service.model and service.model in models:
        answer = input(f"\nPress Enter to use {service.model}, or type ? to see all models: ").strip()
        if answer != "?":
            return answer or service.model
    if not models:
        answer = input("\nThe name of the model to use: ").strip()
        if not answer:
            raise Stop("No model was entered.")
        return answer
    print()
    for number, model in enumerate(models, 1):
        print(f"  {number}. {model}")
    return models[_choose(f"\nType a number from 1 to {len(models)}: ", len(models))]


def list_in_background(web, settings):
    list_models, *_ = _ai()

    def work():
        yield list_models(web, settings)
    return next(web.in_background(work))

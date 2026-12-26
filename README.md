# VOKADRA

![VOKADRA logo](vokadra-logo.png)

**Command the Machine.**

VOKADRA is a general-purpose programming language born talking to AI. In most languages, AI is a library you bolt on. In VOKADRA, asking a model is a verb in the language — and so is teaching your own.

## AI is native

```vokadra
let chat = new_chat("You are a pirate. Keep your answers short.")

while true {
    let message = input("You: ")
    ask(chat, message, write)
    echo()
}
```

No imports. No API plumbing. `new_chat` starts a conversation, `ask` streams the answer. Works with Google Gemini (free tier) or Ollama running privately on your own machine.

## Teach your own AI

```vokadra
const EXAMPLES = [
    ["Who are you?", "Beep boop! I am Blip, a tiny robot from Mars!"],
    ["What is your name?", "Beep! My name is Blip!"]
]

teach("robot.brain", EXAMPLES)
let chat = new_chat("", "robot.brain")
echo(ask(chat, "Who are you?"))
```

Write questions and answers in plain VOKADRA. `teach()` trains a small AI on your own PC and hands you a `.brain` file your programs can chat with.

## Games built in

Window, sprites, sound, music, mouse — native, not a library. The examples include Snake, Pong, Coin Catcher, and Space Battle (with a boss).

![Space Battle, written in VOKADRA](space-battle.png)

## Kind errors

Most languages punish beginners with a wall of red text. VOKADRA points at the exact line and column, says what is missing, and tells you where it looked.

![Same mistake in Python and VOKADRA — actual output from both](kind-errors-actual.jpg)

## The language

- Classes with inheritance, closures, modules
- Files, internet, JSON
- Compiled core for speed, with a Python fallback anywhere else
- VS Code extension with syntax highlighting
- 264 tests passing

## Speed

Milliseconds, lower is better:

| Test | VOKADRA 0.10 | Python 3.13 |
|---|---|---|
| Counting to a million | 74 | 59 |
| 830,000 function calls | 74 | 25 |
| Arrays | 59 | 38 |
| Global variables | 45 | 33 |
| Bouncing objects | 23 | 9 |

Measured honestly: about 1.3–2.6× slower than CPython 3.13 depending on the test. Python is faster. What Python can't do in one verb is `teach()` a robot — that takes libraries and fifty lines. Here it's one word.

## Install

**Windows (standalone):** download `VOKADRA-0.10.0-standalone-win64.zip` from Releases, extract, and run. No Python install needed. Double-click any `.vkd` file to run it.

**Mac / Linux:** with Python 3.11 or newer installed:

```bash
git clone https://github.com/sebnocturnal-crypto/VOKADRA.git
cd VOKADRA
python3 -m pip install .
vokadra run examples/hello.vkd
```

That installs the `vokadra` command and its two dependencies. No standalone Mac/Linux build yet — this is the from-source route, and it works today.

## Developing

From a fresh clone: `python -m pip install pygame-ce truststore pytest`, then `python -m pytest` (no need to install VOKADRA itself first). The suite runs against both interpreters: set `VOKADRA_PLAIN=1` to test the plain-Python interpreter instead of the compiled core in `core/` (rebuild that with `python core/build.py`). Lint with `python -m ruff check src tests core benchmarks`. GitHub Actions runs the same checks on every push.

## About

VOKADRA was built by Sebastian (SebNocturnal) — thirteen releases in about thirty-six hours, December 2026. No degree. Just releases.

I don't build prototypes. I build releases.

## License

Apache License 2.0 — see [LICENSE](LICENSE). The VOKADRA name and logo are not covered by the code license.

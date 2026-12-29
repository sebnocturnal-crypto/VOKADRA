# VOKADRA

![VOKADRA logo](vokadra-logo.png)

**Command the Machine.**

VOKADRA is a general-purpose programming language born talking to AI. In most languages, AI is a library you bolt on. In VOKADRA, asking a model is a verb in the language — and so is teaching your own.

## Kind errors

VOKADRA is built for beginners. Every mistake comes back as a sentence in plain language, with your line quoted and a suggestion:

```
Oops — I can't use "price" yet because it hasn't been created.
Try making it first, like: let price = ...
  (line 4: echo(price))
```

No stack traces. No cryptic codes. Just what happened, where, and what to try next.

## Games built in

A window, shapes, sprites, keyboard, mouse, and sound are part of the language — no engine to install:

```vokadra
window(640, 480, "My Game")
let x = 100
fn update() {
    x += 2
    if x > 640 { x = 0 }
}
fn draw() {
    background("navy")
    circle(x, 240, 30, "gold")
    rect(20, 420, 120, 24, "white")
}
```

Snake, Pong, Coin Catcher, Space Battle, and more live in [`examples/`](examples).

Read the [Game-Native Architecture Specification](docs/GAME_NATIVE_SPEC.md) for how games work as a first-class capability.

## The language

Classes, closures, modules, pattern matching, lists, maps, strings, file I/O, JSON, and a standard library — everything you'd expect, with error messages that assume you're new:

```vokadra
class Hero {
    init(name, hp) {
        this.name = name
        this.hp = hp
    }
    describe() {
        return this.name + " has " + str(this.hp) + " hp"
    }
}

let party = [new Hero("Ada", 30), new Hero("Rex", 45)]
for hero in party {
    echo(hero.describe())
}
```

## AI is native

```vokadra
let chat = new_chat("You are a pirate. Keep your answers short.")

while true {
    let message = input("You: ")
    ask(chat, message, write)
    echo()
}
```

No imports. No API plumbing. `new_chat` starts a conversation, `ask` streams the answer. Works with Google Gemini and local Ollama models — your key, your machine, your choice.

**Streaming output is provisional.** When `ask(show=...)` streams, each chunk delivered to the callback is provisional output, not a completed answer. Completion is separate: only successful completion means the full answer is final. If streaming fails partway through, partial output may already have been shown, and conversation history is committed only after successful completion — a failed or interrupted stream does not add the exchange to history. Consumers that need the complete answer should buffer the chunks and act only after successful completion, and no irreversible action should be taken based on provisional chunks alone.

Read the [AI-Native Architecture Specification](docs/AI_NATIVE_SPEC.md) for how AI works as a first-class part of the language.

## Teach your own AI

```vokadra
let EXAMPLES = [["Who are you?", "I am Blip, a tiny robot."], ["What is your name?", "Blip."], ["Are you a robot?", "Yes, a tiny robot."], ["What do you like?", "I like stars and beeps."], ["Say hello.", "Hello, human. Beep."]]
teach("blip.brain", EXAMPLES)
let chat = new_chat("You are Blip.", "blip.brain")
echo(ask(chat, "Who are you?"))
```

`teach` fine-tunes Qwen2.5-0.5B with a LoRA adapter - it does not train a model from scratch. Give it a brain name and at least five examples; it returns no bot object, so chat with the saved brain via `new_chat` and `ask`. After a one-time setup download of the base model, training and chatting run offline. A from-scratch model is separate private work and is not claimed here.

## Speed

VOKADRA has a Cython-accelerated interpreter core, with a pure-Python fallback when the compiled extension is unavailable. That is a compiled interpreter core, not a native machine-code compiler for VOKADRA programs.

Three separate things, to be clear: (1) the standalone distribution bundles an embedded Python, so users do not need Python installed; (2) the compiled Cython core accelerates the interpreter itself, with a Python fallback; (3) `vokadra build game.vkd` bundles your program together with the interpreter into one executable you can share (it needs PyInstaller once: `pip install pyinstaller`) - it is a bundled interpreter, not native machine code compiled from VOKADRA, so VOKADRA does not claim to compile your programs into independently compiled native executables (the CLI provides run/check/open/repl/ai/teach/build/version).


## Install

On Windows, download the latest release from the [Releases page](https://github.com/sebnocturnal-crypto/VOKADRA/releases), unzip it, and run:

```
vokadra run hello.vkd
```

On macOS or Linux, install from source for now (requires Python 3.11+); release bundles for those systems are not published yet:

```
pip install .
```

The compiled Cython core is optional: if it isn't built, VOKADRA automatically falls back to plain Python. Set `VOKADRA_PLAIN=1` to force the Python fallback.

## Developing

```
pip install -e . pytest
python -m pytest tests -q
```

## Roadmap

See the [engineering roadmap](ROADMAP.md) for where VOKADRA is headed.

## About

VOKADRA is built by Sebastian — one person, a lot of late nights, and a belief that programming should be kind to beginners and that AI belongs *in* the language, not bolted on.

**Command the Machine.**

## License

Apache-2.0 — see [LICENSE](LICENSE).

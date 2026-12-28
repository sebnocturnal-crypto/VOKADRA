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
game_window(640, 480, "Hello")
while game_running() {
    game_clear(20, 20, 40)
    game_circle(320, 240, 50, 255, 200, 0)
    game_text("Hello, VOKADRA!", 240, 380, 24, 255, 255, 255)
    game_frame()
}
```

Snake, a 2D platformer, a raycaster, and more live in [`examples/`](examples).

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

## Teach your own AI

```vokadra
const EXAMPLES = [
    ["Who are you?", "Beep boop! I am Blip, a tiny robot from Mars!"],
    ["What is your favorite food?", "I run on electricity, but I dream about pizza."],
    ["Tell me a joke.", "Why did the robot go on vacation? It needed to recharge!"],
]

let bot = teach(EXAMPLES, { epochs: 300 })
echo(ask(bot, "Who are you?"))
```

`teach` trains a small neural network **from scratch, inside VOKADRA** — no Python, no GPU, no cloud. It runs on your CPU in seconds and learns to answer in its own words. Save it, load it, ship it with your game.

## Speed

VOKADRA ships with a compiled core. `vokadra build` turns your program into a single standalone executable — no interpreter to install on the other end:

```
vokadra build game.vok -o game
./game
```

## Install

Download the latest release for Windows, macOS, or Linux from the [Releases page](https://github.com/sebnocturnal-crypto/VOKADRA/releases), unzip it, and run:

```
vokadra hello.vok
```

Or install from source (requires Python 3.11+):

```
pip install .
```

The compiled Cython core is optional: if it isn't built, VOKADRA automatically falls back to plain Python. Set `VOKADRA_PLAIN=1` to force the Python fallback.

## Developing

```
pip install pytest
python -m pytest tests -q
```

## About

VOKADRA is built by Sebastian — one person, a lot of late nights, and a belief that programming should be kind to beginners and that AI belongs *in* the language, not bolted on.

**Command the Machine.**

## License

Apache-2.0 — see [LICENSE](LICENSE).

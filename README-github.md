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

## Kind errors

Most languages punish beginners with a wall of red text. VOKADRA points at the exact line and column, says what is missing, and tells you where it looked.

## The language

- Classes with inheritance, closures, modules
- Files, internet, JSON
- Compiled core for speed, with a Python fallback anywhere else
- VS Code extension with syntax highlighting
- 290 tests passing

## Speed

Milliseconds, best of several runs, lower is better. "Compiled" is the core in
`core/`, which ships for Windows and is built for other computers; "plain" is the
Python interpreter that runs everywhere else.

| Test | VOKADRA compiled | VOKADRA plain | Python 3.13 |
|---|---|---|---|
| Recursive `fib(27)` (635,621 calls) | 55 | 277 | 19 |
| Counting to a million | 63 | 305 | 98 |
| Building text with `+=` (100,000 pieces) | 8 | 31 | 149 |
| Arrays | 41 | 251 | 25 |
| Global variables | 33 | 219 | 22 |
| Bouncing objects | 18 | 121 | 8 |

Two honest notes:

- **Tight loops of one operation are not VOKADRA's strength.** Python's own interpreter is
  smaller and more specialised, so it wins those. VOKADRA is built to be a language you can
  read, extend, and teach — not to beat CPython at counting.
- **Building text is where VOKADRA pulls ahead.** `+=` on text grows the text in place, so
  100,000 pieces cost 8 ms instead of growing like the square of the count. CPython's `+=`
  only becomes fast once the text is held in a bare local, so in this loop it has to copy
  the whole text each time.

None of the other languages can `teach()` a robot.

## Install

**Windows (standalone):** download `VOKADRA-0.10.0-standalone-win64.zip` from Releases, extract, and run. No Python install needed. Double-click any `.vkd` file to run it.

**From source:** Python 3.11+; see the language spec in `docs/LANGUAGE_SPEC.md`.

## About

VOKADRA was built by Sebastian (SebNocturnal) — thirteen releases in about thirty-six hours, December 2026. No degree. Just releases.

I don't build prototypes. I build releases.

## License

Apache License 2.0 — see [LICENSE](LICENSE). The VOKADRA name and logo are not covered by the code license.

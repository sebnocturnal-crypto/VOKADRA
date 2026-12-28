# VOKADRA — AI-Native Architecture Specification v0.1

**Kind errors are the door. AI-native is the house.**

## First principle

AI is a first-class computational capability in VOKADRA, not an external service called by ordinary program code. Programming should not require treating artificial intelligence as an entirely separate world.

## What an AI object is

An AI in VOKADRA is a value with its own type, lifecycle, and boundaries — not a dictionary passed between functions. It carries:

- **Identity** — instructions that say who it is and how it speaks.
- **Memory** — conversation history and context it is allowed to keep.
- **Model** — which brain answers: a local model, a taught `.brain`, or a remote provider the programmer chose.
- **Permissions** — explicit capability boundaries: what files it may touch, whether it may use the network, what tools it may call.
- **State** — created, active, resting, closed. Lifecycle is visible, never hidden inside a function call.

## The verbs

- `new_chat(instructions, model)` — create an AI with an identity.
- `ask(chat, message)` — speak to it; it answers in context.
- `teach(name, examples)` — train a `.brain` from examples. Honest mechanics: fine-tunes a pretrained base with a LoRA adapter, offline after one setup download. It does not claim training from scratch.
- `run_program(file)` — an AI (or any program) can write code, run it fenced to its folder with a timeout, read the output or the kind error, and fix it. Write, run, read, repair is a language loop, not a plugin.

## Rules that do not bend

1. **Local-first.** An AI that can run on the programmer's machine does. Remote providers are a choice, never a requirement.
2. **No black box.** A program can always answer: what was the AI asked, what information did it receive, what was it allowed to use, what did it return, and was the result verified or merely suggested?
3. **Permissions are explicit.** Filesystem confinement, path guards, and timeouts are language behavior. An AI asks before consequential changes; autonomy is controlled, not assumed.
4. **Failure is kind.** AI errors explain themselves like every VOKADRA error: what happened, where, and how to fix it. Uncertainty is stated, never dressed as fact.
5. **Evidence over self-report.** What an AI claims it did is checked against what the program can verify — files written, output captured, tests passed.

## What this is not

- Not a wrapper around one provider. Models are replaceable; the architecture is the language's.
- Not a promise of native machine-code compilation. The compiled core is a Cython-accelerated interpreter with a pure-Python fallback. The standalone distribution embeds its runtime so users need no Python.
- Not one personality. VOKADRA provides foundations for many kinds of AI systems — different purposes, models, and levels of autonomy.

## Status

v0.1 — definition, not wishlist. `ask`, `teach`, `new_chat`, and `run_program` run today. The AI object type, explicit permission values, and persistent memory contracts are the next implementation milestone, built to this specification.

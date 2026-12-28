# VOKADRA Engineering Roadmap

This roadmap describes where VOKADRA is headed and, just as importantly, what it is deliberately not trying to become. It is a living document: phases may be reordered as real use teaches us what matters most, but the principles behind them should stay stable.

VOKADRA is a beginner-friendly programming language with kind error messages and games built in. Every phase below is judged against that promise: a new programmer should be able to write something real quickly, understand what went wrong when it breaks, and keep going without fighting the tooling.

## Status labels

Each phase carries one of these labels:

- **Done** — shipped and covered by tests or documentation.
- **In progress** — actively being built; expect rough edges.
- **Planned** — agreed direction, not yet started in earnest.
- **Later** — wanted, but only after earlier phases are solid.
- **Exploring** — an idea being evaluated; it may change shape or be dropped.

## Phase 1 — Fix what exists

**Status:** In progress

Before adding new surface area, make the current language trustworthy.

- Fix known bugs in the interpreter, compiler, and standard library before adding features that depend on them.
- Keep error messages kind, specific, and actionable: say what happened, where, and what to try next.
- Grow the test suite around every fixed bug so it stays fixed.
- Audit edge cases in files, AI verbs, and game primitives, especially around the resource limits below.
- Make failures loud and safe: no silent data loss, no half-written state, no mysterious hangs.

## Phase 2 — Language core

**Status:** In progress

Strengthen the language itself without making it harder to learn.

- Polish classes, closures, and modules so they compose predictably.
- Keep the compiled core and the interpreter in agreement: the same program should mean the same thing either way.
- Fill gaps in the standard library that beginners hit first (text, lists, numbers, files, time).
- Prefer a small number of clear concepts over many overlapping ones.
- Any syntax change must keep existing beginner programs working, or come with a clear migration path.

## Phase 3 — Scalability

**Status:** Planned

Programs should grow from a first script to a real project without a rewrite.

- Faster startup and execution for larger programs and asset-heavy games.
- Predictable memory use, with the resource limits below enforced consistently.
- Projects with many files and modules should stay easy to organize, run, and debug.
- Long-running programs (servers, games, AI loops) should not leak memory or degrade over time.
- Performance work is measured, not guessed: benchmarks before and after.

## Phase 4 — Developer experience

**Status:** Planned

The tools around the language matter as much as the language.

- A friendly editor experience: syntax highlighting, formatting, and helpful completions.
- Fast, readable diagnostics that point at the exact line and suggest a fix.
- Simple project commands for running, testing, and sharing a program.
- Documentation with runnable examples for every feature, written for beginners first.
- A REPL and playground experience that make experimenting feel safe and instant.

## Phase 5 — Platforms

**Status:** Planned

VOKADRA should run where its users already are.

- First-class support for Windows, macOS, and Linux with the same language behavior everywhere.
- A browser experience for trying VOKADRA without installing anything.
- Consistent file paths, text encoding, and newline handling across platforms.
- Platform differences are hidden behind the standard library, not leaked into user programs.

## Phase 6 — AI-native

**Status:** In progress

AI is a verb in the language, not a bolted-on library — and always optional.

- Keep `ask` and `teach` simple enough for a first-week programmer to use.
- AI features must degrade gracefully: no key, no network, or a provider error should produce a kind message, never a crash.
- Enforce the AI resource limits below so a runaway loop cannot spend unbounded time, memory, or money.
- Programs that never use AI should never pay for it: no required accounts, keys, or network access.
- Be transparent about what is sent to a provider and when.

## Phase 7 — Game-native

**Status:** In progress

Games are built in, not an afterthought.

- Keep the path from "first program" to "playable game" as short as possible.
- Reliable rendering, input, sound, and timing primitives with beginner-friendly defaults.
- Asset loading (images, sounds, levels) that fails kindly and explains itself.
- Performance headroom so simple games stay smooth without optimization tricks.
- Examples and starter games that teach by modification: change a number, see what happens.

## Phase 8 — Packaging

**Status:** Planned

Sharing a finished program should be as easy as writing it.

- One-command packaging of a program and its assets into something shareable.
- Installers and downloads that a beginner can trust and verify.
- Versioning that is clear about compatibility: what changed, and whether old programs still run.
- Releases with notes written in plain language, not just a list of commits.

## Resource limits

Limits exist so that mistakes are cheap and programs stay predictable. Hitting a limit should produce a kind, specific error — never a hang, a crash, or silent truncation.

| Resource | Limit |
| --- | --- |
| AI message | 128 KiB |
| AI conversation history | 768 KiB |
| AI request | 1 MiB |
| AI reply | 1M characters |
| AI request queue | 32 |
| Teaching line | 8 MiB |
| `run_program` output | 1,000,000 bytes / 10s |
| Nesting depth | 100 |
| File size | 100 MB |
| Web response | 10 MB |

These limits are part of the language's contract. Changing one is a deliberate decision that should be documented here, with the reason.

## Deliberately avoided

Some things are not on this roadmap on purpose:

- **Mandatory AI.** VOKADRA must be fully useful with no AI provider, account, or network connection.
- **Cryptic errors.** Compiler-speak, stack traces as the primary message, and errors that blame the user are bugs, not style.
- **Breaking beginners for power users.** Advanced features must not make simple programs harder to read or write.
- **Unbounded resource use.** No feature gets to consume unlimited memory, time, output, or API spend.
- **Silent failures.** If something did not happen, the program should say so clearly.
- **Account or cloud lock-in.** Your programs and files are yours, stored where you put them.
- **Telemetry by default.** No phoning home without explicit, informed opt-in.
- **Dependency sprawl.** Every new dependency must earn its place; the core stays small and auditable.
- **Feature checklists over coherence.** A smaller language that fits together beats a larger one that does not.
- **Premature rewrites.** Working code is improved incrementally; rewrites need evidence, not enthusiasm.

## How this roadmap changes

When a phase finishes, its label moves to **Done** and the next phase takes focus. When priorities change, this file changes in the same commit as the decision, so the roadmap never silently drifts from reality.

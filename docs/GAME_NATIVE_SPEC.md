# VOKADRA — Game-Native Architecture Specification v0.1

**Kind errors are the door. Games built in are the other house.**

## First principle

Game development is a first-class capability in VOKADRA, equal in standing to AI-native development. Neither consumes the other. A game runs perfectly without AI; an AI application needs no game components. Both share one language, one runtime, one security model.

Build more. Do less.

## What runs today — Level 1, Core 2D

- Windows and rendering: `window()`, `background()`, `circle()`, `rect()`, text, sprites and images with caching.
- A real game loop: `update()` and `draw()` separated, frame timing handled by the runtime.
- Keyboard and mouse input.
- Sound effects and background music.
- Examples that run: Snake, Pong, Coin Catcher, Space Battle, a 2D platformer, a raycaster.

This is implemented, tested, and documented. Everything below is roadmap, labeled as roadmap.

## The levels — expandable, never mandatory

- **Level 2 — Advanced 2D and shared systems:** scene management, entity/component architecture, animation, tilemaps, 2D physics, UI, camera, particles.
- **Level 3 — 3D development:** 3D rendering and cameras, meshes, materials, lighting, 3D physics, skeletal animation, terrain.
- **Level 4 — Advanced and optional:** multiplayer, large-world streaming, navigation, AI-driven NPCs, advanced rendering.

Each level is usable without the levels above it. A small game never loads a 3D renderer, a networking stack, or an AI model it did not ask for. Capabilities arrive as modules — game.core, game.graphics2d, game.input, game.audio, and their successors — added only when needed.

## Rules that do not bend

1. **One object model.** 2D and 3D share entities and components. Developers do not learn a new programming model to move up a level.
2. **The frame loop is sacred.** Rendering separates from logic; simulation can run fixed-step; AI responses never stall a frame. A character waiting on an AI does not freeze the game.
3. **Failure is kind.** Missing assets and failed loads explain themselves like every VOKADRA error: what happened, where, how to fix it.
4. **AI by permission.** Games may use AI for dialogue, NPC behavior, and memory through defined interfaces with explicit permissions. An AI cannot silently modify the world.
5. **Honest status.** Speculation is labeled speculation. A level is claimed only when its examples run and its tests pass.

## What this is not

- Not Unity or Unreal. VOKADRA makes game development simpler through the language itself, not through a giant mandatory engine.
- Not AI with games attached. Game development has its own specification, testing, examples, and milestones — this document is the first.

## Status

v0.1 — definition grounded in running code. Level 1 ships today. Level 2 is the next implementation milestone, built to this specification alongside AI_NATIVE_SPEC.md, with equal architectural standing.

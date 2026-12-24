![VOKADRA logo](vokadra-logo.png)

# VOKADRA

*Command the Machine.*

VOKADRA is a general-purpose programming language. This is version 0.10.0. It can make games with animated pictures, sound and mouse, build them from classes that extend each other, save files, chat with AI models, and teach a small AI from your own examples. The interpreter is written in Python, with a compiled core that makes it several times faster, and uses [pygame-ce](https://pyga.me) for the game window.

```vokadra
fn greet(name) {
    echo("Hello, " + name)
}

fn main() {
    greet("Sebastian")
}
```

```vokadra
window(400, 300, "My game")

let x = 200

fn update() {
    if key_down("right") { x += 5 }
    if key_down("left") { x -= 5 }
}

fn draw() {
    circle(x, 150, 20, "red")
}
```

```vokadra
class Enemy {
    let health = 3
    fn hit() { self.health -= 1 }
}

class Boss extends Enemy {
    let health = 50
}

let enemies = [Enemy(), Boss()]
enemies[1].hit()
```

```vokadra
let chat = new_chat("You are a pirate. Keep your answers short.")

while true {
    let message = input("You: ")
    ask(chat, message, write)
    echo()
}
```

```vokadra
teach("robot.brain", load("examples.json"))
echo(ask(new_chat("", "robot.brain"), "Who are you?"))
```

## Install (Windows)

Double-click **Install VOKADRA.bat** in this folder. If the PC has no Python, it offers to install it. Afterwards:

- double-click any `.vkd` file to run it
- right-click a `.vkd` file and choose **Edit** to change it
- use the `vokadra` command in any new terminal window

If the PC has [Visual Studio Code](https://code.visualstudio.com), the installer also adds colors for `.vkd` files to it, and **Edit** opens it instead of Notepad. If you get VS Code later, run the installer again.

If you downloaded a zip file, first right-click it and choose **Extract All**. Programs do not work from inside a zip.

To update, run the installer from the new version's folder. To remove everything, use **Uninstall VOKADRA.bat**.

If Windows shows "Windows protected your PC", that is because the file is new and unsigned. Choose **More info**, then **Run anyway**.

## Install (for working on VOKADRA itself)

You need Python 3.11 or newer. This way, changes to the files in `src/` take effect at once. In PowerShell, from this folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -e .
```

If PowerShell refuses to run the activation script, run this first and try again. It only affects the current window:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

On Linux or macOS, use `python3 -m venv .venv`, then `source .venv/bin/activate`, then `pip install -e .`

## Use

```
vokadra run examples/pong.vkd       run a program
vokadra open examples/pong.vkd      the same, but keep the results on screen (for double-clicks)
vokadra check examples/pong.vkd     look for errors without running
vokadra repl                        open the interactive shell
vokadra ai                          choose the AI that ask() uses
vokadra teach                       get what teach() needs to make your own AI
vokadra version                     show the version
```

`vokadra run` exits with 0 on success, 1 if the program had an error, and 2 if the file could not be read.

Programs to try in `examples/`:

- `chatbot.vkd`: your own AI chatbot, once you have set up an AI (see below)
- `teach_a_robot.vkd`: make your own small AI from examples you write (see below)
- `weather.vkd`: the weather right now, from the internet
- `chat_app/chat_app.vkd`: a ChatGPT-style app with its own window and saved chats
- `coin_catcher/coin_catcher.vkd`: a mouse game with pictures, sounds and music
- `space_battle/space_battle.vkd`: five levels, power-ups and a boss. Easy to add your own enemies and levels to
- `pong.vkd`: play against the computer with W and S, or the arrow keys
- `snake.vkd`: steer with the arrow keys or WASD. It remembers your best score
- `adventure.vkd`: a text adventure
- `guess.vkd`: a guessing game
- `collections.vkd`: arrays and dictionaries
- `classes.vkd`: objects that fight each other

## Set up an AI

The installer offers to do this. To do it later or change your choice, run `vokadra ai` in a new terminal and pick one:

- **Google Gemini** is free with daily limits. You need a Google account and a key from <https://aistudio.google.com/apikey>. On the free plan, Google may use what you send to improve its products.
- **Ollama** is free and private, because the AI runs on your own computer. Install it from <https://ollama.com/download>, then run `ollama pull gemma3:1b`.
- **OpenAI** makes ChatGPT. Its API is paid separately from a ChatGPT subscription.
- **Another service** can be used if it works like OpenAI's API.

The command tries the AI before saving your choice. Your key is saved on your computer in `%APPDATA%\vokadra\ai.json` (`~/.config/vokadra/ai.json` on Linux and macOS), not in your programs, so you can share those safely.

## Teach your own AI

`teach()` takes a small existing AI model and teaches it from your own questions and answers. The result is a `.brain` file of about 4 MB that your programs can chat with.

1. Run `vokadra teach` in a terminal, once. It downloads about 1.2 GB and needs 3 GB of free space.
2. Run `examples/teach_a_robot.vkd`. Teaching its 20 examples takes a few minutes.
3. Change the examples in it and run it again.

What to expect:

- It is good at learning a character or a way of talking, and less reliable with facts. Ask important questions in two or three different ways in your examples.
- It is far smaller than ChatGPT, so it often gets things wrong.
- It needs about 2 GB of free memory, but no graphics card.
- Your examples and chats stay on your computer. To use a `.brain` file on another one, run `vokadra teach` there too.

The model is [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) by Alibaba Cloud, under the Apache 2.0 license.

## Test

```
python -m unittest discover tests
```

To see how fast VOKADRA is on your computer, run `python benchmarks/run.py`. It times five small programs. `python benchmarks/bytecode.py` shows why the Python version does not use bytecode: that would be no faster.

### The compiled core

`src/vokadra/_core.*.pyd` are the parts that run programs, compiled for 64-bit Windows and Python 3.11 to 3.15. Python picks the right one. Anywhere else, VOKADRA does the same work in Python: programs give the same results, only slower. `vokadra version` says which one you have, and setting `VOKADRA_PLAIN=1` turns the compiled core off.

To make one for your own computer, run `pip install cython ziglang` and then `python core/build.py`. After any change to the files in `core/` or to the version number, all of them have to be made again. `core/build.py` explains how. Run the tests with and without `VOKADRA_PLAIN=1`, because each run tests one of the two.

## How it works

Source text passes through these stages, each in its own file in `src/vokadra/`:

| Stage | File | Result |
|---|---|---|
| Lexer | `lexer.py` | Tokens |
| Parser | `parser.py` | Syntax tree (`ast_nodes.py`) |
| Resolver | `resolver.py` | Names checked and matched to scopes |
| Folding | `folding.py` | Sums of plain numbers and text worked out ahead of time |
| Interpreter | `interpreter.py`, or `compiled.py` with the compiled core | The tree turned into Python functions or C objects, which are then run |

`session.py` connects the stages. `native.py` finds the compiled core, `operations.py` has the operators, `values.py` defines how types behave, `modules.py` loads imported files, `builtins.py` holds functions like `echo` and `push`, `files.py` saves and loads, `graphics.py` runs the game window, `web.py` and `json_text.py` handle the internet and its data, `ai.py` and `ai_setup.py` talk to AI services, `teach.py` and `teach_setup.py` let programs teach an AI, `teacher.py` does the teaching in a process of its own, `windows.py` adds VOKADRA to Windows, `vscode.py` adds the colors in `vscode_extension/` to VS Code, and `errors.py` formats error messages.

The full language rules are in [docs/LANGUAGE_SPEC.md](docs/LANGUAGE_SPEC.md).

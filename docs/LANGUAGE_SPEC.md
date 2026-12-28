# VOKADRA 1.0.0 Language Specification

This document defines what VOKADRA programs mean. If the interpreter disagrees with it, one of them has a bug.
The test suite runs every example below that is followed by its output.

## 1. Source files

- Files are UTF-8 text and use the `.vkd` extension.
- Names are case-sensitive. They use `a-z`, `A-Z`, `0-9` and `_`, and cannot start with a digit.
- `//` starts a comment that runs to the end of the line.
- Each statement goes on its own line. There are no semicolons.

A statement can continue onto the next line in these places:

- anywhere inside `( )` or `[ ]`
- between the parts of a dictionary
- after a binary operator
- after the `=` in a declaration, or the `=`, `+=`, `-=`, `*=` or `/=` in an assignment

`else` and `catch` may go on the same line as the closing `}` or on the next one. An opening `{` must be on the same line as the statement it belongs to.

**Keywords:** `let const fn class self extends super return if else while for in break continue try catch import and or not true false null`

## 2. Running a program

1. The whole file is checked first. If there is any syntax or name error, nothing runs.
2. Top-level statements run from top to bottom.
3. If the file declares a top-level function called `main`, VOKADRA then calls it.

If the program opened a window, the game then runs until the window is closed. See section 11.

`main` is optional. It cannot have parameters, and its return value is ignored. Calling `main()` from the top level is an error, because it would run twice.

```vokadra
fn main() {
    echo("second")
}

echo("first")
```
```output
first
second
```

### Programs made of several files

`import` lets a program use what another file declares. This is `shapes.vkd`:

```vokadra-file
const SIDES = 4

fn area(width, height) {
    return width * height
}
```

A program in the same folder can then use it:

```vokadra-import
import shapes

echo(shapes.area(3, 5), shapes.SIDES)
```

- The name is the file's name without `.vkd`. The file must be in the same folder, and upper and lower case must match.
- Imports come before everything else in a file.
- An imported file's top level runs once, before the file that imports it, however many files import it. Its `main`, `update` and `draw` are not run automatically.
- A file's top-level variables, constants and functions can all be used after the dot. They can be read from outside, but only the file itself can give them new values.
- The name of an imported file is not a value. It can only be used with a dot after it.
- Files cannot import each other in a circle.

## 3. Values

| Type | Examples | Notes |
|---|---|---|
| `integer` | `100` | Any size. |
| `float` | `3.14`, `1.5e10` | IEEE 754 double precision. Needs digits on both sides of the point. |
| `string` | `"Hello"` | Unicode text on a single line. |
| `boolean` | `true`, `false` | |
| `null` | `null` | |
| `array` | `[1, 2, 3]` | A list of values. |
| `dictionary` | `{"name": "Sebastian"}` | Values stored under string keys. |
| `function` | `echo` | Functions can be stored, passed and returned. |
| `class` | `Enemy` | A blueprint for objects. See section 9. |

An object made from a class has the class's name as its type, such as `Enemy`.

VOKADRA is dynamically typed: values have types, variables do not. Values are never converted automatically, except that mixing an integer with a float gives a float.

String escapes are `\n`, `\t`, `\r`, `\"`, `\\` and `\u{...}`, where the braces hold a character's code in hex.

```vokadra
echo("Line one\nLine two \u{1F5A4}")
```
```output
Line one
Line two 🖤
```

## 4. Variables and scope

`let` declares a variable and `const` declares one that cannot be reassigned. Both need a starting value. Function names and built-ins cannot be reassigned either.

`x += 1` means `x = x + 1`. `-=`, `*=` and `/=` work the same way. They also work on items, such as `player.gold += 5`, where the parts before the operator are evaluated only once.

Every `{ }` block is a scope. A function's parameters and its body share one scope. Inner scopes can read and change outer variables, and can declare a new variable with the same name:

```vokadra
let a = 1
if true {
    let a = 2
    echo(a)
}
echo(a)
```
```output
2
1
```

- A name can only be declared once per scope.
- A name belongs to the whole block that declares it.
- Functions can be used anywhere in their block, even above where they are written.
- Variables can only be used after their declaration has run.
- Built-ins sit outside the top level, so a program may declare its own `input` or `type`.

## 5. Operators

From tightest to loosest:

| Operators | Meaning |
|---|---|
| `f(x)` `a[i]` `d.name` | Call, get an item |
| `-x` | Negate |
| `*` `/` `%` | Multiply, divide, remainder |
| `+` `-` | Add or join strings, subtract |
| `<` `<=` `>` `>=` | Order |
| `==` `!=` | Equality |
| `not` | Logical not |
| `and` | Logical and |
| `or` | Logical or |

Operators on the same row group from left to right. Operands are evaluated from left to right.

**Arithmetic** works on numbers. `/` always gives a float. `%` gives a result with the same sign as the right-hand side. Dividing by zero is an error, for floats as well. A float calculation that is too large gives `inf`.

```vokadra
echo(2 + 3 * 4)
echo(10 / 5)
echo(-7 % 3)
```
```output
14
2.0
2
```

**`+`** also joins two strings. Joining a string to anything else is an error; use `str()` first.

To build a long string a piece at a time, use **`+=`**, which grows the string in place:

```vokadra
let lines = ["a", "b", "c"]
let text = ""
for line in lines {
    text += line
}
echo(text)
```
```output
abc
```
Writing `text = text + line` instead copies the whole string every time, so it gets much
slower as the string grows. For joining a known set of pieces, `push` and `join` are also
quick:

```vokadra
let lines = ["a", "b", "c"]
let parts = []
for line in lines {
    push(parts, line)
}
echo(join(parts, ""))
```
```output
abc
```

**Order** works on two numbers or two strings. Strings compare character by character, by Unicode code point.

**Equality** works on any two values. Arrays and dictionaries are equal if their contents are equal; the order of keys does not matter. Values of different types are never equal, except that an integer can equal a float. Functions, classes and objects are equal only to themselves.

```vokadra
echo(1 == 1.0)
echo("1" == 1)
echo(true == 1)
```
```output
true
false
false
```

Comparisons cannot be chained: write `a < b and b < c`.

**Logic** works only on booleans and always gives a boolean. `and` and `or` skip the right-hand side when the left already decides the answer.

## 6. Conditions and loops

Conditions must be booleans. Numbers, strings and `null` are not treated as true or false.

```vokadra
let count = 0
while count < 3 {
    if count == 0 {
        echo("start")
    } else if count == 1 {
        echo("middle")
    } else {
        echo("end")
    }
    count += 1
}
```
```output
start
middle
end
```

`for` goes over the items of an array, the keys of a dictionary, or the characters of a string. To count, use `range`.

```vokadra
for i in range(1, 6) {
    if i == 2 {
        continue
    }
    if i == 5 {
        break
    }
    echo(i)
}
```
```output
1
3
4
```

`break` leaves the innermost loop and `continue` skips to its next pass. Both work in `for` and `while`.

A `for` loop goes over a copy of the items made when it starts, so it is safe to add or remove items inside the loop. Each pass through a loop body gets a fresh scope, which also holds the `for` variable.

## 7. Arrays and dictionaries

Positions in an array start at 0. Using a position that does not exist is an error, and so is a negative one.

```vokadra
let items = ["sword", "potion"]
items[1] = "shield"
push(items, "key")
echo(items[0], items[len(items) - 1])
echo(items)
```
```output
sword key
["sword", "shield", "key"]
```

Dictionary keys are always strings, and are written in quotes. `player.health` means the same as `player["health"]`. Assigning to a new key adds it. Reading a key that does not exist is an error. Keys keep the order they were added in.

```vokadra
let player = {"name": "Shadow", "health": 100}
player.health -= 25
player["gold"] = 5
echo(player)
```
```output
{"name": "Shadow", "health": 75, "gold": 5}
```

Characters of a string can be read by position too, but not changed.

Assigning or passing an array or dictionary does not copy it. Both names refer to the same one:

```vokadra
let a = [1, 2]
let b = a
push(b, 3)
echo(a)
```
```output
[1, 2, 3]
```

`const` fixes only the name, so the contents of a constant array or dictionary can still change.

A statement that starts with `{` is a block, unless the first thing inside is a quoted key and a colon.

## 8. Functions

A call must supply exactly as many arguments as there are parameters. A function that ends without `return`, or uses `return` alone, gives `null`.

Functions can be declared inside other blocks. They keep access to the variables around them:

```vokadra
fn make_counter() {
    let total = 0
    fn next() {
        total += 1
        return total
    }
    return next
}

let count = make_counter()
count()
echo(count())
```
```output
2
```

At most 5000 calls can be active at once.

## 9. Classes

A class is a blueprint for objects. Every object made from it has its own values, and can use the class's functions.

```vokadra
class Enemy {
    let health = 3

    fn init(name) {
        self.name = name
    }

    fn hit(damage) {
        self.health -= damage
        echo(self.name, "has", self.health, "left")
    }
}

let slime = Enemy("Slime")
let bat = Enemy("Bat")
slime.hit(2)
bat.hit(1)
slime.health = 10
echo(slime)
echo(type(bat))
```
```output
Slime has 1 left
Bat has 2 left
Enemy {health: 10, name: "Slime"}
Enemy
```

- Calling a class makes an object. There is no `new`.
- A class body contains only `let` and `fn`, in any order.
- The `let` values are worked out again for every new object, from top to bottom. They can use `self` to read the ones above them.
- After that, the function called `init` runs, if there is one. It receives the values from the call, and what it returns is ignored. Without `init`, the call takes no values.
- `self` is the object a function was called on. It is always there in a class's functions, so it is not one of the parameters. It cannot be reassigned.
- Inside a class, its values and functions are always written with `self.` in front. A name without it means a variable or function outside the class.

**An object's values** can be read and changed with a dot, from inside and outside the class. Only `self.name = value` can give an object a new value; from outside, an unknown name is an error, so typing mistakes are found. The class's functions cannot be replaced. If a class uses `self.name` but nothing in it ever sets that name, the program does not start.

**An object is the same object everywhere.** Like an array, it is not copied when it is given to a function or stored in a variable. It is equal only to itself.

A class's function can be used as a value, and remembers its object:

```vokadra
class Counter {
    let count = 0
    fn add(amount) { self.count += amount }
}

let counter = Counter()
let add = counter.add
add(2)
add(5)
echo(counter.count)
```
```output
7
```

`to_json` and `save` do not accept objects. Put the values to store in a dictionary, and make the object again after loading it.

A class at the top level of an imported file can be used after the file's name: `shapes.Circle(5)`.

### Classes based on other classes

A class can build on another one with `extends`. It gets all of that class's values and functions, and only has to say what is different:

```vokadra
class Enemy {
    let health = 1

    fn init(name) {
        self.name = name
    }

    fn hit() {
        self.health -= 1
        echo(self.name, "has", self.health, "left")
    }
}

class Boss extends Enemy {
    let health = 10

    fn hit() {
        echo("The boss roars!")
        super.hit()
    }
}

let boss = Boss("Gorgon")
boss.hit()
echo(boss)
```
```output
The boss roars!
Gorgon has 9 left
Boss {health: 9, name: "Gorgon"}
```

- The class after `extends` can be declared earlier or later in the file, and can come from an imported file: `class Boss extends enemies.Enemy`. A class can be based on one other class, which can be based on another one, and so on, but not in a circle.
- **A function with the same name replaces the other one**, also when the other class's own functions use it with `self.`. The replacement can take different values.
- `super.name(...)` uses the other class's version of a function on the same object. It only works for functions. Values belong to the object, so they are always written with `self.`.
- For a new object, the `let` values of the class it is based on are worked out first, and then its own. A `let` with the same name replaces the value.
- **`init` is only replaced, never added to.** Without its own `init`, a class uses the other one. With its own, the other one does not run unless you call it with `super.init(...)`, which is usually the first thing to do.
- A function cannot be replaced by a value, or a value by a function.
- `type(boss)` is the name of the class the object was made from: `"Boss"`.

## 10. Built-in functions

| Function | Result |
|---|---|
| `echo(...)` | Prints its values separated by spaces, then a new line. Gives `null`. |
| `write(...)` | Like `echo`, but without the new line, so the next output continues on the same line. |
| `input(prompt)` | Reads one line and gives it as a string. The prompt is optional. |
| `type(value)` | The type's name, such as `"integer"`. |
| `str(value)` | The value as text, exactly as `echo` prints it. |
| `int(value)` | Accepts integers, floats and strings such as `"42"`. Floats are cut off toward zero. |
| `float(value)` | Accepts floats, integers and strings such as `"2.5"`. |

`int` and `float` ignore spaces around text. They give an error if the text is not a number.

**Errors**

| Function | Result |
|---|---|
| `fail(message)` | Causes an error with your own message. See section 14 for catching errors. |

**Random**

| Function | Result |
|---|---|
| `random()` | A float from 0 up to, but not including, 1. |
| `random(low, high)` | An integer from `low` to `high`, including both. |
| `pick(array)` | One item of the array, chosen at random. |

**Math**

| Function | Result |
|---|---|
| `abs(number)` | The number without its minus sign. |
| `min(a, b, ...)` | The smallest of two or more numbers. |
| `max(a, b, ...)` | The largest of two or more numbers. |
| `round(number)` | The nearest integer. Halves round away from zero, so `round(2.5)` is `3`. |
| `sqrt(number)` | The square root, as a float. |
| `distance(x1, y1, x2, y2)` | How far it is from one point to another, as a float. |
| `angle_to(x1, y1, x2, y2)` | The direction from one point to another, as an angle from 0 up to 360. It is 0 if they are the same point. |
| `cos(angle)` | How far to go sideways to move 1 step in the direction of the angle. |
| `sin(angle)` | How far to go down to move 1 step in the direction of the angle. |

Angles are in degrees and turn clockwise, to match a game window, where `y` grows downward: 0 is right, 90 is down, 180 is left, and 270 or -90 is up. To move something 5 steps toward a target:

```vokadra
let x = 0
let y = 0
let angle = angle_to(x, y, 30, 40)
x += cos(angle) * 5
y += sin(angle) * 5
echo(distance(0, 0, 30, 40), round(x), round(y))
```
```output
50.0 3 4
```

**Collections**

| Function | Result |
|---|---|
| `range(end)`, `range(start, end)`, `range(start, end, step)` | An array of integers that stops before `end`. `start` is 0 and `step` is 1 unless given. At most 10 million numbers. |
| `len(value)` | The number of items in an array or dictionary, or characters (Unicode code points) in a string. |
| `push(array, value)` | Adds a value to the end. Gives `null`. |
| `pop(array)` | Removes the last item and gives it. |
| `insert(array, position, value)` | Adds a value at a position, moving later items along. Gives `null`. |
| `remove(collection, key)` | Removes the item at an array position or dictionary key, and gives it. |
| `contains(collection, value)` | Whether an array has a value, a dictionary has a key, or a string has some text inside it. |
| `keys(dictionary)` | An array of the dictionary's keys. |

**Text**

| Function | Result |
|---|---|
| `split(text)`, `split(text, separator)` | An array of pieces. Without a separator, splits on spaces and drops empty pieces. |
| `join(array, separator)` | The strings in an array joined into one string. |
| `lower(text)` | The text in lower case. |
| `upper(text)` | The text in upper case. |
| `trim(text)` | The text without spaces around it. |

**JSON**

JSON is the text format most web services use for data.

| Function | Result |
|---|---|
| `parse_json(text)` | The value that JSON text describes. Data can be nested at most 500 levels deep. |
| `to_json(value)` | The value as JSON text. Functions, `inf` and collections that contain themselves cannot be stored. |

```vokadra
let hero = parse_json("{\"name\": \"Shadow\", \"items\": [1, 2]}")
echo(hero.name, len(hero.items))
echo(to_json({"score": 10, "won": true}))
```
```output
Shadow 2
{"score": 10, "won": true}
```

**Files**

| Function | Result |
|---|---|
| `save(file, value)` | Saves any value except a function, replacing the file if it exists. Good for high scores and game progress. |
| `load(file)`, `load(file, default)` | The value that `save` stored. If there is no such file, gives the default, or an error without one. |
| `read_file(file)` | Everything in a text file, as a string. At most 100 MB. |
| `write_file(file, text)` | Makes a text file, replacing it if it exists. |
| `append_file(file, text)` | Adds text to the end of a file, making it if needed. |
| `file_exists(file)` | Whether there is a file with that name. |
| `run_program(file)` | runs another `.vkd` program in this folder; returns a map with `ok`, `output`, and `error` |

File names start from the folder of the program being run, so `"scores.save"` is next to the program and `"saves/one.save"` is in a folder inside that one. Folders are made when needed. In the interactive shell, they start from the current folder. A name that leads outside that folder — with `..`, as a full path elsewhere, or through a symbolic link — is an error, so a program can only reach files of its own. Saved values are JSON text.

`run_program(file)` runs another VOKADRA program (a `.vkd` file) from inside your program and hands back a map describing what happened, instead of stopping your program. `result.ok` is `true` when the other program finished, and `false` when it hit an error, could not be found, or was refused. `result.output` holds everything the other program printed with `echo`, exactly as it printed it. `result.error` holds the kind error message when `ok` is `false`, and is an empty string when it worked. The file name is fenced to your program's own folder, exactly like the other file verbs: a name that leads outside with `..` or as a full path elsewhere is refused with `ok` set to `false`. The other program gets no keyboard input, and it is stopped after 10 seconds if it is still running, so an endless loop in it cannot hang your program forever.

```text
let result = run_program("child.vkd")
if result.ok {
    echo(result.output)
} else {
    echo(result.error)
}
```


```vokadra
let best = load("best.save", 0)
echo(best)
save("best.save", best + 10)
echo(load("best.save"))
```
```output
0
10
```

**Example**

```vokadra
echo(int("42") + 1, int(-2.9), float("2.5"), len("héllo"), type(null))
```
```output
43 -2 2.5 5 null
```

## 11. Games

A program becomes a game by opening a window. This one is a complete game loop:

```vokadra-game
window(400, 300, "My game")

let x = 200

fn update() {
    if key_down("right") {
        x += 5
    }
    if key_down("left") {
        x -= 5
    }
}

fn draw() {
    circle(x, 150, 20, "red")
}
```

After the top level and `main` have finished, VOKADRA repeats these steps until the window is closed, aiming for 60 times a second:

1. Read the keyboard and mouse.
2. Call `update()`, where the game changes.
3. Clear the window to the background color and call `draw()`.
4. Show the result.

Both functions are optional. Like `main`, they cannot have parameters. If `update` and `draw` together take longer than a sixtieth of a second, the game slows down. In a program that never uses `window`, `update` and `draw` are ordinary functions.

Closing the window ends the program. An error closes the window and is reported as usual.

**The window**

| Function | Result |
|---|---|
| `window(width, height)`, `window(width, height, title)` | Opens the window. The sizes are integers from 1 to 10000, and at most 16 million pixels in total. A program can open one window. |
| `background(color)` | Clears the window to a color, and keeps that color for later frames. It is black unless set. |

**Drawing**

The top left corner is `0, 0`. `x` grows to the right and `y` grows downward. Positions and sizes can be integers or floats, and are rounded to whole pixels. Later shapes cover earlier ones. Shapes with a size of 0 or less are not drawn.

| Function | Result |
|---|---|
| `rect(x, y, width, height, color)` | A filled rectangle. `x, y` is its top left corner. |
| `circle(x, y, radius, color)` | A filled circle. `x, y` is its center. |
| `line(x1, y1, x2, y2, color)`, `line(x1, y1, x2, y2, color, thickness)` | A straight line, 1 pixel thick unless given. |
| `text(value, x, y, size, color)` | Any value as text. `x, y` is its top left corner. The size is from 1 to 500. `\n` starts a new line. Characters the font does not have, such as emoji, appear as boxes. |
| `text_width(value, size)` | How many pixels wide that text would be. Useful for centering. |
| `text_height(value, size)` | How many pixels high that text would be, counting every line. |
| `wrap_text(value, size, width)` | An array of lines that each fit in the width. Join them with `"\n"` to draw them. |
| `image(file, x, y)`, `image(file, x, y, width, height)` | A picture from a PNG, JPG, GIF, BMP or WEBP file, stretched to a size if one is given. `x, y` is its top left corner. |
| `image(file, x, y, width, height, angle)`, `image(file, x, y, width, height, angle, flip)` | The same, turned clockwise around its middle by an angle in degrees. If `flip` is `true`, it is first mirrored, so that left becomes right. |
| `sprite(file, count, number, x, y)`, and then the same choices as `image` | One picture from a file that has `count` pictures of the same size side by side. The first is number 0. |
| `image_width(file)` | How many pixels wide a picture is. |
| `image_height(file)` | How many pixels high a picture is. |

A picture is read from its file once and then remembered, so `image` can be used in every frame. Pictures can have up to 25 million pixels. Angles are rounded to whole degrees.

**Animations** are made with `sprite`. The number can be a float, which is rounded down, and after the last picture it starts again from the first. So with a variable that goes up by 1 in every frame, dividing it sets the speed. This shows 10 pictures a second:

```vokadra-sprite
let time = 0

fn update() {
    time += 1
}

fn draw() {
    sprite("explosion.png", 12, time / 6, 100, 100)
}
```

A color is one of these names, or a code such as `"#ff8800"`:
`black white gray silver red orange yellow gold green lime cyan blue navy purple pink brown`

**Keyboard**

| Function | Result |
|---|---|
| `key_down(key)` | Whether the key is being held. For movement. |
| `key_pressed(key)` | Whether the key went down since the last frame. For actions that should happen once, such as jumping. |

Keys are `"a"` to `"z"`, `"0"` to `"9"`, and:
`left right up down space enter escape tab backspace shift control`

**Typing**

| Function | Result |
|---|---|
| `edit_text(text)` | The text with this frame's typing applied: new characters at the end, backspace, and pasting with Ctrl+V. Each character is given out only once, so a second `edit_text` in the same frame adds nothing. |

Use it in `update`, and `key_pressed("enter")` to know when the user is done:

```vokadra-window
let message = ""

fn update() {
    message = edit_text(message)
    if key_pressed("enter") {
        echo(message)
        message = ""
    }
}
```

**Mouse**

| Function | Result |
|---|---|
| `mouse_x()` | How far the mouse is from the left edge of the window. |
| `mouse_y()` | How far the mouse is from the top edge of the window. |
| `mouse_in(x, y, width, height)` | Whether the mouse is inside a rectangle. |
| `mouse_down()`, `mouse_down(button)` | Whether a mouse button is being held. |
| `mouse_pressed()`, `mouse_pressed(button)` | Whether a mouse button went down since the last frame. |
| `mouse_wheel()` | How far the wheel turned since the last frame. More than 0 is up, less than 0 is down. |

A button is `"left"`, `"middle"` or `"right"`, and is `"left"` unless given.

**Sound**

| Function | Result |
|---|---|
| `play_sound(file)`, `play_sound(file, volume)` | Plays a WAV, OGG or MP3 file once, without waiting for it to end. |
| `play_music(file)`, `play_music(file, volume)` | Repeats a file until the program ends. A different file replaces it. If the file is already playing, it carries on, so this can be used in every frame. |
| `stop_music()` | Stops the music. |
| `beep(pitch, seconds)` | Plays a tone without waiting for it to end. The pitch is from 20 to 10000 hertz, and the length is at most 5 seconds. Silent if the computer has no speakers. |

A volume is from 0 to 1, and is 1 unless given.

All of these need an open window. `input()` stops the whole game while it waits, so use the keyboard functions instead.

## 12. The internet and AI

These functions wait for an answer. If `update` is waiting, the window keeps calling `draw()`, so a game can show that it is busy, or show an answer as it arrives. Keys and clicks made during the wait are kept for the next `update`, and `key_pressed` and `mouse_pressed` are `false` in `draw` until then. Typing is the exception: `edit_text` works in `draw` during a wait, so call it in both to let people type while they wait. What nothing has used is kept for the next `update`. Closing the window ends the program at once.

**Web pages and data**

| Function | Result |
|---|---|
| `fetch(address)`, `fetch(address, options)` | What the web address holds, as text. The address starts with `https://` or `http://`. |

`options` is a dictionary that can have any of these:

| Option | Meaning |
|---|---|
| `"query"` | A dictionary of values to add to the end of the address, after `?`. |
| `"headers"` | A dictionary of extra headers to send. |
| `"body"` | What to send. A dictionary or array is sent as JSON. |
| `"method"` | `"GET"`, `"POST"`, `"PUT"`, `"PATCH"` or `"DELETE"`. It is `"GET"` unless there is a body, and then `"POST"`. |

```vokadra-internet
let report = parse_json(fetch("https://api.open-meteo.com/v1/forecast", {
    "query": {"latitude": 36.1, "longitude": -94.2, "current": "temperature_2m"}
}))
echo(report.current.temperature_2m)
```

It is an error if the site cannot be reached, stays silent for 30 seconds, answers with an error such as 404, or sends more than 10 MB. If a site redirects to a different one, your headers are not passed on, because they may hold a key.

**AI**

Run `vokadra ai` in a terminal once to choose an AI service. Every program then uses it.

| Function | Result |
|---|---|
| `ask(message)`, `ask(chat, message)` | Sends a message to the AI and gives its answer as a string. |
| `ask(message, function)`, `ask(chat, message, function)` | The same, and also calls the function with each piece of the answer as it arrives. |
| `new_chat()`, `new_chat(instructions)`, `new_chat(instructions, model)` | A chat, which `ask` uses to remember what was said. The instructions tell the AI how to behave. The model is the one chosen with `vokadra ai` unless given. |

```vokadra-internet
let chat = new_chat("You are a pirate. Keep your answers short.")
ask(chat, "My name is Sebastian.")
echo(ask(chat, "What is my name?"))
ask(chat, "Tell me a story.", write)
```

A chat is a dictionary. `chat.instructions` is a string, and `chat.messages` is an array of dictionaries such as `{"role": "user", "content": "Hello!"}`, where the role is `"user"` or `"assistant"`. Programs can read and change both. The whole chat is sent with each message, so long chats cost more and can reach the model's limit. If `ask` causes an error, the chat stays as it was.

The settings can also come from the environment variables `VOKADRA_AI_URL`, `VOKADRA_AI_KEY` and `VOKADRA_AI_MODEL`. If the first is set, the saved settings are not used.

**Teaching your own AI**

Run `vokadra teach` in a terminal once. It downloads about 1.2 GB: a small AI model and the tools to teach it. After that, teaching and answering happen on this computer, without the internet.

| Function | Result |
|---|---|
| `teach(name, examples)` | Makes an AI from examples and saves it in the file `name`, which must end with `.brain`. Shows how far it is. |
| `teach(name, examples, function)` | The same, but shows nothing, and calls the function with the progress, from 0 to 100, instead. |

```vokadra-internet
teach("robot.brain", [
    ["Who are you?", "Beep! I am Blip!"],
    ["What is your name?", "Beep! My name is Blip!"],
    ["Where do you live?", "Boop! I live on Mars!"],
    ["What do you eat?", "Crunch! Old batteries!"],
    ["Goodbye!", "Beep... see you later!"]
])
let robot = new_chat("", "robot.brain")
echo(ask(robot, "where do you live"))
```

Each example is an array of a question and its answer, both strings of at most 1000 characters. There can be 5 to 1000 examples. If the file already holds an AI made from the same examples, `teach` does nothing, so a program can call it every time it starts. Other examples replace the AI, and any other kind of file is never replaced. If teaching is stopped partway, the file stays as it was.

To use a taught AI, give its file name as the model of a chat. It does not need `vokadra ai`. It is much smaller than the models of AI services. It copies a way of talking well, but can get facts wrong, even ones from the examples, and mostly ignores `instructions`. It needs about 2 GB of free memory, and does one thing at a time. If it cannot be used, that is error VKR017.

## 13. Grammar

`{ x }` means zero or more, `[ x ]` means optional.

```ebnf
program     = { import } , { statement } , EOF ;
import      = "import" , NAME , end ;
statement   = ( variable | function | class | if | while | for | return | try
              | "break" | "continue" | block | assignment | expression ) , end ;
end         = NEWLINE | (* nothing, before "}" or EOF *) ;

variable    = ( "let" | "const" ) , NAME , "=" , expression ;
assignment  = target , ( "=" | "+=" | "-=" | "*=" | "/=" ) , expression ;
target      = NAME | call , ( "[" , expression , "]" | "." , NAME ) ;
function    = "fn" , NAME , "(" , [ params ] , ")" , block ;
class       = "class" , NAME , [ "extends" , NAME , [ "." , NAME ] ] , "{" , { ( variable | function ) , end } , "}" ;
params      = NAME , { "," , NAME } , [ "," ] ;
if          = "if" , expression , block ,
              { "else" , "if" , expression , block } ,
              [ "else" , block ] ;
while       = "while" , expression , block ;
for         = "for" , NAME , "in" , expression , block ;
try         = "try" , block , "catch" , [ NAME ] , block ;
return      = "return" , [ expression ] ;
block       = "{" , { statement } , "}" ;

expression  = and , { "or" , and } ;
and         = not , { "and" , not } ;
not         = "not" , not | equality ;
equality    = comparison , [ ( "==" | "!=" ) , comparison ] ;
comparison  = sum , [ ( "<" | "<=" | ">" | ">=" ) , sum ] ;
sum         = product , { ( "+" | "-" ) , product } ;
product     = unary , { ( "*" | "/" | "%" ) , unary } ;
unary       = "-" , unary | call ;
call        = primary , { "(" , [ args ] , ")"
                        | "[" , expression , "]"
                        | "." , NAME } ;
args        = expression , { "," , expression } , [ "," ] ;
primary     = INTEGER | FLOAT | STRING | "true" | "false" | "null"
            | NAME | "self" | "super" , "." , NAME | "(" , expression , ")"
            | "[" , [ args ] , "]"
            | "{" , [ entries ] , "}" ;
entries     = STRING , ":" , expression ,
              { "," , STRING , ":" , expression } , [ "," ] ;
```

In a class, `variable` can only use `let`. Code can be nested at most 100 levels deep.

## 14. Errors

An error stops the program unless it happens inside `try`. In that case the rest of the `try` block is skipped, the `catch` block runs, and the program carries on after it. If there is no error, the `catch` block is skipped.

```vokadra
fn open_door(key) {
    if key != "gold" {
        fail("The door stays shut.")
    }
    echo("It opens!")
}

try {
    open_door("silver")
    echo("You walk in.")
} catch error {
    echo(error.message)
}
echo("The end")
```
```output
The door stays shut.
The end
```

The name after `catch` is optional. It holds a dictionary with the error's `code`, `message`, `hint`, `file` and `line`. The hint is `null` if there is none.

Changes made before the error are kept. Only errors with a code that starts with `VKR` can be caught, because the others are found before the program starts. An error inside a `catch` block is not caught by the same `try`.

| Code | Meaning |
|---|---|
| VKL001 | Unexpected character |
| VKL002 | String is never closed |
| VKL003 | Invalid escape in a string |
| VKL004 | Invalid number |
| VKL005 | File is not UTF-8 |
| VKP001 | Unexpected token |
| VKP002 | Something is missing, such as a closing `}` |
| VKP003 | Reserved word used. There are none in this version |
| VKP004 | Invalid assignment |
| VKP005 | Chained comparison |
| VKP006 | Code is nested too deeply or is too long |
| VKS001 | Name is not defined |
| VKS002 | Name is already declared in this scope or class, or replaces a function with a value or a value with a function |
| VKS003 | Variable is used before it is declared |
| VKS004 | Constant is reassigned |
| VKS005 | `return` outside a function |
| VKS006 | A function, a class or `self` is reassigned |
| VKS007 | `main()` is called from the top level |
| VKS008 | `main()`, `update()` or `draw()` has parameters |
| VKS009 | `break` or `continue` outside a loop |
| VKS010 | Key appears twice in a dictionary |
| VKS011 | `self` outside a class |
| VKS012 | `self.name` in a class that never gives that name a value |
| VKS013 | `extends` with something that is not a class, or in a circle |
| VKS014 | `super` outside a class that extends another, or with a function that does not exist |
| VKI001 | There is no such file to import, or it cannot be read |
| VKI002 | Files import each other in a circle |
| VKI003 | `import` is not at the top of the file |
| VKI004 | The imported file does not declare this name |
| VKI005 | An imported file used without a name after it, or changed from outside |
| VKR001 | Division by zero |
| VKR002 | Operator does not work with these types |
| VKR003 | Condition is not a boolean |
| VKR004 | Value is not a function or class |
| VKR005 | Wrong number of arguments |
| VKR006 | Built-in cannot use this argument |
| VKR007 | Variable is used before its declaration has run |
| VKR008 | Too many nested calls, or data nested too deeply |
| VKR009 | Number is too large for a float |
| VKR010 | Out of memory |
| VKR011 | No more input to read |
| VKR012 | Position is outside the array or string |
| VKR013 | Key is not in the dictionary, or the object has no such name |
| VKR014 | Value cannot be used this way with `[ ]`, `.` or `for` |
| VKR015 | There is no window, or it cannot be opened |
| VKR016 | A web address could not be fetched |
| VKR017 | The AI could not answer |
| VKR018 | The program called `fail` |
| VKR019 | A file is missing, or cannot be read or written |

## 15. The interactive shell

`vokadra repl` runs the same language, with these differences:

- An entry that is an expression shows its value, unless the value is `null`.
- Top-level names can be declared again.
- `main` is not called automatically.
- Windows cannot be opened.

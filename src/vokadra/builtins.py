"""The functions every VOKADRA program can use without declaring them."""

import math
import random
import re

from .json_text import parse_json, to_json
from .values import (
    NUMBERS,
    Builtin,
    OperationError,
    check_position,
    equal,
    need,
    remove_item,
    to_text,
    type_name,
)

INTEGER_TEXT = re.compile(r"[+-]?[0-9]+")
FLOAT_TEXT = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?")

MAX_RANGE = 10_000_000


def make_builtins(write, read_line, rng=None, flush=lambda: None):
    """Build the table of built-ins around the given output, input and random source."""
    rng = rng or random.Random()

    def echo(*values):
        write(" ".join(map(to_text, values)) + "\n")

    def write_(*values):
        write(" ".join(map(to_text, values)))
        flush()

    def input_(prompt=""):
        need("input", prompt, str)
        try:
            return read_line(prompt)
        except EOFError:
            raise OperationError("input() found no more input to read.", code="VKR011") from None

    def random_(*limits):
        if not limits:
            return rng.random()
        if len(limits) == 1:
            raise OperationError("random() takes 0 or 2 arguments, but got 1.",
                                 "For a dice roll, use random(1, 6).", "VKR005")
        low, high = limits
        need("random", low, int)
        need("random", high, int)
        if low > high:
            raise OperationError(f"random() needs the smaller number first, but got {low} and {high}.")
        return rng.randint(low, high)

    def pick(array):
        need("pick", array, list)
        if not array:
            raise OperationError("pick() cannot choose from an empty array.")
        return rng.choice(array)

    return {
        b.name: b
        for b in (
            Builtin("echo", 0, None, echo),
            Builtin("write", 0, None, write_),
            Builtin("input", 0, 1, input_),
            Builtin("fail", 1, 1, _fail),
            Builtin("type", 1, 1, type_name),
            Builtin("str", 1, 1, to_text),
            Builtin("int", 1, 1, _int),
            Builtin("float", 1, 1, _float),
            Builtin("random", 0, 2, random_),
            Builtin("pick", 1, 1, pick),
            Builtin("parse_json", 1, 1, parse_json),
            Builtin("to_json", 1, 1, to_json),
            Builtin("abs", 1, 1, _abs),
            Builtin("min", 2, None, _min),
            Builtin("max", 2, None, _max),
            Builtin("round", 1, 1, _round),
            Builtin("sqrt", 1, 1, _sqrt),
            Builtin("sin", 1, 1, _sin),
            Builtin("cos", 1, 1, _cos),
            Builtin("angle_to", 4, 4, _angle_to),
            Builtin("distance", 4, 4, _distance),
            Builtin("range", 1, 3, _range),
            Builtin("len", 1, 1, _len),
            Builtin("push", 2, 2, _push),
            Builtin("pop", 1, 1, _pop),
            Builtin("insert", 3, 3, _insert),
            Builtin("remove", 2, 2, remove_item),
            Builtin("contains", 2, 2, _contains),
            Builtin("keys", 1, 1, _keys),
            Builtin("split", 1, 2, _split),
            Builtin("join", 2, 2, _join),
            Builtin("lower", 1, 1, _lower),
            Builtin("upper", 1, 1, _upper),
            Builtin("trim", 1, 1, _trim),
        )
    }


def _fail(message):
    need("fail", message, str)
    raise OperationError(message, code="VKR018")


# Conversions

def _int(value):
    kind = type(value)
    if kind is int:
        return value
    if kind is float:
        if not math.isfinite(value):
            raise OperationError(f"int() cannot convert {to_text(value)} to an integer.")
        return int(value)
    if kind is str:
        text = value.strip()
        if INTEGER_TEXT.fullmatch(text):
            return int(text)
        hint = "For text with a decimal point, use int(float(...))." if FLOAT_TEXT.fullmatch(text) else None
        raise OperationError("int() was given text that is not a whole number.", hint)
    raise OperationError(f"int() cannot convert {type_name(value)} to an integer.")


def _float(value):
    kind = type(value)
    if kind is float:
        return value
    if kind is int:
        return float(value)  # OverflowError is reported by the interpreter
    if kind is str:
        text = value.strip()
        if not FLOAT_TEXT.fullmatch(text):
            raise OperationError("float() was given text that is not a number.")
        result = float(text)
        if math.isinf(result):
            raise OverflowError
        return result
    raise OperationError(f"float() cannot convert {type_name(value)} to a float.")


# Math

def _abs(value):
    need("abs", value, *NUMBERS)
    return abs(value)


def _min(*values):
    for value in values:
        need("min", value, *NUMBERS)
    return min(values)


def _max(*values):
    for value in values:
        need("max", value, *NUMBERS)
    return max(values)


def _round(value):
    """To the nearest integer. Halves round away from zero, as taught in school."""
    need("round", value, *NUMBERS)
    if type(value) is int:
        return value
    if not math.isfinite(value):
        raise OperationError(f"round() cannot round {to_text(value)}.")
    whole = math.trunc(value)
    if abs(value - whole) >= 0.5:
        whole += 1 if value > 0 else -1
    return whole


def _sqrt(value):
    need("sqrt", value, *NUMBERS)
    if value < 0:
        raise OperationError("sqrt() cannot use a negative number.")
    return math.sqrt(value)


# Angles are in degrees, clockwise from pointing right, because y grows downward in a window.

def _sin(degrees):
    need("sin", degrees, *NUMBERS)
    if type(degrees) is float and not math.isfinite(degrees):
        raise OperationError("sin() needs an ordinary number.")
    # Reduce first: an integer of any size can be taken modulo 360 exactly, and only the
    # small result is turned into a float. Rounded so that sin(180) is 0 and sin(30) is 0.5,
    # as they should be. Adding 0.0 turns -0.0 into 0.0.
    return round(math.sin(math.radians(degrees % 360)), 15) + 0.0


def _cos(degrees):
    need("cos", degrees, *NUMBERS)
    if type(degrees) is float and not math.isfinite(degrees):
        raise OperationError("cos() needs an ordinary number.")
    return round(math.cos(math.radians(degrees % 360)), 15) + 0.0


def _angle_to(x1, y1, x2, y2):
    for value in (x1, y1, x2, y2):
        need("angle_to", value, *NUMBERS)
    across, down = x2 - x1, y2 - y1
    try:
        angle = math.degrees(math.atan2(down, across)) % 360
    except OverflowError:
        # Integers too large to become floats: scale the differences down first.
        # Dividing two integers gives their ratio as a float, however large they are.
        biggest = max(abs(across), abs(down))
        angle = math.degrees(math.atan2(down / biggest, across / biggest)) % 360
    return angle if angle < 360 else 0.0  # a tiny negative angle would round up to 360


def _distance(x1, y1, x2, y2):
    for value in (x1, y1, x2, y2):
        need("distance", value, *NUMBERS)
    return math.hypot(x2 - x1, y2 - y1)


# Arrays and dictionaries

def _range(first, end=None, step=1):
    start = 0 if end is None else first
    end = first if end is None else end
    for value in (start, end, step):
        need("range", value, int)
    if step == 0:
        raise OperationError("range() cannot count in steps of 0.")
    count = max(0, (end - start + step - (1 if step > 0 else -1)) // step)
    if count > MAX_RANGE:
        raise OperationError(f"range() can give at most {MAX_RANGE} numbers.", "Use a 'while' loop to count further.")
    return list(range(start, end, step))


def _len(value):
    if type(value) is not list:  # checked here first, because programs call len() and push() so often
        need("len", value, list, dict, str)
    return len(value)


def _push(array, value):
    if type(array) is not list:
        need("push", array, list)
    array.append(value)


def _pop(array):
    need("pop", array, list)
    if not array:
        raise OperationError("pop() cannot take an item from an empty array.")
    return array.pop()


def _insert(array, position, value):
    need("insert", array, list)
    need("insert", position, int)
    check_position(array, position, len(array) + 1)
    array.insert(position, value)


def _contains(container, value):
    need("contains", container, list, dict, str)
    if type(container) is list:
        for item in container:
            if equal(item, value):
                return True
        return False
    need("contains", value, str)
    return value in container


def _keys(dictionary):
    need("keys", dictionary, dict)
    return list(dictionary)


# Text

def _split(text, separator=None):
    need("split", text, str)
    if separator is None:
        return text.split()
    need("split", separator, str)
    if not separator:
        raise OperationError("split() needs a separator that is not empty.",
                             "To go through the characters, use: for character in text { ... }")
    return text.split(separator)


def _join(array, separator):
    need("join", array, list)
    need("join", separator, str)
    for item in array:
        if type(item) is not str:
            raise OperationError(f"join() needs an array of strings, but this one contains {type_name(item)}.",
                                 "Use str() to turn each value into text first.")
    return separator.join(array)


def _lower(text):
    need("lower", text, str)
    return text.lower()


def _upper(text):
    need("upper", text, str)
    return text.upper()


def _trim(text):
    need("trim", text, str)
    return text.strip()

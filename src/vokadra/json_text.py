"""JSON, the text format most web services use to exchange data."""

import json
import math
import re

from .values import Builtin, Class, Function, Object, OperationError, need, type_name

# Python's JSON reader recurses in C, so very deep text could exhaust the C stack.
MAX_DEPTH = 500
STRUCTURE = re.compile(r'"(?:[^"\\]|\\.)*"|[\[\]{}]', re.DOTALL)
SURROGATE = re.compile("[\ud800-\udfff]")


def parse_json(text):
    need("parse_json", text, str)
    depth = 0
    for match in STRUCTURE.finditer(text):
        if match[0] in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise OperationError(f"parse_json() cannot read data nested more than {MAX_DEPTH} levels deep.")
        elif match[0] in "]}":
            depth -= 1
    try:
        value = json.loads(text, parse_constant=_reject)
    except json.JSONDecodeError as error:
        raise OperationError(f"parse_json() found a mistake on line {error.lineno}, column {error.colno} of the text.",
                             "The text must be JSON, like: {\"name\": \"Shadow\", \"health\": 100}") from None
    return _repair(value) if "\\u" in text else value


def _reject(word):
    raise OperationError(f"parse_json() cannot use {word}, which is not allowed in JSON.")


def _repair(value):
    """Replace halves of characters. JSON can spell them, but they are not valid text."""
    if type(value) is str:
        return SURROGATE.sub("\N{REPLACEMENT CHARACTER}", value)
    if type(value) is list:
        return [_repair(item) for item in value]
    if type(value) is dict:
        return {_repair(key): _repair(item) for key, item in value.items()}
    return value


def to_json(value, function="to_json"):
    parts = []
    _write(value, parts, set(), function)
    return "".join(parts)


def _write(value, parts, open_ids, function):
    kind = type(value)
    if kind is Object:
        raise OperationError(f"{function}() cannot store an object, and this is {type_name(value)}.",
                             "Put the values you need in a dictionary, like: {\"health\": enemy.health}")
    if kind in (Function, Builtin, Class) or (kind is float and not math.isfinite(value)):
        what = f"the number {value}" if kind is float else f"a {type_name(value)}"
        raise OperationError(f"{function}() cannot store {what}.")
    if kind is not list and kind is not dict:
        parts.append(json.dumps(value, ensure_ascii=False))
        return
    if id(value) in open_ids:
        raise OperationError(f"{function}() cannot store {type_name(value)} that contains itself.")
    open_ids.add(id(value))
    parts.append("[" if kind is list else "{")
    first = True
    for item in value:
        if not first:
            parts.append(", ")
        first = False
        if kind is dict:
            parts.append(json.dumps(item, ensure_ascii=False) + ": ")
            item = value[item]
        _write(item, parts, open_ids, function)
    parts.append("]" if kind is list else "}")
    open_ids.remove(id(value))

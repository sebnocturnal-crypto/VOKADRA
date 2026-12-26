"""VOKADRA's value types and the rules for displaying, comparing and indexing them.

Values are stored as Python values, but behaviour is defined here rather than
inherited. In Python, for instance, True == 1; in VOKADRA it does not.
"""

import difflib
from dataclasses import dataclass

from .native import core


@dataclass(slots=True, eq=False)
class Function:
    name: str
    arity: int
    padding: list  # initial values for the variables its frame holds besides the parameters
    body: object  # runs the function in a given frame
    frame: list  # the frame it was created in


@dataclass(slots=True, eq=False)
class Builtin:
    name: str
    min_args: int
    max_args: int | None  # None means no limit
    call: object


@dataclass(slots=True, eq=False)
class Class:
    name: str
    fields: tuple  # of Function, which give a new object its starting values
    methods: dict  # name -> Function. Their frames hold the object itself before the parameters.
    forgets: str | None = None  # the name of a class whose init this class's own init never calls


@dataclass(slots=True, eq=False)
class Object:
    made_by: Class
    fields: dict


if core:  # the compiled core has its own versions of these, which it can read faster
    Function, Class, Object = core.Function, core.Class, core.Object


class OperationError(Exception):
    """An operation rejected its values. The interpreter adds the location."""

    def __init__(self, message, hint=None, code="VKR006"):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.code = code


TYPE_NAMES = {
    int: "integer",
    float: "float",
    str: "string",
    bool: "boolean",
    type(None): "null",
    list: "array",
    dict: "dictionary",
    Function: "function",
    Builtin: "function",
    Class: "class",
}

NUMBERS = (int, float)


def type_name(value):
    if type(value) is Object:
        return value.made_by.name
    return TYPE_NAMES[type(value)]


def need(function, value, *kinds):
    """Require a value to be one of the given types."""
    if type(value) not in kinds:
        names = [TYPE_NAMES[kind] for kind in kinds]
        expected = " or ".join(filter(None, [", ".join(names[:-1]), names[-1]]))
        raise OperationError(f"{function}() needs {expected} here, not {type_name(value)}.")


# Display

def to_text(value):
    """What echo() and str() produce."""
    return value if type(value) is str else to_source(value)


def to_source(value):
    """How a value looks in code: like to_text, but strings keep their quotes."""
    parts = []
    _write(value, parts, set())
    return "".join(parts)


def _write(value, parts, open_ids):
    # Plain recursion with no map() or join() in between, so very deep nesting
    # ends in a reportable RecursionError instead of exhausting the C stack.
    kind = type(value)
    if kind is str:
        text = value.replace("\\", "\\\\").replace('"', '\\"')
        parts.append('"' + text.replace("\n", "\\n").replace("\t", "\\t").replace("\r", "\\r") + '"')
    elif kind is bool:
        parts.append("true" if value else "false")
    elif value is None:
        parts.append("null")
    elif kind is Function or kind is Builtin:
        parts.append(f"<fn {value.name}>")
    elif kind is Class:
        parts.append(f"<class {value.name}>")
    elif kind is Object:
        parts.append(value.made_by.name + " ")
        if id(value) in open_ids:
            parts.append("{...}")
            return
        open_ids.add(id(value))
        separator = "{"
        for name in value.fields:
            parts.append(f"{separator}{name}: ")
            separator = ", "
            _write(value.fields[name], parts, open_ids)
        parts.append("}" if value.fields else "{}")
        open_ids.discard(id(value))
    elif kind is list or kind is dict:
        start, end = "[]" if kind is list else "{}"
        if id(value) in open_ids:  # it contains itself
            parts.append(f"{start}...{end}")
            return
        open_ids.add(id(value))
        parts.append(start)
        first = True
        for item in value:
            if not first:
                parts.append(", ")
            first = False
            _write(item, parts, open_ids)
            if kind is dict:
                parts.append(": ")
                _write(value[item], parts, open_ids)
        parts.append(end)
        open_ids.discard(id(value))
    else:
        parts.append(str(value))


# Comparison

def equal(left, right):
    """Values of different types are never equal, except integers and floats.

    An object, like a function, is equal only to itself.
    """
    return _equal(left, right, set())


def _equal(left, right, seen):
    # `seen` holds the array/dictionary pairs already being compared, so two
    # containers that contain themselves (in the same places) compare equal
    # instead of recursing until Python runs out of stack.
    kind = type(left)
    if kind is not type(right):
        return kind in NUMBERS and type(right) in NUMBERS and left == right
    if kind is list:
        if left is right:
            return True
        if len(left) != len(right):
            return False
        pair = id(left), id(right)
        if pair in seen:
            return True
        seen.add(pair)
        for a, b in zip(left, right, strict=True):
            if not _equal(a, b, seen):
                return False
        return True
    if kind is dict:
        if left is right:
            return True
        if len(left) != len(right):
            return False
        pair = id(left), id(right)
        if pair in seen:
            return True
        seen.add(pair)
        for key in left:
            if key not in right or not _equal(left[key], right[key], seen):
                return False
        return True
    return left == right


# Items inside arrays, dictionaries and strings

def get_item(container, key):
    _check_key(container, key)
    return container[key]


def set_item(container, key, value):
    if type(container) is str:
        raise OperationError("A string cannot be changed in place.", "Build a new string instead.", "VKR014")
    if type(container) is dict and type(key) is str:
        container[key] = value  # adds the key if it is new
        return
    _check_key(container, key)
    container[key] = value


def remove_item(container, key):
    if type(container) not in (list, dict):
        raise OperationError(f"remove() needs an array or dictionary, not {type_name(container)}.")
    _check_key(container, key)
    return container.pop(key)


def _check_key(container, key):
    kind = type(container)
    if kind is dict:
        if type(key) is not str:
            raise OperationError(f"A dictionary key must be a string, not {type_name(key)}.",
                                 "Use str() to turn a value into text.", "VKR014")
        if key not in container:
            close = difflib.get_close_matches(key, container, n=1, cutoff=0.7)
            hint = f"Did you mean {to_source(close[0])}?" if close else "Use contains() to check for a key first."
            raise OperationError(f"This dictionary has no key {to_source(key)}.", hint, "VKR013")
    elif kind is list or kind is str:
        if type(key) is not int:
            raise OperationError(f"A position in {type_name(container)} must be an integer, not {type_name(key)}.",
                                 "Use int() to turn a float into an integer." if type(key) is float else None,
                                 "VKR014")
        check_position(container, key, len(container))
    else:
        hint = "Use a dot for the values of an object, like: enemy.health" if kind is Object else None
        raise OperationError(f"Only an array, dictionary or string has items, and this is {type_name(container)}.",
                             hint, "VKR014")


def check_position(container, position, end):
    """Require 0 <= position < end."""
    if 0 <= position < end:
        return
    what, size = type_name(container), len(container)
    if size == 0:
        hint = f"The {what} is empty."
    elif position < 0:
        hint = "Positions start at 0. For the last item, use len(...) - 1."
    else:
        hint = f"Positions start at 0, so the last item here is at {size - 1}."
    raise OperationError(f"Position {position} is outside this {what}.", hint, "VKR012")


# Named values inside dictionaries and objects

def get_member(container, name):
    """container.name"""
    if type(container) is Object:
        if name in container.fields:
            return container.fields[name]
        method = container.made_by.methods.get(name)
        if not method:
            raise _no_such_member(container, name)
        return bind(method, container)
    _check_has_members(container, name)
    return get_item(container, name)


def set_member(container, name, value, may_add=False):
    """container.name = value. Only `self` may add a new name to an object, so typing mistakes are noticed."""
    if type(container) is Object:
        if name in container.made_by.methods:
            raise OperationError(f"'{name}' is a function of {container.made_by.name}, so it cannot be reassigned.",
                                 code="VKR014")
        if name not in container.fields and not may_add:
            raise _no_such_member(container, name)
        container.fields[name] = value
        return
    _check_has_members(container, name)
    container[name] = value


def bind(method, owner):
    """The method as an ordinary function that remembers its object."""
    if core:
        return Function(method.name, method.arity, method.padding, core.Bound(method, owner), method.frame)

    def body(frame):
        return method.body([*frame[:2], owner, *frame[2:]])
    return Function(method.name, method.arity, method.padding, body, method.frame)


def _no_such_member(container, name):
    kind = container.made_by
    close = difflib.get_close_matches(name, [*container.fields, *kind.methods], n=1, cutoff=0.6)
    hint = f"Did you mean '{close[0]}'?" if close else f"Give it a value inside the class, like: self.{name} = 0"
    if kind.forgets and not close:
        hint = (f"{kind.name} has its own init, so the one in {kind.forgets} did not run. "
                "Call it there with super.init(...).")
    return OperationError(f"This {kind.name} has no '{name}'.", hint, "VKR013")


def _check_has_members(container, name):
    if type(container) is dict:
        return
    hint = "To get its length, use len()." if name in ("length", "size", "len") else None
    if type(container) is Class:
        hint = f"Make an object first, like: let thing = {container.name}(...)"
    raise OperationError(f"Only a dictionary or object has named items, and this is {type_name(container)}.",
                         hint, "VKR014")


def items_of(value):
    """What a `for` loop goes over: a copy, so the loop body can change the original."""
    if type(value) in (list, dict, str):
        return list(value)
    hint = "To repeat something a number of times, use range()." if type(value) is int else None
    raise OperationError(f"'for' needs an array, dictionary or string, not {type_name(value)}.", hint, "VKR014")

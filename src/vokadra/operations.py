"""The operators: what they do to any two values, and quick versions for numbers.

Programs spend most of their time here, so there is a separate function for each common
operator. Sharing one would mean an extra call every time. The quick versions only handle
numbers. Everything else, mistakes included, goes to `careful`, which knows all the rules.
"""

import operator

from .environment import UNSET
from .errors import VokadraRuntimeError
from .values import NUMBERS, type_name

ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv, "%": operator.mod}
ORDER = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
OPERATIONS = ARITHMETIC | ORDER
TEXT_OPERATIONS = {"+", *ORDER}


def checked(node, op):
    """A function that applies an operator to any two values, or reports why it cannot."""
    calculate = OPERATIONS[op]

    def careful(left, right):
        # Only a variable can be unset, and only a Binary node reads variables this way.
        if left is UNSET:
            raise unset(node.left)
        if right is UNSET:
            raise unset(node.right)
        both_text = type(left) is str and type(right) is str and op in TEXT_OPERATIONS
        if not both_text and not (type(left) in NUMBERS and type(right) in NUMBERS):
            hint = None
            if op == "+" and str in (type(left), type(right)):
                hint = "Use str() to turn a value into text before joining it."
            raise VokadraRuntimeError(
                "VKR002", f"Cannot use '{op}' with {type_name(left)} and {type_name(right)}.", node.span, hint)
        try:
            return calculate(left, right)
        except ZeroDivisionError:
            raise VokadraRuntimeError("VKR001", "Division by zero.", node.span) from None
        except OverflowError:
            raise too_large(node) from None
    return careful


def too_large(node):
    return VokadraRuntimeError("VKR009", "This number is too large to become a float.", node.span,
                               "Integers can be any size, but floats stop near 1.8e308.")


def unset(node):
    return VokadraRuntimeError("VKR007", f"'{node.name}' is used before its declaration has run.", node.span,
                               "Move the declaration above the call that needs it.")


# Quick versions
#
# Each side of an operator is described by three values: (read, home, slot). If it is a
# variable, `read` is None and the value is at `slot` in the frame `home`, or in the current
# frame if `home` is None. Otherwise `read(frame)` works it out. Reading variables here,
# rather than through a function of their own, saves a call.

def quick(op, left, right, careful):
    """A function that works out `left op right` in a frame."""
    if op in _QUICK:
        return _QUICK[op](*left, *right, careful)
    calculate = OPERATIONS[op]
    read_a, home_a, slot_a = left
    read_b, home_b, slot_b = right

    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        b = (home_b or frame)[slot_b] if read_b is None else read_b(frame)
        if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
            try:
                return calculate(a, b)
            except ArithmeticError:
                pass
        return careful(a, b)
    return run


def quick_with_number(op, left, b, careful):
    """The same, for when the right side is a number written in the program."""
    if op in _QUICK_WITH_NUMBER:
        return _QUICK_WITH_NUMBER[op](*left, b, careful)
    calculate = OPERATIONS[op]
    read_a, home_a, slot_a = left

    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        if type(a) is int or type(a) is float:
            try:
                return calculate(a, b)
            except ArithmeticError:
                pass
        return careful(a, b)
    return run


def _add(read_a, home_a, slot_a, read_b, home_b, slot_b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        b = (home_b or frame)[slot_b] if read_b is None else read_b(frame)
        if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
            try:
                return a + b
            except OverflowError:
                pass
        return careful(a, b)
    return run


def _subtract(read_a, home_a, slot_a, read_b, home_b, slot_b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        b = (home_b or frame)[slot_b] if read_b is None else read_b(frame)
        if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
            try:
                return a - b
            except OverflowError:
                pass
        return careful(a, b)
    return run


def _multiply(read_a, home_a, slot_a, read_b, home_b, slot_b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        b = (home_b or frame)[slot_b] if read_b is None else read_b(frame)
        if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
            try:
                return a * b
            except OverflowError:
                pass
        return careful(a, b)
    return run


def _less(read_a, home_a, slot_a, read_b, home_b, slot_b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        b = (home_b or frame)[slot_b] if read_b is None else read_b(frame)
        if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
            return a < b
        return careful(a, b)
    return run


def _greater(read_a, home_a, slot_a, read_b, home_b, slot_b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        b = (home_b or frame)[slot_b] if read_b is None else read_b(frame)
        if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
            return a > b
        return careful(a, b)
    return run


def _add_number(read_a, home_a, slot_a, b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        if type(a) is int or type(a) is float:
            try:
                return a + b
            except OverflowError:
                pass
        return careful(a, b)
    return run


def _subtract_number(read_a, home_a, slot_a, b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        if type(a) is int or type(a) is float:
            try:
                return a - b
            except OverflowError:
                pass
        return careful(a, b)
    return run


def _multiply_number(read_a, home_a, slot_a, b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        if type(a) is int or type(a) is float:
            try:
                return a * b
            except OverflowError:
                pass
        return careful(a, b)
    return run


def _less_number(read_a, home_a, slot_a, b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        if type(a) is int or type(a) is float:
            return a < b
        return careful(a, b)
    return run


def _greater_number(read_a, home_a, slot_a, b, careful):
    def run(frame):
        a = (home_a or frame)[slot_a] if read_a is None else read_a(frame)
        if type(a) is int or type(a) is float:
            return a > b
        return careful(a, b)
    return run


_QUICK = {"+": _add, "-": _subtract, "*": _multiply, "<": _less, ">": _greater}
_QUICK_WITH_NUMBER = {"+": _add_number, "-": _subtract_number, "*": _multiply_number, "<": _less_number,
                      ">": _greater_number}


# Changing a variable in place: x += 1 and x -= 1. (x += y with other values is an ordinary assignment.)

def quick_change(op, home, slot, value, careful):
    """A statement that does `variable op= value`, or None if there is no quick version."""
    read_b, home_b, slot_b = value
    if op == "+":
        def run(frame):
            where = home or frame
            a = where[slot]
            b = (home_b or frame)[slot_b] if read_b is None else read_b(frame)
            if type(a) is str and type(b) is str:
                # Grow the text in place. CPython only does that while nothing else refers to
                # it, and the frame slot is holding a reference, so it is emptied for the
                # moment of the append. No Python code runs in between, so nothing sees the gap.
                where[slot] = None
                a += b
                where[slot] = a
                return
            if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
                try:
                    where[slot] = a + b
                    return
                except OverflowError:
                    pass
            where[slot] = careful(a, b)
        return run
    if op == "-":
        def run(frame):
            where = home or frame
            a = where[slot]
            b = (home_b or frame)[slot_b] if read_b is None else read_b(frame)
            if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
                try:
                    where[slot] = a - b
                    return
                except OverflowError:
                    pass
            where[slot] = careful(a, b)
        return run
    return None


def quick_change_by_number(op, home, slot, b, careful):
    """The same, for a number written in the program."""
    if op not in ("+", "-") or b == 0:  # taking away 0 is not quite adding -0: it matters for -0.0
        return None
    amount = b if op == "+" else -b

    def run(frame):
        where = home or frame
        a = where[slot]
        if type(a) is int or type(a) is float:
            try:
                where[slot] = a + amount
                return
            except OverflowError:
                pass
        where[slot] = careful(a, b)
    return run

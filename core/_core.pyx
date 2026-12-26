# cython: language_level=3, boundscheck=False, wraparound=False, initializedcheck=False, nonecheck=False
# cython: cdivision=True, embedsignature=False
"""The compiled version of the parts of the interpreter where programs spend their time.

interpreter.py turns each node of the syntax tree into a Python function. Here each one
becomes a C object with a `run` method instead, built by compiled.py. Frames, values and
signals are the same as in interpreter.py, so the two can be mixed.

Only the usual cases are written out here. Everything else, mistakes included, goes to the
same functions the Python version uses, so there is only one set of rules and messages.

This file is compiled by core/build.py. VOKADRA also works without it, only slower.
"""

import sys

cimport cython
from cpython.dict cimport PyDict_CheckExact, PyDict_SetItem
from cpython.exc cimport PyErr_CheckSignals
from cpython.float cimport PyFloat_AS_DOUBLE, PyFloat_CheckExact, PyFloat_FromDouble
from cpython.list cimport PyList_CheckExact, PyList_GET_ITEM, PyList_GET_SIZE, PyList_New, PyList_SET_ITEM, PyList_SetItem
from cpython.long cimport PyLong_CheckExact, PyLong_FromSsize_t
from cpython.object cimport Py_EQ, Py_GE, Py_GT, Py_LE, Py_LT, PyObject, PyObject_RichCompareBool
from cpython.ref cimport Py_INCREF
from cpython.tuple cimport PyTuple_GET_ITEM, PyTuple_GET_SIZE
from cpython.unicode cimport PyUnicode_CheckExact

from .environment import UNSET as _UNSET
from .errors import VokadraRuntimeError

cdef extern from "helpers.h":
    bint vk_is_small(object)
    Py_ssize_t vk_small(object)
    void vk_enter() noexcept
    void vk_use_stack(Py_ssize_t) noexcept
    bint vk_stack_is_full() noexcept
    void vk_yield() noexcept nogil    
    void vk_leave_earlier() noexcept
    void vk_put(object, Py_ssize_t, PyObject *) noexcept
    object vk_new_frame(Py_ssize_t)
    void vk_reuse_frame(object) noexcept
    const char *VK_VERSION  # these are set by core/build.py
    const char *VK_SOURCE

cdef extern from "Python.h":
    PyObject *PyDict_GetItemWithError(object, object) except? NULL
    object PyUnicode_Concat(object, object)

cdef extern from "unicodeobject.h":
    void PyUnicode_Append(PyObject **, object) except *

cdef object UNSET = _UNSET
cdef object _NONE = None

VERSION = VK_VERSION.decode()  # which VOKADRA this was built for. native.py checks it.
SOURCE = VK_SOURCE.decode()  # identifies the files it was built from. The tests check it.

MAX_CALL_DEPTH = 5000
cdef Py_ssize_t MOST_CALLS = MAX_CALL_DEPTH

BREAK = "break"
CONTINUE = "continue"
cdef object _BREAK = BREAK
cdef object _CONTINUE = CONTINUE

# In here, a `return` leaves its value in `_returned` and gives RETURN, which saves making a tuple.
cdef object RETURN = "return"
cdef object _returned = None


cdef inline object take_returned():
    global _returned
    result, _returned = _returned, None
    return result


# From compiled.py
cdef object _run_deeper = None  # continues on a new, much bigger stack
cdef object _equal = None


def connect(run_deeper, equal):
    global _run_deeper, _equal
    _run_deeper, _equal = run_deeper, equal


# Values

@cython.freelist(16)
cdef class Function:
    cdef public str name
    cdef public Py_ssize_t arity
    cdef public list padding
    cdef public object body
    cdef public list frame
    cdef Step step  # the body, unless that is an ordinary Python function

    def __init__(self, name, arity, padding, body, frame):
        self.name, self.arity, self.padding, self.body, self.frame = name, arity, padding, body, frame
        self.step = body if isinstance(body, Step) else None


cdef class Class:
    cdef public str name
    cdef public tuple fields
    cdef public dict methods
    cdef public object forgets

    def __init__(self, name, fields, methods, forgets=None):
        self.name, self.fields, self.methods, self.forgets = name, fields, methods, forgets


@cython.freelist(64)
cdef class Object:
    cdef public Class made_by
    cdef public dict fields

    def __init__(self, made_by, fields):
        self.made_by, self.fields = made_by, fields


# Being stopped with Ctrl+C, and letting others have a turn
#
# Python looks after this between its own instructions, but a loop that is entirely in C has none.

cdef int _until_pause = 5000
cdef bint _interrupted = False


def interrupt(value=True):
    """Stop the program as soon as possible. For when Ctrl+C arrives in another thread."""
    global _interrupted
    was, _interrupted = _interrupted, value
    return was


cdef int pause() except -1:
    global _until_pause, _interrupted
    _until_pause = 5000
    if PyErr_CheckSignals() < 0: interrupt()  # this also lets Python clean up objects that refer to each other
    with nogil:
        vk_yield()
    if _interrupted:
        _interrupted = False
        raise KeyboardInterrupt
    return 0


cdef inline int tick() except -1:
    global _until_pause
    _until_pause -= 1
    if _until_pause < 0:
        pause()
    return 0


# Steps

cdef enum:
    OTHER, LOCAL, GLOBAL, LITERAL

cdef class Step:
    """One prepared node."""
    cdef int kind
    cdef Py_ssize_t slot
    cdef object value  # of a literal, or the frame of a global variable
    cdef object node   # for error messages

    cdef object run(self, list frame):
        raise NotImplementedError

    cdef int test(self, list frame) except -1:
        """For steps that always give a Boolean: 1 or 0."""
        return self.run(frame) is True

    def __call__(self, list frame):
        vk_enter()
        result = self.run(frame)
        return (take_returned(),) if result is RETURN else result


# These take a plain pointer to a step, because counting references to steps would cost more than
# most of them do. It is safe because steps never change, and whoever runs a function holds on to
# it until it ends, and with it to all of its steps.

cdef inline object run(PyObject *step, list frame):
    return (<Step>step).run(frame)


cdef inline int test(PyObject *step, list frame) except -1:
    return (<Step>step).test(frame)


cdef inline object get(PyObject *step, list frame):
    """The value of a step, without calling anything if it is a variable or a literal."""
    cdef PyObject *value
    cdef int kind = (<Step>step).kind
    if kind == OTHER:
        return (<Step>step).run(frame)
    if kind == LITERAL:
        return (<Step>step).value
    if kind == LOCAL:
        value = PyList_GET_ITEM(frame, (<Step>step).slot)
    else:
        value = PyList_GET_ITEM((<Step>step).value, (<Step>step).slot)
    if value is <PyObject *>UNSET:
        raise (<Step>step).node[0]((<Step>step).node[1])
    return <object>value


cdef inline void put(list frame, Py_ssize_t slot, object value) noexcept:
    Py_INCREF(value)
    vk_put(frame, slot, <PyObject *>value)


cdef class Literal(Step):
    def __init__(self, value):
        self.kind, self.value = LITERAL, value

    cdef object run(self, list frame):
        return self.value


cdef class Local(Step):
    """`unset` is (function that makes the error, node)."""
    def __init__(self, slot, unset):
        self.kind, self.slot, self.node = LOCAL, slot, unset

    cdef object run(self, list frame):
        return get(<PyObject *>self, frame)


cdef class Global(Step):
    def __init__(self, list home, slot, unset):
        self.kind, self.value, self.slot, self.node = GLOBAL, home, slot, unset

    cdef object run(self, list frame):
        return get(<PyObject *>self, frame)


cdef inline list outward(list frame, Py_ssize_t hops):
    while hops > 0:
        frame = <list>PyList_GET_ITEM(frame, 0)
        hops -= 1
    return frame


cdef class Outer(Step):
    """A variable from an enclosing frame."""
    cdef Py_ssize_t hops

    def __init__(self, hops, slot, unset):
        self.hops, self.slot, self.node = hops, slot, unset

    cdef object run(self, list frame):
        value = <object>PyList_GET_ITEM(outward(frame, self.hops), self.slot)
        if value is UNSET:
            raise self.node[0](self.node[1])
        return value


cdef class Array(Step):
    cdef tuple items

    def __init__(self, items):
        self.items = items

    cdef object run(self, list frame):
        cdef Py_ssize_t i
        cdef list result = []
        for i in range(PyTuple_GET_SIZE(self.items)):
            result.append(get(PyTuple_GET_ITEM(self.items, i), frame))
        return result


cdef class Dictionary(Step):
    cdef tuple keys, values

    def __init__(self, keys, values):
        self.keys, self.values = keys, values

    cdef object run(self, list frame):
        cdef Py_ssize_t i
        cdef dict result = {}
        for i in range(PyTuple_GET_SIZE(self.keys)):
            PyDict_SetItem(result, <object>PyTuple_GET_ITEM(self.keys, i),
                           get(PyTuple_GET_ITEM(self.values, i), frame))
        return result


# Operators

cdef enum:
    ADD, SUBTRACT, MULTIPLY, DIVIDE, REMAINDER, LESS, LESS_EQUAL, GREATER, GREATER_EQUAL, EQUAL, DIFFERENT

NUMBER_OF = {"+": ADD, "-": SUBTRACT, "*": MULTIPLY, "/": DIVIDE, "%": REMAINDER,
             "<": LESS, "<=": LESS_EQUAL, ">": GREATER, ">=": GREATER_EQUAL, "==": EQUAL, "!=": DIFFERENT}


cdef inline bint is_number(object value) noexcept:
    return PyLong_CheckExact(value) or PyFloat_CheckExact(value)


cdef inline int as_double(object value, double *result) noexcept:
    """Whether a value is a float, or an integer that fits in one exactly."""
    if PyFloat_CheckExact(value):
        result[0] = PyFloat_AS_DOUBLE(value)
        return True
    if PyLong_CheckExact(value) and vk_is_small(value):
        result[0] = <double>vk_small(value)
        return True
    return False


cdef inline object calculate(int op, object a, object b, PyObject *careful):
    """a op b. `careful` is the function from operations.py that knows all the rules."""
    cdef Py_ssize_t x, y
    cdef double p, q
    if PyLong_CheckExact(a) and PyLong_CheckExact(b):
        if vk_is_small(a) and vk_is_small(b):
            x, y = vk_small(a), vk_small(b)
            if op == ADD:
                return PyLong_FromSsize_t(x + y)
            if op == SUBTRACT:
                return PyLong_FromSsize_t(x - y)
            if op == MULTIPLY:
                return PyLong_FromSsize_t(x * y)
            if y != 0:
                if op == DIVIDE:
                    return PyFloat_FromDouble(<double>x / <double>y)
                if op == REMAINDER:
                    x = x % y
                    if x != 0 and (x < 0) != (y < 0):  # the result has the sign of the right side
                        x += y
                    return PyLong_FromSsize_t(x)
        elif op == ADD:
            return a + b
        elif op == SUBTRACT:
            return a - b
        elif op == MULTIPLY:
            return a * b
    elif as_double(a, &p) and as_double(b, &q):
        if op == ADD:
            return PyFloat_FromDouble(p + q)
        if op == SUBTRACT:
            return PyFloat_FromDouble(p - q)
        if op == MULTIPLY:
            return PyFloat_FromDouble(p * q)
        if op == DIVIDE and q != 0:
            return PyFloat_FromDouble(p / q)
    elif op == ADD and PyUnicode_CheckExact(a) and PyUnicode_CheckExact(b):
        return PyUnicode_Concat(a, b)
    return (<object>careful)(a, b)


cdef inline void append_in_place(PyObject *place, Py_ssize_t slot, object amount) except *:
    """`place += amount` where the place holds text, grown without copying it all first.

    CPython grows a string in place only while nothing else refers to it, and PyUnicode_Concat
    always copies. A frame slot holds one reference, so it is taken over for the length of the
    append: the slot is emptied, the string is grown, and the result is put back. No Python
    code runs while the slot is empty, so nothing can see the gap.
    """
    cdef PyObject *old = PyList_GET_ITEM(<object>place, slot)
    Py_INCREF(<object>old)                     # this is the reference the append will use
    Py_INCREF(_NONE)
    PyList_SetItem(<object>place, slot, _NONE)  # the slot's reference becomes ours alone
    PyUnicode_Append(&old, amount)              # one reference: it may grow in place
    if old == NULL:                             # it sets the pointer to NULL when it fails
        Py_INCREF(_NONE)
        PyList_SetItem(<object>place, slot, _NONE)
        return
    PyList_SetItem(<object>place, slot, <object>old)


cdef inline int compare(int op, object a, object b, PyObject *careful) except -1:
    """Like calculate, for < <= > and >=."""
    cdef Py_ssize_t x, y
    cdef double p, q
    if PyLong_CheckExact(a) and PyLong_CheckExact(b) and vk_is_small(a) and vk_is_small(b):
        x, y = vk_small(a), vk_small(b)
        if op == LESS:
            return x < y
        if op == LESS_EQUAL:
            return x <= y
        if op == GREATER:
            return x > y
        return x >= y
    if PyLong_CheckExact(a) and PyLong_CheckExact(b):
        return PyObject_RichCompareBool(a, b, Py_LT if op == LESS else Py_LE if op == LESS_EQUAL
                                        else Py_GT if op == GREATER else Py_GE)
    if as_double(a, &p) and as_double(b, &q):
        if op == LESS:
            return p < q
        if op == LESS_EQUAL:
            return p <= q
        if op == GREATER:
            return p > q
        return p >= q
    return (<object>careful)(a, b) is True


cdef inline int same(object a, object b) except -1:
    """a == b"""
    cdef double p, q
    if PyLong_CheckExact(a) and PyLong_CheckExact(b):
        if vk_is_small(a) and vk_is_small(b):
            return vk_small(a) == vk_small(b)
        return PyObject_RichCompareBool(a, b, Py_EQ)
    if a is None or b is None or a is True or a is False:
        return a is b
    if as_double(a, &p) and as_double(b, &q):
        return p == q
    if PyUnicode_CheckExact(a) and PyUnicode_CheckExact(b):
        return PyObject_RichCompareBool(a, b, Py_EQ)
    return _equal(a, b) is True


cdef class Binary(Step):
    cdef Step left, right
    cdef object careful

    def __init__(self, Step left, Step right, careful):
        self.left, self.right, self.careful = left, right, careful


# One class for each operator, so that C can leave out everything about the others.

@cython.final
cdef class Add(Binary):
    cdef object run(self, list frame):
        a = get(<PyObject *>self.left, frame)
        return calculate(ADD, a, get(<PyObject *>self.right, frame), <PyObject *><PyObject *>self.careful)

@cython.final
cdef class Subtract(Binary):
    cdef object run(self, list frame):
        a = get(<PyObject *>self.left, frame)
        return calculate(SUBTRACT, a, get(<PyObject *>self.right, frame), <PyObject *><PyObject *>self.careful)

@cython.final
cdef class Multiply(Binary):
    cdef object run(self, list frame):
        a = get(<PyObject *>self.left, frame)
        return calculate(MULTIPLY, a, get(<PyObject *>self.right, frame), <PyObject *><PyObject *>self.careful)

@cython.final
cdef class Divide(Binary):
    cdef object run(self, list frame):
        a = get(<PyObject *>self.left, frame)
        return calculate(DIVIDE, a, get(<PyObject *>self.right, frame), <PyObject *><PyObject *>self.careful)

@cython.final
cdef class Remainder(Binary):
    cdef object run(self, list frame):
        a = get(<PyObject *>self.left, frame)
        return calculate(REMAINDER, a, get(<PyObject *>self.right, frame), <PyObject *>self.careful)

cdef class Comparison(Binary):
    cdef object run(self, list frame):
        return self.test(frame) == 1

@cython.final
cdef class Less(Comparison):
    cdef int test(self, list frame) except -1:
        a = get(<PyObject *>self.left, frame)
        return compare(LESS, a, get(<PyObject *>self.right, frame), <PyObject *><PyObject *>self.careful)

@cython.final
cdef class LessEqual(Comparison):
    cdef int test(self, list frame) except -1:
        a = get(<PyObject *>self.left, frame)
        return compare(LESS_EQUAL, a, get(<PyObject *>self.right, frame), <PyObject *><PyObject *>self.careful)

@cython.final
cdef class Greater(Comparison):
    cdef int test(self, list frame) except -1:
        a = get(<PyObject *>self.left, frame)
        return compare(GREATER, a, get(<PyObject *>self.right, frame), <PyObject *><PyObject *>self.careful)

@cython.final
cdef class GreaterEqual(Comparison):
    cdef int test(self, list frame) except -1:
        a = get(<PyObject *>self.left, frame)
        return compare(GREATER_EQUAL, a, get(<PyObject *>self.right, frame), <PyObject *><PyObject *>self.careful)

@cython.final
cdef class Equal(Comparison):
    cdef int test(self, list frame) except -1:
        a = get(<PyObject *>self.left, frame)
        return same(a, get(<PyObject *>self.right, frame))

@cython.final
cdef class Different(Comparison):
    cdef int test(self, list frame) except -1:
        a = get(<PyObject *>self.left, frame)
        return not same(a, get(<PyObject *>self.right, frame))


OPERATORS = {"+": Add, "-": Subtract, "*": Multiply, "/": Divide, "%": Remainder, "<": Less, "<=": LessEqual,
             ">": Greater, ">=": GreaterEqual, "==": Equal, "!=": Different}


cdef class Condition(Step):
    """A value that has to turn out to be a Boolean. `wrong(value)` makes the error if it does not."""
    cdef Step operand
    cdef object wrong

    def __init__(self, Step operand, wrong):
        self.operand, self.wrong = operand, wrong

    cdef int test(self, list frame) except -1:
        value = get(<PyObject *>self.operand, frame)
        if value is True:
            return 1
        if value is False:
            return 0
        raise self.wrong(value)

    cdef object run(self, list frame):
        return self.test(frame) == 1


cdef class And(Step):
    cdef Step left, right

    def __init__(self, Step left, Step right):
        self.left, self.right = left, right

    cdef int test(self, list frame) except -1:
        return test(<PyObject *>self.left, frame) and test(<PyObject *>self.right, frame)

    cdef object run(self, list frame):
        return self.test(frame) == 1


cdef class Or(And):
    cdef int test(self, list frame) except -1:
        return test(<PyObject *>self.left, frame) or test(<PyObject *>self.right, frame)


cdef class Not(Step):
    cdef Step operand

    def __init__(self, Step operand):
        self.operand = operand

    cdef int test(self, list frame) except -1:
        return not test(<PyObject *>self.operand, frame)

    cdef object run(self, list frame):
        return self.test(frame) == 1


cdef class Negate(Step):
    cdef Step operand
    cdef object wrong

    def __init__(self, Step operand, wrong):
        self.operand, self.wrong = operand, wrong

    cdef object run(self, list frame):
        value = get(<PyObject *>self.operand, frame)
        if is_number(value):
            return -value
        raise self.wrong(value)


# Items and named values

cdef class Index(Step):
    """container[key]. `careful(container, key)` handles everything unusual."""
    cdef Step container, key
    cdef object careful

    def __init__(self, Step container, Step key, careful):
        self.container, self.key, self.careful = container, key, careful

    cdef object run(self, list frame):
        cdef Py_ssize_t i
        cdef PyObject *found
        where = get(<PyObject *>self.container, frame)
        which = get(<PyObject *>self.key, frame)
        if PyList_CheckExact(where):
            if PyLong_CheckExact(which) and vk_is_small(which):
                i = vk_small(which)
                if 0 <= i < PyList_GET_SIZE(where):
                    return <object>PyList_GET_ITEM(where, i)
        elif PyDict_CheckExact(where) and PyUnicode_CheckExact(which):
            found = PyDict_GetItemWithError(where, which)
            if found is not NULL:
                return <object>found
        return self.careful(where, which)


cdef inline dict names_in(object where):
    """The dictionary that holds the named values of a dictionary or object, or None."""
    if type(where) is Object:
        return (<Object>where).fields
    if PyDict_CheckExact(where):
        return <dict>where
    return None


cdef class Member(Step):
    """container.name"""
    cdef Step container
    cdef str name
    cdef object careful

    def __init__(self, Step container, name, careful):
        self.container, self.name, self.careful = container, name, careful

    cdef object run(self, list frame):
        cdef PyObject *found
        where = get(<PyObject *>self.container, frame)
        cdef dict names = names_in(where)
        if names is not None:
            found = PyDict_GetItemWithError(names, self.name)
            if found is not NULL:
                return <object>found
        return self.careful(where, self.name)


# Statements
#
# These return None, BREAK, CONTINUE or RETURN.

cdef class Sequence(Step):
    cdef tuple steps

    def __init__(self, steps):
        self.steps = steps

    cdef object run(self, list frame):
        cdef Py_ssize_t i
        for i in range(PyTuple_GET_SIZE(self.steps)):
            signal = run(PyTuple_GET_ITEM(self.steps, i), frame)
            if signal is not None:
                return signal
        return None


cdef class WithFunctions(Step):
    """A block that first creates the functions and classes it declares."""
    cdef tuple functions  # of (slot, make)
    cdef Step body

    def __init__(self, functions, Step body):
        self.functions, self.body = functions, body

    cdef object run(self, list frame):
        for slot, make in self.functions:
            put(frame, slot, make(frame))
        return run(<PyObject *>self.body, frame)


cdef class Make(Step):
    """Creates a function."""
    cdef str name
    cdef Py_ssize_t arity
    cdef list padding
    cdef Step body

    def __init__(self, name, arity, padding, Step body):
        self.name, self.arity, self.padding, self.body = name, arity, padding, body

    cdef object run(self, list frame):
        return Function(self.name, self.arity, self.padding, self.body, frame)


cdef inline list inner_frame(list enclosing, object depth, Py_ssize_t size):
    """A new frame in which nothing is set yet. `size` includes the first two places."""
    cdef list frame = PyList_New(size)
    cdef Py_ssize_t i
    Py_INCREF(enclosing)
    PyList_SET_ITEM(frame, 0, enclosing)
    Py_INCREF(depth)
    PyList_SET_ITEM(frame, 1, depth)
    for i in range(2, size):
        Py_INCREF(UNSET)
        PyList_SET_ITEM(frame, i, UNSET)
    return frame


cdef class Block(Step):
    """A block with a frame of its own."""
    cdef Py_ssize_t size
    cdef Step body

    def __init__(self, size, Step body):
        self.size, self.body = size, body

    cdef object run(self, list frame):
        return self.body.run(inner_frame(frame, <object>PyList_GET_ITEM(frame, 1), self.size))


cdef class Nothing(Step):
    cdef object run(self, list frame):
        return None


cdef class Signal(Step):
    """`break` or `continue`."""
    def __init__(self, value):
        self.value = value

    cdef object run(self, list frame):
        return self.value


cdef class Return(Step):
    cdef Step result

    def __init__(self, Step result):
        self.result = result

    cdef object run(self, list frame):
        global _returned
        _returned = get(<PyObject *>self.result, frame)
        return RETURN


cdef class Expression(Step):
    """An expression used as a statement."""
    cdef Step expression

    def __init__(self, Step expression):
        self.expression = expression

    cdef object run(self, list frame):
        run(<PyObject *>self.expression, frame)
        return None


cdef class Declare(Step):
    cdef Step result

    def __init__(self, slot, Step result):
        self.slot, self.result = slot, result

    cdef object run(self, list frame):
        put(frame, self.slot, get(<PyObject *>self.result, frame))
        return None


cdef class AssignLocal(Step):
    """variable = value, for one in the current frame."""
    cdef Step result

    def __init__(self, slot, Step result, unset):
        self.slot, self.result, self.node = slot, result, unset

    cdef object run(self, list frame):
        result = get(<PyObject *>self.result, frame)
        if PyList_GET_ITEM(frame, self.slot) is <PyObject *>UNSET:
            raise self.node[0](self.node[1])
        put(frame, self.slot, result)
        return None


cdef class Change(Step):
    """variable += value or variable -= value, for one in the current frame or a global one."""
    cdef list home
    cdef Step amount
    cdef bint adds
    cdef object careful

    def __init__(self, home, slot, adds, Step amount, unset, careful):
        self.home, self.slot, self.adds, self.amount = home, slot, adds, amount
        self.node, self.careful = unset, careful

    cdef object run(self, list frame):
        cdef PyObject *home = <PyObject *>frame if self.home is None else <PyObject *>self.home
        # A raw pointer, not an `object`: holding a reference would stop the append below
        # from growing the string in place, and copying it every time is far slower.
        cdef PyObject *found = PyList_GET_ITEM(<object>home, self.slot)
        if found is <PyObject *>UNSET:
            raise self.node[0](self.node[1])
        amount = get(<PyObject *>self.amount, frame)
        if self.adds and PyUnicode_CheckExact(<object>found) and PyUnicode_CheckExact(amount):
            append_in_place(home, self.slot, amount)
            return None
        old = <object>found
        if self.adds:
            result = calculate(ADD, old, amount, <PyObject *>self.careful)
        else:
            result = calculate(SUBTRACT, old, amount, <PyObject *>self.careful)
        put(<list>home, self.slot, result)
        return None


cdef class Assign(Step):
    """variable = value. `home` is the frame of a global variable, or None."""
    cdef Step result
    cdef list home
    cdef Py_ssize_t hops

    def __init__(self, home, hops, slot, Step result, unset):
        self.home, self.hops, self.slot, self.result, self.node = home, hops, slot, result, unset

    cdef object run(self, list frame):
        result = get(<PyObject *>self.result, frame)
        cdef list home = self.home if self.home is not None else outward(frame, self.hops)
        if <object>PyList_GET_ITEM(home, self.slot) is UNSET:
            raise self.node[0](self.node[1])
        put(home, self.slot, result)
        return None


cdef class AssignItem(Step):
    """container[key] = value, or with an operator if `op` is not -1."""
    cdef Step container, key, result
    cdef int op
    cdef object read, write, combine

    def __init__(self, Step container, Step key, Step result, op, read, write, combine):
        self.container, self.key, self.result, self.op = container, key, result, op
        self.read, self.write, self.combine = read, write, combine

    cdef object run(self, list frame):
        cdef Py_ssize_t i
        where = get(<PyObject *>self.container, frame)
        which = get(<PyObject *>self.key, frame)
        if self.op < 0:
            value = get(<PyObject *>self.result, frame)
        elif PyList_CheckExact(where) and PyLong_CheckExact(which) and vk_is_small(which) \
                and 0 <= vk_small(which) < PyList_GET_SIZE(where):
            old = <object>PyList_GET_ITEM(where, vk_small(which))
            value = calculate(self.op, old, get(<PyObject *>self.result, frame), <PyObject *>self.combine)
        else:
            old = self.read(where, which)
            value = calculate(self.op, old, get(<PyObject *>self.result, frame), <PyObject *>self.combine)
        # Working out the value may have changed the size of the array, so its size is only checked now.
        if PyList_CheckExact(where) and PyLong_CheckExact(which) and vk_is_small(which):
            i = vk_small(which)
            if 0 <= i < PyList_GET_SIZE(where):
                put(<list>where, i, value)
                return None
        elif PyDict_CheckExact(where) and PyUnicode_CheckExact(which):
            PyDict_SetItem(where, which, value)
            return None
        self.write(where, which, value)
        return None


cdef class AssignMember(Step):
    """container.name = value, or with an operator if `op` is not -1."""
    cdef Step container, result
    cdef str name
    cdef int op
    cdef object read, write, combine

    def __init__(self, Step container, name, Step result, op, read, write, combine):
        self.container, self.name, self.result, self.op = container, name, result, op
        self.read, self.write, self.combine = read, write, combine

    cdef object run(self, list frame):
        cdef PyObject *found
        where = get(<PyObject *>self.container, frame)
        cdef dict names = names_in(where)
        if self.op < 0:
            value = get(<PyObject *>self.result, frame)
        else:
            found = PyDict_GetItemWithError(names, self.name) if names is not None else NULL
            old = <object>found if found is not NULL else self.read(where, self.name)
            value = calculate(self.op, old, get(<PyObject *>self.result, frame), <PyObject *>self.combine)
        if names is not None and (names is where or PyDict_GetItemWithError(names, self.name) is not NULL):
            PyDict_SetItem(names, self.name, value)
        else:
            self.write(where, self.name, value)
        return None


cdef class If(Step):
    cdef Step condition, body, otherwise

    def __init__(self, Step condition, Step body, Step otherwise):
        self.condition, self.body, self.otherwise = condition, body, otherwise

    cdef object run(self, list frame):
        if test(<PyObject *>self.condition, frame):
            return run(<PyObject *>self.body, frame)
        if self.otherwise is not None:
            return run(<PyObject *>self.otherwise, frame)
        return None


cdef class While(Step):
    cdef Step condition, body

    def __init__(self, Step condition, Step body):
        self.condition, self.body = condition, body

    cdef object run(self, list frame):
        while test(<PyObject *>self.condition, frame):
            tick()
            signal = run(<PyObject *>self.body, frame)
            if signal is not None and signal is not _CONTINUE:
                return None if signal is _BREAK else signal
        return None


cdef class For(Step):
    """`size` is 0 if the body does not need a frame of its own."""
    cdef Step iterable, body
    cdef Py_ssize_t size
    cdef object items_of

    def __init__(self, Step iterable, slot, size, Step body, items_of):
        self.iterable, self.slot, self.size, self.body, self.items_of = iterable, slot, size, body, items_of

    cdef object run(self, list frame):
        cdef Py_ssize_t i
        cdef list inner = frame
        cdef list items = self.items_of(get(<PyObject *>self.iterable, frame))  # always a new array
        for i in range(PyList_GET_SIZE(items)):
            tick()
            if self.size:
                inner = inner_frame(frame, <object>PyList_GET_ITEM(frame, 1), self.size)
            put(inner, self.slot, <object>PyList_GET_ITEM(items, i))
            signal = run(<PyObject *>self.body, inner)
            if signal is not None and signal is not _CONTINUE:
                return None if signal is _BREAK else signal
        return None


cdef class Try(Step):
    """`limit(problem)` makes the error for running out of room, and `describe(error)` the value for `catch`."""
    cdef Step body, handler
    cdef Py_ssize_t size
    cdef object limit, describe

    def __init__(self, Step body, Step handler, slot, size, limit, describe):
        self.body, self.handler, self.slot, self.size = body, handler, slot, size
        self.limit, self.describe = limit, describe

    cdef object run(self, list frame):
        cdef list inner = frame
        try:
            return run(<PyObject *>self.body, frame)
        except VokadraRuntimeError as problem:
            error = problem
        except (RecursionError, MemoryError) as problem:
            error = self.limit(problem)
        if self.describe is not None:
            if self.size:
                inner = inner_frame(frame, <object>PyList_GET_ITEM(frame, 1), self.size)
            put(inner, self.slot, self.describe(error))
        return run(<PyObject *>self.handler, inner)


# Calls

cdef object enter(Function function, list frame, PyObject *span):
    """Run a function in a frame that is ready for it."""
    cdef bint worked = False
    tick()
    try:  # `finally` costs nothing when there is no error, unlike `except`
        if vk_stack_is_full():
            # C keeps track of calls on a stack of limited size, and running out of it would end
            # everything without a message. Continue on a new one instead, which takes a while. If
            # that happens often, leave this stack earlier: a function near the start of a deep
            # recursion runs less often than one near its end.
            vk_leave_earlier()
            signal = _run_deeper(function.body, frame)
        elif function.step is not None:
            signal = run(<PyObject *>function.step, frame)
        else:
            signal = function.body(frame)
        worked = True
    finally:
        if not worked:
            error = sys.exc_info()[1]
            if isinstance(error, VokadraRuntimeError):
                error.frames.append((function.name, <object>span))
    vk_reuse_frame(frame)
    if signal is None:
        return None
    if signal is RETURN:
        return take_returned()
    return signal[0]


def run_with_stack(body, list frame, Py_ssize_t size):
    """Run a function's body knowing that this thread has `size` bytes of stack to use."""
    vk_use_stack(size)
    return body(frame)


cdef inline list new_frame(Function function, Py_ssize_t depth, Py_ssize_t count):
    """A frame with `count` places that still have to be filled, starting at 2."""
    cdef Py_ssize_t start = 2 + count, size = start + PyList_GET_SIZE(function.padding), i
    cdef list frame = vk_new_frame(size)
    cdef object number = PyLong_FromSsize_t(depth)
    Py_INCREF(function.frame)
    PyList_SET_ITEM(frame, 0, function.frame)
    Py_INCREF(number)
    PyList_SET_ITEM(frame, 1, number)
    for i in range(start, size):
        Py_INCREF(UNSET)
        PyList_SET_ITEM(frame, i, UNSET)
    return frame


cdef inline int fill(list new, Py_ssize_t start, tuple args, list frame) except -1:
    cdef Py_ssize_t i
    for i in range(PyTuple_GET_SIZE(args)):
        value = get(PyTuple_GET_ITEM(args, i), frame)
        Py_INCREF(value)
        PyList_SET_ITEM(new, start + i, value)
    return 0


cdef inline list all_of(tuple args, list frame):
    cdef list values = PyList_New(PyTuple_GET_SIZE(args))
    fill(values, 0, args, frame)
    return values


cdef inline Py_ssize_t depth_in(list frame) noexcept:
    """How many calls are active, counting the one about to be made."""
    return vk_small(<object>PyList_GET_ITEM(frame, 1)) + 1


cdef object construct(Class kind, tuple args, list frame, PyObject *span):
    """A new object. The number of values has already been checked."""
    cdef Py_ssize_t depth = depth_in(frame), i
    cdef Object made
    cdef list new = None
    cdef Function init = kind.methods.get("init"), fields
    if init is not None:
        new = new_frame(init, depth, 1 + PyTuple_GET_SIZE(args))
        fill(new, 3, args, frame)
    made = Object.__new__(Object)
    made.made_by, made.fields = kind, {}
    for i in range(PyTuple_GET_SIZE(kind.fields)):
        fields = <Function>PyTuple_GET_ITEM(kind.fields, i)
        first = new_frame(fields, depth, 1)
        Py_INCREF(made)
        PyList_SET_ITEM(first, 2, made)
        enter(fields, first, span)
    if init is not None:
        Py_INCREF(made)
        PyList_SET_ITEM(new, 2, made)
        enter(init, new, span)
    return made


cdef class Call(Step):
    """callee(...). `other(function, values, depth)` handles everything unusual."""
    cdef Step callee
    cdef tuple args
    cdef object span, other

    def __init__(self, Step callee, args, span, other):
        self.callee, self.args, self.span, self.other = callee, args, span, other

    cdef object run(self, list frame):
        cdef Py_ssize_t depth = depth_in(frame), count = PyTuple_GET_SIZE(self.args)
        cdef list new
        cdef Function init
        callee = get(<PyObject *>self.callee, frame)
        if depth <= MOST_CALLS:
            if type(callee) is Function:
                if (<Function>callee).arity == count:
                    new = new_frame(<Function>callee, depth, count)
                    fill(new, 2, self.args, frame)
                    return enter(<Function>callee, new, <PyObject *>self.span)
            elif type(callee) is Class:
                init = (<Class>callee).methods.get("init")
                if (init.arity if init is not None else 0) == count:
                    return construct(<Class>callee, self.args, frame, <PyObject *>self.span)
        return self.other(callee, all_of(self.args, frame), depth)


cdef class CallMember(Step):
    """container.name(...), which skips making a separate function value when this is a method."""
    cdef Step container
    cdef str name
    cdef tuple args
    cdef object span, read, other

    def __init__(self, Step container, name, args, span, read, other):
        self.container, self.name, self.args = container, name, args
        self.span, self.read, self.other = span, read, other

    cdef object run(self, list frame):
        cdef PyObject *found = NULL
        cdef Function method = None
        cdef Py_ssize_t depth = depth_in(frame), count = PyTuple_GET_SIZE(self.args)
        cdef list new
        where = get(<PyObject *>self.container, frame)
        if type(where) is Object:
            found = PyDict_GetItemWithError((<Object>where).made_by.methods, self.name)
            if found is not NULL:
                method = <Function>found
                if method.arity == count and depth <= MOST_CALLS:
                    new = new_frame(method, depth, count + 1)
                    Py_INCREF(where)
                    PyList_SET_ITEM(new, 2, where)
                    fill(new, 3, self.args, frame)
                    return enter(method, new, <PyObject *>self.span)
        function = method if method is not None else self.read(where, self.name)
        return self.other(function, all_of(self.args, frame), depth, where if method is not None else None)


cdef class CallSuper(Step):
    """super.name(...). `parent` is the class this one is based on, and `me` is `self`."""
    cdef Step parent, me
    cdef str name
    cdef tuple args
    cdef object span, other

    def __init__(self, Step parent, Step me, name, args, span, other):
        self.parent, self.me, self.name, self.args, self.span, self.other = parent, me, name, args, span, other

    cdef object run(self, list frame):
        cdef Py_ssize_t depth = depth_in(frame), count = PyTuple_GET_SIZE(self.args)
        cdef Function method = (<Class>get(<PyObject *>self.parent, frame)).methods[self.name]
        cdef list new
        me = get(<PyObject *>self.me, frame)
        if method.arity == count and depth <= MOST_CALLS:
            new = new_frame(method, depth, count + 1)
            Py_INCREF(me)
            PyList_SET_ITEM(new, 2, me)
            fill(new, 3, self.args, frame)
            return enter(method, new, <PyObject *>self.span)
        return self.other(method, all_of(self.args, frame), depth, me)


@cython.final
cdef class Bound(Step):
    """The body of a method that is used as an ordinary value: it adds the object to the frame."""
    cdef Function method
    cdef object owner

    def __init__(self, Function method, owner):
        self.method, self.owner = method, owner

    cdef object run(self, list frame):
        cdef list longer = [*frame[:2], self.owner, *frame[2:]]
        if self.method.step is not None:
            return run(<PyObject *>self.method.step, longer)
        return self.method.body(longer)


cdef class CallBuiltin(Step):
    """A built-in function with a number of values that it accepts."""
    cdef object work, problem
    cdef tuple args, problems

    def __init__(self, work, args, problems, problem):
        self.work, self.args, self.problems, self.problem = work, args, problems, problem

    cdef object run(self, list frame):
        cdef Py_ssize_t count = PyTuple_GET_SIZE(self.args)
        if count == 1:
            value = get(PyTuple_GET_ITEM(self.args, 0), frame)
            return self.ask(value)
        if count == 2:
            value = get(PyTuple_GET_ITEM(self.args, 0), frame)
            return self.ask_two(value, get(PyTuple_GET_ITEM(self.args, 1), frame))
        values = all_of(self.args, frame)
        try:
            return self.work(*values)
        except self.problems as error:
            raise self.problem(error) from None

    cdef object ask(self, object value):
        try:
            return self.work(value)
        except self.problems as error:
            raise self.problem(error) from None

    cdef object ask_two(self, object a, object b):
        try:
            return self.work(a, b)
        except self.problems as error:
            raise self.problem(error) from None


# The built-in functions that programs use most, for the usual kinds of values.

cdef class Len(CallBuiltin):
    cdef object ask(self, object value):
        if PyList_CheckExact(value):
            return PyLong_FromSsize_t(PyList_GET_SIZE(value))
        return CallBuiltin.ask(self, value)

cdef class Push(CallBuiltin):
    cdef object ask_two(self, object a, object b):
        if PyList_CheckExact(a):
            (<list>a).append(b)
            return None
        return CallBuiltin.ask_two(self, a, b)

cdef class Min(CallBuiltin):
    cdef object ask_two(self, object a, object b):
        if is_number(a) and is_number(b):
            return b if PyObject_RichCompareBool(b, a, Py_LT) else a
        return CallBuiltin.ask_two(self, a, b)

cdef class Max(CallBuiltin):
    cdef object ask_two(self, object a, object b):
        if is_number(a) and is_number(b):
            return b if PyObject_RichCompareBool(b, a, Py_GT) else a
        return CallBuiltin.ask_two(self, a, b)


QUICK_BUILTINS = {"len": Len, "push": Push, "min": Min, "max": Max}

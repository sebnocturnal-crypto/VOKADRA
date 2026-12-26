"""Runs a resolved syntax tree.

Walking the tree directly would mean asking "what kind of node is this?" again
on every pass through every loop. Instead, each node is prepared once: turned
into a Python function that does that node's work when given a frame (see
environment.py). Running the program is then just calling those functions.

compiled.py does the same with objects written in C, and is used where it can be. Everything
unusual, such as mistakes in the program, is handled by this file and the ones it uses, so
both behave the same.
"""

from contextlib import contextmanager
from typing import ClassVar

from . import ast_nodes as ast
from .environment import FIRST_SLOT, UNSET
from .errors import VokadraRuntimeError
from .folding import fold
from .operations import (
    ARITHMETIC,
    checked,
    quick,
    quick_change,
    quick_change_by_number,
    quick_with_number,
    too_large,
    unset,
)
from .values import (
    NUMBERS,
    Builtin,
    Class,
    Function,
    Object,
    OperationError,
    bind,
    equal,
    get_item,
    get_member,
    items_of,
    set_item,
    set_member,
    type_name,
)

MAX_CALL_DEPTH = 5000

# What a prepared statement returns when it cuts the normal flow short. A `return`
# gives its value wrapped in a tuple. A statement that simply finishes gives None.
BREAK = "break"
CONTINUE = "continue"


class Interpreter:
    def __init__(self, builtins):
        self.builtins = builtins
        self.globals = [None, 0]  # the outermost frame

    def run(self, program):
        """Run a program. Returns the value of its last statement if that was an expression."""
        with _reporting_limits(program.span):
            fold(program.body)
            body = program.body
            statements = [self._prepare(s) for s in body.statements]
            functions = self._functions(body)
            last = None
            if body.statements and type(body.statements[-1]) is ast.ExpressionStmt:
                statements.pop()
                last = self._prepare(body.statements[-1].expression)

            frame = self.globals
            frame.extend([UNSET] * (body.frame_size - len(frame)))
            for _, slot in body.variables:
                frame[slot] = UNSET
            for slot, make in functions:
                frame[slot] = make(frame)
            for statement in statements:
                statement(frame)
            result = last(frame) if last else None
        if program.main:
            self.start(program.main)
        return result

    def start(self, declaration):
        """Call a global function that has no parameters, on VOKADRA's own behalf."""
        with _reporting_limits(declaration.name_span):
            self.call(self.globals[declaration.slot], [])

    def call(self, function, values):
        """Call any function on VOKADRA's own behalf, such as one given to a built-in."""
        if type(function) is Builtin:
            # Built-ins given as callbacks (ask(), teach()) are checked by those functions, but
            # never let a wrong count escape as a bare Python TypeError from inside the host.
            low, high = function.min_args, function.max_args
            if not low <= len(values) <= (high if high is not None else len(values)):
                expected = str(low) if low == high else f"{low} to {high}" if high is not None else f"at least {low}"
                raise OperationError(f"{function.name}() takes {expected} argument{'s' if expected != '1' else ''}, "
                                     f"but got {len(values)}.", code="VKR005")
            return function.call(*values)
        if type(function) is Function and len(values) != function.arity:
            raise OperationError(f"{function.name}() takes {function.arity} argument{'s' if function.arity != 1 else ''}, "
                                 f"but got {len(values)}.", code="VKR005")
        try:
            result = function.body([function.frame, 1, *values, *function.padding])
        except VokadraRuntimeError as error:
            error.frames.append((function.name, None))
            raise
        return None if result is None else result[0]

    def _prepare(self, node):
        return getattr(self, self._PREPARE[type(node)])(node)

    # Blocks and functions

    def _sequence(self, statements):
        """Run statements in order, in the frame given."""
        steps = tuple(self._prepare(s) for s in statements)
        if len(steps) == 1:
            return steps[0]
        if len(steps) == 2:  # the usual lengths, without the cost of a loop
            first, second = steps

            def run_two(frame):
                signal = first(frame)
                return second(frame) if signal is None else signal
            return run_two
        if len(steps) == 3:
            first, second, third = steps

            def run_three(frame):
                signal = first(frame)
                if signal is None:
                    signal = second(frame)
                    if signal is None:
                        return third(frame)
                return signal
            return run_three

        def run(frame):
            for step in steps:
                signal = step(frame)
                if signal is not None:
                    return signal
        return run

    def _functions(self, block):
        """[(slot, make)] for each function and class a block declares. `make(frame)` creates it."""
        return [(node.slot, self._class(node) if type(node) is ast.ClassDecl else self._function(node))
                for node in block.functions]

    def _class(self, node):
        name = node.name
        fields = self._function(node.fields, in_class=True)
        methods = [(method.name, self._function(method, name + ".", in_class=True)) for method in node.methods]
        if not node.parent:
            return lambda frame: Class(name, (fields(frame),), {method: make(frame) for method, make in methods})
        parent, forgets = self._prepare(node.parent), node.forgets

        def make_class(frame):
            base = parent(frame)
            inner = [frame, frame[1], base]  # where `super` is found
            own = {method: make(inner) for method, make in methods}
            return Class(name, (*base.fields, fields(inner)), base.methods | own, forgets or base.forgets)
        return make_class

    def _function(self, node, prefix="", in_class=False):
        name, arity = prefix + node.name, len(node.params)
        padding = [UNSET] * (node.body.frame_size - FIRST_SLOT - arity - in_class)
        body = self._with_functions(node.body)
        return lambda frame: Function(name, arity, padding, body, frame)

    def _with_functions(self, block):
        """Run a block in the frame given, first creating the functions it declares."""
        body = self._sequence(block.statements)
        functions = self._functions(block)
        if not functions:
            return body

        def run(frame):
            for slot, make in functions:
                frame[slot] = make(frame)
            return body(frame)
        return run

    def _block(self, node):
        body = self._with_functions(node)
        if not node.frame_size:
            return body
        padding = [UNSET] * (node.frame_size - FIRST_SLOT)
        return lambda frame: body([frame, frame[1], *padding])

    def _nothing(self, node):
        """For what is already done: files are imported and functions created before the rest runs."""
        return lambda frame: None

    # Statements

    def _variable_decl(self, node):
        slot, value = node.slot, self._prepare(node.value)

        def run(frame):
            frame[slot] = value(frame)
        return run

    def _assign(self, node):
        target, value = node.target, self._prepare(node.value)
        if type(target) is not ast.Identifier:
            return self._assign_item(node, target, value)
        if node.op:
            # x += 1 means x = x + 1
            change = self._quick_change(node, target)
            if change:
                return change
            value = self._binary(ast.Binary(node.span, target, node.op, node.value))
        slot, hops = target.slot, target.hops
        find = self._frame_finder(target)

        if target.kind == "global" and target.may_be_unset:
            home = self.globals

            def run(frame):
                result = value(frame)
                if home[slot] is UNSET:
                    raise unset(target)
                home[slot] = result
        elif target.may_be_unset:
            def run(frame):
                result = value(frame)
                home = find(frame)
                if home[slot] is UNSET:
                    raise unset(target)
                home[slot] = result
        elif target.kind == "local" and hops == 0:
            def run(frame):
                frame[slot] = value(frame)
        else:
            def run(frame):
                result = value(frame)
                find(frame)[slot] = result
        return run

    def _quick_change(self, node, target):
        """A quick version of `variable += value`, where there is one."""
        careful = checked(ast.Binary(node.span, target, node.op, node.value), node.op)
        number = _is_number(node.value)
        value = (None, None, 0) if number else self._operand(node.value, may_be_unset=True)
        read, home, slot = self._operand(target, may_be_unset=value[0] is None)
        if read is not None:
            return None
        if number:
            return quick_change_by_number(node.op, home, slot, node.value.value, careful)
        return quick_change(node.op, home, slot, value, careful)

    def _operand(self, node, may_be_unset=False):
        """How operations.py should get a value: (read, home, slot).

        A variable that might not be set yet is only read directly if the caller says it can deal
        with UNSET. Otherwise a function reads it, and reports the mistake at the right moment.
        """
        if type(node) is ast.Identifier and (may_be_unset or not node.may_be_unset):
            if node.kind == "global":
                return None, self.globals, node.slot
            if node.kind == "local" and node.hops == 0:
                return None, None, node.slot
        return self._prepare(node), None, 0

    def _assign_item(self, node, target, value):
        container = self._prepare(target.container)
        combine = checked(node, node.op) if node.op else None
        if type(target) is ast.Member:
            name, may_add = target.name, ast.is_own_member(target)
            if node.op in ("+", "-"):
                return self._change_member(node, target, value, combine)

            def run_member(frame):
                where = container(frame)
                if combine:
                    result = combine(_guard(target, get_member, where, name), value(frame))
                else:
                    result = value(frame)
                if type(where) is dict or (type(where) is Object and name in where.fields):
                    (where if type(where) is dict else where.fields)[name] = result
                else:
                    _guard(target, set_member, where, name, result, may_add)
            return run_member

        key = self._prepare(target.key)

        def run(frame):
            where, which = container(frame), key(frame)
            if combine:
                old = _guard(target, get_item, where, which)
                _guard(target, set_item, where, which, combine(old, value(frame)))
            else:
                _guard(target, set_item, where, which, value(frame))
        return run

    def _change_member(self, node, target, value, combine):
        """container.name += value, or -=, with a quick path for numbers."""
        name, adding = target.name, node.op == "+"
        read_where, home, slot = self._operand(target.container)

        def run(frame):
            where = (home or frame)[slot] if read_where is None else read_where(frame)
            fields = where.fields if type(where) is Object else where if type(where) is dict else ()
            a = fields[name] if name in fields else _guard(target, get_member, where, name)
            b = value(frame)
            if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
                try:
                    result = a + b if adding else a - b
                except OverflowError:
                    raise too_large(node) from None
            else:
                result = combine(a, b)
            if name in fields:
                fields[name] = result
            else:
                _guard(target, set_member, where, name, result)
        return run

    def _if(self, node):
        branches = tuple((self._condition(condition, "An 'if' condition"), self._block(body))
                         for condition, body in node.branches)
        otherwise = self._block(node.otherwise) if node.otherwise else None
        if len(branches) == 1:
            (condition, body), = branches
            if not otherwise:
                return lambda frame: body(frame) if condition(frame) else None

            def run(frame):
                if condition(frame):
                    return body(frame)
                return otherwise(frame)
            return run

        def run(frame):
            for condition, body in branches:
                if condition(frame):
                    return body(frame)
            if otherwise:
                return otherwise(frame)
        return run

    def _while(self, node):
        condition = self._condition(node.condition, "A 'while' condition")
        body = self._block(node.body)

        def run(frame):
            while condition(frame):
                signal = body(frame)
                if signal is not None and signal is not CONTINUE:
                    return None if signal is BREAK else signal
        return run

    def _for(self, node):
        iterable, slot = self._prepare(node.iterable), node.slot
        body = self._with_functions(node.body)
        frame_size = node.body.frame_size
        padding = [UNSET] * (frame_size - FIRST_SLOT)

        def run(frame):
            for item in _guard(node.iterable, items_of, iterable(frame)):
                inner = [frame, frame[1], *padding] if frame_size else frame
                inner[slot] = item
                signal = body(inner)
                if signal is not None and signal is not CONTINUE:
                    return None if signal is BREAK else signal
        return run

    def _try(self, node):
        body = self._block(node.body)
        if not node.variable:
            handler = self._block(node.handler)

            def run_without_name(frame):
                error, signal = _attempt(node, body, frame)
                return handler(frame) if error else signal
            return run_without_name

        handler, slot = self._with_functions(node.handler), node.slot
        frame_size = node.handler.frame_size
        padding = [UNSET] * (frame_size - FIRST_SLOT)

        def run(frame):
            error, signal = _attempt(node, body, frame)
            if not error:
                return signal
            inner = [frame, frame[1], *padding] if frame_size else frame
            inner[slot] = what_caught(error)
            return handler(inner)
        return run

    def _break(self, node):
        return lambda frame: BREAK

    def _continue(self, node):
        return lambda frame: CONTINUE

    def _return(self, node):
        if not node.value or type(node.value) is ast.Literal:
            result = (node.value.value if node.value else None,)
            return lambda frame: result
        read, home, slot = self._operand(node.value)
        if read is None:
            return lambda frame: ((home or frame)[slot],)
        value = read
        return lambda frame: (value(frame),)

    def _expression_stmt(self, node):
        expression = self._prepare(node.expression)

        def run(frame):
            expression(frame)
        return run

    # Values

    def _literal(self, node):
        value = node.value
        return lambda frame: value

    def _identifier(self, node):
        if node.kind == "built-in":
            value = self.builtins[node.name]
            return lambda frame: value
        slot, hops, find = node.slot, node.hops, self._frame_finder(node)
        if node.kind == "global":
            home = self.globals
            if not node.may_be_unset:
                return lambda frame: home[slot]

            def read_global(frame):
                value = home[slot]
                if value is UNSET:
                    raise unset(node)
                return value
            return read_global
        if node.may_be_unset:
            def read(frame):
                value = find(frame)[slot]
                if value is UNSET:
                    raise unset(node)
                return value
            return read
        if hops == 0:
            return lambda frame: frame[slot]
        if hops == 1:
            return lambda frame: frame[0][slot]
        return lambda frame: find(frame)[slot]

    def _frame_finder(self, node):
        """Given the current frame, find the one that holds this variable."""
        if node.kind == "global":
            home = self.globals
            return lambda frame: home
        hops = node.hops
        if hops == 0:
            return lambda frame: frame
        if hops == 1:
            return lambda frame: frame[0]

        def find(frame):
            for _ in range(hops):
                frame = frame[0]
            return frame
        return find

    def _array(self, node):
        items = tuple(self._prepare(item) for item in node.items)
        return lambda frame: [item(frame) for item in items]

    def _dictionary(self, node):
        entries = tuple((key.value, self._prepare(value)) for key, value in node.entries)
        return lambda frame: {key: value(frame) for key, value in entries}

    def _index(self, node):
        read_where, home_where, slot_where = self._operand(node.container)
        read_which, home_which, slot_which = self._operand(node.key)

        def read(frame):
            where = (home_where or frame)[slot_where] if read_where is None else read_where(frame)
            which = (home_which or frame)[slot_which] if read_which is None else read_which(frame)
            if type(where) is list and type(which) is int and 0 <= which < len(where):
                return where[which]
            return _guard(node, get_item, where, which)
        return read

    def _member(self, node):
        if node.module:
            # Imported files run first, so everything they declare already has its value.
            home, slot = node.module.interpreter.globals, node.slot
            return lambda frame: home[slot]
        read_where, home, slot = self._operand(node.container)
        name = node.name

        def read(frame):
            where = (home or frame)[slot] if read_where is None else read_where(frame)
            if type(where) is Object:
                fields = where.fields
                if name in fields:
                    return fields[name]
            elif type(where) is dict and name in where:
                return where[name]
            return _guard(node, get_member, where, name)
        return read

    # Operators

    def _condition(self, node, what):
        """Like _prepare, but the result is certain to be a boolean."""
        value = self._prepare(node)
        if type(node) is ast.Logical or (type(node) is ast.Binary and node.op not in ARITHMETIC):
            return value

        def check(frame):
            result = value(frame)
            if result is True or result is False:
                return result
            raise not_boolean(what, result, node)
        return check

    def _unary(self, node):
        if node.op == "not":
            condition = self._condition(node.operand, "The value after 'not'")
            return lambda frame: not condition(frame)
        operand = self._prepare(node.operand)

        def negate(frame):
            value = operand(frame)
            if type(value) in NUMBERS:
                return -value
            raise VokadraRuntimeError("VKR002", f"Cannot negate {type_name(value)}.", node.span)
        return negate

    def _logical(self, node):
        left = self._condition(node.left, f"The left side of '{node.op}'")
        right = self._condition(node.right, f"The right side of '{node.op}'")
        if node.op == "and":
            return lambda frame: left(frame) and right(frame)
        return lambda frame: left(frame) or right(frame)

    def _binary(self, node):
        if node.op in ("==", "!="):
            return self._equality(node)
        careful = checked(node, node.op)
        if _is_number(node.right):
            return quick_with_number(node.op, self._operand(node.left, may_be_unset=True), node.right.value, careful)
        right = self._operand(node.right, may_be_unset=True)
        # If working out the right side could do something, a mistake on the left must be noticed first.
        left = self._operand(node.left, may_be_unset=right[0] is None)
        return quick(node.op, left, right, careful)

    def _equality(self, node):
        left, right = self._prepare(node.left), self._prepare(node.right)
        if type(node.right) is ast.Literal:
            b = node.right.value
            kind = type(b)
            if node.op == "==":
                def same(frame):
                    a = left(frame)
                    return a == b if type(a) is kind else equal(a, b)
                return same

            def different(frame):
                a = left(frame)
                return a != b if type(a) is kind else not equal(a, b)
            return different
        if node.op == "==":
            return lambda frame: equal(left(frame), right(frame))
        return lambda frame: not equal(left(frame), right(frame))

    # Calls

    def _call(self, node):
        args = tuple(self._prepare(arg) for arg in node.args)
        count, span = len(args), node.span
        callee_node = node.callee
        if type(callee_node) is ast.Identifier and callee_node.kind == "built-in":
            builtin = self.builtins[callee_node.name]
            return self._builtin_call(node, builtin, args)
        if type(callee_node) is ast.Super:
            return self._call_super(node, args)
        if type(callee_node) is ast.Member and not callee_node.module:
            return self._call_member(node, args)
        read, home, slot = self._operand(callee_node)

        def other(function, values, depth):
            if type(function) is not Function:
                return self._call_other(node, function, values, depth)
            if count != function.arity:
                raise _wrong_count(function.name, str(function.arity), count, span)
            return _enter(function, values, depth, span)

        # The same as _enter, written out here because calls are where most programs spend
        # their time. Anything unusual goes to `other`.
        if count == 1:
            arg, = args

            def call_with_one(frame):
                function = (home or frame)[slot] if read is None else read(frame)
                value, depth = arg(frame), frame[1] + 1
                if type(function) is not Function or function.arity != 1 or depth > MAX_CALL_DEPTH:
                    return other(function, [value], depth)
                try:
                    result = function.body([function.frame, depth, value, *function.padding])
                except VokadraRuntimeError as error:
                    error.frames.append((function.name, span))
                    raise
                return None if result is None else result[0]
            return call_with_one

        def call(frame):
            function = (home or frame)[slot] if read is None else read(frame)
            values, depth = [arg(frame) for arg in args], frame[1] + 1
            if type(function) is not Function or function.arity != count or depth > MAX_CALL_DEPTH:
                return other(function, values, depth)
            try:
                result = function.body([function.frame, depth, *values, *function.padding])
            except VokadraRuntimeError as error:
                error.frames.append((function.name, span))
                raise
            return None if result is None else result[0]
        return call

    def _builtin_call(self, node, builtin, args):
        count, high = len(args), builtin.max_args
        if count < builtin.min_args or (high is not None and count > high):
            return lambda frame: _call_builtin(node, builtin, [arg(frame) for arg in args])
        work = builtin.call
        if count == 1:
            arg, = args

            def call_with_one(frame):
                value = arg(frame)
                try:
                    return work(value)
                except (OperationError, OverflowError) as error:
                    raise _located(node, error) from None
            return call_with_one

        def call(frame):
            values = [arg(frame) for arg in args]
            try:
                return work(*values)
            except (OperationError, OverflowError) as error:
                raise _located(node, error) from None
        return call

    def _call_member(self, node, args):
        """container.name(...), which skips making a separate function value when this is a method."""
        read_where, home, slot = self._operand(node.callee.container)
        name = node.callee.name
        count, span = len(args), node.span

        def call(frame):
            where = (home or frame)[slot] if read_where is None else read_where(frame)
            methods = where.made_by.methods if type(where) is Object else ()
            is_method = name in methods
            function = methods[name] if is_method else _guard(node.callee, get_member, where, name)
            values = [arg(frame) for arg in args]
            depth = frame[1] + 1
            if is_method and count == function.arity and depth <= MAX_CALL_DEPTH:  # the same as _enter
                try:
                    result = function.body([function.frame, depth, where, *values, *function.padding])
                except VokadraRuntimeError as error:
                    error.frames.append((function.name, span))
                    raise
                return None if result is None else result[0]
            if type(function) is not Function:
                return self._call_other(node, function, values, depth)
            if count != function.arity:
                raise _wrong_count(function.name, str(function.arity), count, span)
            return _enter(function, [where, *values] if is_method else values, depth, span)
        return call

    def _super(self, node):
        parent, me, name = self._prepare(node.parent), self._prepare(node.me), node.name
        return lambda frame: bind(parent(frame).methods[name], me(frame))

    def _call_super(self, node, args):
        """super.name(...): the version of a function from the class this one is based on."""
        parent, me, name = self._prepare(node.callee.parent), self._prepare(node.callee.me), node.callee.name
        count, span = len(args), node.span

        def call(frame):
            function = parent(frame).methods[name]
            values = [arg(frame) for arg in args]
            if count != function.arity:
                raise _wrong_count(function.name, str(function.arity), count, span)
            return _enter(function, [me(frame), *values], frame[1] + 1, span)
        return call

    def _call_other(self, node, value, values, depth):
        """Call something that is not a function written in VOKADRA."""
        if type(value) is Builtin:
            return _call_builtin(node, value, values)
        if type(value) is not Class:
            raise self._not_callable(node.callee, value)
        init = value.methods.get("init")
        arity = init.arity if init else 0
        if len(values) != arity:
            hint = None if init else "To accept values, give the class a function called init."
            raise _wrong_count(value.name, str(arity), len(values), node.span, hint)
        made = Object(value, {})
        for fields in value.fields:
            _enter(fields, [made], depth, node.span)
        if init:
            _enter(init, [made, *values], depth, node.span)
        return made

    def _not_callable(self, node, value):
        hint = None
        if type(node) is ast.Identifier and node.name in self.builtins:
            hint = f"'{node.name}' is also a built-in function, but your own '{node.name}' has replaced it here."
        return VokadraRuntimeError("VKR004", f"Only functions and classes can be called, and this is {type_name(value)}.",
                                   node.span, hint)

    _PREPARE: ClassVar[dict] = {
        ast.Block: "_block",
        ast.Import: "_nothing",
        ast.VariableDecl: "_variable_decl",
        ast.FunctionDecl: "_nothing",
        ast.ClassDecl: "_nothing",
        ast.Assign: "_assign",
        ast.If: "_if",
        ast.While: "_while",
        ast.For: "_for",
        ast.Try: "_try",
        ast.Break: "_break",
        ast.Continue: "_continue",
        ast.Return: "_return",
        ast.ExpressionStmt: "_expression_stmt",
        ast.Literal: "_literal",
        ast.Identifier: "_identifier",
        ast.Unary: "_unary",
        ast.Binary: "_binary",
        ast.Logical: "_logical",
        ast.Call: "_call",
        ast.Array: "_array",
        ast.Dictionary: "_dictionary",
        ast.Index: "_index",
        ast.Member: "_member",
        ast.Super: "_super",
    }


# Checked operations, and the errors they report

@contextmanager
def _reporting_limits(span):
    """Turn Python running out of room into VOKADRA errors."""
    try:
        yield
    except (RecursionError, MemoryError) as problem:
        raise out_of_room(problem, span) from None


def out_of_room(problem, span):
    if isinstance(problem, RecursionError):
        return VokadraRuntimeError("VKR008", "The program is nested too deeply to run.", span)
    return VokadraRuntimeError("VKR010", "The program ran out of memory.", span)


def _attempt(node, body, frame):
    """Run the body of a `try`. Returns (the error that stopped it or None, what it returned)."""
    try:
        with _reporting_limits(node.span):
            return None, body(frame)
    except VokadraRuntimeError as error:
        return error, None


def what_caught(error):
    """The value that `catch` gives a name to."""
    return {"code": error.code, "message": error.message, "hint": error.hint,
            "file": error.span.source.name, "line": error.span.line}


def not_boolean(what, value, node):
    return VokadraRuntimeError("VKR003", f"{what} must be a boolean, not {type_name(value)}.", node.span,
                               "Compare it to something, like: value != 0")


def _is_number(node):
    """Whether this is a number written in the program."""
    return type(node) is ast.Literal and type(node.value) in NUMBERS


def _enter(function, values, depth, span):
    """Run a function written in VOKADRA."""
    if depth > MAX_CALL_DEPTH:
        raise VokadraRuntimeError("VKR008", f"Too many nested function calls (the limit is {MAX_CALL_DEPTH}).", span,
                                  "Check that recursive functions always reach a case that stops.")
    try:
        result = function.body([function.frame, depth, *values, *function.padding])
    except VokadraRuntimeError as error:
        error.frames.append((function.name, span))
        raise
    return None if result is None else result[0]


def _guard(node, operation, *args):
    """Run an operation on values, giving any error it reports a location."""
    try:
        return operation(*args)
    except (OperationError, OverflowError) as error:
        raise _located(node, error) from None


def _located(node, error):
    if type(error) is OverflowError:
        return too_large(node)
    return VokadraRuntimeError(error.code, error.message, node.span, error.hint)


def _call_builtin(node, builtin, values):
    low, high = builtin.min_args, builtin.max_args
    if len(values) < low or (high is not None and len(values) > high):
        expected = str(low) if low == high else f"{low} to {high}" if high is not None else f"at least {low}"
        raise _wrong_count(builtin.name, expected, len(values), node.span)
    return _guard(node, builtin.call, *values)


def _wrong_count(name, expected, got, span, hint=None):
    noun = "argument" if expected == "1" else "arguments"
    return VokadraRuntimeError("VKR005", f"{name}() takes {expected} {noun}, but got {got}.", span, hint)

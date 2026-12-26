"""The interpreter that uses the compiled core. See interpreter.py for how it all works.

Each function here prepares one kind of node, like the function with the same name in
Interpreter, but returns an object from core/_core.pyx instead of a Python function.
"""

from . import ast_nodes as ast
from . import builtins
from .environment import FIRST_SLOT, UNSET
from .errors import VokadraRuntimeError
from .interpreter import (
    Interpreter,
    _call_builtin,
    _enter,
    _guard,
    _located,
    _wrong_count,
    not_boolean,
    out_of_room,
    what_caught,
)
from .native import core, run_deeper
from .operations import ARITHMETIC, checked, unset
from .values import OperationError, bind, equal, get_item, get_member, items_of, set_item, set_member, type_name


class CompiledInterpreter(Interpreter):
    # Blocks and functions

    def _sequence(self, statements):
        if len(statements) == 1:
            return self._prepare(statements[0])
        return core.Sequence(tuple(self._prepare(s) for s in statements))

    def _function(self, node, prefix="", in_class=False):
        arity = len(node.params)
        padding = [UNSET] * (node.body.frame_size - FIRST_SLOT - arity - in_class)
        return core.Make(prefix + node.name, arity, padding, self._with_functions(node.body))

    def _with_functions(self, block):
        body = self._sequence(block.statements)
        functions = self._functions(block)
        return core.WithFunctions(tuple(functions), body) if functions else body

    def _block(self, node):
        body = self._with_functions(node)
        return core.Block(node.frame_size, body) if node.frame_size else body

    def _nothing(self, node):
        return core.Nothing()

    # Statements

    def _variable_decl(self, node):
        return core.Declare(node.slot, self._prepare(node.value))

    def _assign(self, node):
        target, value = node.target, self._prepare(node.value)
        if type(target) is not ast.Identifier:
            return self._assign_item(node, target, value)
        home = self.globals if target.kind == "global" else None
        if node.op:  # x += 1 means x = x + 1
            longer = ast.Binary(node.span, target, node.op, node.value)
            if node.op in ("+", "-") and target.hops == 0:
                return core.Change(home, target.slot, node.op == "+", value, (unset, target), checked(longer, node.op))
            value = self._binary(longer)
        if home is None and target.hops == 0:
            return core.AssignLocal(target.slot, value, (unset, target))
        return core.Assign(home, target.hops, target.slot, value, (unset, target))

    def _assign_item(self, node, target, value):
        container = self._prepare(target.container)
        op, combine = (core.NUMBER_OF[node.op], checked(node, node.op)) if node.op else (-1, None)
        if type(target) is ast.Member:
            may_add = ast.is_own_member(target)
            return core.AssignMember(
                container, target.name, value, op, _guarded(target, get_member),
                lambda where, name, new: _guard(target, set_member, where, name, new, may_add), combine)
        return core.AssignItem(container, self._prepare(target.key), value, op, _guarded(target, get_item),
                               _guarded(target, set_item), combine)

    def _if(self, node):
        result = self._block(node.otherwise) if node.otherwise else None
        for condition, body in reversed(node.branches):
            result = core.If(self._condition(condition, "An 'if' condition"), self._block(body), result)
        return result

    def _while(self, node):
        return core.While(self._condition(node.condition, "A 'while' condition"), self._block(node.body))

    def _for(self, node):
        return core.For(self._prepare(node.iterable), node.slot, node.body.frame_size, self._with_functions(node.body),
                        _guarded(node.iterable, items_of))

    def _try(self, node):
        body, limit = self._block(node.body), lambda problem: out_of_room(problem, node.span)
        if not node.variable:
            return core.Try(body, self._block(node.handler), 0, 0, limit, None)
        return core.Try(body, self._with_functions(node.handler), node.slot, node.handler.frame_size, limit, what_caught)

    def _break(self, node):
        return core.Signal(core.BREAK)

    def _continue(self, node):
        return core.Signal(core.CONTINUE)

    def _return(self, node):
        return core.Return(self._prepare(node.value) if node.value else core.Literal(None))

    def _expression_stmt(self, node):
        return core.Expression(self._prepare(node.expression))

    # Values

    def _literal(self, node):
        return core.Literal(node.value)

    def _identifier(self, node):
        if node.kind == "built-in":
            return core.Literal(self.builtins[node.name])
        if node.kind == "global":
            return core.Global(self.globals, node.slot, (unset, node))
        if node.hops:
            return core.Outer(node.hops, node.slot, (unset, node))
        return core.Local(node.slot, (unset, node))

    def _array(self, node):
        return core.Array(tuple(self._prepare(item) for item in node.items))

    def _dictionary(self, node):
        return core.Dictionary(tuple(key.value for key, _ in node.entries),
                               tuple(self._prepare(value) for _, value in node.entries))

    def _index(self, node):
        return core.Index(self._prepare(node.container), self._prepare(node.key), _guarded(node, get_item))

    def _member(self, node):
        if node.module:
            return core.Global(node.module.interpreter.globals, node.slot, (unset, node))
        return core.Member(self._prepare(node.container), node.name, _guarded(node, get_member))

    # Operators

    def _condition(self, node, what):
        value = self._prepare(node)
        if type(node) is ast.Logical or (type(node) is ast.Binary and node.op not in ARITHMETIC):
            return value
        return core.Condition(value, lambda result: not_boolean(what, result, node))

    def _unary(self, node):
        if node.op == "not":
            return core.Not(self._condition(node.operand, "The value after 'not'"))
        return core.Negate(self._prepare(node.operand), lambda value: VokadraRuntimeError(
            "VKR002", f"Cannot negate {type_name(value)}.", node.span))

    def _logical(self, node):
        kind = core.And if node.op == "and" else core.Or
        return kind(self._condition(node.left, f"The left side of '{node.op}'"),
                    self._condition(node.right, f"The right side of '{node.op}'"))

    def _binary(self, node):
        careful = None if node.op in ("==", "!=") else checked(node, node.op)
        return core.OPERATORS[node.op](self._prepare(node.left), self._prepare(node.right), careful)

    # Calls

    def _call(self, node):
        callee, span = node.callee, node.span
        args = tuple(self._prepare(arg) for arg in node.args)

        def other(function, values, depth, me=None):
            """Any call that is not simply a function getting as many values as it has parameters."""
            if type(function) is not core.Function:
                return self._call_other(node, function, values, depth)
            if len(values) != function.arity:
                raise _wrong_count(function.name, str(function.arity), len(values), span)
            return _enter(function, [me, *values] if me is not None else values, depth, span)

        if type(callee) is ast.Identifier and callee.kind == "built-in":
            return self._builtin_call(node, self.builtins[callee.name], args)
        if type(callee) is ast.Super:
            return core.CallSuper(self._prepare(callee.parent), self._prepare(callee.me), callee.name, args, span, other)
        if type(callee) is ast.Member and not callee.module:
            return core.CallMember(self._prepare(callee.container), callee.name, args, span,
                                   _guarded(callee, get_member), other)
        return core.Call(self._prepare(callee), args, span, other)

    def _builtin_call(self, node, builtin, args):
        count, high = len(args), builtin.max_args
        problems, located = (OperationError, OverflowError), lambda error: _located(node, error)
        if count < builtin.min_args or (high is not None and count > high):
            return core.CallBuiltin(lambda *values: _call_builtin(node, builtin, values), args, problems, located)
        own = builtin.call is getattr(builtins, "_" + builtin.name, None)
        kind = core.QUICK_BUILTINS.get(builtin.name, core.CallBuiltin) if own else core.CallBuiltin
        return kind(builtin.call, args, problems, located)

    def _super(self, node):
        parent, me, name = self._prepare(node.parent), self._prepare(node.me), node.name
        return core.CallBuiltin(lambda parent, me: bind(parent.methods[name], me), (parent, me), (), None)


def _guarded(node, operation):
    return lambda *values: _guard(node, operation, *values)


def make_interpreter(builtins):
    """The fastest interpreter that this computer can use."""
    return (CompiledInterpreter if core else Interpreter)(builtins)


if core:
    core.connect(run_deeper, equal)

"""Works out sums of plain numbers and text once, before the program runs.

`60 * 60 * 24` in a loop becomes `86400`, so it costs nothing each time around. Anything that
would be an error, like `1 / 0`, is left alone: it is reported if the program gets there.
"""

from . import ast_nodes as ast
from .errors import VokadraRuntimeError
from .operations import checked
from .values import NUMBERS, equal

# The parts of each kind of node that can contain an expression.
_PARTS = {
    ast.Block: ("statements",),
    ast.VariableDecl: ("value",),
    ast.FunctionDecl: ("body",),
    ast.ClassDecl: ("fields", "methods"),
    ast.Assign: ("target", "value"),
    ast.If: ("branches", "otherwise"),
    ast.While: ("condition", "body"),
    ast.For: ("iterable", "body"),
    ast.Try: ("body", "handler"),
    ast.Return: ("value",),
    ast.ExpressionStmt: ("expression",),
    ast.Unary: ("operand",),
    ast.Binary: ("left", "right"),
    ast.Logical: ("left", "right"),
    ast.Call: ("callee", "args"),
    ast.Array: ("items",),
    ast.Dictionary: ("entries",),
    ast.Index: ("container", "key"),
    ast.Member: ("container",),
}


def fold(node):
    """Simplify everything inside `node`. Returns what should take its place, usually itself."""
    kind = type(node)
    if kind is list:
        node[:] = [fold(item) for item in node]
        return node
    if kind is tuple:  # a condition with its block, or a dictionary key with its value
        return tuple([fold(item) for item in node])
    for part in _PARTS.get(kind, ()):
        setattr(node, part, fold(getattr(node, part)))
    if kind is ast.Binary and type(node.left) is ast.Literal and type(node.right) is ast.Literal:
        a, b = node.left.value, node.right.value
        if node.op in ("==", "!="):
            return ast.Literal(node.span, equal(a, b) == (node.op == "=="))
        try:
            return ast.Literal(node.span, checked(node, node.op)(a, b))
        except VokadraRuntimeError:
            return node
    if kind is ast.Unary and type(node.operand) is ast.Literal:
        value = node.operand.value
        if node.op == "-" and type(value) in NUMBERS:
            return ast.Literal(node.span, -value)
        if node.op == "not" and type(value) is bool:
            return ast.Literal(node.span, not value)
    return node

"""The abstract syntax tree.

Fields listed after a `# resolver` comment are filled in by resolver.py.
"""

from dataclasses import dataclass, field

from .errors import Span


@dataclass(slots=True, eq=False)
class Node:
    span: Span


# Expressions

@dataclass(slots=True, eq=False)
class Literal(Node):
    value: object


@dataclass(slots=True, eq=False)
class Identifier(Node):
    name: str
    # resolver: where the value is stored (see environment.py)
    kind: str = ""  # "built-in", "global" or "local"
    hops: int = 0  # for locals: how many frames outward
    slot: int = 0
    may_be_unset: bool = False  # True if its declaration might not have run yet


@dataclass(slots=True, eq=False)
class Unary(Node):
    op: str
    operand: Node


@dataclass(slots=True, eq=False)
class Binary(Node):
    left: Node
    op: str
    right: Node


@dataclass(slots=True, eq=False)
class Logical(Node):
    left: Node
    op: str
    right: Node


@dataclass(slots=True, eq=False)
class Call(Node):
    callee: Node
    args: list


@dataclass(slots=True, eq=False)
class Array(Node):
    items: list


@dataclass(slots=True, eq=False)
class Dictionary(Node):
    entries: list  # of (Literal key, value)


@dataclass(slots=True, eq=False)
class Index(Node):
    """container[key]"""
    container: Node
    key: Node


@dataclass(slots=True, eq=False)
class Member(Node):
    """container.name, which means the same as container["name"], or file.name for an imported file"""
    container: Node
    name: str
    # resolver, if this is a name from an imported file
    module: object = None
    slot: int = 0


@dataclass(slots=True, eq=False)
class Super(Node):
    """super.name: a function of the class this one is based on"""
    name: str
    # resolver: where that class and the current object are stored
    parent: Identifier | None = None
    me: Identifier | None = None


def is_own_member(node):
    """Whether this is self.name"""
    return type(node) is Member and type(node.container) is Identifier and node.container.name == "self"


# Statements

@dataclass(slots=True, eq=False)
class Import(Node):
    name: str
    name_span: Span
    path: str = ""  # relative module path using '/', e.g. "enemies/boss" (defaults to name)
    module: object = None  # filled in by modules.py

    def __post_init__(self):
        if not self.path:
            self.path = self.name


@dataclass(slots=True, eq=False)
class Block(Node):
    statements: list
    contains_functions: bool = False  # anywhere inside, however deep
    # resolver: what this block declares
    variables: list = field(default_factory=list)  # of (name, slot)
    functions: list = field(default_factory=list)  # of FunctionDecl and ClassDecl
    frame_size: int = 0  # 0 if this block does not need a frame of its own


@dataclass(slots=True, eq=False)
class VariableDecl(Node):
    name: str
    name_span: Span
    value: Node
    is_const: bool
    # resolver
    slot: int = 0


@dataclass(slots=True, eq=False)
class FunctionDecl(Node):
    name: str
    name_span: Span
    params: list  # of Identifier
    body: Block
    # resolver
    slot: int = 0


@dataclass(slots=True, eq=False)
class ClassDecl(Node):
    name: str
    name_span: Span
    fields: FunctionDecl  # gives a new object its starting values: `let x = 1` became self.x = 1
    methods: list  # of FunctionDecl
    field_names: set  # every name that gets a value through `self.name = ...`
    parent: Node | None = None  # the class after `extends`: Identifier, or Member for one in an imported file
    # resolver
    slot: int = 0
    base: object = None  # the ClassDecl that `parent` refers to
    forgets: str | None = None  # the name of a class whose init this class's own init never calls

    def family(self):
        """This class, the one it is based on, and so on."""
        node = self
        while node:
            yield node
            node = node.base


@dataclass(slots=True, eq=False)
class Assign(Node):
    target: Node  # Identifier, Index or Member
    op: str | None  # "+" for +=, and so on. None for plain =
    value: Node


@dataclass(slots=True, eq=False)
class If(Node):
    branches: list  # of (condition, Block): the `if` and every `else if`
    otherwise: Block | None


@dataclass(slots=True, eq=False)
class While(Node):
    condition: Node
    body: Block


@dataclass(slots=True, eq=False)
class For(Node):
    variable: Identifier
    iterable: Node
    body: Block  # its frame, if it has one, also holds the loop variable
    # resolver
    slot: int = 0


@dataclass(slots=True, eq=False)
class Try(Node):
    body: Block
    variable: Identifier | None  # the name after `catch`
    handler: Block  # its frame, if it has one, also holds that variable
    # resolver
    slot: int = 0


@dataclass(slots=True, eq=False)
class Break(Node):
    pass


@dataclass(slots=True, eq=False)
class Continue(Node):
    pass


@dataclass(slots=True, eq=False)
class Return(Node):
    value: Node | None


@dataclass(slots=True, eq=False)
class ExpressionStmt(Node):
    expression: Node


@dataclass(slots=True, eq=False)
class Program(Node):
    body: Block
    imports: list  # of Import. These are also statements in the body.
    # resolver: the top-level functions VOKADRA runs by itself, where they exist
    main: FunctionDecl | None = None
    update: FunctionDecl | None = None
    draw: FunctionDecl | None = None

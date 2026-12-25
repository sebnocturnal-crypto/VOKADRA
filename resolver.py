"""Checks names before a program runs, and decides where each variable is stored.

A name belongs to the whole block that declares it. Functions are usable
anywhere in their block; variables only after their declaration has run.
"""

import difflib
from dataclasses import dataclass

from . import ast_nodes as ast
from .environment import FIRST_SLOT
from .errors import ParseError, SemanticError, Span


@dataclass(slots=True)
class Frame:
    """The layout of one runtime frame. See environment.py."""
    level: int  # how many frames enclose it
    size: int = FIRST_SLOT

    def new_slot(self):
        self.size += 1
        return self.size - 1


@dataclass(slots=True)
class Symbol:
    kind: str  # "variable", "constant", "parameter", "function", "class", "self", "super",
    # "built-in function" or "imported file"
    span: Span | None
    ready: bool
    slot: int = 0
    node: ast.FunctionDecl | ast.ClassDecl | None = None
    module: object = None  # for an imported file


@dataclass(slots=True)
class Scope:
    names: dict
    function: ast.FunctionDecl | None  # the function this scope is inside, if any
    frame: Frame | None  # where its variables are stored. None for built-ins.


class Resolver:
    def __init__(self, builtin_names):
        builtins = {name: Symbol("built-in function", None, True) for name in builtin_names}
        self.globals = Scope({}, None, Frame(0))
        self.scopes = [Scope(builtins, None, None), self.globals]
        self.function = None
        self.class_ = None  # the class we are inside, if any
        self.supers = set()  # the names used as super.name in the function we are inside
        self.loops = 0  # how many loops we are inside, within the current function
        self.uses_window = False
        self.interactive = False
        self.automatic = True
        self.errors = []

    def snapshot(self):
        """Save the persistent state that a REPL entry may change."""
        return {
            "names": dict(self.globals.names),
            "frame_size": self.globals.frame.size,
            "uses_window": self.uses_window,
            "function": self.function,
            "class_": self.class_,
            "supers": set(self.supers),
            "loops": self.loops,
            "interactive": self.interactive,
            "automatic": self.automatic,
            "errors": list(self.errors),
            "scopes": list(self.scopes),
        }

    def restore(self, state):
        """Restore a snapshot without replacing objects captured by old functions."""
        self.globals.names.clear()
        self.globals.names.update(state["names"])
        self.globals.frame.size = state["frame_size"]
        self.uses_window = state["uses_window"]
        self.function = state["function"]
        self.class_ = state["class_"]
        self.supers = state["supers"]
        self.loops = state["loops"]
        self.interactive = state["interactive"]
        self.automatic = state["automatic"]
        self.errors = state["errors"]
        self.scopes[:] = state["scopes"]

    def resolve(self, program, interactive=False, automatic=True):
        """Annotate `program` in place and return the list of errors found.

        In interactive mode, globals from earlier entries may be redeclared.
        `automatic` is whether functions like main() are run by VOKADRA itself.
        """
        self.interactive = interactive
        self.automatic = automatic
        self.errors = []
        try:
            self._resolve(program)
        except RecursionError:
            return [ParseError("VKP006", "This expression is too long to process.", program.span,
                               "Split it across several variables.")]
        self.errors.sort(key=lambda e: (e.span.line, e.span.column))
        return self.errors

    def _resolve(self, program):
        self.uses_window |= any(node.module.uses_window for node in program.imports)
        self._declare_all(program.body, self.globals)
        self._link_classes(program.body)
        if self.automatic and not self.interactive:
            program.main = self._automatic("main")
        for statement in program.body.statements:
            self._visit(statement)
        if self.uses_window and self.automatic:  # otherwise these are ordinary functions
            program.update = self._automatic("update")
            program.draw = self._automatic("draw")
        program.body.frame_size = self.globals.frame.size

    def _automatic(self, name):
        """The global function `name`, checked to be one VOKADRA can call by itself."""
        symbol = self.globals.names.get(name)
        if not symbol or symbol.kind != "function":
            return None
        if symbol.node.params:
            self._error("VKS008", f"{name}() cannot have parameters.", symbol.node.params[0].span,
                        f"VOKADRA runs {name}() itself, so there is nothing to pass in.")
        return symbol.node

    def _error(self, code, message, span, hint=None):
        self.errors.append(SemanticError(code, message, span, hint))

    # Declarations

    def _declare_all(self, block, scope):
        """Enter every name `block` declares into `scope`, before visiting it."""
        seen = set()
        for node in block.statements:
            if not isinstance(node, (ast.VariableDecl, ast.FunctionDecl, ast.ClassDecl, ast.Import)):
                continue
            existing = scope.names.get(node.name)
            if existing and not (self.interactive and scope is self.globals and node.name not in seen):
                self._error("VKS002", f"'{node.name}' is already declared in this scope.", node.name_span,
                            f"It was first declared on line {existing.span.line}.")
                continue
            seen.add(node.name)
            if isinstance(node, ast.Import):
                scope.names[node.name] = Symbol("imported file", node.name_span, True, module=node.module)
                continue
            # Redeclaring keeps the slot, so functions from earlier REPL entries see the new value.
            node.slot = existing.slot if existing and existing.slot else scope.frame.new_slot()
            if isinstance(node, (ast.FunctionDecl, ast.ClassDecl)):
                kind = "class" if isinstance(node, ast.ClassDecl) else "function"
                symbol = Symbol(kind, node.name_span, True, node.slot, node)
                block.functions.append(node)
            else:
                symbol = Symbol("constant" if node.is_const else "variable", node.name_span, False, node.slot)
                block.variables.append((node.name, node.slot))
            scope.names[node.name] = symbol

    def _link_classes(self, block):
        """Find what each class in `block` is based on, and put those first so they are created first."""
        classes = [node for node in block.functions if isinstance(node, ast.ClassDecl)]
        for node in classes:
            if node.parent:
                node.base = self._base_of(node)
        for node in classes:
            seen = set()
            for ancestor in node.family():
                if ancestor in seen:
                    if ancestor is node:
                        self._error("VKS013", f"'{node.name}' cannot be based on itself.", node.parent.span)
                        node.base = None  # break the circle, so that nothing goes around it forever
                    break
                seen.add(ancestor)
        block.functions.sort(key=lambda node: len(list(node.family())) if isinstance(node, ast.ClassDecl) else 0)

    def _base_of(self, node):
        """The class after `extends`, or None after reporting an error."""
        parent, symbol = node.parent, None
        if isinstance(parent, ast.Identifier):
            found = self._lookup(parent.name)
            symbol = found[1] if found and not found[1].module else None
        if not symbol:
            before = len(self.errors)
            self._visit(parent)
            if len(self.errors) > before:
                return None
            if parent.module:
                symbol = parent.module.names[parent.name]
        if symbol and symbol.kind == "class":
            if isinstance(parent, ast.Identifier):
                self._visit(parent)
            return symbol.node
        what = f"'{parent.name}' is a {symbol.kind}" if symbol else "this is not one"
        self._error("VKS013", f"A class can only be based on another class, and {what}.", parent.span)
        return None

    def _lookup(self, name):
        for scope in reversed(self.scopes):
            symbol = scope.names.get(name)
            if symbol:
                return scope, symbol
        return None

    def _inner_frame(self, block):
        """The frame for a block's own variables: a new one only if a function could remember them."""
        current = self.scopes[-1].frame
        return Frame(current.level + 1) if block.contains_functions else current

    def _suggest(self, name):
        if self.class_ and name == "this":
            return "Use 'self' for the object a function belongs to."
        if self.class_ and name in self._own_names():
            return f"Did you mean 'self.{name}'?"
        known = {n for scope in self.scopes for n in scope.names}
        match = difflib.get_close_matches(name, known, n=1, cutoff=0.7)
        return f"Did you mean '{match[0]}'?" if match else None

    def _own_names(self):
        """Every name that objects of the current class can have."""
        return {name for node in self.class_.family()
                for name in (*node.field_names, *(method.name for method in node.methods))}

    def _resolve_name(self, node):
        """Record where node is stored and return its symbol, or report an error and return None."""
        found = self._lookup(node.name)
        if not found:
            if node.name == "self":
                self._error("VKS011", "'self' can only be used inside a class.", node.span)
            else:
                self._error("VKS001", f"'{node.name}' is not defined.", node.span, self._suggest(node.name))
            return None
        scope, symbol = found
        if symbol.module:
            self._error("VKI005", f"'{node.name}' is an imported file, so it cannot be used by itself.", node.span,
                        f"Use something inside it, like: {node.name}.{next(iter(symbol.module.names), 'name')}")
            return None
        # A function body may mention an outer variable declared further down,
        # because it might not be called until later. The interpreter checks that.
        if not symbol.ready and scope.function is self.function:
            self._error("VKS003", f"'{node.name}' is used before it is declared.", node.span,
                        f"It is declared on line {symbol.span.line}.")
            return None
        node.slot = symbol.slot
        node.may_be_unset = scope.function is not self.function and symbol.kind in ("variable", "constant")
        if scope.frame is None:
            node.kind = "built-in"
            self.uses_window |= node.name == "window"
        elif scope.frame is self.globals.frame:
            node.kind = "global"
        else:
            node.kind = "local"
            node.hops = self.scopes[-1].frame.level - scope.frame.level
        return symbol

    # Tree walk

    def _visit(self, node):
        self._VISIT[type(node)](self, node)

    def _literal(self, node):
        pass

    def _unary(self, node):
        self._visit(node.operand)

    def _binary(self, node):
        self._visit(node.left)
        self._visit(node.right)

    def _call(self, node):
        callee = node.callee
        if isinstance(callee, ast.Identifier):
            symbol = self._resolve_name(callee)
            if (callee.name == "main" and self.function is None and self.automatic and not self.interactive
                    and symbol and symbol is self.globals.names.get("main") and symbol.kind == "function"):
                self._error("VKS007", "main() runs automatically, so this call would run it twice.",
                            node.span, "Remove this line.")
        else:
            self._visit(callee)
        for arg in node.args:
            self._visit(arg)

    def _block(self, node):
        if not any(isinstance(s, (ast.VariableDecl, ast.FunctionDecl, ast.ClassDecl)) for s in node.statements):
            for statement in node.statements:
                self._visit(statement)
            return
        self._visit_scope(Scope({}, self.function, self._inner_frame(node)), node)

    def _visit_scope(self, scope, block):
        """Visit a block's statements in `scope`, which may already hold parameters."""
        has_own_frame = scope.frame is not self.scopes[-1].frame
        self._declare_all(block, scope)
        self.scopes.append(scope)
        self._link_classes(block)
        for statement in block.statements:
            self._visit(statement)
        self.scopes.pop()
        if has_own_frame:
            block.frame_size = scope.frame.size

    def _variable_decl(self, node):
        self._visit(node.value)
        symbol = self.scopes[-1].names.get(node.name)
        if symbol:
            symbol.ready = True

    def _class_decl(self, node):
        enclosing, self.class_ = self.class_, node
        names = {}
        for member in sorted([*node.fields.body.statements, *node.methods], key=lambda m: (m.span.line, m.span.column)):
            name, span = ((member.name, member.name_span) if isinstance(member, ast.FunctionDecl)
                          else (member.target.name, member.target.span))
            if name in names:
                self._error("VKS002", f"'{name}' is already declared in this class.", span,
                            f"It was first declared on line {names[name]}.")
            names.setdefault(name, span.line)
            self._check_replaces(node, member, name, span)
        if node.parent:
            # A frame around the class's functions, holding the class that `super` refers to.
            frame = Frame(self.scopes[-1].frame.level + 1)
            self.scopes.append(Scope({"super": Symbol("super", node.parent.span, True, frame.new_slot())}, self.function,
                                     frame))
        self._function_decl(node.fields, in_class=True)
        for method in node.methods:
            outside, self.supers = self.supers, set()
            self._function_decl(method, in_class=True)
            if method.name == "init" and "init" not in self.supers:
                node.forgets = next((other.name for other in node.family() if other is not node
                                     and any(m.name == "init" for m in other.methods)), None)
            self.supers = outside
        if node.parent:
            self.scopes.pop()
        self.class_ = enclosing

    def _check_replaces(self, node, member, name, span):
        """A class may replace what it is based on: a function by a function, and a value by a value."""
        is_function = isinstance(member, ast.FunctionDecl)
        for other in node.family():
            if other is node:
                continue
            clash = name in other.field_names if is_function else any(m.name == name for m in other.methods)
            if clash:
                was, now = ("value", "function") if is_function else ("function", "value")
                self._error("VKS002", f"'{name}' is a {was} in '{other.name}', so it cannot be a {now} here.", span,
                            "Use a different name.")
                return

    def _super(self, node):
        if not self.class_ or not self.class_.parent:
            hint = ("Write what the class is based on, like: class Boss extends Enemy" if self.class_
                    else "It means the class that the current one is based on.")
            self._error("VKS014", "'super' can only be used inside a class that extends another.", node.span, hint)
            return
        if not self.class_.base:
            return  # already reported
        self.supers.add(node.name)
        methods = {method.name for other in self.class_.base.family() for method in other.methods}
        if node.name not in methods:
            base = self.class_.base.name
            match = difflib.get_close_matches(node.name, methods, n=1, cutoff=0.6)
            hint = f"Did you mean 'super.{match[0]}'?" if match else None
            if any(node.name in other.field_names for other in self.class_.base.family()):
                hint = f"Values are shared, so write: self.{node.name}"
            elif node.name == "init":
                hint = f"'{base}' has no init, so there is nothing to call. Its values are already set."
            self._error("VKS014", f"'{base}' has no function called '{node.name}'.", node.span, hint)
            return
        node.parent, node.me = ast.Identifier(node.span, "super"), ast.Identifier(node.span, "self")
        self._resolve_name(node.parent)
        self._resolve_name(node.me)

    def _function_decl(self, node, in_class=False):
        enclosing, self.function = self.function, node
        enclosing_loops, self.loops = self.loops, 0
        scope = Scope({}, node, Frame(self.scopes[-1].frame.level + 1))
        if in_class:
            scope.names["self"] = Symbol("self", node.name_span, True, scope.frame.new_slot())
        for param in node.params:
            if param.name in scope.names:
                self._error("VKS002", f"The parameter '{param.name}' appears twice.", param.span)
            scope.names[param.name] = Symbol("parameter", param.span, True, scope.frame.new_slot())
        self._visit_scope(scope, node.body)
        self.function = enclosing
        self.loops = enclosing_loops

    def _assign(self, node):
        target = node.target
        if not isinstance(target, ast.Identifier):
            # Changing an item inside a constant is allowed; only the name is fixed.
            self._visit(target)
            self._visit(node.value)
            is_field = self.class_ and self.function is self.class_.fields  # already checked for clashes
            if (self.class_ and not is_field and ast.is_own_member(target)
                    and any(method.name == target.name for node_ in self.class_.family() for method in node_.methods)):
                self._error("VKS006", f"'{target.name}' is a function of this class, so it cannot be reassigned.",
                            target.span, "Use a different name for this value.")
            if isinstance(target, ast.Member) and target.module:
                file = target.module.file
                self._error("VKI005", f"'{target.name}' belongs to {file}, so it can only be changed there.", target.span,
                            f"Add a function to {file} that changes it, and call that.")
            return
        self._visit(node.value)
        found = self._lookup(target.name)
        if not found:
            self._error("VKS001", f"'{target.name}' is not defined.", target.span,
                        self._suggest(target.name) or f"To create it, write: let {target.name} = ...")
            return
        symbol = self._resolve_name(target)
        if not symbol:
            return
        if symbol.kind == "constant":
            self._error("VKS004", f"'{target.name}' is a constant, so it cannot be changed.", target.span,
                        f"Declare it with 'let' on line {symbol.span.line} if it needs to change.")
        elif symbol.kind == "self":
            self._error("VKS006", "'self' is always the current object, so it cannot be reassigned.", target.span)
        elif symbol.kind in ("function", "class", "built-in function"):
            self._error("VKS006", f"'{target.name}' is a {symbol.kind}, so it cannot be reassigned.", target.span,
                        "Use a different variable name.")

    def _if(self, node):
        for condition, body in node.branches:
            self._visit(condition)
            self._visit(body)
        if node.otherwise:
            self._visit(node.otherwise)

    def _while(self, node):
        self._visit(node.condition)
        self.loops += 1
        self._visit(node.body)
        self.loops -= 1

    def _for(self, node):
        self._visit(node.iterable)
        self.loops += 1
        node.slot = self._visit_with_variable(node.variable, node.body)
        self.loops -= 1

    def _try(self, node):
        self._visit(node.body)
        if node.variable:
            node.slot = self._visit_with_variable(node.variable, node.handler)
        else:
            self._visit(node.handler)

    def _visit_with_variable(self, variable, block):
        """Visit a block that starts with one variable already set. Returns the variable's slot."""
        frame = self._inner_frame(block)
        slot = frame.new_slot()
        scope = Scope({variable.name: Symbol("variable", variable.span, True, slot)}, self.function, frame)
        self._visit_scope(scope, block)
        return slot

    def _break(self, node):
        self._check_in_loop(node, "break")

    def _continue(self, node):
        self._check_in_loop(node, "continue")

    def _check_in_loop(self, node, word):
        if not self.loops:
            self._error("VKS009", f"'{word}' can only be used inside a loop.", node.span)

    def _array(self, node):
        for item in node.items:
            self._visit(item)

    def _dictionary(self, node):
        seen = set()
        for key, value in node.entries:
            if key.value in seen:
                self._error("VKS010", "This key appears twice in the same dictionary.", key.span)
            seen.add(key.value)
            self._visit(value)

    def _index(self, node):
        self._visit(node.container)
        self._visit(node.key)

    def _member(self, node):
        found = self._lookup(node.container.name) if isinstance(node.container, ast.Identifier) else None
        if not found or not found[1].module:
            self._visit(node.container)
            unknown_base = self.class_ and self.class_.parent and not self.class_.base  # already reported
            if self.class_ and not unknown_base and ast.is_own_member(node) and node.name not in self._own_names():
                match = difflib.get_close_matches(node.name, self._own_names(), n=1, cutoff=0.6)
                self._error("VKS012", f"'{self.class_.name}' never gives 'self.{node.name}' a value.", node.span,
                            f"Did you mean 'self.{match[0]}'?" if match
                            else f"Give it one in the class, like: let {node.name} = 0")
            return
        module = found[1].module
        symbol = module.names.get(node.name)
        if not symbol or symbol.module:
            names = [name for name, other in module.names.items() if not other.module]
            match = difflib.get_close_matches(node.name, names, n=1, cutoff=0.6)
            self._error("VKI004", f"{module.file} does not declare '{node.name}'.", node.span,
                        f"Did you mean '{match[0]}'?" if match else None)
            return
        node.module, node.slot = module, symbol.slot

    def _import(self, node):
        pass

    def _return(self, node):
        if self.function is None:
            self._error("VKS005", "'return' can only be used inside a function.", node.span)
        if node.value:
            self._visit(node.value)

    def _expression_stmt(self, node):
        self._visit(node.expression)

    _VISIT = {
        ast.Literal: _literal,
        ast.Identifier: _resolve_name,
        ast.Unary: _unary,
        ast.Binary: _binary,
        ast.Logical: _binary,
        ast.Call: _call,
        ast.Array: _array,
        ast.Dictionary: _dictionary,
        ast.Index: _index,
        ast.Member: _member,
        ast.Block: _block,
        ast.Import: _import,
        ast.VariableDecl: _variable_decl,
        ast.FunctionDecl: _function_decl,
        ast.ClassDecl: _class_decl,
        ast.Super: _super,
        ast.Assign: _assign,
        ast.If: _if,
        ast.While: _while,
        ast.For: _for,
        ast.Try: _try,
        ast.Break: _break,
        ast.Continue: _continue,
        ast.Return: _return,
        ast.ExpressionStmt: _expression_stmt,
    }

"""Recursive descent parser: tokens in, syntax tree out.

The grammar each method implements is written out in docs/LANGUAGE_SPEC.md.
"""

import sys
from contextlib import contextmanager

from . import ast_nodes as ast
from .errors import ImportFailure, ParseError, Span
from .tokens import KEYWORDS, T

MAX_NESTING = 100
# Each nesting level uses about a dozen Python frames, so raise the limit enough
# for VKP006 to be reported before Python's own recursion check cuts in.
MIN_RECURSION_LIMIT = 10_000

EQUALITY = (T.EQUAL_EQUAL, T.BANG_EQUAL)
COMPARISON = (T.GREATER, T.GREATER_EQUAL, T.LESS, T.LESS_EQUAL)
ADDITIVE = (T.PLUS, T.MINUS)
MULTIPLICATIVE = (T.STAR, T.SLASH, T.PERCENT)
ASSIGNMENT = {T.EQUAL: None, T.PLUS_EQUAL: "+", T.MINUS_EQUAL: "-", T.STAR_EQUAL: "*", T.SLASH_EQUAL: "/"}
CLOSING = {T.LPAREN: T.RPAREN, T.LBRACKET: T.RBRACKET, T.LBRACE: T.RBRACE}


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        self.nesting = 0
        self.functions_seen = 0
        self.field_names = []  # for each class we are inside, the names it gives its objects

    def parse(self):
        sys.setrecursionlimit(max(sys.getrecursionlimit(), MIN_RECURSION_LIMIT))
        first = self.tokens[0]
        imports = []
        self._skip_newlines()
        while self._at(T.IMPORT):
            imports.append(self._import())
            self._skip_newlines()
        statements = list(imports)
        while self._current.type is not T.EOF:
            statements.append(self._statement())
            self._skip_newlines()
        span = first.span.to(self._current.span)
        return ast.Program(span, ast.Block(span, statements, self.functions_seen > 0), imports)

    # Token helpers

    @property
    def _current(self):
        return self.tokens[self.pos]

    @property
    def _previous(self):
        return self.tokens[self.pos - 1]

    def _at(self, *types):
        return self.tokens[self.pos].type in types

    def _advance(self):
        token = self.tokens[self.pos]
        if token.type is not T.EOF:
            self.pos += 1
        return token

    def _match(self, *types):
        return self._advance() if self._at(*types) else None

    def _skip_newlines(self):
        while self._at(T.NEWLINE):
            self.pos += 1

    def _expect(self, type_, context, hint=None):
        if self._at(type_):
            return self._advance()
        self._check_reserved()
        if type_ is T.IDENTIFIER and self._current.value in KEYWORDS:
            hint = hint or f"'{self._current.value}' has a meaning of its own in VOKADRA, so it cannot be a name."
        want = type_.value if type_ is T.IDENTIFIER else f"'{type_.value}'"
        raise self._error("VKP002", f"Expected {want} {context}, but found {self._current.describe()}.", hint)

    def _error(self, code, message, hint=None, span=None):
        at_eof = self._at(T.EOF)
        if span is None:
            span = self._current.span
            if at_eof and self.pos > 0:
                # Point just past the last real token, not at an empty last line.
                i = self.pos - 1
                while i > 0 and self.tokens[i].type is T.NEWLINE:
                    i -= 1
                end = self.tokens[i].span
                span = Span(end.source, end.end_line, end.end_column, end.end_line, end.end_column + 1)
        return ParseError(code, message, span, hint, incomplete=at_eof)

    def _check_reserved(self):
        if self._at(T.RESERVED):
            word = self._current.value
            raise self._error("VKP003", f"'{word}' is reserved for a future version of VOKADRA.",
                              "Choose a different name if you meant this as a variable or function.")

    @contextmanager
    def _nested(self):
        self.nesting += 1
        if self.nesting > MAX_NESTING:
            raise self._error("VKP006", f"This code is nested more than {MAX_NESTING} levels deep.",
                              "Split it into smaller expressions or functions.")
        yield
        self.nesting -= 1

    # Statements

    def _import(self):
        keyword = self._advance()
        hint = "Write the file name without quotes or .vkd, like: import shapes (or import enemies/boss for a file in a folder)"
        name = self._expect(T.IDENTIFIER, "after import", hint)
        segments = [name]
        while self._at(T.SLASH):
            self._advance()
            segments.append(self._expect(T.IDENTIFIER, "after / in an import", hint))
        if self._at(T.DOT):
            raise self._error("VKP002", "Expected only a name after import.", "Import the whole file, then use the module name.")
        self._end_statement()
        path = "/".join(segment.value for segment in segments) if len(segments) > 1 else None
        return ast.Import(keyword.span.to(segments[-1].span), segments[-1].value, segments[-1].span, path)

    def _statement(self):
        type_ = self._current.type
        if type_ in (T.LET, T.CONST):
            node = self._variable()
        elif type_ is T.FN:
            node = self._function()
        elif type_ is T.CLASS:
            node = self._class()
        elif type_ is T.IF:
            node = self._if()
        elif type_ is T.WHILE:
            node = self._while()
        elif type_ is T.FOR:
            node = self._for()
        elif type_ is T.TRY:
            node = self._try()
        elif type_ is T.BREAK:
            node = ast.Break(self._advance().span)
        elif type_ is T.CONTINUE:
            node = ast.Continue(self._advance().span)
        elif type_ is T.RETURN:
            node = self._return()
        elif type_ is T.LBRACE and not self._at_dictionary():
            node = self._block("to start a block")
        elif type_ is T.IMPORT:
            raise ImportFailure("VKI003", "Imports must come before everything else in the file.", self._current.span,
                                "Move this line to the top of the file.")
        elif type_ is T.ELSE:
            raise self._error("VKP001", "This 'else' has no matching 'if'.")
        elif type_ is T.CATCH:
            raise self._error("VKP001", "This 'catch' has no matching 'try'.")
        elif type_ is T.RBRACE:
            raise self._error("VKP001", "This '}' has no matching '{'.")
        else:
            node = self._expression_or_assignment()
        self._end_statement()
        return node

    def _at_dictionary(self):
        """A statement starting with '{' is a block, unless it opens with a quoted key."""
        i = self.pos + 1
        while self.tokens[i].type is T.NEWLINE:
            i += 1
        return self.tokens[i].type is T.STRING and self.tokens[i + 1].type is T.COLON

    def _end_statement(self):
        if self._match(T.NEWLINE) or self._at(T.EOF, T.RBRACE):
            return
        self._check_reserved()
        hint = "Put each statement on its own line."
        if self._at(T.IDENTIFIER) and self._previous.value == "new":
            hint = f"VOKADRA does not use 'new'. Write only: {self._current.value}(...)"
        raise self._error("VKP002", f"Expected the statement to end here, but found {self._current.describe()}.", hint)

    def _variable(self):
        keyword = self._advance()
        name = self._expect(T.IDENTIFIER, f"after '{keyword.type.value}'")
        self._expect(T.EQUAL, f"after '{name.value}'", "Every variable needs a starting value. null is allowed.")
        self._skip_newlines()
        value = self._expression()
        return ast.VariableDecl(keyword.span.to(value.span), name.value, name.span, value,
                                keyword.type is T.CONST)

    def _function(self):
        self.functions_seen += 1
        keyword = self._advance()
        name = self._expect(T.IDENTIFIER, "after 'fn'")
        opening = self._expect(T.LPAREN, f"after '{name.value}'")
        params = []
        while not self._at(T.RPAREN):
            hint = "Leave 'self' out. It is always there inside a class." if self._at(T.SELF) else None
            param = self._closing_or(opening, T.IDENTIFIER, "as a parameter", hint)
            params.append(ast.Identifier(param.span, param.value))
            if not self._match(T.COMMA):
                break
        self._close(opening)
        body = self._block("to start the function body")
        return ast.FunctionDecl(keyword.span.to(body.span), name.value, name.span, params, body)

    def _class(self):
        self.functions_seen += 1
        keyword = self._advance()
        name = self._expect(T.IDENTIFIER, "after 'class'")
        parent = None
        if self._match(T.EXTENDS):
            base = self._expect(T.IDENTIFIER, "after 'extends'", "Name the class to build on, like: class Boss extends Enemy")
            parent = ast.Identifier(base.span, base.value)
            if self._match(T.DOT):
                base = self._expect(T.IDENTIFIER, "after '.'")
                parent = ast.Member(parent.span.to(base.span), parent, base.value)
        hint = ("Values for a new object go in its own function: fn init(x, y) { ... }" if self._at(T.LPAREN)
                else f"To base it on another class, write: class {name.value} extends Other" if self._at(T.COLON, T.LESS)
                else None)
        opening = self._expect(T.LBRACE, "to start the class", hint)
        fields, methods = [], []
        self.field_names.append(set())
        with self._nested():
            self._skip_newlines()
            while not self._at(T.RBRACE):
                if self._at(T.EOF):
                    self._close(opening)
                if self._at(T.FN):
                    methods.append(self._function())
                elif self._at(T.LET):
                    fields.append(self._field())
                else:
                    raise self._error("VKP001", f"A class can only contain 'let' and 'fn', not "
                                                f"{self._current.describe()}.",
                                      "Use 'let' here, or put the constant above the class." if self._at(T.CONST)
                                      else "Put code that should run inside one of the class's functions.")
                self._end_statement()
                self._skip_newlines()
        closing = self._advance()
        span = keyword.span.to(closing.span)
        starting_values = ast.FunctionDecl(span, name.value, name.span, [], ast.Block(span, fields))
        return ast.ClassDecl(span, name.value, name.span, starting_values, methods, self.field_names.pop(), parent)

    def _field(self):
        """`let x = 1` inside a class, turned into self.x = 1"""
        variable = self._variable()
        self.field_names[-1].add(variable.name)
        target = ast.Member(variable.name_span, ast.Identifier(variable.name_span, "self"), variable.name)
        return ast.Assign(variable.span, target, None, variable.value)

    def _if(self):
        keyword = self._advance()
        branches = [(self._condition("if"), self._block("after the if condition"))]
        otherwise = None
        while self._next_is_else():
            self._skip_newlines()
            self._advance()
            if self._match(T.IF):
                branches.append((self._condition("else if"), self._block("after the else if condition")))
            else:
                otherwise = self._block("after 'else'")
                break
        last = otherwise or branches[-1][1]
        return ast.If(keyword.span.to(last.span), branches, otherwise)

    def _next_is_else(self):
        if self._at(T.ELSE):
            return True
        return self._at(T.NEWLINE) and self.tokens[self.pos + 1].type is T.ELSE

    def _while(self):
        keyword = self._advance()
        condition = self._condition("while")
        body = self._block("after the while condition")
        return ast.While(keyword.span.to(body.span), condition, body)

    def _for(self):
        keyword = self._advance()
        name = self._expect(T.IDENTIFIER, "after 'for'", "Loops look like: for item in items { ... }")
        self._expect(T.IN, f"after '{name.value}'", "Loops look like: for item in items { ... }")
        iterable = self._expression()
        body = self._block("to start the loop body")
        return ast.For(keyword.span.to(body.span), ast.Identifier(name.span, name.value), iterable, body)

    def _try(self):
        keyword = self._advance()
        body = self._block("after 'try'")
        self._skip_newlines()
        self._expect(T.CATCH, "after the try block", "Write what to do if it fails: catch error { ... }")
        name = self._match(T.IDENTIFIER)
        variable = ast.Identifier(name.span, name.value) if name else None
        handler = self._block("after 'catch'")
        return ast.Try(keyword.span.to(handler.span), body, variable, handler)

    def _condition(self, keyword):
        condition = self._expression()
        if self._at(T.EQUAL):
            raise self._error("VKP004", "'=' assigns a value, so it cannot be used in a condition.",
                              f"Use '==' to compare values in this '{keyword}'.")
        return condition

    def _return(self):
        keyword = self._advance()
        if self._at(T.NEWLINE, T.RBRACE, T.EOF):
            return ast.Return(keyword.span, None)
        value = self._expression()
        return ast.Return(keyword.span.to(value.span), value)

    def _block(self, context):
        hint = "The '{' must be on the same line." if self._at(T.NEWLINE) else None
        opening = self._expect(T.LBRACE, context, hint)
        statements = []
        functions_before = self.functions_seen
        with self._nested():
            self._skip_newlines()
            while not self._at(T.RBRACE):
                if self._at(T.EOF):
                    self._close(opening)
                statements.append(self._statement())
                self._skip_newlines()
        closing = self._advance()
        return ast.Block(opening.span.to(closing.span), statements, self.functions_seen > functions_before)

    def _expression_or_assignment(self):
        starts_with_parenthesis = self._at(T.LPAREN)
        expression = self._expression()
        if not self._at(*ASSIGNMENT):
            return ast.ExpressionStmt(expression.span, expression)
        if starts_with_parenthesis or not isinstance(expression, (ast.Identifier, ast.Index, ast.Member)):
            raise self._error("VKP004", "Only a variable, or an item inside one, can be assigned to.",
                              "Use '==' if you meant to compare.", expression.span)
        operator = self._advance()
        if operator.type is T.EQUAL and self.field_names and ast.is_own_member(expression):
            self.field_names[-1].add(expression.name)
        self._skip_newlines()
        value = self._expression()
        return ast.Assign(expression.span.to(value.span), expression, ASSIGNMENT[operator.type], value)

    # Expressions, from loosest to tightest binding

    def _expression(self):
        return self._or()

    def _or(self):
        left = self._and()
        while self._match(T.OR):
            self._skip_newlines()
            right = self._and()
            left = ast.Logical(left.span.to(right.span), left, "or", right)
        return left

    def _and(self):
        left = self._not()
        while self._match(T.AND):
            self._skip_newlines()
            right = self._not()
            left = ast.Logical(left.span.to(right.span), left, "and", right)
        return left

    def _not(self):
        operator = self._match(T.NOT)
        if not operator:
            return self._equality()
        with self._nested():
            operand = self._not()
        return ast.Unary(operator.span.to(operand.span), "not", operand)

    def _equality(self):
        return self._unchained(self._comparison, EQUALITY)

    def _comparison(self):
        return self._unchained(self._additive, COMPARISON)

    def _unchained(self, operand, operators):
        left = operand()
        operator = self._match(*operators)
        if not operator:
            return left
        self._skip_newlines()
        right = operand()
        if self._at(*operators):
            raise self._error("VKP005", "Comparisons cannot be chained.",
                              "Combine them with 'and', like: a < b and b < c")
        return ast.Binary(left.span.to(right.span), left, operator.type.value, right)

    def _additive(self):
        return self._chain(self._multiplicative, ADDITIVE)

    def _multiplicative(self):
        return self._chain(self._unary, MULTIPLICATIVE)

    def _chain(self, operand, operators):
        left = operand()
        while operator := self._match(*operators):
            self._skip_newlines()
            right = operand()
            left = ast.Binary(left.span.to(right.span), left, operator.type.value, right)
        return left

    def _unary(self):
        operator = self._match(T.MINUS)
        if not operator:
            return self._call()
        with self._nested():
            operand = self._unary()
        return ast.Unary(operator.span.to(operand.span), "-", operand)

    def _call(self):
        """Everything that can follow a value: calls, [index] and .name"""
        expression = self._primary()
        while token := self._match(T.LPAREN, T.LBRACKET, T.DOT):
            if token.type is T.LPAREN:
                args, closing = self._list(token)
                expression = ast.Call(expression.span.to(closing.span), expression, args)
            elif token.type is T.LBRACKET:
                with self._nested():
                    if self._at(T.EOF):
                        self._close(token)
                    key = self._expression()
                closing = self._close(token)
                expression = ast.Index(expression.span.to(closing.span), expression, key)
            else:
                name = self._expect(T.IDENTIFIER, "after '.'")
                expression = ast.Member(expression.span.to(name.span), expression, name.value)
        return expression

    def _list(self, opening):
        """Comma-separated expressions up to the closing bracket. Returns (expressions, closing token)."""
        items = []
        with self._nested():
            while not self._at(CLOSING[opening.type]):
                if self._at(T.EOF):
                    self._close(opening)
                items.append(self._expression())
                if not self._match(T.COMMA):
                    break
        return items, self._close(opening)

    def _dictionary(self):
        opening = self._advance()
        entries = []
        with self._nested():
            self._skip_newlines()
            while not self._at(T.RBRACE):
                if self._at(T.EOF):
                    self._close(opening)
                key = self._expect(T.STRING, "as a dictionary key", 'Put keys in double quotes, like {"name": 1}.')
                self._skip_newlines()
                self._expect(T.COLON, "after the dictionary key")
                self._skip_newlines()
                entries.append((ast.Literal(key.span, key.value), self._expression()))
                self._skip_newlines()
                if not self._match(T.COMMA):
                    break
                self._skip_newlines()
        closing = self._close(opening)
        return ast.Dictionary(opening.span.to(closing.span), entries)

    def _primary(self):
        token = self._current
        type_ = token.type
        if type_ in (T.INTEGER, T.FLOAT, T.STRING):
            self._advance()
            return ast.Literal(token.span, token.value)
        if type_ is T.IDENTIFIER or type_ is T.SELF:
            self._advance()
            return ast.Identifier(token.span, token.value)
        if type_ is T.SUPER:
            self._advance()
            self._expect(T.DOT, "after 'super'", "Name the function to use, like: super.update()")
            name = self._expect(T.IDENTIFIER, "after '.'")
            return ast.Super(token.span.to(name.span), name.value)
        if type_ is T.TRUE or type_ is T.FALSE:
            self._advance()
            return ast.Literal(token.span, type_ is T.TRUE)
        if type_ is T.NULL:
            self._advance()
            return ast.Literal(token.span, None)
        if type_ is T.LPAREN:
            self._advance()
            with self._nested():
                expression = self._expression()
            closing = self._close(token)
            expression.span = token.span.to(closing.span)
            return expression
        if type_ is T.LBRACKET:
            self._advance()
            items, closing = self._list(token)
            return ast.Array(token.span.to(closing.span), items)
        if type_ is T.LBRACE:
            return self._dictionary()
        self._check_reserved()
        hint = "'not' must be wrapped in parentheses here." if type_ is T.NOT else None
        raise self._error("VKP001", f"Expected a value, but found {token.describe()}.", hint)

    def _closing_or(self, opening, type_, context, hint=None):
        if self._at(T.EOF):
            self._close(opening)
        return self._expect(type_, context, hint)

    def _close(self, opening):
        """Expect the bracket that matches `opening`."""
        opened, closing = opening.type.value, CLOSING[opening.type]
        if self._at(T.EOF):
            raise self._error("VKP002", f"This '{opened}' is never closed.", f"Add a matching '{closing.value}'.",
                              opening.span)
        return self._expect(closing, f"to close the '{opened}' on line {opening.span.line}")

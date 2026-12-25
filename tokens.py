"""Token types produced by the lexer."""

from dataclasses import dataclass
from enum import Enum

from .errors import Span


class T(Enum):
    # Literals and names
    IDENTIFIER = "a name"
    INTEGER = "an integer"
    FLOAT = "a float"
    STRING = "a string"

    # Keywords
    LET = "let"
    CONST = "const"
    FN = "fn"
    RETURN = "return"
    IF = "if"
    ELSE = "else"
    WHILE = "while"
    FOR = "for"
    IN = "in"
    BREAK = "break"
    CONTINUE = "continue"
    TRY = "try"
    CATCH = "catch"
    IMPORT = "import"
    CLASS = "class"
    SELF = "self"
    EXTENDS = "extends"
    SUPER = "super"
    AND = "and"
    OR = "or"
    NOT = "not"
    TRUE = "true"
    FALSE = "false"
    NULL = "null"
    RESERVED = "a reserved word"

    # Operators
    PLUS = "+"
    MINUS = "-"
    STAR = "*"
    SLASH = "/"
    PERCENT = "%"
    EQUAL = "="
    PLUS_EQUAL = "+="
    MINUS_EQUAL = "-="
    STAR_EQUAL = "*="
    SLASH_EQUAL = "/="
    EQUAL_EQUAL = "=="
    BANG_EQUAL = "!="
    GREATER = ">"
    GREATER_EQUAL = ">="
    LESS = "<"
    LESS_EQUAL = "<="

    # Punctuation
    LPAREN = "("
    RPAREN = ")"
    LBRACE = "{"
    RBRACE = "}"
    LBRACKET = "["
    RBRACKET = "]"
    COMMA = ","
    COLON = ":"
    DOT = "."

    NEWLINE = "end of line"
    EOF = "end of file"


KEYWORDS = {
    t.value: t
    for t in (
        T.LET, T.CONST, T.FN, T.RETURN, T.IF, T.ELSE, T.WHILE,
        T.FOR, T.IN, T.BREAK, T.CONTINUE, T.TRY, T.CATCH, T.IMPORT, T.CLASS, T.SELF, T.EXTENDS, T.SUPER,
        T.AND, T.OR, T.NOT, T.TRUE, T.FALSE, T.NULL,
    )
}

# Words to keep free for later, so adding them breaks no programs. There are none at the moment.
RESERVED_WORDS = frozenset()


@dataclass(frozen=True, slots=True)
class Token:
    type: T
    value: object
    span: Span

    def describe(self):
        """How to refer to this token in an error message."""
        if self.type in (T.IDENTIFIER, T.RESERVED):
            return f"'{self.value}'"
        if self.type in (T.INTEGER, T.FLOAT, T.STRING, T.NEWLINE, T.EOF):
            return self.type.value
        return f"'{self.type.value}'"

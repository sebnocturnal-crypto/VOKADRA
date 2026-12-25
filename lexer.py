"""Turns source text into tokens."""

import math

from .errors import LexError, Span
from .tokens import KEYWORDS, RESERVED_WORDS, T, Token

SYMBOLS = {
    t.value: t
    for t in (
        T.EQUAL_EQUAL, T.BANG_EQUAL, T.GREATER_EQUAL, T.LESS_EQUAL,
        T.PLUS_EQUAL, T.MINUS_EQUAL, T.STAR_EQUAL, T.SLASH_EQUAL,
        T.PLUS, T.MINUS, T.STAR, T.SLASH, T.PERCENT, T.EQUAL, T.GREATER, T.LESS,
        T.LPAREN, T.RPAREN, T.LBRACE, T.RBRACE,
        T.LBRACKET, T.RBRACKET, T.COMMA, T.COLON, T.DOT,
    )
}

ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}

SYMBOL_HINTS = {
    ";": "VOKADRA ends statements with a new line, not a semicolon.",
    "'": "Strings use double quotes, like \"this\".",
    "!": "Use 'not' to negate a condition, or '!=' for \"not equal\".",
    "&": "Use 'and' to combine conditions.",
    "|": "Use 'or' to combine conditions.",
    "#": "Comments start with //.",
}

DIGITS = frozenset("0123456789")
NAME_START = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_")
NAME_PART = NAME_START | DIGITS


class Lexer:
    def __init__(self, source):
        self.source = source
        self.text = source.text
        self.pos = 0
        self.line = 1
        self.line_start = 0
        self.bracket_depth = 0  # how many ( and [ are open
        self.tokens = []

    def tokenize(self):
        text = self.text
        while self.pos < len(text):
            ch = text[self.pos]
            if ch in " \t":
                self.pos += 1
            elif ch == "\n":
                self._newline()
            elif text.startswith("//", self.pos):
                end = text.find("\n", self.pos)
                self.pos = len(text) if end == -1 else end
            elif ch in DIGITS:
                self._number()
            elif ch in NAME_START:
                self._name()
            elif ch == '"':
                self._string()
            else:
                self._symbol()
        self._add(T.EOF, None, self.pos)
        return self.tokens

    def _peek(self, offset=0):
        i = self.pos + offset
        return self.text[i] if i < len(self.text) else ""

    def _span(self, start, end=None):
        """A span on the current line between two absolute positions."""
        end = self.pos if end is None else end
        return Span(self.source, self.line, start - self.line_start + 1,
                    self.line, end - self.line_start + 1)

    def _add(self, type_, value, start):
        self.tokens.append(Token(type_, value, self._span(start)))

    def _newline(self):
        # Inside ( ) and [ ] a line break means nothing. Blank lines collapse.
        if self.bracket_depth == 0 and self.tokens and self.tokens[-1].type is not T.NEWLINE:
            self.tokens.append(Token(T.NEWLINE, None, self._span(self.pos, self.pos + 1)))
        self.pos += 1
        self.line += 1
        self.line_start = self.pos

    def _digits(self):
        while self._peek() in DIGITS:
            self.pos += 1

    def _number(self):
        start = self.pos
        is_float = False
        self._digits()
        if self._peek() == "." and self._peek(1) in DIGITS:
            is_float = True
            self.pos += 1
            self._digits()
        if self._peek() in ("e", "E"):
            sign = 1 if self._peek(1) in ("+", "-") else 0
            if self._peek(1 + sign) in DIGITS:
                is_float = True
                self.pos += 1 + sign
                self._digits()

        if self._peek() == ".":
            self.pos += 1
            raise LexError("VKL004", f"'{self.text[start:self.pos]}' is not a valid number.",
                           self._span(start), "A decimal point needs digits on both sides, like 1.0.")
        if self._peek() in NAME_PART:
            while self._peek() in NAME_PART:
                self.pos += 1
            raise LexError("VKL004", f"'{self.text[start:self.pos]}' is not a valid number.",
                           self._span(start), "Names cannot start with a digit.")

        text = self.text[start:self.pos]
        if not is_float:
            self._add(T.INTEGER, int(text), start)
            return
        value = float(text)
        if math.isinf(value):
            raise LexError("VKL004", "This number is too large for a float.", self._span(start))
        self._add(T.FLOAT, value, start)

    def _name(self):
        start = self.pos
        while self._peek() in NAME_PART:
            self.pos += 1
        name = self.text[start:self.pos]
        if name in RESERVED_WORDS:
            self._add(T.RESERVED, name, start)
        else:
            self._add(KEYWORDS.get(name, T.IDENTIFIER), name, start)

    def _string(self):
        start = self.pos
        self.pos += 1
        parts = []
        while True:
            ch = self._peek()
            if ch in ("", "\n"):
                raise LexError("VKL002", "This string is never closed.", self._span(start),
                               'Add a closing " on the same line. Use \\n for a line break.')
            if ch == '"':
                self.pos += 1
                break
            if ch == "\\":
                parts.append(self._escape())
            else:
                parts.append(ch)
                self.pos += 1
        self._add(T.STRING, "".join(parts), start)

    def _escape(self):
        start = self.pos
        self.pos += 1
        ch = self._peek()
        if ch in ESCAPES:
            self.pos += 1
            return ESCAPES[ch]
        if ch == "u" and self._peek(1) == "{":
            end = self.pos + 2
            while end < len(self.text) and self.text[end] in "0123456789abcdefABCDEF":
                end += 1
            digits = self.text[self.pos + 2:end]
            if 1 <= len(digits) <= 6 and self.text[end:end + 1] == "}":
                code = int(digits, 16)
                if code <= 0x10FFFF and not 0xD800 <= code <= 0xDFFF:
                    self.pos = end + 1
                    return chr(code)
            raise LexError("VKL003", "This is not a valid Unicode escape.", self._span(start, end),
                           "Write the character's code in hex, like \\u{1F5A4}.")
        end = min(self.pos + 1, len(self.text))
        if ch == "\n":
            end = self.pos
        raise LexError("VKL003", "Unknown escape sequence in string.", self._span(start, end),
                       'Valid escapes are \\n \\t \\r \\" \\\\ and \\u{...}. For a backslash, write \\\\.')

    def _symbol(self):
        start = self.pos
        if self.text[start] == "." and self._peek(1) in DIGITS:
            self.pos += 1
            self._digits()
            text = self.text[start:self.pos]
            raise LexError("VKL004", f"'{text}' is not a valid number.", self._span(start),
                           f"Write a zero before the point, like 0{text}.")
        for length in (2, 1):
            type_ = SYMBOLS.get(self.text[start:start + length])
            if type_:
                self.pos += length
                if type_ in (T.LPAREN, T.LBRACKET):
                    self.bracket_depth += 1
                elif type_ in (T.RPAREN, T.RBRACKET):
                    self.bracket_depth = max(0, self.bracket_depth - 1)
                self._add(type_, None, start)
                return
        ch = self.text[start]
        shown = f"'{ch}'" if ch.isprintable() else f"U+{ord(ch):04X}"
        hint = SYMBOL_HINTS.get(ch)
        if hint is None and ch.isalpha():
            hint = "Names can only use the letters a-z and A-Z, digits, and underscores."
        raise LexError("VKL001", f"Unexpected character {shown}.", self._span(start, start + 1), hint)

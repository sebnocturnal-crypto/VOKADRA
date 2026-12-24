"""Source locations and the diagnostics VOKADRA shows to programmers."""

import unicodedata
from dataclasses import dataclass


class Source:
    """A named piece of source code, kept so errors can quote it."""

    def __init__(self, name, text):
        self.name = name
        self.text = text.replace("\r\n", "\n").replace("\r", "\n")
        self.lines = self.text.split("\n")


@dataclass(frozen=True, slots=True)
class Span:
    """A region of source. Lines and columns start at 1; the end is exclusive."""

    source: Source
    line: int
    column: int
    end_line: int
    end_column: int

    def to(self, other):
        return Span(self.source, self.line, self.column, other.end_line, other.end_column)


class VokadraError(Exception):
    """Base class for every error a VOKADRA program can cause."""

    label = "Error"
    footer = "The program was not run."

    def __init__(self, code, message, span, hint=None, incomplete=False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.span = span
        self.hint = hint
        self.incomplete = incomplete  # True if more input could fix it (used by the REPL)
        self.frames = []  # runtime errors only: [(function name, call span or None)], innermost first

    def render(self):
        span = self.span
        parts = [
            f"VOKADRA {self.label} [{self.code}]",
            self.message,
            f"File: {span.source.name}\nLine: {span.line}\nColumn: {span.column}",
            _quote(span),
        ]
        if self.hint:
            parts.append(f"Hint: {self.hint}")
        if self.frames:
            parts.append(_render_frames(self.frames))
        parts.append(self.footer)
        return "\n\n".join(parts)


class LexError(VokadraError):
    label = "Lexer Error"


class ParseError(VokadraError):
    label = "Parser Error"


class SemanticError(VokadraError):
    label = "Semantic Error"


class ImportFailure(VokadraError):
    label = "Import Error"


class VokadraRuntimeError(VokadraError):
    label = "Runtime Error"
    footer = "Execution terminated."


def _quote(span):
    line = span.source.lines[span.line - 1]
    start = span.column - 1
    end = span.end_column - 1 if span.end_line == span.line else len(line)
    prefix = f"{span.line} | "
    # Keep tabs so the marker lines up however wide the terminal draws them.
    padding = "".join("\t" if ch == "\t" else " " * _width(ch) for ch in line[:start])
    marker = "^" * max(1, sum(_width(ch) for ch in line[start:end]))
    return f"{prefix}{line}\n{' ' * len(prefix)}{padding}{marker}"


def _width(ch):
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in "WF" else 1


def _render_frames(frames, limit=8):
    lines = ["Call stack (most recent call first):"]
    for name, span in frames[:limit]:
        where = f"called at {span.source.name}:{span.line}" if span else "started by VOKADRA"
        lines.append(f"  {name}() {where}")
    if len(frames) > limit:
        lines.append(f"  ... and {len(frames) - limit} more")
    return "\n".join(lines)

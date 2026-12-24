import unittest

from vokadra.errors import LexError, Source
from vokadra.lexer import Lexer
from vokadra.tokens import T


def lex(text):
    return Lexer(Source("test.vkd", text)).tokenize()


def types(text):
    return [t.type for t in lex(text)]


class LexerTests(unittest.TestCase):
    def test_blueprint_example(self):
        tokens = lex("let health = 100\n")
        self.assertEqual([t.type for t in tokens],
                         [T.LET, T.IDENTIFIER, T.EQUAL, T.INTEGER, T.NEWLINE, T.EOF])
        self.assertEqual(tokens[1].value, "health")
        self.assertEqual(tokens[3].value, 100)

    def test_positions(self):
        token = lex("let a = 1\n  b")[5]
        self.assertEqual((token.span.line, token.span.column, token.span.end_column), (2, 3, 4))

    def test_two_character_operators(self):
        self.assertEqual(types("== != <= >= < > ="),
                         [T.EQUAL_EQUAL, T.BANG_EQUAL, T.LESS_EQUAL, T.GREATER_EQUAL,
                          T.LESS, T.GREATER, T.EQUAL, T.EOF])

    def test_numbers(self):
        self.assertEqual([t.value for t in lex("7 3.14 1e3 2.5E-1")][:-1], [7, 3.14, 1000.0, 0.25])

    def test_very_long_integer(self):
        self.assertEqual(lex("9" * 10_000)[0].value, 10**10_000 - 1)

    def test_escapes(self):
        self.assertEqual(lex(r'"a\n\t\"\\\u{1F5A4}"')[0].value, 'a\n\t"\\🖤')

    def test_newlines_collapse_and_vanish_in_parentheses(self):
        self.assertEqual(types("\n\na\n\n// note\nb"), [T.IDENTIFIER, T.NEWLINE, T.IDENTIFIER, T.EOF])
        self.assertEqual(types("(\na\n)"), [T.LPAREN, T.IDENTIFIER, T.RPAREN, T.EOF])
        self.assertEqual(types("[\na\n]"), [T.LBRACKET, T.IDENTIFIER, T.RBRACKET, T.EOF])

    def test_windows_line_endings(self):
        self.assertEqual(types("a\r\nb"), [T.IDENTIFIER, T.NEWLINE, T.IDENTIFIER, T.EOF])

    def test_slashes_inside_a_string_are_not_a_comment(self):
        self.assertEqual(lex('"http://x"')[0].value, "http://x")

    def test_errors(self):
        cases = {
            "let a = 1;": "VKL001", "a ? b": "VKL001", "é": "VKL001",
            '"abc': "VKL002", '"abc\n"': "VKL002",
            r'"\q"': "VKL003", r'"\u{D800}"': "VKL003", r'"\u{}"': "VKL003", '"\\': "VKL003",
            "1.": "VKL004", ".5": "VKL004", "12abc": "VKL004", "1e999": "VKL004",
        }
        for text, code in cases.items():
            with self.subTest(text=text), self.assertRaises(LexError) as caught:
                lex(text)
            self.assertEqual(caught.exception.code, code)

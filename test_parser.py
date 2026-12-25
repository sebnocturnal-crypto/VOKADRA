import unittest

from vokadra import ast_nodes as ast
from vokadra.errors import ParseError, Source
from vokadra.lexer import Lexer
from vokadra.parser import Parser


def parse(text):
    return Parser(Lexer(Source("test.vkd", text)).tokenize()).parse().body.statements


def shape(node):
    """An expression as nested parentheses, to show how it was grouped."""
    if isinstance(node, ast.Literal):
        return str(node.value)
    if isinstance(node, ast.Identifier):
        return node.name
    if isinstance(node, ast.Unary):
        return f"({node.op} {shape(node.operand)})"
    if isinstance(node, ast.Call):
        return f"{shape(node.callee)}({', '.join(map(shape, node.args))})"
    if isinstance(node, ast.Index):
        return f"{shape(node.container)}[{shape(node.key)}]"
    if isinstance(node, ast.Member):
        return f"{shape(node.container)}.{node.name}"
    if isinstance(node, ast.Array):
        return f"[{', '.join(map(shape, node.items))}]"
    return f"({shape(node.left)} {node.op} {shape(node.right)})"


class ParserTests(unittest.TestCase):
    def test_precedence(self):
        cases = {
            "1 + 2 * 3": "(1 + (2 * 3))",
            "(1 + 2) * 3": "((1 + 2) * 3)",
            "10 - 4 - 3": "((10 - 4) - 3)",
            "8 / 4 * 2": "((8 / 4) * 2)",
            "-a * b": "((- a) * b)",
            "not a == b": "(not (a == b))",
            "a or b and c": "(a or (b and c))",
            "a + 1 < b == c": "(((a + 1) < b) == c)",
            "f(1)(2, 3)": "f(1)(2, 3)",
            "-f(x)": "(- f(x))",
            "-a[0] * 2": "((- a[0]) * 2)",
            "a.b[1 + 2](3).c": "a.b[(1 + 2)](3).c",
            "[1, [2], a.b,]": "[1, [2], a.b]",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(shape(parse(text)[0].expression), expected)

    def test_line_continuation(self):
        for text in ("[\n1,\n2\n]", 'let d = {\n"a":\n1,\n\n"b": 2\n}', '{\n"a": 1}', '{"a"\n: 1}', '{"a"\n:\n1}', "a +\nb", "f(\n  a,\n  b,\n)", "let x =\n  1", "a and\nb"):
            with self.subTest(text=text):
                self.assertEqual(len(parse(text)), 1)

    def test_else_on_the_next_line(self):
        node, = parse("if a {\n}\n\nelse if b {\n}\nelse {\n}")
        self.assertEqual(len(node.branches), 2)
        self.assertIsNotNone(node.otherwise)

    def test_one_line_block(self):
        self.assertEqual(len(parse("fn f() { return 1 }")), 1)

    def test_errors(self):
        cases = {
            "1 +": "VKP001", "else {\n}": "VKP001", "}": "VKP001", "a + not b": "VKP001",
            "let x": "VKP002", "let 5 = 1": "VKP002", "echo(1": "VKP002", "if a {": "VKP002",
            "a b": "VKP002", "if a\n{\n}": "VKP002", "fn f(a b) {\n}": "VKP002", "fn f(": "VKP002",
            "for in x {\n}": "VKP002", "for x {\n}": "VKP002", "let x = [1": "VKP002", "a[": "VKP002", "a[]": "VKP001",
            "let x = {a: 1}": "VKP002", 'let x = {"a" 1}': "VKP002", 'let x = {"a": 1': "VKP002",
            "[1, 2)": "VKP002", "a.": "VKP002", "a.class": "VKP002", "a.super": "VKP002", "super": "VKP002", "super()": "VKP002", "[1] = 2": "VKP004", "(a.b) = 2": "VKP004",
            "[" * 5000: "VKP006", "let class = 1": "VKP002", "class A extends {\n}": "VKP002", "class A : B {\n}": "VKP002",
            "class A(x) {\n}": "VKP002", "class A {\nconst X = 1\n}": "VKP001", "class A {\necho(1)\n}": "VKP001",
            "class A {\nfn f(self) {\n}\n}": "VKP002", "class A {": "VKP002", "let a = new A()": "VKP002",
            "if a = 1 {\n}": "VKP004", "f() = 1": "VKP004", "(a) = 1": "VKP004",
            "1 < 2 < 3": "VKP005", "a == b == c": "VKP005",
            "(" * 5000 + "1" + ")" * 5000: "VKP006", "-" * 5000 + "1": "VKP006",
            "{\n" * 5000 + "}\n" * 5000: "VKP006",
        }
        for text, code in cases.items():
            with self.subTest(text=text[:30]), self.assertRaises(ParseError) as caught:
                parse(text)
            self.assertEqual(caught.exception.code, code)

    def test_unclosed_brace_points_at_the_brace(self):
        with self.assertRaises(ParseError) as caught:
            parse("if a {\n  b\n\n")
        self.assertEqual((caught.exception.span.line, caught.exception.span.column), (1, 6))

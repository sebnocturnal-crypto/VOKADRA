"""The shortcuts that make programs faster must never change what a program does."""

import unittest

from helpers import codes, output_of, run

from vokadra import ast_nodes as ast
from vokadra.folding import fold
from vokadra.session import Session

VALUES = ["0", "1", "7", "0.5", "0.0", "1e308", "9" * 400, '"a"', '""', "true", "null", "[1]"]
OPERATORS = ["+", "-", "*", "/", "%", "<", "<=", ">", ">=", "==", "!="]


def folded(expression):
    """What an expression becomes before the program runs."""
    program, errors = Session().check(expression, "test.vkd")
    assert not errors
    return fold(program.body).statements[0].expression


class FoldingTests(unittest.TestCase):
    def test_folds(self):
        for source, value in {"2 + 3 * 4": 14, "60 * 60 * 24": 86400, "-(2 - 5)": 3, "10 / 4": 2.5,
                              '"a" + "b"': "ab", "not (1 > 2)": True, "1 == 1.0": True, '"1" != 1': True}.items():
            with self.subTest(source=source):
                node = folded(source)
                self.assertIs(type(node), ast.Literal)
                self.assertEqual((type(node.value), node.value), (type(value), value))

    def test_everywhere(self):
        output = output_of("""
            class Box { let size = 2 * 3  fn double() { return self.size + 2 * 3 } }
        """.replace("  fn", "\n fn") + """
            let all = [1 + 1, {"key": 2 + 2}]
            for i in range(1 + 1) { all[0 + 0] += 1 * 5 }
            if 1 + 1 == 3 { echo("no") } else if not false { echo(all, Box().double()) } else { echo("no") }
            while 2 > 1 { break }
            try { fail("a" + "b") } catch e { echo(e.message + "c" + "d") }
        """)
        self.assertEqual(output, '[12, {"key": 4}] 12\nabcd\n')

    def test_mistakes_wait_until_they_are_reached(self):
        self.assertEqual(output_of('if false { echo(1 / 0) }\necho("fine")'), "fine\n")
        output, errors = run('echo("first")\necho(2 * 3 + 1 / 0)')
        self.assertEqual((output, errors[0].code), ("first\n", "VKR001"))
        self.assertEqual((errors[0].span.line, errors[0].span.column), (2, 14))

    def test_condition_is_still_checked(self):
        self.assertEqual(codes("if 1 + 1 { }"), ["VKR003"])


class SameResultTests(unittest.TestCase):
    def test_every_way_to_calculate(self):
        """Each operator has several quick versions. All must agree with the plain one."""
        for op in OPERATORS:
            for a in VALUES:
                for b in VALUES:
                    ways = {
                        "folded": f"echo({a} {op} {b})",
                        "with a number": f"fn f(a) {{ echo(a {op} {b}) }}\nf({a})",
                        "local": f"fn f(a, b) {{ echo(a {op} b) }}\nf({a}, {b})",
                        "global": f"let a = {a}\nlet b = {b}\nfn f() {{ echo(a {op} b) }}\nf()",
                        "calls": f"fn a() {{ return {a} }}\nfn b() {{ return {b} }}\necho(a() {op} b())",
                    }
                    if op in "+-*/":
                        ways |= {
                            "change": f"let a = {a}\na {op}= {b}\necho(a)",
                            "change by variable": f"let a = {a}\nlet b = {b}\nfn f() {{ a {op}= b }}\nf()\necho(a)",
                            "change item": f"let a = [{a}]\na[0] {op}= {b}\necho(a[0])",
                            "change member": f'let a = {{"x": {a}}}\na.x {op}= {b}\necho(a.x)',
                        }
                    results = {}
                    for way, source in ways.items():
                        output, errors = run(source)
                        results[way] = output, [(e.code, e.message, e.hint) for e in errors]
                    with self.subTest(a=a[:9], op=op, b=b[:9]):
                        for way, result in results.items():
                            self.assertEqual(result, results["calls"], way)

    def test_negative_zero(self):
        self.assertEqual(output_of("let x = -0.0\nx -= 0\necho(x)"), "-0.0\n")

    def test_left_side_is_noticed_first(self):
        """If both sides are at fault, the error is about the left one, before the right one runs."""
        for line in ("late + noisy()", "late + later", "late += noisy()", "late < later", "late += later"):
            with self.subTest(line=line):
                use = line if "=" in line else f"echo({line})"
                output, errors = run(f"""
                    fn noisy() {{ echo("noisy") }}
                    fn f() {{ {use} }}
                    f()
                    let late = 1
                    let later = 2
                """)
                self.assertEqual((output, errors[0].code), ("", "VKR007"))
                self.assertIn("'late'", errors[0].message)

    def test_calls(self):
        output = output_of("""
            fn none() { return }
            fn one(a) { return a }
            fn two(a, b) { let c = a + b
                return c }
            echo(none(), one(1), two(1, 2), one(one)(5))
        """)
        self.assertEqual(output, "null 1 3 5\n")
        for call in ("one()", "one(1, 2)", "one(1)(2)", "len()", "len(1, 2)"):
            with self.subTest(call=call):
                self.assertIn(codes(f"fn one(a) {{ return a }}\n{call}"), (["VKR004"], ["VKR005"]))


class GrowingTextTests(unittest.TestCase):
    """`text += more` must grow the string in place, not copy the whole thing every time."""

    def test_plus_equals_joins_text(self):
        self.assertEqual(output_of("""
            let s = "a"
            s += "b"
            echo(s)
            let t = ""
            for i in range(1000) { t += str(i % 10) }
            echo(len(t))
            let u = ""
            for i in range(10) { u += "x" }
            echo(u)
        """), "ab\n1000\nxxxxxxxxxx\n")

    def test_growing_text_is_not_quadratic(self):
        """Compared with push() + join(), which is linear, on the same computer.

        A `+=` that copied the whole string each time would be tens of times slower here, so
        the bound is loose enough for a slow machine but still catches the old behaviour.
        """
        import time

        n = 300000
        sources = {
            "plus equals": f"fn main() {{\n    let s = \"\"\n    for i in range({n}) {{ s += \"x\" }}\n    echo(len(s))\n}}",
            "push and join": f"fn main() {{\n    let parts = []\n    for i in range({n}) {{ push(parts, \"x\") }}\n    echo(len(join(parts, \"\")))\n}}",
        }
        took = {}
        for name, source in sources.items():
            began = time.perf_counter()
            output, errors = run(source)
            took[name] = time.perf_counter() - began
            with self.subTest(name):
                self.assertEqual((output, errors), (f"{n}\n", []))
        self.assertLess(took["plus equals"], max(took["push and join"] * 20, 0.5),
                        "`s += \"x\"` is copying the whole string each time, not growing it in place")

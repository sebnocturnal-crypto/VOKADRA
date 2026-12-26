import unittest

from helpers import codes, output_of, run


class ExpressionTests(unittest.TestCase):
    def test_values(self):
        cases = {
            "2 + 3 * 4": "14",
            "(2 + 3) * 4": "20",
            "10 / 2": "5.0",
            "7 % 3": "1",
            "-7 % 3": "2",
            "1 + 0.5": "1.5",
            "0.1 + 0.2": "0.30000000000000004",
            "2 * 99999999999999999999": "199999999999999999998",
            '"a" + "b"': "ab",
            '"apple" < "banana"': "true",
            "1 == 1.0": "true",
            "true == 1": "false",
            "false == 0": "false",
            "null == false": "false",
            '"1" == 1': "false",
            "null == null": "true",
            "echo == echo": "true",
            "not true": "false",
            "true and false": "false",
            "false or true": "true",
            "null": "null",
            "echo": "<fn echo>",
            "1e308 * 10": "inf",
        }
        for expression, expected in cases.items():
            with self.subTest(expression=expression):
                self.assertEqual(output_of(f"echo({expression})"), expected + "\n")

    def test_errors(self):
        cases = {
            "1 / 0": "VKR001", "1.0 / 0.0": "VKR001", "1 % 0": "VKR001",
            '"a" + 1': "VKR002", "true + 1": "VKR002", '"a" * 3': "VKR002", '"a" - "b"': "VKR002",
            '1 < "2"': "VKR002", "true < false": "VKR002", "null + null": "VKR002",
            '-"a"': "VKR002", "-true": "VKR002",
            "1 and true": "VKR003", "true and 1": "VKR003", "not 0": "VKR003",
            "5(1)": "VKR004", "null()": "VKR004",
            "9" * 400 + " / 2": "VKR009", "9" * 400 + " + 0.5": "VKR009",
        }
        for expression, code in cases.items():
            with self.subTest(expression=expression[:30]):
                self.assertEqual(codes(f"echo({expression})"), [code])

    def test_logic_short_circuits(self):
        self.assertEqual(output_of("echo(false and 1 / 0 == 1)\necho(true or 1 / 0 == 1)"), "false\ntrue\n")


class StatementTests(unittest.TestCase):
    def test_assignment_and_scope(self):
        self.assertEqual(output_of("let a = 1\n{\n let b = 2\n a = a + b\n let c = 0\n}\necho(a)"), "3\n")

    def test_shadowing(self):
        self.assertEqual(output_of("let a = 1\n{\n let a = 2\n echo(a)\n}\necho(a)"), "2\n1\n")

    def test_conditions_must_be_boolean(self):
        for source in ("if 1 {\n}", 'while "x" {\n}', "if null {\n}"):
            with self.subTest(source=source):
                self.assertEqual(codes(source), ["VKR003"])

    def test_empty_programs(self):
        for source in ("", "\n\n", "// only a comment"):
            self.assertEqual(run(source), ("", []))

    def test_large_program(self):
        self.assertEqual(output_of("let a = 0\n" + "a = a + 1\n" * 10_000 + "echo(a)"), "10000\n")


class FunctionTests(unittest.TestCase):
    def test_return_leaves_nested_blocks_and_loops(self):
        self.assertEqual(output_of("""
            fn first_over(limit) {
                let n = 0
                while true {
                    let square = n * n
                    if square > limit {
                        let answer = square
                        return answer
                    }
                    n = n + 1
                }
            }
            echo(first_over(50), first_over(3))
        """), "64 4\n")

    def test_missing_return_gives_null(self):
        self.assertEqual(output_of("fn f() {\n}\nfn g() {\n return\n}\necho(f(), g())"), "null null\n")

    def test_arguments_do_not_leak_between_calls(self):
        self.assertEqual(output_of("fn f(n) {\n if n > 0 {\n f(n - 1)\n }\n return n\n}\necho(f(3))"), "3\n")

    def test_mutual_recursion(self):
        self.assertEqual(output_of("""
            fn main() { echo(is_even(101)) }
            fn is_even(n) {
                if n == 0 { return true }
                return is_odd(n - 1)
            }
            fn is_odd(n) {
                if n == 0 { return false }
                return is_even(n - 1)
            }
        """), "false\n")

    def test_scope_is_lexical(self):
        self.assertEqual(output_of('let x = "outer"\nfn show() {\n echo(x)\n}\n'
                                   'fn f() {\n let x = "inner"\n show()\n}\nf()'), "outer\n")

    def test_each_closure_has_its_own_variables(self):
        self.assertEqual(output_of("""
            fn counter() {
                let n = 0
                fn next() {
                    n = n + 1
                    return n
                }
                return next
            }
            let a = counter()
            let b = counter()
            a()
            a()
            echo(a(), b())
        """), "3 1\n")

    def test_argument_count(self):
        for call in ("f()", "f(1, 2)", "len()", "input(1, 2)"):
            with self.subTest(call=call):
                self.assertEqual(codes(f"fn f(a) {{\n}}\n{call}"), ["VKR005"])

    def test_variable_used_too_early_through_a_function(self):
        self.assertEqual(codes("fn f() {\n echo(x)\n}\nf()\nlet x = 1"), ["VKR007"])
        self.assertEqual(codes("fn f() {\n x = 2\n}\nf()\nlet x = 1"), ["VKR007"])

    def test_deep_recursion(self):
        source = "fn f(n) {{\n if n == 0 {{\n return 0\n }}\n return 1 + f(n - 1)\n}}\necho(f({}))"
        self.assertEqual(output_of(source.format(4999)), "4999\n")
        self.assertEqual(codes(source.format(5000)), ["VKR008"])

    def test_call_stack_in_errors(self):
        _, errors = run("fn main() {\n f(0)\n}\nfn f(n) {\n return 1 / n\n}")
        text = errors[0].render()
        self.assertIn("f() called at test.vkd:2", text)
        self.assertIn("main() started by VOKADRA", text)


class BuiltinTests(unittest.TestCase):
    def test_echo(self):
        self.assertEqual(output_of('echo()\necho("a", 1, true)'), "\na 1 true\n")

    def test_input(self):
        self.assertEqual(output_of('let n = input("Name? ")\necho("Hi " + n)', ["Seb"]), "Name? Hi Seb\n")
        self.assertEqual(codes("input()"), ["VKR011"])

    def test_type(self):
        self.assertEqual(output_of('echo(type(1), type(1.0), type("a"), type(true), type(null), type(len))'),
                         "integer float string boolean null function\n")

    def test_conversions(self):
        self.assertEqual(output_of('echo(int(" 42 "), int("-7"), int(-2.9), float("1e2"), float(3), str(1.0) + "!")'),
                         "42 -7 -2 100.0 3.0 1.0!\n")

    def test_bad_arguments(self):
        for call in ('int("abc")', 'int("1.5")', 'int("1_000")', 'int("")', "int(true)", "int(null)",
                     "int(1e308 * 10)", 'float("nan")', "float(false)", "len(5)", "input(5)"):
            with self.subTest(call=call):
                self.assertEqual(codes(call), ["VKR006"])
        self.assertEqual(codes('float("1e999")'), ["VKR009"])

    def test_len_counts_characters(self):
        self.assertEqual(output_of('echo(len("héllo 🖤"))'), "7\n")


class CompoundAssignmentTests(unittest.TestCase):
    def test_variables(self):
        self.assertEqual(output_of("let x = 10\nx += 5\nx -= 3\nx *= 4\necho(x)\nx /= 2 + 2\necho(x)"), "48\n12.0\n")

    def test_text(self):
        self.assertEqual(output_of('let s = "a"\ns += "b"\necho(s)'), "ab\n")

    def test_items_are_evaluated_once(self):
        self.assertEqual(output_of("""
            let d = {"list": [1, 2]}
            fn get() {
                echo("get")
                return d
            }
            get().list[1] *= 10
            echo(d)
        """), 'get\n{"list": [1, 20]}\n')

    def test_outer_variables(self):
        self.assertEqual(output_of("""
            fn counter() {
                let n = 0
                fn next() {
                    n += 1
                    return n
                }
                return next
            }
            let a = counter()
            let b = counter()
            a()
            echo(a(), b())
        """), "2 1\n")

    def test_errors(self):
        for source, code in {
            "const x = 1\nx += 1": "VKS004", "x += 1": "VKS001", "let x = 1\nx += null": "VKR002",
            "let x = 1\nx /= 0": "VKR001", 'let d = {}\nd.x += 1': "VKR013", "1 += 2": "VKP004",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(codes(source), [code])


class MathTests(unittest.TestCase):
    def test_results(self):
        self.assertEqual(output_of("echo(abs(-3), min(3, 1.5, 2), max(1, 7), sqrt(9))"), "3 1.5 7 3.0\n")
        self.assertEqual(output_of("echo(round(2.5), round(-2.5), round(2.4), round(0.49999999999999994), round(7))"),
                         "3 -3 2 0 7\n")

    def test_errors(self):
        for source in ("sqrt(-1)", 'max(1, "2")', "abs(true)", "round(1e308 * 10)"):
            with self.subTest(source=source):
                self.assertEqual(codes(source), ["VKR006"])


class TryTests(unittest.TestCase):
    def test_the_error(self):
        self.assertEqual(output_of("""
            try {
                echo("before")
                echo(1 / 0)
                echo("never")
            } catch error {
                echo(error)
            }
            echo("after")
        """), 'before\n{"code": "VKR001", "message": "Division by zero.", "hint": null, "file": "test.vkd", "line": 4}\nafter\n')

    def test_no_error(self):
        self.assertEqual(output_of("try { echo(1) } catch { echo(2) }"), "1\n")

    def test_catch_on_the_next_line(self):
        self.assertEqual(output_of("try {\n fail(\"x\")\n}\n\ncatch e {\n echo(e.message, e.code)\n}"), "x VKR018\n")

    def test_leaving_from_inside(self):
        self.assertEqual(output_of("""
            fn f(n) {
                for i in range(5) {
                    try {
                        if i == n { return "found" }
                        if i == 1 { continue }
                        if i == 3 { fail("three") }
                        echo(i)
                    } catch {
                        break
                    }
                }
                return "left"
            }
            echo(f(2))
            echo(f(9))
        """), "0\nfound\n0\n2\nleft\n")

    def test_errors_from_deep_calls(self):
        self.assertEqual(output_of("""
            fn forever(n) { return forever(n + 1) }
            try { forever(0) } catch e { echo(e.code) }
            let big = []
            for i in range(300000) { big = [big] }
            try { echo(len(str(big))) } catch e { echo(e.code) }
        """), "VKR008\nVKR008\n")

    def test_each_catch_has_its_own_variable(self):
        self.assertEqual(output_of("""
            let saved = []
            for i in range(2) {
                try { fail(str(i)) } catch e {
                    fn show() { return e.message }
                    push(saved, show)
                }
            }
            echo(saved[0](), saved[1]())
            let e = "outer"
            try { fail("a") } catch e {
                try { fail("b") } catch e { echo(e.message) }
                echo(e.message)
            }
            echo(e)
        """), "0 1\nb\na\nouter\n")

    def test_error_inside_catch(self):
        self.assertEqual(codes('try { fail("a") } catch { fail("b") }'), ["VKR018"])

    def test_syntax(self):
        for source, code in {
            "try { }": "VKP002", "try echo(1)": "VKP002", "catch { }": "VKP001", "try { } catch e": "VKP002",
            "try { } catch e { let e = 1 }": "VKS002", "try { let a = 1 } catch { echo(a) }": "VKS001",
            "let try = 1": "VKP002",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(codes(source), [code])

    def test_fail_needs_text(self):
        self.assertEqual(codes("fail(1)"), ["VKR006"])


class AngleTests(unittest.TestCase):
    def test_values(self):
        for source, value in {
            "sin(0), sin(30), sin(90), sin(180), sin(-90), sin(720)": "0.0 0.5 1.0 0.0 -1.0 0.0",
            "cos(0), cos(60), cos(90), cos(180), cos(-90)": "1.0 0.5 0.0 -1.0 0.0",
            "angle_to(0, 0, 5, 0), angle_to(0, 0, 0, 5), angle_to(0, 0, -5, 0), angle_to(0, 0, 0, -5)": "0.0 90.0 180.0 270.0",
            "angle_to(1, 1, 1, 1), angle_to(0, 0, 1, -1e-30)": "0.0 0.0",
            "distance(1, 1, 4, 5), distance(0, 0, 0, 0)": "5.0 0.0",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(output_of(f"echo({source})"), value + "\n")

    def test_huge_integers(self):
        # sin/cos/angle_to reduce integers exactly before turning them into floats,
        # so size alone is not an error (10^400 degrees is 280 degrees).
        huge = "1" + "0" * 400
        self.assertEqual(output_of(f"echo(sin({huge}), cos({huge}), angle_to(0, 0, {huge}, 1))"),
                         "-0.984807753012208 0.17364817766693 0.0\n")

    def test_errors(self):
        for source in ('sin("a")', "cos(1e308 * 10)", "angle_to(0, 0, 0, null)", "distance(true, 0, 0, 0)"):
            with self.subTest(source=source):
                self.assertEqual(codes(source), ["VKR006"])
        self.assertEqual(codes("distance(0, 0, 0, " + "9" * 400 + ")"), ["VKR009"])


class WriteTests(unittest.TestCase):
    def test_no_new_line(self):
        self.assertEqual(output_of('write("a", 1)\nwrite()\nwrite("b\\n")'), "a 1b\n")

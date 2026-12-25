import unittest

from helpers import codes, output_of, run


class ResolverTests(unittest.TestCase):
    def test_errors(self):
        cases = {
            "echo(x)": ["VKS001"],
            "x = 1": ["VKS001"],
            "{\n let a = 1\n}\necho(a)": ["VKS001"],
            "let a = 1\nlet a = 2": ["VKS002"],
            "fn f() {\n}\nfn f() {\n}": ["VKS002"],
            "fn main() {\n}\nfn main() {\n}": ["VKS002"],
            "fn f(a, a) {\n}": ["VKS002"],
            "fn f(a) {\n let a = 1\n}": ["VKS002"],
            "echo(a)\nlet a = 1": ["VKS003"],
            "let a = a": ["VKS003"],
            "let a = 1\n{\n echo(a)\n let a = 2\n}": ["VKS003"],
            "const A = 1\nA = 2": ["VKS004"],
            "const A = 1\nfn f() {\n A = 2\n}": ["VKS004"],
            "return 1": ["VKS005"],
            "fn f() {\n}\nf = 1": ["VKS006"],
            "echo = 1": ["VKS006"],
            "fn main() {\n}\nmain()": ["VKS007"],
            "fn main(args) {\n}": ["VKS008"],
            "break": ["VKS009"],
            "if true {\n continue\n}": ["VKS009"],
            "while true {\n fn f() {\n break\n }\n}": ["VKS009"],
            'let d = {"a": 1, "a": 2}': ["VKS010"],
            "for i in [1] {\n let i = 2\n}": ["VKS002"],
            "for i in [1] {\n}\necho(i)": ["VKS001"],
            "for i in i {\n}": ["VKS001"],
            "a[0] = 1": ["VKS001"],
            "let a = [b, {\"k\": c}, d.e, f[g]]": ["VKS001"] * 5,
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual(codes(source), expected)

    def test_nothing_runs_if_there_is_an_error(self):
        output, errors = run('echo("hi")\necho(missing)')
        self.assertEqual(output, "")
        self.assertEqual(len(errors), 1)

    def test_all_errors_are_reported_in_order(self):
        _, errors = run("echo(a)\nreturn 1\necho(b)")
        self.assertEqual([(e.code, e.span.line) for e in errors],
                         [("VKS001", 1), ("VKS005", 2), ("VKS001", 3)])

    def test_suggestion(self):
        _, errors = run("let health = 1\necho(heath)")
        self.assertIn("'health'", errors[0].hint)

    def test_functions_can_use_things_declared_below(self):
        self.assertEqual(output_of("fn main() {\n echo(twice(X))\n}\nconst X = 4\n"
                                   "fn twice(n) {\n return n * 2\n}"), "8\n")

    def test_programs_can_redefine_builtin_names(self):
        self.assertEqual(output_of('let type = "fire"\necho(type)'), "fire\n")

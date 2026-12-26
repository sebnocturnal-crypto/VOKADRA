"""Arrays, dictionaries, for loops, and the built-ins that work on them."""

import unittest
from pathlib import Path
from typing import ClassVar

from helpers import codes, output_of, run

ADVENTURE = (Path(__file__).parent.parent / "examples" / "adventure.vkd").read_text(encoding="utf-8")


class ItemTests(unittest.TestCase):
    def check(self, cases, setup=""):
        for expression, expected in cases.items():
            with self.subTest(expression=expression):
                self.assertEqual(output_of(f"{setup}\necho({expression})"), expected + "\n")

    def test_reading(self):
        self.check({
            "a[0]": "10", "a[2][1]": "x", "d.name": "Seb", 'd["name"]': "Seb", "d.pos.x": "3",
            '"héy"[1]': "é", "a": '[10, 20, ["w", "x"]]', "d": '{"name": "Seb", "pos": {"x": 3}}',
            "[]": "[]", "{}": "{}", r'["a\"b\n"]': r'["a\"b\n"]',
        }, 'let a = [10, 20, ["w", "x"]]\nlet d = {"name": "Seb", "pos": {"x": 3}}')

    def test_writing(self):
        self.assertEqual(output_of("""
            const D = {"list": [1, 2]}
            D.list[1] = 5
            D["new key"] = null
            D.list[0] = D.list[0] + 1
            echo(D)
        """), '{"list": [2, 5], "new key": null}\n')

    def test_names_share_one_collection(self):
        self.assertEqual(output_of("let a = [1]\nlet b = a\nfn add(list) {\n push(list, 2)\n}\nadd(b)\necho(a)"),
                         "[1, 2]\n")

    def test_literals_are_new_each_time(self):
        self.assertEqual(output_of("fn make() {\n return []\n}\nlet a = make()\npush(a, 1)\necho(make())"), "[]\n")

    def test_equality(self):
        self.check({
            "[1, [2]] == [1.0, [2]]": "true", "[1] == [true]": "false", "[1] == [1, 2]": "false",
            '{"a": 1, "b": 2} == {"b": 2, "a": 1}': "true", '{"a": 0} == {"a": false}': "false",
            '{"a": 1} == {"b": 1}': "false", "[] == {}": "false", "[1] != [2]": "true",
        })

    def test_collections_that_contain_themselves(self):
        self.assertEqual(output_of('let a = [1]\npush(a, a)\necho(a, a == a)\nlet d = {}\nd.me = d\necho(d)'),
                         '[1, [...]] true\n{"me": {...}}\n')
        # Two different containers that contain themselves in the same places are equal,
        # instead of recursing until Python runs out of stack.
        self.assertEqual(output_of("""
            let a = [1]
            push(a, a)
            let b = [1]
            push(b, b)
            let c = [2]
            push(c, c)
            let d = {}
            d.me = d
            let e = {}
            e.me = e
            echo(a == b, a == c, d == e, contains(a, b))
        """), "true false true true\n")
        self.assertEqual(output_of("let a = []\nlet b = []\npush(a, b)\npush(b, a)\necho(a == b)"), "true\n")

    def test_extremely_deep_nesting(self):
        build = "let a = []\nlet i = 0\nwhile i < {} {{\n a = [a]\n i = i + 1\n}}\n"
        self.assertEqual(output_of(build.format(50_000) + "echo(len(str(a)))"), "100002\n")
        self.assertEqual(codes(build.format(300_000) + "echo(a)"), ["VKR008"])

    def test_errors(self):
        cases = {
            "a[1]": "VKR012", "a[-1]": "VKR012", "[][0]": "VKR012", '""[0]': "VKR012",
            "d.b": "VKR013", 'd["b"]': "VKR013",
            "a[0.0]": "VKR014", 'a["0"]': "VKR014", "a[true]": "VKR014", "d[1]": "VKR014", "5[0]": "VKR014",
            "null.x": "VKR014", "a.length": "VKR014", '"abc".length': "VKR014",
            "a + a": "VKR002", "a < a": "VKR002", "-a": "VKR002", "not a": "VKR003",
        }
        for expression, code in cases.items():
            with self.subTest(expression=expression):
                self.assertEqual(codes(f'let a = [1]\nlet d = {{"a": 1}}\necho({expression})'), [code])

    def test_assignment_errors(self):
        cases = {"a[1] = 0": "VKR012", 's[0] = "x"': "VKR014", "a.x = 1": "VKR014", "d[1] = 1": "VKR014"}
        for statement, code in cases.items():
            with self.subTest(statement=statement):
                self.assertEqual(codes(f'let a = [1]\nlet s = "abc"\nlet d = {{}}\n{statement}'), [code])

    def test_missing_key_suggestion(self):
        _, errors = run('let d = {"health": 1}\necho(d.heath)')
        self.assertIn('"health"', errors[0].hint)


class ForTests(unittest.TestCase):
    def test_what_it_goes_over(self):
        self.assertEqual(output_of('for x in [1, "a"] { echo(x) }'), "1\na\n")
        self.assertEqual(output_of('for c in "hé" { echo(c) }'), "h\né\n")
        self.assertEqual(output_of('for k in {"b": 1, "a": 2} { echo(k) }'), "b\na\n")
        self.assertEqual(output_of("for x in [] { echo(x) }"), "")
        for value in ("5", "null", "true"):
            self.assertEqual(codes(f"for x in {value} {{\n}}"), ["VKR014"])

    def test_break_and_continue(self):
        self.assertEqual(output_of("""
            for i in range(10) {
                if i == 1 { continue }
                if i == 4 { break }
                echo(i)
            }
            let n = 0
            while true {
                n = n + 1
                if n < 3 { continue }
                break
            }
            echo("n", n)
        """), "0\n2\n3\nn 3\n")

    def test_break_only_leaves_the_inner_loop(self):
        self.assertEqual(output_of("for i in range(2) {\n for j in range(5) {\n"
                                   " if j == 1 {\n break\n }\n echo(i, j)\n }\n}"), "0 0\n1 0\n")

    def test_return_from_nested_loops(self):
        self.assertEqual(output_of("fn f() {\n for i in range(3) {\n for j in range(3) {\n"
                                   " if i * j == 2 {\n return [i, j]\n }\n }\n }\n}\necho(f())\necho(f())"),
                         "[1, 2]\n[1, 2]\n")

    def test_changing_the_array_during_the_loop(self):
        self.assertEqual(output_of("let a = [1, 2, 3]\nfor x in a {\n pop(a)\n push(a, 9)\n push(a, x)\n}\n"
                                   "echo(len(a))"), "6\n")

    def test_each_pass_has_its_own_variable(self):
        self.assertEqual(output_of("let fs = []\nfor i in range(3) {\n fn f() {\n return i\n }\n push(fs, f)\n}\n"
                                   "echo(fs[0](), fs[2]())"), "0 2\n")


class BuiltinTests(unittest.TestCase):
    def test_range_matches_its_definition(self):
        for args in [(0,), (5,), (-3,), (1, 6), (6, 1), (0, 10, 3), (10, 0, -3), (9, 0, -3), (0, 9, 3), (0, 5, -1)]:
            with self.subTest(args=args):
                call = f"range({', '.join(map(str, args))})"
                self.assertEqual(output_of(f"echo({call})"), f"{list(range(*args))}\n")

    def test_changing_arrays(self):
        self.assertEqual(output_of('let a = [1, 2, 3]\necho(push(a, 4), pop(a), remove(a, 0))\ninsert(a, 0, "x")\n'
                                   'insert(a, 3, "end")\necho(a)\nlet d = {"k": 7}\necho(remove(d, "k"), d)'),
                         'null 4 1\n["x", 2, 3, "end"]\n7 {}\n')

    def test_results(self):
        cases = {
            'len([1, 2]), len({"a": 1}), len("")': "2 1 0",
            "contains([1, 2], 2.0), contains([1], true)": "true false",
            'contains({"a": 1}, "a"), contains("hello", "ell")': "true true",
            'keys({"b": 1, "a": 2})': '["b", "a"]',
            'split(" a  b "), split("a,,b", ",")': '["a", "b"] ["a", "", "b"]',
            'join(["a", "b"], "-"), join([], "-") == ""': "a-b true",
            'lower("ÀB") + upper("cd") + trim("  e ")': "àbCDe",
            "type([]), type({})": "array dictionary",
        }
        for expression, expected in cases.items():
            with self.subTest(expression=expression):
                self.assertEqual(output_of(f"echo({expression})"), expected + "\n")

    def test_random(self):
        self.assertEqual(output_of("""
            let seen = {}
            for i in range(300) {
                seen[str(random(1, 6))] = true
                let f = random()
                if f < 0 or f >= 1 { echo("out of range", f) }
                if not contains(["a", "b"], pick(["a", "b"])) { echo("bad pick") }
            }
            echo(len(seen), contains(seen, "1"), contains(seen, "6"), random(3, 3))
        """, seed=1), "6 true true 3\n")

    def test_bad_arguments(self):
        cases = {
            "VKR005": ["random(5)", "range()", "push([])"],
            "VKR006": ["random(6, 1)", "random(1.5, 2)", "pick([])", 'pick("ab")', "pop([])", "push({}, 1)",
                       "range(1.0)", "range(0, 5, 0)", "range(10000000000000)", "len(5)", "contains(5, 1)",
                       'contains({"a": 1}, 1)', "keys([])", 'split("a", "")', 'join([1], "")', "lower(1)",
                       'remove("abc", 0)', 'insert([], "0", 1)'],
            "VKR012": ["remove([1], 1)", "insert([], 1, 0)", "remove([1], -1)"],
            "VKR013": ['remove({}, "a")'],
        }
        for code, calls in cases.items():
            for call in calls:
                with self.subTest(call=call):
                    self.assertEqual(codes(call), [code])


class AdventureTests(unittest.TestCase):
    WIN: ClassVar[list] = ["take potion", "north", "east", "take the sword", "west", "north", "west", *["attack"] * 4,
           "take key", "east", "go north"]

    def test_can_be_won(self):
        # The sword needs at most 4 hits, so later attacks find nothing. The guard can never win this fight.
        for seed in range(50):
            output = output_of(ADVENTURE, self.WIN, seed)
            self.assertIn("The gate is locked", output)
            self.assertTrue(output.endswith("YOU ESCAPED!\n"), output)

    def test_can_be_lost(self):
        endings = [run(ADVENTURE, ["north", "west", *["attack"] * 10], seed)[0] for seed in range(20)]
        self.assertTrue(any("YOU DIED" in ending for ending in endings))

    def test_odd_commands(self):
        output = output_of(ADVENTURE, ["", "dance", "go", "take", "take moon", "attack", "use potion", "use key",
                                       "take potion", "drink potion", "bag", "look", "help", "south", "quit"])
        self.assertTrue(output.endswith("You sit back down in the dark.\n"))

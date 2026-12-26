"""The compiled core must do exactly what the Python version does, only faster."""

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import output_of, run

from vokadra import __version__
from vokadra.interpreter import Interpreter
from vokadra.native import core

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "core"))

PROGRAMS = {
    "changing an array while working out its new value": """
        let all = [1, 2, 3]
        fn shrink() {
            pop(all)
            pop(all)
            return 5
        }
        try { all[2] += shrink() } catch e { echo(e.message, e.hint) }
        echo(all)
        all = [1, 2, 3]
        try { all[2] = shrink() } catch e { echo(e.message) }
        all[0] += shrink2()
        echo(all)
        fn shrink2() {
            all[0] = 100
            return 1
        }""",
    "adding while a member is worked out": """
        class Box {
            let size = 1
            fn grow() {
                self.extra = 5
                self.size = 10
                return 1
            }
        }
        let box = Box()
        box.size += box.grow()
        echo(box)
        try { box.other = 1 } catch e { echo(e.message) }
        try { box.grow = 1 } catch e { echo(e.message) }""",
    "adding to an array that a loop goes over": """
        let all = [1, 2]
        for item in all { push(all, item * 10) }
        for item in all {
            if item == 2 { continue }
            if item == 20 { break }
            echo(item)
        }""",
    "large and small numbers": """
        for a in [0, -7, 1073741823, 1073741824, -1073741824, 9223372036854775807, 2.5, -0.0, 1e308] {
            for b in [1, -3, 1073741823, 4611686018427387904, 0.5, -1e308, 1e308] {
                echo(a + b, a - b, a * b, a / b, a % b, a < b, a <= b, a > b, a >= b, a == b, -a, min(a, b), max(a, b))
            }
        }""",
    "values that are not numbers": """
        let nothing = 1e308 * 10 - 1e308 * 10
        echo(nothing == nothing, nothing < 1, nothing > 1, nothing != nothing, min(nothing, 1), max(1, nothing))
        echo([1, 2] == [1, 2.0], {"a": 1} == {"a": 1}, "a" == 1, true == 1, null == null, false == false, len == len)""",
    "leaving loops from inside": """
        fn find(all, wanted) {
            let i = 0
            while true {
                for item in all {
                    try {
                        if item == wanted { return [i, item] }
                    } catch e { return "never" }
                }
                i += 1
                if i > 3 { return }
            }
        }
        echo(find([1, 2], 2), find([1, 2], 3))""",
    "functions that remember": """
        fn counter() {
            let count = 0
            fn next() {
                count += 1
                return count
            }
            return next
        }
        let a = counter()
        let b = counter()
        echo(a(), a(), b(), a())
        let all = []
        for i in range(3) {
            fn get() { return i }
            push(all, get)
        }
        for get in all { echo(get()) }""",
    "methods as values": """
        class Counter {
            let count = 0
            fn add(n) {
                self.count += n
                return self.count
            }
        }
        class Double extends Counter {
            fn add(n) {
                let above = super.add
                return above(n) + super.add(n)
            }
        }
        let add = Double().add
        echo(add(1), add(1), add)
        try { add() } catch e { echo(e.message) }""",
    "errors inside calls": """
        class A {
            fn init(x) { self.x = 1 / x }
        }
        fn make(x) { return A(x) }
        make(1)
        try { A() } catch e { echo(e.message) }
        try { make() } catch e { echo(e.message) }
        make(0)""",
}


@unittest.skipUnless(core, "there is no compiled core here")
class SameTests(unittest.TestCase):
    def test_same_as_python(self):
        for name, source in PROGRAMS.items():
            with self.subTest(name):
                fast = run(source)
                with mock.patch("vokadra.session.make_interpreter", Interpreter):
                    plain = run(source)
                self.assertEqual(fast[0], plain[0])
                self.assertEqual([e.render() for e in fast[1]], [e.render() for e in plain[1]])
                self.assertNotEqual(fast[0], "")


class BuiltCoreTests(unittest.TestCase):
    def test_up_to_date(self):
        """Every compiled file must come from the files in core/ and this version."""
        import build
        for file in (ROOT / "src" / "vokadra").glob("_core.*"):
            with self.subTest(file=file.name):
                content = file.read_bytes()
                self.assertTrue(__version__.encode() + b"\0" in content, "made for another version")
                self.assertTrue(build.fingerprint().encode() + b"\0" in content, "made from older files")


class DeepTests(unittest.TestCase):
    """The compiled core uses the C stack, which is small, and Python crashes if it runs out."""

    def test_deep_and_nested(self):
        times = 20 if core else 5  # Python itself has a limit too
        for start, end in (("1 + (", ")"), ("[", "][0]"), ("max(0, ", ")"), ("not (not (", "))")):
            with self.subTest(start):
                inside = "f(n - 1)" if "not" not in start else "f(n - 1) == 1"
                source = f"fn f(n) {{\n if n == 0 {{ return 1 }}\n let x = {start * times}{inside}{end * times}\n return 1\n}}\n"
                self.assertEqual(output_of(source + "echo(f(4990))"), "1\n")

    def test_deep_in_every_kind_of_call(self):
        output = output_of("""
            class Node {
                let next = null
                fn init(n) { if n > 0 { self.next = Node(n - 1) } }
                fn count(n) {
                    let again = self.count
                    for i in [1] {
                        while true {
                            try { if n == 0 { return 0 } else { return 1 + again(n - 1) } } catch e { fail(e.message) }
                        }
                    }
                }
            }
            class Child extends Node {
                fn count(n) { if n == 0 { return 0 } else { return 1 + super.count(n - 1) } }
            }
            let node = Node(4990)
            let length = 0
            while node != null {
                length += 1
                node = node.next
            }
            echo(length, Node(0).count(4990), Child(0).count(2490))
        """)
        self.assertEqual(output, "4991 4990 2490\n")

    def test_error_from_the_deepest_call(self):
        _, errors = run("fn f(n) {\n return 1 + f(n + 1)\n}\nf(1)")
        self.assertEqual((errors[0].code, len(errors[0].frames)), ("VKR008", 5000))
        self.assertEqual(output_of("""
            fn f(n) { if n == 0 { fail("bottom") } else { return f(n - 1) } }
            try { f(4000) } catch e { echo(e.message) }
            echo("still here")
        """), "bottom\nstill here\n")


@unittest.skipIf(os.name == "nt", "Ctrl+C cannot be sent to one program on Windows")
class InterruptTests(unittest.TestCase):
    def test_every_loop_can_be_stopped(self):
        for source in ("while true { }", "fn f(n) {\n while n == 0 { }\n return f(n - 1)\n}\nf(4900)",
                       "fn f(n) {\n if n == 0 { return 1 }\n return f(n - 1) + f(n - 1)\n}\nf(99)"):
            with self.subTest(source), tempfile.TemporaryDirectory() as folder:
                path = Path(folder, "loop.vkd")
                path.write_text('write("go")\n' + source)
                program = subprocess.Popen([sys.executable, "-m", "vokadra", "run", str(path)], stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE)
                self.assertEqual(program.stdout.read(2), b"go")
                time.sleep(0.3)
                program.send_signal(signal.SIGINT)
                try:
                    program.communicate(timeout=10)
                finally:
                    program.kill()
                self.assertEqual(program.returncode, 130)


if __name__ == "__main__":
    unittest.main()

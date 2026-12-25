import unittest

from helpers import FolderTestCase, codes, output_of, run

ENEMY = """
class Enemy {
    let health = 3
    let items = []
    fn init(name) { self.name = name }
    fn hit(damage) {
        self.health -= damage
        return self.health
    }
}
let e = Enemy("Bat")
"""


class ClassTests(unittest.TestCase):
    def after(self, source):
        return output_of(ENEMY + source).splitlines()

    def assert_error(self, source, code, words=""):
        errors = run(source)[1]
        self.assertEqual([error.code for error in errors], [code], source)
        self.assertIn(words, f"{errors[0].message} {errors[0].hint}")

    def test_each_object_has_its_own_values(self):
        self.assertEqual(self.after('let f = Enemy("Orc")\ne.hit(2)\npush(e.items, 1)\necho(e)\necho(f)'),
                         ['Enemy {health: 1, items: [1], name: "Bat"}', 'Enemy {health: 3, items: [], name: "Orc"}'])

    def test_names_and_equality(self):
        self.assertEqual(self.after('echo(type(e), Enemy, type(Enemy), e.hit)'),
                         ["Enemy <class Enemy> class <fn Enemy.hit>"])
        self.assertEqual(self.after('echo(e == e, e == Enemy("Bat"), e == null, contains([1, e], e))'),
                         ["true false false true"])

    def test_changing_from_outside(self):
        self.assertEqual(self.after("e.health += 2\ne.name = 5\necho(e.health, e.name)"), ["5 5"])
        self.assertEqual(self.after('let all = [e, Enemy("Orc")]\nall[1].hit(1)\necho(all[1].health, e.health)'), ["2 3"])

    def test_a_function_remembers_its_object(self):
        self.assertEqual(self.after('let d = {"hit": e.hit}\nd.hit(1)\necho(d.hit(1), e.health)'), ["1 1"])

    def test_values_can_use_the_ones_above(self):
        self.assertEqual(output_of("class A {\nlet a = 2\nlet b = self.a * 3\n}\necho(A().b)"), "6\n")

    def test_classes_inside_functions(self):
        self.assertEqual(output_of("""
fn make(n) {
    class C {
        fn get() {
            fn inner() { return self.v + n }
            self.v = 1
            return inner()
        }
    }
    return C
}
echo(make(7)().get(), make(8)().get())"""), "8 9\n")

    def test_used_before_its_declaration_in_a_function(self):
        self.assertEqual(output_of("fn main() { echo(A().v) }\nclass A { let v = 4 }"), "4\n")

    def test_object_that_contains_itself(self):
        self.assertEqual(output_of("class A { let me = null }\nlet a = A()\na.me = a\necho(a)"), "A {me: A {...}}\n")

    def test_what_init_returns_is_ignored(self):
        self.assertEqual(output_of("class A { fn init() { return 5 } }\necho(A())"), "A {}\n")

    def test_recursion(self):
        node = """
class Node {
    fn init(n) {
        self.next = null
        if n > 0 { self.next = Node(n - 1) }
    }
}
"""
        self.assertEqual(output_of(node + "echo(Node(1000).next.next == null)"), "false\n")
        self.assert_error(node + "Node(6000)", "VKR008")

    def test_errors_while_running(self):
        for source, code, words in (
                ("e.helth = 2", "VKR013", "'health'"), ("echo(e.helth)", "VKR013", "'health'"),
                ("e.speed = 2", "VKR013", "self.speed"), ("e.speed += 2", "VKR013", "self.speed"),
                ("e.hit = 2", "VKR014", "hit"), ("e.hit()", "VKR005", "Enemy.hit()"), ("Enemy()", "VKR005", "Enemy()"),
                ("e.name()", "VKR004", ""), ('echo(e["name"])', "VKR014", "dot"), ("for x in e { }", "VKR014", ""),
                ("echo(Enemy.health)", "VKR014", "Make an object"), ("echo(e + 1)", "VKR002", "Enemy"),
                ("echo(to_json(e))", "VKR006", "dictionary"), ("echo(to_json([e]))", "VKR006", "dictionary")):
            with self.subTest(source):
                self.assert_error(ENEMY + source, code, words)
        self.assert_error("class A { }\nA(1)", "VKR005", "init")

    def test_errors_before_running(self):
        for source, code, words in (
                ("echo(self)", "VKS011", ""), ("fn f() { return self.x }", "VKS011", ""),
                ("class A { fn f() { return self.x } }", "VKS012", "let x"),
                ("class A { fn f() { self.x += 1 } }", "VKS012", "let x"),
                ("class A {\nlet x = 1\nfn f() { return x }\n}", "VKS001", "self.x"),
                ("class A { fn f() { return this } }", "VKS001", "self"),
                ("class A {\nlet x = 1\nfn x() { }\n}", "VKS002", ""), ("class A {\nlet x = 1\nlet x = 1\n}", "VKS002", ""),
                ("class A { fn f() { self = 1 } }", "VKS006", ""), ("class A { fn f() { self.f = 1 } }", "VKS006", ""),
                ("class A { }\nA = 1", "VKS006", "class"), ("class A { }\nclass A { }", "VKS002", "")):
            with self.subTest(source):
                self.assert_error(source, code, words)

    def test_error_can_be_caught(self):
        self.assertEqual(self.after('try { e.hit("a") } catch error { echo(error.code) }\necho(e.health)'), ["VKR002", "3"])


FAMILY = """
class Enemy {
    let health = 1
    let half = self.health / 2
    fn init(x) { self.x = x }
    fn hit(n) {
        self.health -= n
        self.after()
    }
    fn after() { echo("enemy", self.health) }
}
"""


class ExtendsTests(unittest.TestCase):
    def after(self, source):
        return output_of(FAMILY + source).splitlines()

    def assert_error(self, source, code, words=""):
        errors = run(source)[1]
        self.assertEqual([error.code for error in errors], [code], source)
        self.assertIn(words, f"{errors[0].message} {errors[0].hint}")

    def test_gets_everything(self):
        self.assertEqual(self.after('class Bat extends Enemy { }\nlet b = Bat(4)\nb.hit(1)\necho(b, type(b), b.hit)'),
                         ["enemy 0", "Bat {health: 0, half: 0.5, x: 4} Bat <fn Enemy.hit>"])

    def test_replacing(self):
        self.assertEqual(self.after("""
class Boss extends Enemy {
    let health = 10
    let rage = self.health * 2 + self.half
    fn after() { echo("boss", self.health) }
}
let b = Boss(4)
b.hit(1)
echo(b)
Enemy(1).hit(1)"""), ["boss 9", "Boss {health: 9, half: 0.5, rage: 20.5, x: 4}", "enemy 0"])

    def test_super(self):
        """Through three classes, from an inner function, and as a value."""
        self.assertEqual(self.after("""
class Boss extends Enemy {
    fn init(x, name) {
        super.init(x)
        self.name = name
    }
    fn hit(n) {
        echo("boss")
        fn later() { super.hit(n) }
        later()
    }
}
class King extends Boss {
    fn hit(n) {
        echo("king")
        let above = super.hit
        above(n * 2)
    }
}
let k = King(3, "Bob")
k.hit(1)
echo(k)"""), ["king", "boss", "enemy -1", 'King {health: -1, half: 0.5, x: 3, name: "Bob"}'])

    def test_order_in_the_file_does_not_matter(self):
        self.assertEqual(output_of("""
class C extends B { fn f() { return super.f() + "c" } }
class B extends A { fn f() { return super.f() + "b" } }
class A { fn f() { return "a" } }
echo(C().f())"""), "abc\n")

    def test_inside_functions(self):
        self.assertEqual(output_of("""
class A { fn f() { return 1 } }
fn make(n) {
    class B extends A { fn f() { return super.f() + n } }
    return B
}
let two = make(2)
let three = make(3)
echo(two().f(), three().f())"""), "3 4\n")

    def test_errors_before_running(self):
        for source, code, words in (
                ("class A extends A { }", "VKS013", "itself"), ("class A extends echo { }", "VKS013", "built-in"),
                ("let x = 1\nclass A extends x { }", "VKS013", "variable"),
                ("class Enemy { }\nclass B extends Enmy { fn f() { return self.q } }", "VKS001", "'Enemy'"),
                ("super.f()", "VKS014", ""), ("class A { fn f() { super.f() } }", "VKS014", "extends"),
                ("class A { let v = 1 }\nclass B extends A { fn f() { return super.v } }", "VKS014", "self.v"),
                ("class A { }\nclass B extends A { fn init() { super.init() } }", "VKS014", "no init"),
                ("class A { fn go() { } }\nclass B extends A { fn f() { super.goo() } }", "VKS014", "super.go"),
                ("class A { fn go() { } }\nclass B extends A { let go = 1 }", "VKS002", "'A'"),
                ("class A { let go = 1 }\nclass B extends A { fn go() { } }", "VKS002", "'A'"),
                ("class A { fn go() { } }\nclass B extends A { fn f() { self.go = 1 } }", "VKS006", ""),
                ("class A { }\nclass B extends A { fn f() { return self.x } }", "VKS012", "let x")):
            with self.subTest(source):
                self.assert_error(source, code, words)
        self.assertEqual(codes("class D extends A { }\nclass A extends B { }\nclass B extends C { }\nclass C extends A { }"),
                         ["VKS013"])

    def test_errors_while_running(self):
        self.assert_error(FAMILY + "class B extends Enemy { fn init() { } }\nB().x", "VKR013", "super.init")
        self.assert_error(FAMILY + "class B extends Enemy { }\nB()", "VKR005", "B()")
        self.assert_error(FAMILY + "class B extends Enemy { fn init() { super.init() } }\nB()", "VKR005", "Enemy.init()")
        self.assert_error("class A { fn f() { self.f() } }\nclass B extends A { fn f() { super.f() } }\nB().f()", "VKR008")


class ImportedClassTests(FolderTestCase):
    def test_extends(self):
        self.write(shapes="let made = 0\nclass Box {\nfn init(w) {\nself.w = w\nmade += 1\n}\nfn area() { return self.w * self.w }\n}")
        self.assertEqual(output_of("""import shapes
class Cube extends shapes.Box { fn area() { return super.area() * 6 } }
echo(Cube(2).area(), shapes.made)""", folder=self.folder), "24 1\n")
        self.assertEqual(codes("import shapes\nclass A extends shapes.made { }", folder=self.folder), ["VKS013"])
        self.assertEqual(codes("import shapes\nclass A extends shapes { }", folder=self.folder), ["VKI005"])
        self.assertEqual(codes("import shapes\nclass A extends shapes.Bax { }", folder=self.folder), ["VKI004"])

    def test_import(self):
        self.write(shapes="let made = 0\nclass Box {\nfn init(w) {\nself.w = w\nmade += 1\n}\nfn area() { return self.w * self.w }\n}")
        self.assertEqual(output_of("import shapes\nlet b = shapes.Box(3)\necho(b.area(), shapes.made, b)", folder=self.folder),
                         "9 1 Box {w: 3}\n")
        self.assertEqual(codes("import shapes\nshapes.Box = 1", folder=self.folder), ["VKI005"])

    def test_save_refuses_objects(self):
        self.assertEqual(codes('class A { }\nsave("a.save", A())', folder=self.folder), ["VKR006"])


if __name__ == "__main__":
    unittest.main()

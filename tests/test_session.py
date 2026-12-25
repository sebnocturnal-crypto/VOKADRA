import unittest

from vokadra.session import Session


class EntryStateTests(unittest.TestCase):
    def test_failed_entry_restores_bindings_and_closures(self):
        session = Session(write=lambda _: None)
        self.assertEqual(session.enter("let x = 5\nfn get() { return x }\n")[1], [])
        _, errors = session.enter("let x = 1\necho(1 / 0)\n")
        self.assertEqual([error.code for error in errors], ["VKR001"])
        self.assertEqual(session.enter("get()\n")[0], 5)

        _, errors = session.enter("let y = 2\necho(1 / 0)\n")
        self.assertEqual([error.code for error in errors], ["VKR001"])
        self.assertEqual(session.enter("y\n")[1][0].code, "VKS001")

    def test_failed_entry_restores_window_mode(self):
        session = Session(write=lambda _: None)
        self.assertEqual(session.enter("window(10, 10)\n")[1][0].code, "VKR015")
        self.assertEqual(session.enter("fn draw(x) { echo(x) }\n")[1], [])


if __name__ == "__main__":
    unittest.main()

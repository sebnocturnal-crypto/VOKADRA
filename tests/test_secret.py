import io
import unittest
from unittest import mock

from vokadra import secret


class KeyPromptTests(unittest.TestCase):
    def read(self, keys, copied=""):
        """Returns (what was entered, what was shown)."""
        shown = io.StringIO()
        with mock.patch("sys.stdout", shown):
            key = secret._read("Key: ", iter(keys).__next__, lambda: copied)
        return key, shown.getvalue()

    def test_typing(self):
        self.assertEqual(self.read("abx\bc\r"), ("abc", "Key: ***\b \b*\n"))
        self.assertEqual(self.read("\b\r"), ("", "Key: \n"))

    def test_pasting(self):
        self.assertEqual(self.read("\x16\r", " AIza-1\r\n"), ("AIza-1", "Key: ******\n"))
        self.assertEqual(self.read("\xe0R\r", "ab"), ("ab", "Key: **\n"))
        self.assertEqual(self.read("\x16\r"), ("", "Key: \n"))

    def test_other_keys(self):
        self.assertEqual(self.read("\xe0Ha\x00;\x1b\r")[0], "a")
        with self.assertRaises(KeyboardInterrupt):
            self.read("a\x03")
        with self.assertRaises(EOFError):
            self.read("\x1a")


if __name__ == "__main__":
    unittest.main()

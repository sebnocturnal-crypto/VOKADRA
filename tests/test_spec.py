"""Keeps the written specification and the interpreter in agreement."""

import re
import unittest
from pathlib import Path

from vokadra.ai import AI
from vokadra.builtins import make_builtins
from vokadra.files import Files
from vokadra.graphics import COLORS, KEYS, Graphics
from vokadra.teach import Teacher

from helpers import FolderTestCase, output_of, play, run

ROOT = Path(__file__).parent.parent
SPEC = (ROOT / "docs" / "LANGUAGE_SPEC.md").read_text(encoding="utf-8")


class SpecTests(FolderTestCase):
    def test_examples(self):
        examples = re.findall(r"```vokadra\n(.*?)```\n```output\n(.*?)```", SPEC, re.DOTALL)
        self.assertEqual(len(examples), SPEC.count("```vokadra\n"))
        for source, expected in examples:
            with self.subTest(source=source):
                self.assertEqual(output_of(source, folder=self.folder), expected)

    def test_builtins_are_all_documented(self):
        for title, builtins in {
            "10. Built-in functions": {**make_builtins(None, None), **Files().builtins()}, "11. Games": Graphics().builtins(),
            "12. The internet and AI": {
                "fetch", *AI(None, None, None).builtins(), *Teacher(None, None, None, None, None).builtins()},
        }.items():
            section = SPEC.split("## " + title)[1].split("\n## ")[0]
            documented = set(re.findall(r"^\| `(\w+)\(", section, re.MULTILINE))
            self.assertEqual(documented, set(builtins))

    def test_games(self):
        self.assertIn("\n`" + " ".join(COLORS) + "`\n", SPEC)
        self.assertIn("\n`" + " ".join(key for key in KEYS if len(key) > 1) + "`\n", SPEC)
        sample = re.search(r"```vokadra-game\n(.*?)```", SPEC, re.DOTALL)[1]
        self.assertEqual(play(sample, {0: "+right"}, frames=3).errors, [])
        sample = "window(9, 9)\n" + re.search(r"```vokadra-window\n(.*?)```", SPEC, re.DOTALL)[1]
        game = play(sample, {1: "+enter"}, each_frame=lambda g: g.type("x") if g.frame == 0 else None)
        self.assertEqual((game.output, game.errors), ("x\n", []))

        sample = "window(300, 300)\n" + re.search(r"```vokadra-sprite\n(.*?)```", SPEC, re.DOTALL)[1]
        self.assertEqual(play(sample, frames=80, folder=ROOT / "examples" / "space_battle").errors, [])

    def test_import(self):
        self.write(shapes=re.search(r"```vokadra-file\n(.*?)```", SPEC, re.DOTALL)[1])
        sample = re.search(r"```vokadra-import\n(.*?)```", SPEC, re.DOTALL)[1]
        self.assertEqual(output_of(sample, folder=self.folder), "15 4\n")

    def test_example_programs(self):
        for path in sorted((ROOT / "examples").glob("*.vkd")):
            if path.stem in ("guess", "adventure", "pong", "snake", "space_battle", "weather",
                             "chatbot", "teach_a_robot"):  # these have their own tests
                continue
            with self.subTest(path=path.name):
                output, errors = run(path.read_text(encoding="utf-8"))
                self.assertEqual(errors, [])
                self.assertTrue(output)

    def test_error_codes(self):
        code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "vokadra").glob("*.py"))
        pattern = r"VK[LPSRI]\d{3}"
        self.assertEqual(set(re.findall(pattern, SPEC)), set(re.findall(pattern, code)))

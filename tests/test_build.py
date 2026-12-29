"""`vokadra build`: bundling a program into one executable."""

import unittest
from pathlib import Path
from unittest import mock

from helpers import FolderTestCase

from vokadra.build import build_executable, program_files


class BuildTests(FolderTestCase):
    def test_program_files_skips_caches_and_output(self):
        self.write(game='echo("hi")', helper="let n = 1")
        (self.folder / "__pycache__").mkdir()
        (self.folder / "__pycache__" / "x.pyc").write_bytes(b"x")
        output = self.folder / "game"
        output.write_bytes(b"old")
        names = [p.name for p in program_files(self.folder, output)]
        self.assertEqual(names, ["game.vkd", "helper.vkd"])

    def test_refuses_non_vkd_and_missing(self):
        _path, problem = build_executable(self.folder / "game.txt")
        self.assertIn("not a .vkd", problem)
        _path, problem = build_executable(self.folder / "nope.vkd")
        self.assertIn("no file", problem)

    def test_missing_pyinstaller_is_a_kind_error(self):
        self.write(game='echo("hi")')
        with mock.patch("vokadra.build.shutil.which", return_value=None), \
                mock.patch("vokadra.build._pyinstaller_missing", return_value=True):
            _path, problem = build_executable(self.folder / "game.vkd")
        self.assertIn("pip install pyinstaller", problem)

    def test_build_command_bundles_program_folder(self):
        self.write(game="import helper\necho(helper.n)", helper="let n = 42")
        seen = {}

        def fake_run(command, capture_output, text):
            seen["command"] = command
            dist = Path(command[command.index("--distpath") + 1])
            name = command[command.index("--name") + 1]
            (dist / name).write_bytes(b"exe")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch("vokadra.build.shutil.which", return_value="pyinstaller"):
            path, problem = build_executable(self.folder / "game.vkd",
                                             self.folder / "game", say=lambda *_: None,
                                             run=fake_run)
        self.assertIsNone(problem)
        self.assertTrue(path.is_file())
        joined = " ".join(seen["command"])
        self.assertIn("--onefile", joined)
        self.assertIn("game.vkd", joined)
        self.assertIn("helper.vkd", joined)
        self.assertIn("program", joined)


if __name__ == "__main__":
    unittest.main()

"""Compiles _core.pyx, which makes VOKADRA programs run several times faster.

    python core/build.py                        for this computer and this Python
    python core/build.py windows <folder>...    for 64-bit Windows, on any computer

This needs `pip install cython`, and a C compiler or `pip install ziglang`. For Windows it
needs ziglang, and a folder for each Python version. Those come from https://www.nuget.org/packages/python:
unpack the .nupkg file as a zip, and give its `tools` folder.
"""

import hashlib
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

HERE = Path(__file__).parent
PACKAGE = HERE.parent / "src" / "vokadra"
ZIG = [sys.executable, "-m", "ziglang", "cc"]


def main(arguments):
    version = re.search(r'__version__ = "(.+)"', (PACKAGE / "__init__.py").read_text(encoding="utf-8"))[1]
    source = HERE / "build" / "_core.c"
    source.parent.mkdir(exist_ok=True)
    subprocess.run([sys.executable, "-m", "cython", "-3", HERE / "_core.pyx", "-o", source, "--module-name",
                    "vokadra._core"], check=True)
    # Integers wrap around and pointers may alias in Python's own headers, as in Python's own build.
    common = ["-shared", "-O2", "-fwrapv", "-fno-strict-aliasing", "-DNDEBUG", f'-DVK_VERSION="{version}"', f'-DVK_SOURCE="{fingerprint()}"',
              f"-I{HERE}", str(source)]
    if arguments[:1] == ["windows"]:
        for folder in map(Path, arguments[1:]):
            library = next(path for path in (folder / "libs").iterdir() if re.fullmatch(r"python3\d+\.lib", path.name))
            digits = library.stem.removeprefix("python")
            target = PACKAGE / f"_core.cp{digits}-win_amd64.pyd"
            # Python's headers expect Microsoft's compiler to say that this is 64-bit Windows.
            compile_with([*ZIG, "-target", "x86_64-windows-gnu", "-s", "-w", "-DMS_WIN64"], common,
                         [f"-I{folder / 'include'}", str(library), "-o", str(target)])
            for extra in (target.with_suffix(".pdb"), target.with_suffix(".lib"), PACKAGE / "_core.lib"):
                extra.unlink(missing_ok=True)
        return
    target = PACKAGE / ("_core" + sysconfig.get_config_var("EXT_SUFFIX"))
    compiler = shlex.split(sysconfig.get_config_var("CC") or "cc")
    if not shutil.which(compiler[0]):
        compiler = ZIG
    compile_with(compiler, common, ["-fPIC", *(["-undefined", "dynamic_lookup"] if sys.platform == "darwin" else []), f"-I{sysconfig.get_path('include')}", "-o", str(target)])


def fingerprint():
    """Changes whenever the files that the core is made from do."""
    text = "".join((HERE / name).read_text(encoding="utf-8") for name in ("_core.pyx", "helpers.h"))
    return "source-" + hashlib.sha256(text.encode()).hexdigest()[:16]


def compile_with(compiler, common, own):
    subprocess.run([*compiler, *common, *own], check=True)
    print("made", Path(own[-1]).name)


if __name__ == "__main__":
    main(sys.argv[1:])

"""`vokadra teach`: gets what teach() needs. Kept apart from VOKADRA itself, so updates do not remove it."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile

from .teach import MODEL, tools_are_ready, tools_folder, tools_id
from .values import OperationError


def Web():  # noqa: N802 - stands in for vokadra.web.Web until it is needed
    """A web client, made by importing the module that holds it. `vokadra teach` runs it at
    once, and it must not cost anything for the rest of VOKADRA: these are the modules that
    take most of the start."""
    from .web import Web as _Web

    return _Web()


def start_teacher(folder):
    from .teach import start_teacher as _start

    return _start(folder)


def end(process):
    from .teach import end as _end

    _end(process)


def exchange(process, request):
    from .teach import exchange as _exchange

    yield from _exchange(process, request)


def tools_environment(folder):
    from .teach import tools_environment as _environment

    return _environment(folder)

# Exact versions, so that everyone gets what was tested.
PACKAGES = ("torch==2.16.0", "tokenizers==0.23.3", "safetensors==0.8.0", "numpy>=2.1")
TORCH_WITHOUT_GRAPHICS_CARD = "https://download.pytorch.org/whl/cpu"  # much smaller on Linux

MODEL_ADDRESS = f"https://huggingface.co/Qwen/{MODEL}/resolve/7ae557604adf67be50417f59c2c2f167def9a775/"
MODEL_FILES = {  # name: (bytes, SHA-256)
    "config.json": (659, "18e18afcaccafade98daf13a54092927904649e1dd4eba8299ab717d5d94ff45"),
    "tokenizer.json": (7_031_645, "c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539"),
    "model.safetensors": (988_097_824, "fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe"),
}
SPACE = 3_000_000_000  # bytes, including room to unpack


def model_download():
    """How many bytes the small AI itself is, in total and in a form worth reading."""
    total = sum(size for size, _ in MODEL_FILES.values())
    return total, f"{total / 1_000_000:.0f} MB"

# PyTorch needs newer versions of these parts of Windows than many PCs have. They are Microsoft's own files, signed
# by Microsoft, from a package that holds them. They go next to PyTorch, so nothing else on the PC changes.
WINDOWS_PARTS = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll", "vcruntime140_threads.dll")
WINDOWS_PARTS_ADDRESS = ("https://files.pythonhosted.org/packages/c2/6e/7ba5696e9d8c1bcb01352f06e441497c308e84f75aba"
                         "598400646ab31ca7/msvc_runtime-14.51.36231-cp313-cp313-win_amd64.whl")
WINDOWS_PARTS_FILE = (2_052_033, "f3c3ac4f733a774f6ae209567e533bfde6f72dc1c10977733bfe09ce01e5b624")

RUNTIME_ADDRESS = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


class Stop(Exception):
    """Setup cannot continue. Holds what to tell the user."""


def setup():
    """Download what is missing, and try it. Returns whether it worked."""
    folder = tools_folder()
    if tools_are_ready(folder):
        print("This PC is ready to teach an AI. Try teach_a_robot.vkd in the examples folder.")
        return True
    _, size = model_download()
    print("This gets what VOKADRA needs to teach an AI from your own examples:\n\n"
          "  - PyTorch, the tool that does the teaching\n"
          f"  - {MODEL}, a small AI to start from (made by Alibaba, free to use)\n\n"
          f"It downloads about 1.2 GB, once: PyTorch, plus the small AI itself ({size}).\n"
          "It needs 3 GB of free space while it sets up. After that, teaching works without\n"
          "the internet, and your examples never leave this PC.\n\n"
          "If it stops partway, run `vokadra teach` again: the small AI's download continues\n"
          "where it left off, and PyTorch stays in a cache on this PC, so nothing is fetched\n"
          "twice. You do not need this at all to use ask() with an AI service instead.\n")
    try:
        if sys.maxsize < 2**32 or platform.machine().lower() not in ("amd64", "x86_64", "arm64", "aarch64"):
            raise Stop("PyTorch does not work with the kind of Python on this PC.")
        folder.mkdir(parents=True, exist_ok=True)
        if not _model_is_complete(folder / "model") and shutil.disk_usage(folder).free < SPACE:
            raise Stop(f"There is not enough free space. It needs {SPACE / 1e9:.1f} GB while it is setting up.")
        print("1 of 3: Getting PyTorch. This can take a few minutes...", flush=True)
        _get_tools(folder)
        print("\n2 of 3: Getting the small AI...", flush=True)
        _get_model(folder / "model")
        print("\n3 of 3: Trying it...", flush=True)
        _try(folder)
        (folder / "ready.txt").write_text(tools_id(), encoding="utf-8")
        print("\nDONE. Now try teach_a_robot.vkd in the examples folder.")
        return True
    except Stop as stop:
        print(f"\n{stop}")
    except OperationError as error:
        print(f"\n{error.message}" + (f"\n{error.hint}" if error.hint else ""))
    except OSError as error:
        print(f"\nA file could not be saved: {error.strerror or error}.")
    print("\nIt is not ready yet. Run vokadra teach to try again. It continues where it stopped.")
    return False


def _get_tools(folder):
    tools = folder / "tools"
    done = tools / "complete.txt"
    wanted = " ".join((*PACKAGES, WINDOWS_PARTS_FILE[1], tools_id()))
    if done.is_file() and done.read_text(encoding="utf-8") == wanted:
        print("  Already here.")
        return
    shutil.rmtree(tools, ignore_errors=True)  # half an installation, or one for another version of Python
    # A cache of its own, kept after a failure: stopping partway through PyTorch used to mean
    # downloading the whole thing again, because --no-cache-dir threw the wheels away.
    cache = folder / "pip-cache"
    cache.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
               "--cache-dir", str(cache),
               "--only-binary", ":all:", "--quiet", "--progress-bar", "on", "--target", str(tools), *PACKAGES]
    if sys.platform == "linux":
        command += "--extra-index-url", TORCH_WITHOUT_GRAPHICS_CARD
    # Unpack next to where it goes, because the usual place for temporary files can be small.
    temporary = folder / "temp"
    temporary.mkdir(exist_ok=True)
    places = dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(temporary))
    try:
        result = subprocess.run(command, env={**os.environ, **places}, check=False)
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
    if result.returncode:
        raise Stop("PyTorch could not be installed. Check your internet connection and free space.")
    if sys.platform == "win32" and platform.machine().lower() == "amd64":
        _add_windows_parts(tools / "torch" / "lib")
    done.write_text(wanted, encoding="utf-8")


def _add_windows_parts(folder):
    package = folder / "parts.zip"
    _get_file(Web(), WINDOWS_PARTS_ADDRESS, package, *WINDOWS_PARTS_FILE)
    with zipfile.ZipFile(package) as files:
        for name in files.namelist():
            place, _, part = name.rpartition("/")
            if place.endswith("/Scripts") and part in WINDOWS_PARTS:
                (folder / part).write_bytes(files.read(name))
    package.unlink()


def _model_is_complete(folder):
    return all(_right_file(folder / name, size, wanted) for name, (size, wanted) in MODEL_FILES.items())


def _right_file(path, size, wanted):
    # Size alone is not enough: a file of the right size with wrong contents would be
    # trusted, and then fail inside the teacher with a confusing message.
    if not path.is_file() or path.stat().st_size != size:
        return False
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == wanted


def _get_model(folder):
    folder.mkdir(exist_ok=True)
    web = Web()
    total = sum(size for size, _ in MODEL_FILES.values())
    before = 0
    for name, (size, wanted) in MODEL_FILES.items():
        path = folder / name
        if not _right_file(path, size, wanted):
            _get_file(web, MODEL_ADDRESS + name, path, size, wanted,
                      lambda have, before=before: print(f"\r  {100 * (before + have) // total}%", end="", flush=True))
        before += size
    print("\r  100%")


def _get_file(web, address, path, size, wanted, show=lambda have: None):
    """Download a file and check that it is the right one."""
    part = path.with_name(path.name + ".part")
    for _ in range(20):  # a connection can drop during a long download
        if _download(web, address, part, size, show):
            break
        time.sleep(2)
    else:
        raise Stop("The connection kept failing. Check your internet connection.")
    with open(part, "rb") as file:
        right = hashlib.file_digest(file, "sha256").hexdigest() == wanted
    if not right:
        part.unlink()
        raise Stop(f"{path.name} was damaged during the download.")
    part.replace(path)


def _download(web, address, part, size, show):
    """Continue a download. Returns whether it is complete."""
    import http.client  # only a download needs this, and it is one of the slowest imports

    have = part.stat().st_size if part.is_file() else 0
    if have >= size:
        return True
    try:
        response = web.open(address, "GET", {"Range": f"bytes={have}-"} if have else {}, None, 60)
    except OperationError:
        return False
    with response:
        if response.status != 206:
            have = 0  # it is sending the whole file
        shown = have
        with open(part, "ab" if have else "wb") as file:
            while have < size:
                try:
                    chunk = response.read(1 << 18)
                except (OSError, http.client.HTTPException):
                    return False
                if not chunk:
                    return False
                file.write(chunk)
                have += len(chunk)
                if have - shown > 5_000_000:
                    shown = have
                    show(have)
    return True


def _try(folder):
    """Let the small AI say something, without anything taught."""
    process = start_teacher(folder)
    try:
        hello = {"file": None, "messages": [{"role": "user", "content": "Say hello in one short, friendly sentence."}]}
        said = "".join(reply.get("piece", "") for reply in Web().in_background(lambda: exchange(process, hello)))
    except OperationError as error:
        raise Stop(_why_it_failed(folder) or f"{error.message} {error.hint}") from None
    finally:
        end(process)
    print(f"  The small AI says: {said.strip()}")


def _why_it_failed(folder):
    """What Python says if PyTorch does not even start, or None."""
    test = subprocess.run([sys.executable, "-P", "-c", "import torch, tokenizers, safetensors.torch"], check=False,
                          env=tools_environment(folder), capture_output=True, encoding="utf-8", errors="replace")
    if not test.returncode:
        return None
    said = " ".join(test.stderr.strip().splitlines()[-1:])[:300]
    if sys.platform == "win32":
        return ("PyTorch does not start on this PC. It may need a free part of Windows from Microsoft.\n"
                f"Get it here, install it, then run vokadra teach again:\n\n  {RUNTIME_ADDRESS}\n\nIt said: {said}")
    return f"PyTorch does not start on this PC. It said: {said}"

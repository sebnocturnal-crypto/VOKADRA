"""Colors for .vkd files in Visual Studio Code. The extension itself is in the vscode_extension folder.

Used by windows.py. VS Code only accepts extensions as .vsix files, which are zip files.
"""

import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from . import __version__

EXTENSION = Path(__file__).with_name("vscode_extension")
NAME = "vokadra.vokadra"  # publisher and name, as in package.json

CONTENT_TYPES = """\
<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="json" ContentType="application/json"/>
<Default Extension="md" ContentType="text/markdown"/>
<Default Extension="png" ContentType="image/png"/>
<Default Extension="vsixmanifest" ContentType="text/xml"/>
</Types>
"""
MANIFEST = """\
<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
<Metadata>
<Identity Language="en-US" Id="vokadra" Version="{version}" Publisher="vokadra"/>
<DisplayName>VOKADRA</DisplayName>
<Description xml:space="preserve">Colors for VOKADRA programs (.vkd files).</Description>
<Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="^1.75.0"/></Properties>
</Metadata>
<Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
<Dependencies/>
<Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>
"""


def find():
    """VS Code's command line program, or None if it is not on this PC."""
    if os.name != "nt":
        found = shutil.which("code")
        return Path(found) if found else None
    places = [rf"{os.environ.get('LOCALAPPDATA')}\Programs\Microsoft VS Code\bin\code.cmd",
              rf"{os.environ.get('ProgramFiles')}\Microsoft VS Code\bin\code.cmd", shutil.which("code.cmd")]
    return next((Path(place) for place in places if place and Path(place).is_file()), None)


def pack(path):
    """Make the .vsix file."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
        file.writestr("[Content_Types].xml", CONTENT_TYPES)
        file.writestr("extension.vsixmanifest", MANIFEST.format(version=escape(__version__)))
        for part in sorted(EXTENSION.iterdir()):
            file.write(part, f"extension/{part.name}")


def install(code):
    """Add the colors to VS Code. Returns whether that worked."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        package = Path(folder) / "vokadra.vsix"
        pack(package)
        return _run(code, "--install-extension", str(package), "--force")


def uninstall(code):
    return _run(code, "--uninstall-extension", NAME)


def _run(code, *arguments):
    try:
        done = subprocess.run([str(code), *arguments], stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                                check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0

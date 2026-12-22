"""Check release inputs and negative signing paths without any signing keys."""
from importlib import metadata
import os
from pathlib import Path
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest

from tools.build_windows import leave_out_unused, licence_files, write_manifest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("suffix", ["", "-dev", "-build"])
def test_locks_have_exact_versions_and_sha256(suffix):
    text = (ROOT / f"requirements{suffix}.txt").read_text(encoding="utf-8")
    entries = [line for line in text.replace("\\\n", " ").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert entries
    for line in entries:
        assert re.match(r"^[\w.-]+==[\w.]+(?:\s|$)", line)
        assert re.search(r"--hash=sha256:[a-f0-9]{64}\b", line)
        name = line.split("==")[0].lower()
        assert name not in {"flask", "playwright"}
        if not suffix:
            assert name not in {"pyslope", "pytest", "pyinstaller", "django"}


def test_manifest_encodes_identity(tmp_path):
    publisher = "CN=Design & Review"
    write_manifest(tmp_path, publisher, "3.0.0.1")
    root = ET.parse(tmp_path / "AppxManifest.xml")
    identity = root.find("{*}Identity")
    assert identity.get("Publisher") == publisher
    assert identity.get("Version") == "3.0.0.1"
    assert root.find(".//{*}Application").get("Executable") == "GeoDesignApp.exe"


def test_every_runtime_package_has_a_notice():
    lock = dict(re.findall(r"^([\w.-]+)==([\w.]+)", (ROOT / "requirements.txt").read_text(encoding="utf-8"), re.M))
    text = (ROOT / "docs" / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    missing = [name for name in lock if name.lower() not in text.lower()]
    assert not missing, "Read the licence, then add it to docs/THIRD_PARTY_NOTICES.md"
    assert lock["pyside6-essentials"] == lock["shiboken6"]
    assert f"Qt for Python {lock['shiboken6']}**" in text and f"PySide6-{lock['shiboken6']}-src" in text
    assert f"qtbase-everywhere-src-{lock['shiboken6']}.tar.xz" in text and f"lxml-{lock['lxml']})" in text
    for link in re.findall(r"\]\((licenses/[^)]+|\.\./\w+)\)", text):
        assert (ROOT / "docs" / link).exists(), link


def test_licence_texts_are_complete():
    """GitHub recognises only an unchanged licence. The LGPL needs its own text and the GPL text."""
    mit = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert mit.startswith("MIT License") and mit.rstrip().endswith("SOFTWARE.") and "DISCLAIMER" not in mit
    folder = ROOT / "docs" / "licenses"
    for name, start, end in (("LGPL-3.0", "GNU LESSER GENERAL PUBLIC LICENSE", "for the\nLibrary."),
                             ("GPL-3.0", "GNU GENERAL PUBLIC LICENSE", "why-not-lgpl.html>."),
                             ("LGPL-2.1", "GNU LESSER GENERAL PUBLIC LICENSE", "That's all there is to it!")):
        text = (folder / f"{name}.txt").read_text(encoding="utf-8").strip()
        assert text.startswith(start) and text.endswith(end), name


def test_every_licence_text_of_a_package_is_collected():
    """numpy keeps one as dragon4_LICENSE.txt, which a search for names that start with LICENSE misses."""
    dist = metadata.distribution("numpy")
    found = {item.as_posix() for item in licence_files(dist.files)}
    assert {f.as_posix() for f in dist.files if ".dist-info/licenses/" in f.as_posix()} <= found
    assert any(name.endswith("dragon4_LICENSE.txt") for name in found)
    assert not list(licence_files(f for f in metadata.files("shiboken6") if "Commercial" in f.name))


def test_package_leaves_out_files_with_extra_conditions(tmp_path):
    qt = tmp_path / "PySide6"
    (qt / "plugins" / "tls").mkdir(parents=True)
    for path in (qt / "Qt6Core.dll", qt / "opengl32sw.dll", qt / "plugins" / "tls" / "qopensslbackend.dll",
                 tmp_path / "libssl-3.dll", tmp_path / "libssl-3-x64.dll"):
        path.write_bytes(b"")
    leave_out_unused(tmp_path)
    assert sorted(p.name for p in tmp_path.rglob("*.dll")) == ["Qt6Core.dll", "libssl-3.dll"]
    (qt / "Qt6VirtualKeyboard.dll").write_bytes(b"")
    with pytest.raises(SystemExit, match="Qt6VirtualKeyboard.dll"):
        leave_out_unused(tmp_path)


def test_workflow_values_do_not_break_yaml():
    """GitHub runs no check at all when a plain value holds ': ' (it did on the Phase 5 commit)."""
    files = list((ROOT / ".github" / "workflows").glob("*.yml"))
    assert files
    for path in files:
        block = None
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            indent = len(line) - len(line.lstrip())
            if not line.strip() or line.lstrip().startswith("#") or (block is not None and indent > block):
                continue
            block = None
            assert "\t" not in line, f"{path.name}:{number}: tab"
            value = re.sub(r"^\s*(?:- )?[\w-]+:(?: |$)", "", line).split(" #")[0].strip()
            if value[:1] in ("|", ">"):
                block = indent
            elif value[:1] not in ("'", '"', "{", "[", "-"):
                assert ": " not in value and not value.endswith(":"), f"{path.name}:{number}: quote this value"


@pytest.mark.skipif(os.name != "nt", reason="Windows certificate store and SignTool only")
@pytest.mark.parametrize("url,message", [
    ("http://timestamp.invalid/", "approved HTTPS"),
    ("https://timestamp.invalid/", "No valid matching code-signing certificate"),
])
def test_signing_fails_closed_without_credentials(tmp_path, url, message):
    path = tmp_path / "GeoDesignApp-3.0.0.0-x64.unsigned.msix"
    path.write_bytes(b"not a real package")
    shell = shutil.which("pwsh.exe") or "powershell.exe"
    result = subprocess.run([shell, "-NoProfile", "-NonInteractive",
                             "-File", str(ROOT / "tools" / "sign_windows.ps1"),
                             "-Package", str(path), "-Thumbprint", "0" * 40, "-TimestampUrl", url],
                            capture_output=True, text=True, errors="replace", timeout=30)
    assert result.returncode != 0
    assert message in " ".join(re.sub(r"\x1b\[[0-9;]*m", "", result.stderr).split())
    assert path.read_bytes() == b"not a real package"
    assert list(tmp_path.iterdir()) == [path]

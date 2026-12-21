"""Check release inputs and negative signing paths without any signing keys."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest

from tools.build_windows import write_manifest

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

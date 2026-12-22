"""Build a Windows x64 review MSIX. Never sign, install or publish it here."""
from __future__ import annotations

import argparse
import hashlib
from importlib import metadata
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from xml.sax.saxutils import quoteattr

ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd=ROOT, timeout=600):
    print("Running", Path(args[0]).name, *args[1:3], flush=True)
    if Path(args[0]).name.lower() == "makeappx.exe":
        process = subprocess.run(args, cwd=cwd, timeout=timeout, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, errors="replace")
        if process.returncode:
            print("\n".join(line for line in process.stdout.splitlines() if "error" in line.lower())[-4000:])
        process.check_returncode()
    else:
        subprocess.run(args, cwd=cwd, check=True, timeout=timeout)


def check_environment():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 14) or sysconfig.get_platform() != "win-amd64":
        raise SystemExit("Use the isolated Windows x64 CPython 3.14 build environment.")
    if sys.prefix == sys.base_prefix:
        raise SystemExit("Build inside a clean virtual environment.")
    expected = {}
    for lock in ("requirements.txt", "requirements-build.txt"):
        text = (ROOT / lock).read_text(encoding="utf-8")
        for name, version, marker in re.findall(r"^([\w.-]+)==([^\s;]+)(.*)$", text, re.M):
            if "darwin" not in marker:
                expected[name] = version
    installed = {re.sub(r"[-_.]+", "-", d.name.lower()): d.version for d in metadata.distributions()}
    installed.pop("pip", None)
    mismatch = sorted(k for k in set(expected) | set(installed) if installed.get(k) != expected.get(k))
    if mismatch:
        raise SystemExit("Install only the runtime and build locks. Mismatch: " + ", ".join(mismatch))


def logos(folder):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPolygon

    folder.mkdir()
    for size in (44, 50, 150):
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(QColor("#173651"))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(size / 100, size / 100)
        painter.setPen(Qt.PenStyle.NoPen)
        for color, corners in (
            ("#62d9b8", [(10, 65), (32, 65), (64, 25), (90, 25), (90, 42), (10, 74)]),
            ("#faf6e9", [(10, 80), (90, 48), (90, 80)]),
        ):
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygon([QPoint(*p) for p in corners]))
        painter.end()
        if not image.save(str(folder / f"logo{size}.png")):
            raise RuntimeError("Could not create the application logos.")


def write_manifest(stage, publisher, version):
    manifest = f"""<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
 xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
 xmlns:uap10="http://schemas.microsoft.com/appx/manifest/uap/windows10/10"
 xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
 IgnorableNamespaces="uap uap10 rescap">
  <Identity Name="GeoDesignApp.Desktop" Publisher={quoteattr(publisher)}
            Version="{version}" ProcessorArchitecture="x64"/>
  <Properties>
    <DisplayName>GeoDesignApp</DisplayName>
    <PublisherDisplayName>DesignApp Contributors</PublisherDisplayName>
    <Logo>Assets\\logo50.png</Logo>
  </Properties>
  <Resources><Resource Language="en-US"/></Resources>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.19041.0" MaxVersionTested="10.0.26100.0"/>
  </Dependencies>
  <Applications>
    <Application Id="GeoDesignApp" Executable="GeoDesignApp.exe"
                 uap10:RuntimeBehavior="packagedClassicApp" uap10:TrustLevel="mediumIL">
      <uap:VisualElements DisplayName="GeoDesignApp" Description="Geotechnical calculations for review"
                         Square150x150Logo="Assets\\logo150.png" Square44x44Logo="Assets\\logo44.png"
                         BackgroundColor="#173651"/>
    </Application>
  </Applications>
  <Capabilities><rescap:Capability Name="runFullTrust"/></Capabilities>
</Package>
"""
    (stage / "AppxManifest.xml").write_text(manifest, encoding="utf-8")


QT_MODULES = {"Qt6Core.dll", "Qt6Gui.dll", "Qt6Network.dll", "Qt6Svg.dll", "Qt6Widgets.dll"}   # all LGPL
UNUSED = (
    "PySide6/opengl32sw.dll", "PySide6/translations", "PySide6/plugins/tls", "PySide6/plugins/networkinformation",
    *(f"PySide6/plugins/imageformats/{name}.dll" for name in ("qicns", "qtga", "qtiff", "qwbmp", "qwebp")),
    "libssl-3-x64.dll", "libcrypto-3-x64.dll", "lxml/isoschematron", "ucrtbase.dll", "api-ms-win-*.dll",
)


def leave_out_unused(internal):
    """Remove files that the app does not use and that carry extra licence conditions, then check what is left."""
    for pattern in UNUSED:
        for path in internal.glob(pattern):
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    extra = sorted({p.name for p in internal.rglob("Qt6*.dll")} - QT_MODULES)
    if extra:
        raise SystemExit("Check the licence of these Qt modules first, some are GPL only: " + ", ".join(extra))


def licence_files(files):
    """Licence texts of a package: everything in its licence folder, and files elsewhere that are named as one."""
    for item in files or []:
        if item.name == "LicenseRef-Qt-Commercial.txt":
            continue                                         # used under the LGPL instead
        if "licenses" in item.parts[1:2] or item.name.lower().startswith(("license", "licence", "copying", "notice")):
            yield item


def notices(stage):
    """Collect every licence text. See docs/THIRD_PARTY_NOTICES.md. Not a substitute for a legal review."""
    folder = stage / "Notices"
    folder.mkdir()
    shutil.copy2(ROOT / "LICENSE", folder / "GeoDesignApp.txt")
    shutil.copy2(ROOT / "DISCLAIMER.md", folder)
    shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", folder / "Python.txt")
    shutil.copy2(ROOT / "docs" / "THIRD_PARTY_NOTICES.md", folder)
    for path in (ROOT / "docs" / "licenses").glob("*.txt"):
        shutil.copy2(path, folder)
    shutil.copy2(ROOT / "docs" / "CALCULATION_BASIS.md", folder)
    for name in re.findall(r"^([\w.-]+)==", (ROOT / "requirements.txt").read_text(), re.M):
        dist = metadata.distribution(name)
        dest = folder / f"{name}-{dist.version}"
        dest.mkdir()
        for i, item in enumerate(licence_files(dist.files)):
            shutil.copyfile(dist.locate_file(item), dest / f"{i}-{item.name}")
        if not any(dest.iterdir()):
            dest.rmdir()
            if name not in ("pyside6-essentials", "shiboken6"):
                raise SystemExit(f"No licence text found for {name}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publisher", default="CN=GeoDesignApp Local Review")
    parser.add_argument("--version", default="3.0.0.0")
    parser.add_argument("--sdk", type=Path, help="Windows SDK x64 tools directory")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){3}", args.version) or any(
            int(part) > 65535 for part in args.version.split(".")):
        parser.error("Use a four-part numeric MSIX version.")
    check_environment()
    if args.sdk:
        makeappx = args.sdk.resolve() / "makeappx.exe"
    else:
        kits = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits" / "10" / "bin"
        makeappx = max(kits.glob("10.*/x64/makeappx.exe"), default=None)
    if not makeappx or not makeappx.is_file():
        parser.error("Install the Windows SDK or pass --sdk pointing to its x64 tools.")
    destination = ROOT / "dist" / f"GeoDesignApp-{args.version}-x64.unsigned.msix"
    destination.parent.mkdir(exist_ok=True)
    build_dir = ROOT / "build"
    build_dir.mkdir(exist_ok=True)
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(build_dir / "pyinstaller-cache")
    with TemporaryDirectory(dir=build_dir, prefix="windows-") as temp:
        work = Path(temp)
        stage = work / "dist" / "GeoDesignApp"
        run(sys.executable, "-m", "PyInstaller", "--onedir", "--windowed", "--noupx",
            "--log-level", "WARN", "--name", "GeoDesignApp", "--paths", ROOT,
            "--workpath", work / "work", "--specpath", work, "--distpath", stage.parent,
            "--add-data", f"{ROOT / 'data' / 'soil_library.json'}:data",
            "--add-data", f"{ROOT / 'data' / 'ec7.json'}:data",
            "--add-data", f"{ROOT / 'data' / 'standards' / 'ec7.json'}:data/standards",
            "--additional-hooks-dir", ROOT / "tools" / "hooks",
            "--hidden-import", "matplotlib.backends.backend_qtagg", ROOT / "desktop" / "app.py")
        leave_out_unused(stage / "_internal")
        logos(stage / "Assets")
        write_manifest(stage, args.publisher, args.version)
        notices(stage)
        package = work / "review.msix"
        run(makeappx, "pack", "/d", stage, "/p", package, "/h", "SHA256", "/no")
        unpacked = work / "unpacked"
        run(makeappx, "unpack", "/p", package, "/d", unpacked, "/no")
        run(unpacked / "GeoDesignApp.exe", "--smoke-test", cwd=work, timeout=120)
        os.replace(package, destination)
    with destination.open("rb") as stream:
        print(f"Unsigned review package: {destination}\nSHA256: {hashlib.file_digest(stream, 'sha256').hexdigest()}")


if __name__ == "__main__":
    main()

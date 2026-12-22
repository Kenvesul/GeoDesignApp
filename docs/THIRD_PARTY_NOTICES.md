# Third-party notices

GeoDesignApp is under the [MIT License](../LICENSE). It uses the software below, which keeps its own licences. The
source repository contains none of this software, only the licence texts in [licenses](licenses/). The Windows package
contains the software and puts all texts in its `Notices` folder.

## Qt and Qt for Python (LGPL)

GeoDesignApp uses **Qt 6.11.3** and **Qt for Python 6.11.3** (PySide6-Essentials, shiboken6) under the
**GNU Lesser General Public License, version 3**. Copyright (C) The Qt Company Ltd. and other contributors. They are
not modified. Licence texts: [LGPL 3.0](licenses/LGPL-3.0.txt), [GPL 3.0](licenses/GPL-3.0.txt) and the
[parts inside Qt](licenses/Qt-6.11-third-party.txt).

**Source code** of the versions used:

- [Qt base](https://download.qt.io/official_releases/qt/6.11/6.11.3/submodules/qtbase-everywhere-src-6.11.3.tar.xz) (Core, GUI, Network, Widgets)
- [Qt SVG](https://download.qt.io/official_releases/qt/6.11/6.11.3/submodules/qtsvg-everywhere-src-6.11.3.tar.xz)
- [Qt for Python and shiboken6](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.3-src/)

Whoever shares a package must make sure that this source stays available for as long as the package is offered.

**Using your own Qt.** You may change Qt and run GeoDesignApp with your version, and you may reverse engineer the
program to debug such changes. Qt is in separate DLL files. Either run the app from source with your build of PySide6,
or unpack the package (`makeappx unpack /p GeoDesignApp.msix /d folder`), replace the files in
`_internal/PySide6` and `_internal/shiboken6` with compatible ones, and start `GeoDesignApp.exe` in that folder. To
install the result, pack it again and sign it with your own certificate. No key of ours is needed.

## Other parts of the Windows package

| Component | Licence | Text in `Notices` |
|---|---|---|
| Python 3.14, with OpenSSL, bzip2, libffi, Zstandard, expat, zlib, libmpdec and others | PSF License 2.0; OpenSSL is Apache 2.0 | `Python.txt`, `Python-3.14-third-party.txt` |
| Microsoft Visual C++ runtime (`MSVCP140*.dll`, `VCRUNTIME140*.dll`) | Microsoft's conditions for distributable code | `Python.txt`, "Additional Conditions for this Windows binary build" |
| charset-normalizer | MIT | own folder |
| contourpy | BSD 3-Clause | own folder |
| cycler | BSD 3-Clause | own folder |
| fonttools | MIT | own folder |
| kiwisolver | BSD 3-Clause | own folder |
| lxml, with libxml2, libxslt, zlib and libiconv | BSD 3-Clause; libiconv is LGPL 2.1 | own folder, `LGPL-2.1.txt` |
| matplotlib, with its fonts, Qhull, FreeType and Anti-Grain Geometry | Matplotlib licence (PSF based) and others | own folder, `Matplotlib-and-others.txt` |
| numpy, with OpenBLAS, LAPACK, Dragon4 and the GCC runtime library | BSD 3-Clause, MIT and others; the GCC library is GPL 3.0 with an exception that allows any licence for the program | own folder |
| packaging | Apache 2.0 or BSD 2-Clause | own folder |
| pillow, with its image libraries | MIT-CMU and others | own folder |
| pyparsing | MIT | own folder |
| pypdf | BSD 3-Clause | own folder |
| python-dateutil | BSD 3-Clause, Apache 2.0 | own folder |
| python-docx | MIT | own folder |
| reportlab | BSD 3-Clause | own folder |
| typing-extensions | PSF License 2.0 | own folder |
| tzdata | Apache 2.0 | own folder |
| PyInstaller launcher | GPL 2.0 with an exception that allows any licence for the packaged program | not required |

This software is based in part on the work of the Independent JPEG Group. Portions of this software are copyright (C)
The FreeType Project (www.freetype.org). All rights reserved.

**libiconv** (LGPL 2.1 or later) is inside the lxml files. Source:
[libiconv 1.19](https://ftp.gnu.org/pub/gnu/libiconv/libiconv-1.19.tar.gz) and
[lxml 6.2.1](https://github.com/lxml/lxml/releases/tag/lxml-6.2.1), which has the build scripts. You may replace lxml
with your own build in the same way as Qt.

## Left out of the package on purpose

`tools/build_windows.py` removes files that the app does not use and that would add conditions: the Mesa graphics
driver, Qt's TLS and network plugins with OpenSSL copies from other programs on the build computer, the Qt Image
Formats plugins, Qt translations, lxml's Schematron files (some have no licence) and copies of Windows system files.
The build stops if a Qt module outside Core, GUI, Network, SVG and Widgets appears. Some others are GPL only.

## Not in the package

Test tools (pytest, pytest-qt, pytest-cov, PySlope and what they need) are installed from PyPI by developers. PySlope
(MIT) is used only for comparison.

## Before each release

A list of licences is not a legal review. Check the unpacked files against this page again after every change in
`requirements.txt`, and record who checked it.

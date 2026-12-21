# Third-party review checklist

This checklist is not a complete set of notices or permission to redistribute.
The Windows review build includes the application and Python license files,
and copies notice files found in the runtime wheels into versioned directories
under `Notices/`. Check what actually shipped against `requirements.txt`
and the unpacked package before approving any distribution.

| Component | Use | Review before release |
|---|---|---|
| Python | Interpreter and standard library | Python license and notices for embedded libraries |
| PySide6-Essentials, shiboken6, Qt | Desktop UI | Selected Qt terms, module and plugin licenses, bundled libraries, source and replacement requirements |
| NumPy | Numerical operations | Included native math libraries and runtimes |
| Matplotlib, Pillow | Plots and image handling | Fonts, rendering and image codecs |
| ReportLab, python-docx, lxml, pypdf | PDF and Word reports | Templates, fonts, native components and notices |
| PyInstaller | Application launcher | Bootloader and distribution terms |

Review the remaining transitive packages, OS runtime files and any new assets
individually. Preserve upstream copyright and license text, add any missing
notices and record the exact versions, sources and reviewer with the release.
A discovered license filename alone does not establish that a component is covered.

Test tools (including pytest, pytest-qt and PySlope) belong to the development
environment, not the Windows runtime. PySlope is used for independent comparison,
not as the application's solver.

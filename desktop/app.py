from __future__ import annotations

import sys
import os

from PySide6.QtWidgets import QApplication

from desktop.main_window import MainWindow
from desktop.theme import build_palette


def main() -> int:
    smoke_test = sys.argv[1:] == ["--smoke-test"]
    if smoke_test:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("DesignApp")
    app.setOrganizationName("DesignApp")
    app.setStyle("Fusion")
    app.setPalette(build_palette(dark=False))

    window = MainWindow(app)
    window.show()
    if smoke_test:
        from desktop.smoke import verify

        try:
            app.processEvents()
            verify(window)
        finally:
            window.hide()       # do not ask about unsaved changes
        return 0
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())


from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget


class ExportBar(QWidget):
    """Buttons that save the current result. extra: the label and action of one more button."""

    def __init__(self, on_pdf, on_docx, on_png, extra: tuple | None = None):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.buttons = []
        for label, action in [("Export PDF", on_pdf), ("Export DOCX", on_docx), ("Export PNG", on_png),
                              *([extra] if extra else [])]:
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, action=action: action())
            layout.addWidget(button)
            self.buttons.append(button)
        self.pdf_button, self.docx_button, self.png_button = self.buttons[:3]
        layout.addStretch(1)

    def set_enabled_state(self, enabled: bool) -> None:
        for button in self.buttons:
            button.setEnabled(enabled)

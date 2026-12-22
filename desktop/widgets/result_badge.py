from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from api import guards


class ResultBadge(QLabel):
    """High-contrast pass/fail/warning badge used across desktop pages."""

    def __init__(self, text: str = "Idle"):
        super().__init__(text)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumWidth(116)
        self.set_pass_state(None)

    def set_pass_state(self, passes: bool | None) -> None:
        if passes is None:
            self.setText("IDLE")
            self.setStyleSheet(
                "padding: 7px 14px; border-radius: 12px; "
                "background: #e2e8f0; color: #334155; font-weight: 700; font-size: 12px;"
            )
            return

        self.setText("PASS ✓" if passes else "FAIL ✗")
        bg = "#dcfce7" if passes else "#fee2e2"
        fg = "#166534" if passes else "#991b1b"
        border = "#86efac" if passes else "#fca5a5"
        self.setStyleSheet(
            f"padding: 7px 14px; border-radius: 12px; border: 1px solid {border}; "
            f"background: {bg}; color: {fg}; font-weight: 700; font-size: 12px;"
        )

    def set_status(self, status: str) -> None:
        """PASS and FAIL as before; NOT ASSESSED in amber."""
        if status != guards.NOT_ASSESSED:
            self.set_pass_state(status == guards.PASS)
            return
        self.setText(status)
        self.setStyleSheet(
            "padding: 7px 14px; border-radius: 12px; border: 1px solid #fbbf24; "
            "background: #fef3c7; color: #92400e; font-weight: 700; font-size: 12px;"
        )

    def set_running(self) -> None:
        self.setText("RUNNING…")
        self.setStyleSheet(
            "padding: 7px 14px; border-radius: 12px; border: 1px solid #93c5fd; "
            "background: #dbeafe; color: #1e40af; font-weight: 700; font-size: 12px;"
        )

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette


def build_palette(dark: bool) -> QPalette:
    """Return a clean light or dark QPalette for GeoDesignApp."""
    palette = QPalette()
    if not dark:
        palette.setColor(QPalette.Window, QColor("#f4f6f9"))
        palette.setColor(QPalette.WindowText, QColor("#0f172a"))
        palette.setColor(QPalette.Base, QColor("#ffffff"))
        palette.setColor(QPalette.AlternateBase, QColor("#f8fafc"))
        palette.setColor(QPalette.ToolTipBase, QColor("#0f172a"))
        palette.setColor(QPalette.ToolTipText, QColor("#f8fafc"))
        palette.setColor(QPalette.Text, QColor("#0f172a"))
        palette.setColor(QPalette.Button, QColor("#ffffff"))
        palette.setColor(QPalette.ButtonText, QColor("#0f172a"))
        palette.setColor(QPalette.Highlight, QColor("#0f766e"))
        palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        return palette

    palette.setColor(QPalette.Window, QColor("#111827"))
    palette.setColor(QPalette.WindowText, QColor("#f1f5f9"))
    palette.setColor(QPalette.Base, QColor("#1e293b"))
    palette.setColor(QPalette.AlternateBase, QColor("#172033"))
    palette.setColor(QPalette.ToolTipBase, QColor("#0f172a"))
    palette.setColor(QPalette.ToolTipText, QColor("#f1f5f9"))
    palette.setColor(QPalette.Text, QColor("#f1f5f9"))
    palette.setColor(QPalette.Button, QColor("#1e293b"))
    palette.setColor(QPalette.ButtonText, QColor("#f1f5f9"))
    palette.setColor(QPalette.Highlight, QColor("#14b8a6"))
    palette.setColor(QPalette.HighlightedText, QColor("#0f172a"))
    return palette


def build_stylesheet(dark: bool) -> str:
    """Return a cohesive engineering QSS stylesheet for light or dark mode."""
    if dark:
        bg = "#111827"
        surface = "#1e293b"
        surface_alt = "#172033"
        border = "#334155"
        text = "#f1f5f9"
        muted = "#94a3b8"
        accent = "#14b8a6"
        accent_hover = "#0d9488"
        accent_fg = "#042f2e"
        tab_bg = "#0f172a"
        input_bg = "#0f172a"
    else:
        bg = "#f4f6f9"
        surface = "#ffffff"
        surface_alt = "#f8fafc"
        border = "#cbd5e1"
        text = "#0f172a"
        muted = "#475569"
        accent = "#0f766e"
        accent_hover = "#115e59"
        accent_fg = "#ffffff"
        tab_bg = "#e2e8f0"
        input_bg = "#ffffff"

    return f"""
    QMainWindow, QWidget {{
        background-color: {bg};
        color: {text};
        font-family: "Segoe UI", "Inter", "Helvetica Neue", sans-serif;
        font-size: 13px;
    }}
    QMenuBar {{
        background-color: {surface};
        border-bottom: 1px solid {border};
        padding: 2px 6px;
    }}
    QMenuBar::item:selected {{
        background-color: {accent};
        color: {accent_fg};
        border-radius: 4px;
    }}
    QMenu {{
        background-color: {surface};
        border: 1px solid {border};
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 20px;
        border-radius: 4px;
    }}
    QMenu::item:selected {{
        background-color: {accent};
        color: {accent_fg};
    }}
    QTabWidget::pane {{
        border: 1px solid {border};
        border-radius: 6px;
        background-color: {bg};
        top: -1px;
    }}
    QTabBar::tab {{
        background-color: {tab_bg};
        color: {muted};
        padding: 9px 18px;
        margin-right: 2px;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        font-weight: 600;
    }}
    QTabBar::tab:selected {{
        background-color: {surface};
        color: {accent};
        border: 1px solid {border};
        border-bottom: 2px solid {accent};
    }}
    QTabBar::tab:hover:!selected {{
        color: {text};
    }}
    QGroupBox {{
        background-color: {surface};
        border: 1px solid {border};
        border-radius: 8px;
        margin-top: 12px;
        padding: 12px 10px 10px 10px;
        font-weight: 700;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 10px;
        padding: 0 6px;
        color: {accent};
    }}
    QFrame#dashboardCard, QFrame#metricCard {{
        background-color: {surface};
        border: 1px solid {border};
        border-radius: 10px;
    }}
    QLabel#pageTitle {{
        font-size: 20px;
        font-weight: 700;
        color: {text};
        background: transparent;
    }}
    QLabel#mutedLabel {{
        color: {muted};
        font-size: 12px;
        background: transparent;
    }}
    QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background-color: {input_bg};
        color: {text};
        border: 1px solid {border};
        border-radius: 5px;
        padding: 5px 8px;
        selection-background-color: {accent};
        selection-color: {accent_fg};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
        border: 1.5px solid {accent};
    }}
    QLineEdit[inputState="unusual"] {{
        border: 1.5px solid #d97706;
    }}
    QLineEdit[inputState="error"] {{
        border: 1.5px solid #dc2626;
    }}
    QPushButton {{
        background-color: {surface};
        color: {text};
        border: 1px solid {border};
        border-radius: 6px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        border-color: {accent};
        color: {accent};
    }}
    QPushButton:disabled {{
        color: {muted};
        border-color: {border};
        background-color: {surface_alt};
    }}
    QPushButton#primaryButton {{
        background-color: {accent};
        color: {accent_fg};
        border: 1px solid {accent};
        padding: 8px 18px;
        font-weight: 700;
    }}
    QPushButton#primaryButton:hover {{
        background-color: {accent_hover};
        border-color: {accent_hover};
        color: {accent_fg};
    }}
    QPushButton#primaryButton:disabled {{
        background-color: {border};
        border-color: {border};
        color: {muted};
    }}
    QTableWidget {{
        background-color: {surface};
        alternate-background-color: {surface_alt};
        color: {text};
        gridline-color: {border};
        border: 1px solid {border};
        border-radius: 6px;
    }}
    QHeaderView::section {{
        background-color: {surface_alt};
        color: {text};
        border: none;
        border-bottom: 1px solid {border};
        border-right: 1px solid {border};
        padding: 6px 8px;
        font-weight: 700;
    }}
    QScrollArea {{
        border: none;
        background-color: transparent;
    }}
    QStatusBar {{
        background-color: {surface};
        border-top: 1px solid {border};
        color: {muted};
    }}
    """

"""Edit the first-generation DA1 factors for one project."""
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout,
    QLabel, QLineEdit, QMessageBox, QTabWidget, QVBoxLayout, QWidget,
)

import api


class AnnexDialog(QDialog):
    def __init__(self, current=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("National Annex | First-generation DA1")
        self.resize(565, 490)
        layout = QVBoxLayout(self)
        self.selection = QComboBox()
        self.selection.addItem("EN recommended values", "EN")
        self.selection.addItem("T\u00fcrkiye (TR) | Project factors, not an official annex", "TR")
        self.selection.addItem("Other | Engineer-supplied National Annex", "PROJECT")
        layout.addWidget(self.selection)
        self.template = api.get_design_basis()
        self.profile = current
        scope = QLabel(
            "EN 1997-1:2004 DA1 only. M1, GEO favourable G, A2 G and non-pile R1 stay at 1. "
            "Enter the pile model factor on the pile page. The 2024 rules are not implemented."
        )
        scope.setWordWrap(True)
        layout.addWidget(scope)
        self.turkey_note = QLabel(
            "No official Turkish National Annex factors verified. Enter the project values and source. "
            "The EN column is for comparison only. Select TBDY 2018 separately on the slope page."
        )
        self.turkey_note.setWordWrap(True)
        layout.addWidget(self.turkey_note)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        identification = QWidget()
        form = QFormLayout(identification)
        self.fields = {}
        for key, label in (("name", "Annex or project ID"), ("edition", "Source edition"),
                           ("source", "Source and tables")):
            field = QLineEdit((current or {}).get(key, ""))
            field.setMaxLength(180)
            self.fields[key] = field
            form.addRow(label, field)
        self.tabs.addTab(identification, "Identification")
        self.values = {}
        self.project_columns = []
        self._factor_tab("Actions and strength", [
            ("a1_g", "A1 permanent G"), ("a1_q", "A1 variable Q"), ("a2_q", "A2 variable Q"),
            ("m2_phi", "M2 tan(phi)"), ("m2_c", "M2 cohesion c"), ("m2_cu", "M2 undrained cu"),
            ("equ_g_unfav", "EQU adverse G"), ("equ_g_fav", "EQU favourable G"), ("equ_q", "EQU variable Q"),
            ("equ_phi", "EQU tan(phi)"),
            ("hyd_g_dst", "HYD adverse G"), ("hyd_g_stb", "HYD favourable G"),
        ], current)
        for group in ("r1", "r4"):
            self._factor_tab("Piles " + group.upper(), [
                (f"{group}_{part}_{kind.lower()}", f"{kind} {part}")
                for kind in ("Driven", "Bored", "CFA") for part in ("base", "shaft")
            ], current)
        self.confirm = QCheckBox("I have checked all factors and the fixed DA1 assumptions against my source.")
        layout.addWidget(self.confirm)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.selection.setCurrentIndex(self.selection.findData((current or self.template)["jurisdiction"]))
        self.selection.currentIndexChanged.connect(self._switch)
        for field in (*self.values.values(), *self.fields.values()):
            field.textChanged.connect(lambda: self.confirm.setChecked(False))
        self._switch()

    def _factor_tab(self, title, rows, current):
        page = QWidget()
        grid = QGridLayout(page)
        for col, text in enumerate(("Partial factor", "EN default", "Project")):
            header = QLabel(text)
            grid.addWidget(header, 0, col)
            if col == 2:
                self.project_columns.append(header)
        for row, (key, label) in enumerate(rows, 1):
            default = self.template["factors"][key]
            grid.addWidget(QLabel(label), row, 0)
            grid.addWidget(QLabel(str(default)), row, 1)
            field = QLineEdit(str(current["factors"][key]) if current else "")
            self.project_columns.append(field)
            self.values[key] = field
            grid.addWidget(field, row, 2)
        grid.setRowStretch(len(rows) + 1, 1)
        self.tabs.addTab(page, title)

    def _switch(self):
        custom = self.selection.currentData() != "EN"
        self.turkey_note.setVisible(self.selection.currentData() == "TR")
        self.confirm.setChecked(False)
        self.confirm.setVisible(custom)
        self.tabs.setTabEnabled(0, custom)
        self.tabs.setCurrentIndex(0 if custom else 1)
        for cell in self.project_columns:
            cell.setVisible(custom)

    def accept(self):
        if not self.selection.currentIndex():
            self.profile = None
        else:
            try:
                if not self.confirm.isChecked():
                    raise ValueError("Check all factors and the fixed assumptions before applying the annex.")
                values = {}
                for key, field in self.values.items():
                    try:
                        values[key] = float(field.text().strip().replace(",", "."))
                    except ValueError:
                        raise ValueError(f"Enter a number for {key}.") from None
                self.profile = api.get_design_basis({
                    "standard": self.template["standard"],
                    "jurisdiction": self.selection.currentData(),
                    **{key: field.text() for key, field in self.fields.items()},
                    "factors": values,
                })
            except ValueError as exc:
                QMessageBox.warning(self, "Check National Annex", str(exc))
                return
        super().accept()

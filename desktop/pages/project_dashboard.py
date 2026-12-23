from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from api import guards

FINISHED = (guards.PASS, guards.FAIL, guards.NOT_ASSESSED, "Calculated", "Review checks")

MODULE_SPECS = [
    ("Slope", "Bishop / Spencer / Ordinary • Layered • Phreatic • TBDY 2018", "EC7 §11"),
    ("Foundation", "EC7 Annex D Bearing • Boussinesq & Terzaghi Consolidation", "EC7 §6"),
    ("Wall", "Rankine / Coulomb • Sliding • EQU Overturn • Stem M/V", "EC7 §9"),
    ("Pile", "Alpha (Clay) & Beta (Sand) Layered Axial Capacity", "EC7 §7"),
    ("Sheet Pile", "Blum Free-Earth Embedment • Prop Force • Max Moment", "EC7 §9.7"),
]


class ProjectDashboard(QWidget):
    """Project command center with live analysis status cards and project actions."""

    navigate_requested = Signal(str)
    metadata_changed = Signal(dict)
    run_all_requested = Signal()
    load_sample_requested = Signal()
    export_project_pdf_requested = Signal()

    def __init__(self):
        super().__init__()
        self.cards: dict[str, dict] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(16)

        # Header + quick action bar
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(4)
        heading = QLabel("GeoDesignApp — Eurocode 7 Engineering Suite")
        heading.setObjectName("pageTitle")
        intro = QLabel(
            "Standalone geotechnical design workstation (EN 1997-1:2004 DA1/DA2/DA3/EQU & TBDY 2018). "
            "Configure shared project details below, run individual or all modules, and compile a unified calculation package."
        )
        intro.setObjectName("mutedLabel")
        intro.setWordWrap(True)
        title_box.addWidget(heading)
        title_box.addWidget(intro)
        header_row.addLayout(title_box, 1)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        self.sample_button = QPushButton("Load Sample Project")
        self.sample_button.clicked.connect(self.load_sample_requested.emit)
        self.run_all_button = QPushButton("Run All Modules")
        self.run_all_button.setObjectName("primaryButton")
        self.run_all_button.clicked.connect(self.run_all_requested.emit)
        self.export_project_button = QPushButton("Export Project PDF")
        self.export_project_button.setEnabled(False)
        self.export_project_button.clicked.connect(self.export_project_pdf_requested.emit)

        actions_row.addWidget(self.sample_button)
        actions_row.addWidget(self.run_all_button)
        actions_row.addWidget(self.export_project_button)
        header_row.addLayout(actions_row)
        layout.addLayout(header_row)

        # Shared project metadata panel
        meta_group = QGroupBox("Project Title Block (Synced to All Modules && Reports)")
        meta_grid = QGridLayout(meta_group)
        meta_grid.setHorizontalSpacing(16)
        meta_grid.setVerticalSpacing(8)

        self.project_edit = QLineEdit("GeoDesignApp Project")
        self.job_ref_edit = QLineEdit("GEO-2026-001")
        self.client_edit = QLineEdit("")
        self.client_edit.setPlaceholderText("Client / Site location")
        self.calc_by_edit = QLineEdit("")
        self.calc_by_edit.setPlaceholderText("Engineer initials")
        self.checked_by_edit = QLineEdit("")
        self.checked_by_edit.setPlaceholderText("Checker initials")

        for field in (
            self.project_edit,
            self.job_ref_edit,
            self.client_edit,
            self.calc_by_edit,
            self.checked_by_edit,
        ):
            field.editingFinished.connect(self._emit_metadata)

        meta_grid.addWidget(QLabel("Project name"), 0, 0)
        meta_grid.addWidget(self.project_edit, 0, 1)
        meta_grid.addWidget(QLabel("Job reference"), 0, 2)
        meta_grid.addWidget(self.job_ref_edit, 0, 3)
        meta_grid.addWidget(QLabel("Client / Site"), 1, 0)
        meta_grid.addWidget(self.client_edit, 1, 1)
        meta_grid.addWidget(QLabel("Calculated by"), 1, 2)
        meta_grid.addWidget(self.calc_by_edit, 1, 3)
        meta_grid.addWidget(QLabel("Checked by"), 1, 4)
        meta_grid.addWidget(self.checked_by_edit, 1, 5)
        layout.addWidget(meta_group)

        # Status summary banner
        self.summary_banner = QLabel("Completed modules: 0 / 5  |  Run analyses to enable unified Project PDF export.")
        self.summary_banner.setObjectName("mutedLabel")
        layout.addWidget(self.summary_banner)

        # Live analysis cards grid
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)

        for idx, (name, subtitle, code_ref) in enumerate(MODULE_SPECS):
            card = self._build_card(name, subtitle, code_ref)
            row, col = divmod(idx, 2)
            grid.addWidget(card, row, col)

        layout.addLayout(grid)
        layout.addStretch(1)

    def _build_card(self, name: str, subtitle: str, code_ref: str) -> QFrame:
        frame = QFrame()
        frame.setObjectName("dashboardCard")
        frame.setFrameShape(QFrame.StyledPanel)

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        top = QHBoxLayout()
        title = QLabel(name)
        title.setStyleSheet("font-size: 16px; font-weight: 700; background: transparent;")
        ref_lbl = QLabel(code_ref)
        ref_lbl.setStyleSheet(
            "font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 8px; "
            "background: rgba(15, 118, 110, 0.14); color: #0f766e;"
        )
        top.addWidget(title)
        top.addStretch(1)
        top.addWidget(ref_lbl)

        sub = QLabel(subtitle)
        sub.setObjectName("mutedLabel")
        sub.setWordWrap(True)

        status = QLabel("Idle")
        status.setStyleSheet("font-size: 13px; font-weight: 700; color: #64748b; background: transparent;")

        summary = QLabel("No desktop run yet.")
        summary.setWordWrap(True)
        summary.setObjectName("mutedLabel")

        btn_row = QHBoxLayout()
        open_btn = QPushButton(f"Open {name} →")
        open_btn.clicked.connect(lambda _=False, target=name: self.navigate_requested.emit(target))
        btn_row.addStretch(1)
        btn_row.addWidget(open_btn)

        layout.addLayout(top)
        layout.addWidget(sub)
        layout.addWidget(status)
        layout.addWidget(summary)
        layout.addLayout(btn_row)

        self.cards[name] = {
            "status": status,
            "summary": summary,
            "passes": None,
            "completed": False,
        }
        return frame

    def get_metadata(self) -> dict:
        return {
            "project": self.project_edit.text().strip() or "GeoDesignApp Project",
            "job_ref": self.job_ref_edit.text().strip(),
            "client": self.client_edit.text().strip(),
            "calc_by": self.calc_by_edit.text().strip(),
            "checked_by": self.checked_by_edit.text().strip(),
        }

    def set_metadata(self, meta: dict) -> None:
        self.project_edit.setText(str(meta.get("project", "GeoDesignApp Project")))
        self.job_ref_edit.setText(str(meta.get("job_ref", "")))
        self.client_edit.setText(str(meta.get("client", "")))
        self.calc_by_edit.setText(str(meta.get("calc_by", "")))
        self.checked_by_edit.setText(str(meta.get("checked_by", "")))

    def _emit_metadata(self) -> None:
        self.metadata_changed.emit(self.get_metadata())

    def update_analysis(self, name: str, state: dict) -> None:
        card = self.cards.get(name)
        if not card:
            return

        status_text = state.get("status", "Idle")
        summary_text = state.get("summary", "No details yet.")
        passes = state.get("passes")

        card["status"].setText(status_text)
        card["summary"].setText(summary_text)
        card["passes"] = passes
        card["completed"] = status_text in FINISHED

        if passes is True:
            colour = "#16a34a"
        elif passes is False:
            colour = "#dc2626"
        elif status_text == guards.NOT_ASSESSED:
            colour = "#d97706"
        elif status_text == "Running":
            colour = "#2563eb"
        else:
            colour = "#64748b"
        card["status"].setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {colour}; background: transparent;"
        )

        completed_count = sum(1 for c in self.cards.values() if c["completed"])
        pass_count = sum(1 for c in self.cards.values() if c["completed"] and c["passes"] is True)
        fail_count = sum(1 for c in self.cards.values() if c["completed"] and c["passes"] is False)
        open_count = sum(1 for c in self.cards.values() if c["status"].text() == guards.NOT_ASSESSED)
        self.export_project_button.setEnabled(completed_count > 0)
        self.summary_banner.setText(
            f"Completed modules: {completed_count} / {len(self.cards)}  |  "
            f"PASS: {pass_count}  |  FAIL: {fail_count}  |  NOT ASSESSED: {open_count}"
        )

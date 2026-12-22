from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import api
from desktop.widgets.export_bar import ExportBar
from desktop.widgets.plot_canvas import PlotCanvas
from desktop.widgets.result_badge import ResultBadge
from desktop.widgets.soil_picker import SoilPicker
from desktop.workers import AnalysisPage


SHEET_PILE_PRESETS = {
    "Craig Ex. 12.1 — Propped Top (h=6 m, φ'=38°)": {
        "gamma": 20.0, "phi_k": 38.0, "c_k": 0.0,
        "h_retained": 6.0, "q": 0.0, "z_w": "", "z_prop": "", "prop_type": "propped_top",
    },
    "Propped at Mid-Height + Surcharge + Water": {
        "gamma": 19.0, "phi_k": 34.0, "c_k": 0.0,
        "h_retained": 5.5, "q": 15.0, "z_w": 2.0, "z_prop": "", "prop_type": "propped_mid",
        "excavation_width": 30.0,
    },
    "Propped 1.2 m Below Crest (Custom Prop Depth)": {
        "gamma": 19.5, "phi_k": 35.0, "c_k": 0.0,
        "h_retained": 6.0, "q": 10.0, "z_w": 3.0, "z_prop": -4.8, "prop_type": "propped_top",
        "excavation_width": 30.0,
    },
    "Cantilever — 3 m, Dense Sand + Surcharge": {
        "gamma": 19.0, "phi_k": 36.0, "c_k": 0.0,
        "h_retained": 3.0, "q": 10.0, "z_w": "", "z_prop": "", "prop_type": "cantilever",
    },
}


class SheetPilePage(AnalysisPage):
    """Full PySide6 desktop page for EC7 §9.7 embedded sheet pile walls."""

    def __init__(self, status_callback=None):
        super().__init__()
        self.thread_pool = QThreadPool.globalInstance()
        self.last_result: dict | None = None
        self.last_plot_png: bytes | None = None
        self._status_callback = status_callback
        self._project_meta = {"project": "GeoDesignApp", "job_ref": "", "calc_by": "", "checked_by": ""}

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        splitter = QSplitter()
        root.addWidget(splitter, 1)

        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_inner = QWidget()
        left_scroll.setWidget(left_inner)
        left_layout = QVBoxLayout(left_inner)
        left_layout.setContentsMargins(4, 4, 8, 4)
        left_layout.setSpacing(10)

        heading = QLabel("Embedded Sheet Pile (EC7 §9.7)")
        heading.setObjectName("pageTitle")
        left_layout.addWidget(heading)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Select preset…", None)
        for name, data in SHEET_PILE_PRESETS.items():
            self.preset_combo.addItem(name, data)
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        preset_row.addWidget(self.preset_combo, 1)
        left_layout.addLayout(preset_row)

        # Soil parameters group
        soil_grp = QGroupBox("Soil Parameters (Cohesionless)")
        s_form = QFormLayout(soil_grp)
        s_form.setSpacing(6)
        self.soil_picker = SoilPicker()
        self.soil_picker.currentIndexChanged.connect(self._apply_selected_soil)
        self.gamma_field = QLineEdit("20.0")
        self.phi_field = QLineEdit("38.0")
        self.c_field = QLineEdit("0.0")
        s_form.addRow("Library preset", self.soil_picker)
        s_form.addRow("Unit weight γ (kN/m³)", self.gamma_field)
        s_form.addRow("Friction angle φ'k (°)", self.phi_field)
        s_form.addRow("Cohesion c'k (kPa)", self.c_field)
        left_layout.addWidget(soil_grp)

        # Geometry & Support group
        wall_grp = QGroupBox("Excavation, Support && Water")
        w_form = QFormLayout(wall_grp)
        w_form.setSpacing(6)
        self.h_field = QLineEdit("6.0")
        self.q_field = QLineEdit("0.0")
        self.water_field = QLineEdit("")
        self.water_field.setPlaceholderText("Blank = dry on both sides")
        self.width_field = QLineEdit("")
        self.width_field.setPlaceholderText("Needed if there is water")
        self.width_field.setToolTip("Distance between the walls. In a narrow excavation the upward flow of water is\n"
                                    "stronger and can lift the ground (hydraulic heave).")
        self.overdig_field = QLineEdit("")
        self.overdig_field.setPlaceholderText("Blank = 10% of the free height, max 0.5 m")
        self.support_combo = QComboBox()
        self.support_combo.addItem("Propped at top", "propped_top")
        self.support_combo.addItem("Propped at mid-height", "propped_mid")
        self.support_combo.addItem("Cantilever (no prop)", "cantilever")
        self.z_prop_field = QLineEdit("")
        self.support_combo.currentIndexChanged.connect(self._support_changed)
        self._support_changed()

        w_form.addRow("Retained height h (m)", self.h_field)
        w_form.addRow("Surface surcharge q (kPa)", self.q_field)
        w_form.addRow("Water table depth z_w (m)", self.water_field)
        w_form.addRow("Excavation width (m)", self.width_field)
        w_form.addRow("Over-dig allowance (m)", self.overdig_field)
        w_form.addRow("Support condition", self.support_combo)
        w_form.addRow("Custom z_prop datum (m)", self.z_prop_field)
        left_layout.addWidget(wall_grp)

        self.project_field = QLineEdit("GeoDesignApp")
        self.job_ref_field = QLineEdit("")
        self.calc_by_field = QLineEdit("")
        self.checked_by_field = QLineEdit("")

        run_row = QHBoxLayout()
        self.run_button = QPushButton("Run Sheet Pile Analysis")
        self.run_button.setObjectName("primaryButton")
        self.run_button.clicked.connect(self.run_analysis)
        run_row.addWidget(self.run_button)
        run_row.addStretch(1)
        left_layout.addLayout(run_row)
        left_layout.addStretch(1)

        # ── Right results panel ──────────────────────────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(6, 0, 0, 0)
        right_layout.setSpacing(10)

        summary_layout = QGridLayout()
        summary_layout.setHorizontalSpacing(14)
        summary_layout.setVerticalSpacing(6)

        self.result_badge = ResultBadge()
        self.governing_label = QLabel("-")
        self.d_label = QLabel("-")
        self.t_label = QLabel("-")
        self.m_max_label = QLabel("-")
        self.length_label = QLabel("-")
        self.warning_label = QLabel("None")
        self.warning_label.setWordWrap(True)

        summary_layout.addWidget(QLabel("Status"), 0, 0)
        summary_layout.addWidget(self.result_badge, 0, 1)
        summary_layout.addWidget(QLabel("Governing"), 0, 2)
        summary_layout.addWidget(self.governing_label, 0, 3)
        summary_layout.addWidget(QLabel("Embedment d_design"), 1, 0)
        summary_layout.addWidget(self.d_label, 1, 1)
        summary_layout.addWidget(QLabel("Total Wall Length L"), 1, 2)
        summary_layout.addWidget(self.length_label, 1, 3)
        summary_layout.addWidget(QLabel("Prop Force T_design"), 2, 0)
        summary_layout.addWidget(self.t_label, 2, 1)
        summary_layout.addWidget(QLabel("Max Bending Moment"), 2, 2)
        summary_layout.addWidget(self.m_max_label, 2, 3)
        summary_layout.addWidget(QLabel("Notes / Warnings"), 3, 0)
        summary_layout.addWidget(self.warning_label, 3, 1, 1, 3)
        right_layout.addLayout(summary_layout)

        self.plot_canvas = PlotCanvas()
        right_layout.addWidget(self.plot_canvas, 1)

        self.results_table = QTableWidget(2, 6)
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results_table.setHorizontalHeaderLabels(
            ["Combination", "Ka_d", "Kp_d", "d_min (m)", "T_d (kN/m)", "M_max (kN·m/m)"]
        )
        self.results_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.results_table.setMaximumHeight(112)
        right_layout.addWidget(self.results_table)

        self.export_bar = ExportBar(show_png=True)
        self.export_bar.set_enabled_state(False)
        self.export_bar.set_handlers(
            on_pdf=self.export_pdf,
            on_docx=self.export_docx,
            on_png=self.export_png,
        )
        right_layout.addWidget(self.export_bar)

        splitter.addWidget(left_scroll)
        splitter.addWidget(right)
        splitter.setSizes([450, 880])

        self._watch_inputs(left_inner)
        self._guard_fields("sheet_pile", {
            "gamma": self.gamma_field, "phi_k": self.phi_field, "c_k": self.c_field,
            "h_retained": self.h_field, "q": self.q_field, "z_w": self.water_field,
            "excavation_width": self.width_field, "overdig": self.overdig_field, "z_prop": self.z_prop_field,
        })
        self._push_status("Idle", "No sheet pile run yet.", None)

    def _is_cantilever(self) -> bool:
        return self.support_combo.currentData() == "cantilever"

    def _support_changed(self) -> None:
        self.z_prop_field.setEnabled(not self._is_cantilever())
        self.z_prop_field.setPlaceholderText(
            "No prop" if self._is_cantilever() else "Auto from support (m, neg=above dredge)")

    def _apply_preset(self) -> None:
        data = self.preset_combo.currentData()
        if data:
            self.load_state(data)

    def apply_project_meta(self, meta: dict) -> None:
        self._project_meta = dict(meta)
        self.project_field.setText(str(meta.get("project", "GeoDesignApp")))
        self.job_ref_field.setText(str(meta.get("job_ref", "")))
        self.calc_by_field.setText(str(meta.get("calc_by", "")))
        self.checked_by_field.setText(str(meta.get("checked_by", "")))

    def export_state(self) -> dict:
        return {
            "gamma": self.gamma_field.text(), "phi_k": self.phi_field.text(), "c_k": self.c_field.text(),
            "h_retained": self.h_field.text(), "q": self.q_field.text(),
            "z_w": self.water_field.text(), "overdig": self.overdig_field.text(), "z_prop": self.z_prop_field.text(),
            "excavation_width": self.width_field.text(),
            "prop_type": self.support_combo.currentData(),
        }

    def load_state(self, state: dict) -> None:
        self.invalidate_result()
        pt = state.get("prop_type")
        if pt:
            idx = self.support_combo.findData(pt)
            if idx >= 0:
                self.support_combo.setCurrentIndex(idx)
        for key, field in (
            ("gamma", self.gamma_field), ("phi_k", self.phi_field), ("c_k", self.c_field),
            ("h_retained", self.h_field), ("q", self.q_field),
            ("z_w", self.water_field), ("z_prop", self.z_prop_field),
        ):
            if key in state and state[key] is not None:
                field.setText(str(state[key]))
        for key, field in (("overdig", self.overdig_field), ("excavation_width", self.width_field)):
            value = state.get(key)       # absent in older projects
            field.setText("" if value is None else str(value))

    def _push_status(self, status: str, summary: str, passes: bool | None) -> None:
        if self._status_callback:
            self._status_callback("Sheet Pile", {"status": status, "summary": summary, "passes": passes})

    def _apply_selected_soil(self) -> None:
        soil = self.soil_picker.selected_soil()
        if not soil:
            return
        self.gamma_field.setText(str(soil.get("gamma", "")))
        self.phi_field.setText(str(soil.get("phi_k", "")))
        self.c_field.setText(str(soil.get("c_k", 0)))

    def _build_payload(self) -> dict:
        payload: dict = {
            **self._design_inputs(),
            "label": self.soil_picker.currentText() if self.soil_picker.currentIndex() > 0 else "Sheet Pile",
            **self._numbers("gamma", "phi_k", "c_k", "h_retained", "q", "z_w", "excavation_width", "overdig", "z_prop"),
            "prop_type": self.support_combo.currentData(),
            **({"z_prop": None} if self._is_cantilever() else {}),
            "project": self.project_field.text() or "GeoDesignApp",
            "job_ref": self.job_ref_field.text(),
            "calc_by": self.calc_by_field.text(),
            "checked_by": self.checked_by_field.text(),
        }
        return payload

    def _run_request(self, payload: dict) -> dict:
        result = api.run_sheet_pile_analysis(payload)
        if result.get("ok"):
            result["plot_png"] = api.export_sheet_pile_plot_png(result, dpi=130)
        return result

    def _clear_result(self) -> None:
        self.last_result = self.last_plot_png = None
        self.export_bar.set_enabled_state(False)
        self.results_table.clearContents()
        for label in (self.governing_label, self.d_label, self.length_label,
                      self.t_label, self.m_max_label, self.warning_label):
            label.setText("-")
        self.plot_canvas.show_message("No current sheet pile result.")

    def run_analysis(self) -> None:
        self.invalidate_result()
        self._clear_result()
        self.result_badge.set_pass_state(None)
        try:
            payload = self._build_payload()
            errors = api.validate_sheet_pile_params(payload)
            if errors:
                raise ValueError("\n".join(errors))
        except Exception as exc:
            self._reject_input("Sheet Pile", exc)
            return

        self.run_button.setEnabled(False)
        self.result_badge.set_running()
        self.plot_canvas.show_message("Solving embedment & pressure diagram…")
        self._push_status("Running", "Sheet pile embedment search in progress.", None)

        self._start_worker(payload)

    def _on_result(self, result: dict) -> None:
        self.run_button.setEnabled(True)
        if not result.get("ok"):
            self._on_failure("; ".join(result.get("errors") or [result.get("error", "Analysis failed")]))
            return

        self.last_result = dict(result)
        self.last_plot_png = self.last_result.pop("plot_png", None)
        status = self._show_status(result)
        self.governing_label.setText(str(result.get("governing_combination") or result.get("governing") or "-"))
        overdig = (result.get("wall") or {}).get("overdig", 0)
        self.d_label.setText(f"{result.get('d_design', '-')} m (includes {overdig:.2f} m over-dig)")
        self.warning_label.setText(self._bullets(result.get("warnings")))
        total_l = (result.get("wall") or {}).get("total_length", "-")
        self.length_label.setText(f"{total_l} m")
        cantilever = (result.get("wall") or {}).get("support") == "free"
        prop = "No prop" if cantilever else f"T={result.get('T_design', '-')} kN/m"
        self.t_label.setText("none, cantilever" if cantilever else f"{result.get('T_design', '-')} kN/m")
        self.m_max_label.setText(
            f"{result.get('M_max_design', '-')} kN·m/m, {result.get('z_Mmax_design', '-')} m below "
            f"{'top' if cantilever else 'prop'}"
        )

        if self.last_plot_png:
            self.plot_canvas.show_png_bytes(self.last_plot_png)
        else:
            self.plot_canvas.show_message("Plot unavailable for this result.")

        for row, key in enumerate(["comb1", "comb2"]):
            comb = result.get(key, {})
            values = [
                comb.get("label", key.upper()),
                str(comb.get("Ka_d", "-")),
                str(comb.get("Kp_d", "-")),
                str(comb.get("d_min", "-")),
                "no prop" if cantilever else str(comb.get("T_k", "-")),
                str(comb.get("M_max", "-")),
            ]
            for col, value in enumerate(values):
                self.results_table.setItem(row, col, QTableWidgetItem(value))

        self.export_bar.set_enabled_state(True)
        self._push_status(
            status,
            f"d={result.get('d_design', '-')} m, {prop}, M={result.get('M_max_design', '-')}",
            result.get("passes"),
        )

    def _on_failure(self, message: str) -> None:
        self._clear_result()
        self.run_button.setEnabled(True)
        self.result_badge.set_pass_state(False)
        self.result_badge.setText("NO RESULT")
        self.plot_canvas.show_message("Sheet pile analysis failed.")
        self._push_status("Error", message, False)
        QMessageBox.critical(self, "Sheet Pile Analysis Error", message)

    def export_pdf(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PDF", "sheet_pile.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        try:
            api.export_sheet_pile_pdf(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_docx(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save DOCX", "sheet_pile.docx", "Word Files (*.docx)")
        if not path:
            return
        try:
            api.export_sheet_pile_docx(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_png(self) -> None:
        if not self.last_plot_png:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PNG", "sheet_pile_pressure.png", "PNG Files (*.png)")
        if not path:
            return
        try:
            Path(path).write_bytes(self.last_plot_png)
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def _meta(self) -> dict:
        return {
            "project": self.project_field.text() or "GeoDesignApp",
            "job_ref": self.job_ref_field.text(),
            "calc_by": self.calc_by_field.text(),
            "checked_by": self.checked_by_field.text(),
            "client": self._project_meta.get("client", ""),
        }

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


FOUNDATION_PRESETS = {
    "EC7 Strip Footing — Medium Sand (2 m)": {
        "gamma": 18.0, "phi_k": 30.0, "c_k": 0.0,
        "B": 2.0, "L": "", "Df": 1.0, "e_B": 0.0, "e_L": 0.0,
        "Gk": 200.0, "Qk": 80.0, "Hk": 0.0, "Hk_height": "",
        "Es_kpa": 15000.0, "nu": 0.3, "s_lim": 0.025, "consol_enabled": False,
    },
    "Rectangular Pad 2×3 m + Eccentric Load": {
        "gamma": 19.0, "phi_k": 33.0, "c_k": 0.0,
        "B": 2.0, "L": 3.0, "Df": 1.2, "e_B": 0.15, "e_L": 0.10,
        "Gk": 650.0, "Qk": 220.0, "Hk": 45.0, "Hk_height": 1.2,
        "Es_kpa": 22000.0, "nu": 0.3, "s_lim": 0.025, "consol_enabled": False,
    },
    "Pad on Clay — Bearing + Terzaghi Consolidation": {
        "gamma": 19.0, "phi_k": 24.0, "c_k": 15.0,
        "B": 2.5, "L": 2.5, "Df": 1.2, "e_B": 0.0, "e_L": 0.0,
        "Gk": 400.0, "Qk": 120.0, "Hk": 0.0, "Hk_height": "",
        "Es_kpa": 12000.0, "nu": 0.35, "s_lim": 0.050,
        "consol_enabled": True, "H_layer": 4.0, "Cc": 0.25, "Cs": 0.05,
        "e0": 0.85, "sigma_v0": 60.0, "sigma_pc": 90.0, "cv": 2.5,
    },
}


def drainage_text(result: dict) -> str:
    """Time to 95 % consolidation for both ways the clay can drain; the longer path takes 4 times as long."""
    t95 = result.get("t_95_years")
    if t95 is None:
        return "—"
    return f"{t95:g} yr if the clay drains at top and bottom, {4*t95:.3g} yr if on one side only"


class FoundationPage(AnalysisPage):
    """Full PySide6 desktop page for EC7 §6 spread foundation bearing & settlement."""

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

        heading = QLabel("Foundation Bearing & Settlement (EC7 §6)")
        heading.setObjectName("pageTitle")
        left_layout.addWidget(heading)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Select preset…", None)
        for name, data in FOUNDATION_PRESETS.items():
            self.preset_combo.addItem(name, data)
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        preset_row.addWidget(self.preset_combo, 1)
        left_layout.addLayout(preset_row)

        # Soil group
        soil_grp = QGroupBox("Foundation Soil Parameters")
        s_form = QFormLayout(soil_grp)
        s_form.setSpacing(6)
        self.soil_picker = SoilPicker()
        self.soil_picker.currentIndexChanged.connect(self._apply_selected_soil)
        self.gamma_field = QLineEdit("18.0")
        self.phi_field = QLineEdit("30.0")
        self.c_field = QLineEdit("0.0")
        s_form.addRow("Library preset", self.soil_picker)
        s_form.addRow("Unit weight γ (kN/m³)", self.gamma_field)
        s_form.addRow("Friction angle φ'k (°)", self.phi_field)
        s_form.addRow("Cohesion c'k (kPa)", self.c_field)
        left_layout.addWidget(soil_grp)

        # Geometry & loads group
        geom_grp = QGroupBox("Footing Geometry && Characteristic Loads")
        g_form = QFormLayout(geom_grp)
        g_form.setSpacing(6)
        self.b_field = QLineEdit("2.0")
        self.l_field = QLineEdit("")
        self.l_field.setPlaceholderText("Blank = infinite strip")
        self.df_field = QLineEdit("1.0")
        self.eb_field = QLineEdit("0.0")
        self.el_field = QLineEdit("0.0")
        self.gk_field = QLineEdit("200.0")
        self.qk_field = QLineEdit("80.0")
        self.hk_field = QLineEdit("0.0")
        self.hk_height_field = QLineEdit("")
        self.hk_height_field.setPlaceholderText("Needed if Hk is not 0")
        self.hk_height_field.setToolTip("Hk acts along the width B. Its moment, Hk times this height, is added\n"
                                        "to the eccentricity e_B, which is for the vertical loads only.")
        g_form.addRow("Width B (m)", self.b_field)
        g_form.addRow("Length L (m)", self.l_field)
        g_form.addRow("Embedment Df (m)", self.df_field)
        g_form.addRow("Eccentricity e_B (m)", self.eb_field)
        g_form.addRow("Eccentricity e_L (m)", self.el_field)
        g_form.addRow("Permanent Gk (kN or kN/m)", self.gk_field)
        g_form.addRow("Variable Qk (kN or kN/m)", self.qk_field)
        g_form.addRow("Horizontal Hk along B (kN or kN/m)", self.hk_field)
        g_form.addRow("Height of Hk above base (m)", self.hk_height_field)
        left_layout.addWidget(geom_grp)

        # Elastic settlement group
        sls_grp = QGroupBox("Elastic Settlement && SLS Limit")
        sls_form = QFormLayout(sls_grp)
        sls_form.setSpacing(6)
        self.es_field = QLineEdit("10000")
        self.nu_field = QLineEdit("0.3")
        self.s_lim_field = QLineEdit("0.025")
        sls_form.addRow("Elastic modulus Es (kPa)", self.es_field)
        sls_form.addRow("Poisson's ratio ν", self.nu_field)
        sls_form.addRow("Settlement limit s_lim (m)", self.s_lim_field)
        left_layout.addWidget(sls_grp)

        # Optional Terzaghi clay consolidation group
        self.consol_grp = QGroupBox("Clay Consolidation Settlement (Boussinesq + Terzaghi)")
        self.consol_grp.setCheckable(True)
        self.consol_grp.setChecked(False)
        c_form = QFormLayout(self.consol_grp)
        c_form.setSpacing(6)
        self.h_layer_field = QLineEdit("4.0")
        self.cc_field = QLineEdit("0.25")
        self.cs_field = QLineEdit("0.05")
        self.e0_field = QLineEdit("0.85")
        self.sv0_field = QLineEdit("60.0")
        self.spc_field = QLineEdit("")
        self.spc_field.setPlaceholderText("Blank = NC clay")
        self.cv_field = QLineEdit("2.5")
        c_form.addRow("Clay thickness H below the footing (m)", self.h_layer_field)
        c_form.addRow("Compression index Cc", self.cc_field)
        c_form.addRow("Swelling index Cs", self.cs_field)
        c_form.addRow("Initial void ratio e0", self.e0_field)
        c_form.addRow("Initial σ'_v0 at mid-depth of the clay (kPa)", self.sv0_field)
        c_form.addRow("Preconsolidation σ'_pc at mid-depth (kPa)", self.spc_field)
        c_form.addRow("Consolidation cv (m²/yr)", self.cv_field)
        left_layout.addWidget(self.consol_grp)

        self.project_field = QLineEdit("GeoDesignApp")
        self.job_ref_field = QLineEdit("")
        self.calc_by_field = QLineEdit("")
        self.checked_by_field = QLineEdit("")

        run_row = QHBoxLayout()
        self.run_button = QPushButton("Run Foundation Analysis")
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
        self.uls_label = QLabel("-")
        self.sls_label = QLabel("-")
        self.settlement_label = QLabel("-")
        self.t95_label = QLabel("-")
        self.warning_label = QLabel("None")
        self.warning_label.setWordWrap(True)

        summary_layout.addWidget(QLabel("Overall Status"), 0, 0)
        summary_layout.addWidget(self.result_badge, 0, 1)
        summary_layout.addWidget(QLabel("ULS Bearing + Sliding"), 0, 2)
        summary_layout.addWidget(self.uls_label, 0, 3)
        summary_layout.addWidget(QLabel("SLS Settlement"), 1, 0)
        summary_layout.addWidget(self.sls_label, 1, 1)
        summary_layout.addWidget(QLabel("Settlement (Imm / Cons / Tot)"), 1, 2)
        summary_layout.addWidget(self.settlement_label, 1, 3)
        summary_layout.addWidget(QLabel("t_95 Consolidation"), 2, 0)
        summary_layout.addWidget(self.t95_label, 2, 1, 1, 3)
        summary_layout.addWidget(QLabel("Notes / Warnings"), 3, 0)
        summary_layout.addWidget(self.warning_label, 3, 1, 1, 3)
        right_layout.addLayout(summary_layout)

        self.plot_canvas = PlotCanvas()
        right_layout.addWidget(self.plot_canvas, 1)

        self.results_table = QTableWidget(2, 8)
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results_table.setHorizontalHeaderLabels(
            ["Combination", "Vd", "Rd", "Bearing η", "Hd", "R slide", "Sliding η", "Pass"]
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
        self._guard_fields("foundation", {
            "gamma": self.gamma_field, "phi_k": self.phi_field, "c_k": self.c_field,
            "B": self.b_field, "L": self.l_field, "Df": self.df_field, "e_B": self.eb_field, "e_L": self.el_field,
            "Gk": self.gk_field, "Qk": self.qk_field, "Hk": self.hk_field,
            "Hk_height": self.hk_height_field,
            "Es_kpa": self.es_field, "nu": self.nu_field, "s_lim": self.s_lim_field,
            "H_layer": self.h_layer_field, "Cc": self.cc_field, "Cs": self.cs_field, "e0": self.e0_field,
            "sigma_v0": self.sv0_field, "sigma_pc": self.spc_field, "cv": self.cv_field,
        })
        self._push_status("Idle", "No foundation run yet.", None)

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
            "B": self.b_field.text(), "L": self.l_field.text(), "Df": self.df_field.text(),
            "e_B": self.eb_field.text(), "e_L": self.el_field.text(),
            "Gk": self.gk_field.text(), "Qk": self.qk_field.text(), "Hk": self.hk_field.text(),
            "Hk_height": self.hk_height_field.text(),
            "Es_kpa": self.es_field.text(), "nu": self.nu_field.text(), "s_lim": self.s_lim_field.text(),
            "consol_enabled": self.consol_grp.isChecked(),
            "H_layer": self.h_layer_field.text(), "Cc": self.cc_field.text(),
            "Cs": self.cs_field.text(), "e0": self.e0_field.text(),
            "sigma_v0": self.sv0_field.text(), "sigma_pc": self.spc_field.text(), "cv": self.cv_field.text(),
        }

    def load_state(self, state: dict) -> None:
        self.invalidate_result()
        if "consol_enabled" in state:
            self.consol_grp.setChecked(bool(state["consol_enabled"]))
        for key, field in (
            ("gamma", self.gamma_field), ("phi_k", self.phi_field), ("c_k", self.c_field),
            ("B", self.b_field), ("L", self.l_field), ("Df", self.df_field),
            ("e_B", self.eb_field), ("e_L", self.el_field),
            ("Gk", self.gk_field), ("Qk", self.qk_field), ("Hk", self.hk_field),
            ("Hk_height", self.hk_height_field),
            ("Es_kpa", self.es_field), ("nu", self.nu_field), ("s_lim", self.s_lim_field),
            ("H_layer", self.h_layer_field), ("Cc", self.cc_field), ("Cs", self.cs_field),
            ("e0", self.e0_field), ("sigma_v0", self.sv0_field),
            ("sigma_pc", self.spc_field), ("cv", self.cv_field),
        ):
            if key in state and state[key] is not None:
                field.setText(str(state[key]))

    def _push_status(self, status: str, summary: str, passes: bool | None) -> None:
        if self._status_callback:
            self._status_callback("Foundation", {"status": status, "summary": summary, "passes": passes})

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
            "soil_name": self.soil_picker.currentText() if self.soil_picker.currentIndex() > 0 else "Soil",
            **self._numbers("gamma", "phi_k", "c_k", "B", "L", "Df", "e_B", "e_L",
                            "Gk", "Qk", "Hk", "Hk_height", "Es_kpa", "nu", "s_lim"),
            "project": self.project_field.text() or "GeoDesignApp",
            "job_ref": self.job_ref_field.text(),
            "calc_by": self.calc_by_field.text(),
            "checked_by": self.checked_by_field.text(),
        }
        if self.consol_grp.isChecked():
            payload.update(self._numbers("H_layer", "Cc", "e0", "sigma_v0", required=True))
            payload.update(self._numbers("Cs", "sigma_pc", "cv"))
        return payload

    def _run_request(self, payload: dict) -> dict:
        result = api.run_foundation_analysis(payload)
        if result.get("ok"):
            result["plot_png"] = api.export_foundation_plot_png(result, dpi=130)
        return result

    def _clear_result(self) -> None:
        self.last_result = self.last_plot_png = None
        self.export_bar.set_enabled_state(False)
        self.results_table.clearContents()
        for label in (self.uls_label, self.sls_label, self.settlement_label, self.t95_label, self.warning_label):
            label.setText("-")
        self.plot_canvas.show_message("No current result.")

    def run_analysis(self) -> None:
        self.invalidate_result()
        self._clear_result()
        self.result_badge.set_pass_state(None)
        try:
            payload = self._build_payload()
            errors = api.validate_foundation_params(payload)
            if errors:
                raise ValueError("\n".join(errors))
        except Exception as exc:
            self._reject_input("Foundation", exc)
            return

        self.run_button.setEnabled(False)
        self.result_badge.set_running()
        self.plot_canvas.show_message("Running EC7 bearing & settlement analysis…")
        self._push_status("Running", "Bearing and settlement checks in progress.", None)

        self._start_worker(payload)

    def _on_result(self, result: dict) -> None:
        self.run_button.setEnabled(True)
        if not result.get("ok"):
            self._on_failure(result.get("error", "Analysis failed"))
            return

        self.last_result = dict(result)
        self.last_plot_png = self.last_result.pop("plot_png", None)
        status = self._show_status(result)
        self.uls_label.setText("PASS" if result.get("uls_passes") else "FAIL")
        sls_value = result.get("sls_passes")
        self.sls_label.setText("NOT ASSESSED" if sls_value is None else ("PASS" if sls_value else "FAIL"))

        s_i = result.get("s_immediate_mm")
        s_c = result.get("s_consolidation_mm")
        s_t = result.get("s_total_mm")
        s_lim = result.get("s_lim_mm")
        self.settlement_label.setText(
            f"{s_i if s_i is not None else '-'} / {s_c if s_c is not None else '-'} / "
            f"{s_t if s_t is not None else '-'} mm (lim {s_lim} mm)"
        )
        self.t95_label.setText(drainage_text(result))
        self.warning_label.setText(self._bullets(result.get("warnings")))

        if self.last_plot_png:
            self.plot_canvas.show_png_bytes(self.last_plot_png)
        else:
            self.plot_canvas.show_message("Plot unavailable for this result.")

        for row, key in enumerate(["comb1", "comb2"]):
            comb = result.get(key, {})
            values = [
                comb.get("label", key.upper()),
                str(comb.get("Vd", "-")),
                str(comb.get("Rd", "-")),
                str(comb.get("utilisation", "-")).replace("inf", "∞"),
                str(comb.get("Hd", "-")),
                str(comb.get("R_slide", "-")),
                str(comb.get("sliding_utilisation", "-")).replace("inf", "∞"),
                "PASS" if comb.get("passes") else "FAIL",
            ]
            for col, value in enumerate(values):
                self.results_table.setItem(row, col, QTableWidgetItem(value))

        self.export_bar.set_enabled_state(True)
        self._push_status(
            status,
            f"ULS={'PASS' if result.get('uls_passes') else 'FAIL'}, s_tot={s_t} mm",
            result.get("passes"),
        )

    def _on_failure(self, message: str) -> None:
        self._clear_result()
        self.run_button.setEnabled(True)
        self.result_badge.set_pass_state(False)
        self.result_badge.setText("NO RESULT")
        self.plot_canvas.show_message("Foundation analysis failed.")
        self._push_status("Error", message, False)
        QMessageBox.critical(self, "Foundation Analysis Error", message)

    def export_pdf(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PDF", "foundation_bearing.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        try:
            api.export_foundation_pdf(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_docx(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save DOCX", "foundation_bearing.docx", "Word Files (*.docx)")
        if not path:
            return
        try:
            api.export_foundation_docx(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_png(self) -> None:
        if not self.last_plot_png:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PNG", "foundation_section.png", "PNG Files (*.png)")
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

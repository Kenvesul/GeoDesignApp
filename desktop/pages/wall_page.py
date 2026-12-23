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
from desktop.widgets.layer_table import LayerTable
from desktop.widgets.plot_canvas import PlotCanvas
from desktop.widgets.result_badge import ResultBadge
from desktop.widgets.soil_picker import SoilPicker
from desktop.workers import AnalysisPage


WALL_PRESETS = {
    "Cantilever RC Wall — 4 m Granular Fill": {
        "wall_type": "cantilever", "gamma": 18.0, "phi_k": 30.0, "c_k": 0.0,
        "H_wall": 4.0, "B_base": 3.0, "B_toe": 0.8,
        "t_stem_base": 0.4, "t_stem_top": 0.3, "t_base": 0.5, "cover_front": 0.5,
        "surcharge_kpa": 10.0, "delta_wall": 0.0, "beta_backfill": 0.0,
        "shear_key_depth": 0.0, "shear_key_width": 0.0,
        "distinct_found": False,
    },
    "Cantilever + Shear Key (5 m, Dense Sand Found.)": {
        "wall_type": "cantilever", "gamma": 18.5, "phi_k": 32.0, "c_k": 0.0,
        "H_wall": 5.0, "B_base": 3.6, "B_toe": 0.9,
        "t_stem_base": 0.5, "t_stem_top": 0.3, "t_base": 0.6, "cover_front": 0.6,
        "surcharge_kpa": 15.0, "delta_wall": 0.0, "beta_backfill": 0.0,
        "shear_key_depth": 0.6, "shear_key_width": 0.4,
        "distinct_found": True, "gamma_found": 20.0, "phi_k_found": 36.0, "c_k_found": 0.0,
    },
    "Counterfort Wall — 6 m High": {
        "wall_type": "counterfort", "gamma": 19.0, "phi_k": 33.0, "c_k": 0.0,
        "H_wall": 6.0, "B_base": 4.5, "B_toe": 1.1,
        "t_stem_base": 0.45, "t_stem_top": 0.35, "t_base": 0.65, "cover_front": 0.65,
        "surcharge_kpa": 10.0, "delta_wall": 0.0, "beta_backfill": 0.0,
        "shear_key_depth": 0.0, "shear_key_width": 0.0,
        "counterfort_spacing": 3.0, "counterfort_thickness": 0.35,
        "distinct_found": False,
    },
    "Layered Backfill — 5 m, Fill over Sand": {
        "wall_type": "cantilever", "soil_model": "layered",
        "layers": [
            {"soil_name": "Fill", "gamma": 17.0, "phi_k": 28.0, "c_k": 0.0, "depth_bottom": 2.0},
            {"soil_name": "Sand", "gamma": 19.0, "phi_k": 34.0, "c_k": 0.0, "depth_bottom": None},
        ],
        "H_wall": 5.0, "B_base": 4.5, "B_toe": 0.9,
        "t_stem_base": 0.5, "t_stem_top": 0.3, "t_base": 0.5, "cover_front": 0.5,
        "surcharge_kpa": 10.0, "delta_wall": 0.0, "beta_backfill": 0.0,
        "shear_key_depth": 0.0, "shear_key_width": 0.0,
        "distinct_found": True, "gamma_found": 20.0, "phi_k_found": 35.0, "c_k_found": 0.0,
    },
}


class WallPage(AnalysisPage):
    """Full PySide6 desktop page for EC7 §9 retaining wall (GEO + EQU + stem M/V)."""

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

        heading = QLabel("Retaining Wall (EC7 §9 GEO + EQU)")
        heading.setObjectName("pageTitle")
        left_layout.addWidget(heading)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Select preset…", None)
        for name, data in WALL_PRESETS.items():
            self.preset_combo.addItem(name, data)
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        preset_row.addWidget(self.preset_combo, 1)
        left_layout.addLayout(preset_row)

        # Backfill soil group
        bf_grp = QGroupBox("Retained Backfill Soil")
        bf_box = QVBoxLayout(bf_grp)
        profile_row = QHBoxLayout()
        profile_row.addWidget(QLabel("Profile type"))
        self.soil_model_combo = QComboBox()
        self.soil_model_combo.addItem("One soil", "homogeneous")
        self.soil_model_combo.addItem("Level layers", "layered")
        self.soil_model_combo.currentIndexChanged.connect(self._toggle_soil_model)
        profile_row.addWidget(self.soil_model_combo, 1)
        bf_box.addLayout(profile_row)
        self.one_soil_box = QWidget()
        bf_form = QFormLayout(self.one_soil_box)
        bf_form.setContentsMargins(0, 0, 0, 0)
        bf_form.setSpacing(6)
        self.soil_picker = SoilPicker()
        self.soil_picker.currentIndexChanged.connect(self._apply_selected_soil)
        self.gamma_field = QLineEdit("18.0")
        self.phi_field = QLineEdit("30.0")
        self.c_field = QLineEdit("0.0")
        bf_form.addRow("Library preset", self.soil_picker)
        bf_form.addRow("Unit weight γ (kN/m³)", self.gamma_field)
        bf_form.addRow("Friction angle φ'k (°)", self.phi_field)
        bf_form.addRow("Cohesion c'k (kPa)", self.c_field)
        bf_box.addWidget(self.one_soil_box)
        self.layers_box = LayerTable(WALL_PRESETS["Layered Backfill — 5 m, Fill over Sand"]["layers"])
        self.layers_box.table.setToolTip("Depths run from the top of the wall. Leave the last one blank.\n"
                                         "Level ground only. The soil under the base is entered below.")
        self.layers_box.hide()
        bf_box.addWidget(self.layers_box)
        left_layout.addWidget(bf_grp)

        # Optional separate foundation soil
        self.found_soil_grp = QGroupBox("Distinct Foundation Soil (Optional)")
        self.found_soil_grp.setCheckable(True)
        self.found_soil_grp.setChecked(False)
        fs_form = QFormLayout(self.found_soil_grp)
        fs_form.setSpacing(6)
        self.gamma_found_field = QLineEdit("19.5")
        self.phi_found_field = QLineEdit("34.0")
        self.c_found_field = QLineEdit("0.0")
        fs_form.addRow("Found. γ (kN/m³)", self.gamma_found_field)
        fs_form.addRow("Found. φ'k (°)", self.phi_found_field)
        fs_form.addRow("Found. c'k (kPa)", self.c_found_field)
        left_layout.addWidget(self.found_soil_grp)

        # Wall geometry group
        geom_grp = QGroupBox("Wall Geometry && Earth Pressure")
        g_form = QFormLayout(geom_grp)
        g_form.setSpacing(6)
        self.wall_type_combo = QComboBox()
        for wt in ("cantilever", "L-wall", "counterfort"):
            self.wall_type_combo.addItem(wt.title() if wt != "L-wall" else "L-wall", wt)
        self.wall_type_combo.currentIndexChanged.connect(self._toggle_counterfort)
        self.h_field = QLineEdit("4.0")
        self.base_field = QLineEdit("3.0")
        self.toe_field = QLineEdit("0.8")
        self.stem_base_field = QLineEdit("0.4")
        self.stem_top_field = QLineEdit("0.3")
        self.t_base_field = QLineEdit("0.5")
        self.q_field = QLineEdit("0.0")
        self.delta_field = QLineEdit("0.0")
        self.delta_field.setToolTip("Counts in full only for a wall without a heel. With a heel the pressure acts on\n"
                                    "a plane through the soil, where friction is limited to the backfill slope.")
        self.cover_field = QLineEdit("")
        self.cover_field.setPlaceholderText("Blank = none")
        self.cover_field.setToolTip("Depth of soil in front, from the ground surface to the underside of the base.\n"
                                    "Count only ground that will always be there.")
        self.beta_field = QLineEdit("0.0")
        self.key_depth_field = QLineEdit("0.0")
        self.key_width_field = QLineEdit("0.0")
        self.cf_spacing_field = QLineEdit("3.0")
        self.cf_thick_field = QLineEdit("0.35")

        g_form.addRow("Wall type", self.wall_type_combo)
        g_form.addRow("Wall height H (m)", self.h_field)
        g_form.addRow("Base width B (m)", self.base_field)
        g_form.addRow("Toe width (m)", self.toe_field)
        g_form.addRow("Stem base thickness (m)", self.stem_base_field)
        g_form.addRow("Stem top thickness (m)", self.stem_top_field)
        g_form.addRow("Base slab thickness (m)", self.t_base_field)
        g_form.addRow("Soil cover in front (m)", self.cover_field)
        g_form.addRow("Surcharge q (kPa)", self.q_field)
        g_form.addRow("Wall friction δ (°)", self.delta_field)
        g_form.addRow("Backfill slope β (°)", self.beta_field)
        g_form.addRow("Shear key depth (m)", self.key_depth_field)
        g_form.addRow("Shear key width (m)", self.key_width_field)
        g_form.addRow("Counterfort spacing (m)", self.cf_spacing_field)
        g_form.addRow("Counterfort thickness (m)", self.cf_thick_field)
        left_layout.addWidget(geom_grp)
        self._toggle_counterfort()

        self.project_field = QLineEdit("GeoDesignApp")
        self.job_ref_field = QLineEdit("")
        self.calc_by_field = QLineEdit("")
        self.checked_by_field = QLineEdit("")

        run_row = QHBoxLayout()
        self.run_button = QPushButton("Run Wall Analysis")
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
        self.ka_label = QLabel("-")
        self.kp_label = QLabel("-")
        self.slide_label = QLabel("-")
        self.equ_label = QLabel("-")
        self.base_press_label = QLabel("-")
        self.stem_label = QLabel("-")
        self.warning_label = QLabel("None")
        self.warning_label.setWordWrap(True)

        summary_layout.addWidget(QLabel("Overall Status"), 0, 0)
        summary_layout.addWidget(self.result_badge, 0, 1)
        summary_layout.addWidget(QLabel("Ka / Kp"), 0, 2)
        summary_layout.addWidget(self.ka_label, 0, 3)
        summary_layout.addWidget(QLabel("C2 Sliding FoS"), 1, 0)
        summary_layout.addWidget(self.slide_label, 1, 1)
        summary_layout.addWidget(QLabel("EQU Overturning"), 1, 2)
        summary_layout.addWidget(self.equ_label, 1, 3)
        summary_layout.addWidget(QLabel("Base Pressure (C2)"), 2, 0)
        summary_layout.addWidget(self.base_press_label, 2, 1)
        summary_layout.addWidget(QLabel("Stem Design M / V"), 2, 2)
        summary_layout.addWidget(self.stem_label, 2, 3)
        summary_layout.addWidget(QLabel("Notes / Warnings"), 3, 0)
        summary_layout.addWidget(self.warning_label, 3, 1, 1, 3)
        right_layout.addLayout(summary_layout)

        self.plot_canvas = PlotCanvas()
        right_layout.addWidget(self.plot_canvas, 1)

        self.results_table = QTableWidget(2, 5)
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results_table.setHorizontalHeaderLabels(
            ["Combination", "Slide FoS", "Overturn FoS", "Bearing Util.", "Pass"]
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
        self._guard_fields("wall", {
            "gamma": self.gamma_field, "phi_k": self.phi_field, "c_k": self.c_field,
            "gamma_found": self.gamma_found_field, "phi_k_found": self.phi_found_field,
            "c_k_found": self.c_found_field,
            "H_wall": self.h_field, "B_base": self.base_field, "B_toe": self.toe_field,
            "t_stem_base": self.stem_base_field, "t_stem_top": self.stem_top_field, "t_base": self.t_base_field,
            "cover_front": self.cover_field,
            "surcharge_kpa": self.q_field, "delta_wall": self.delta_field, "beta_backfill": self.beta_field,
            "shear_key_depth": self.key_depth_field, "shear_key_width": self.key_width_field,
            "counterfort_spacing": self.cf_spacing_field, "counterfort_thickness": self.cf_thick_field,
        })
        self._push_status("Idle", "No wall run yet.", None)

    def _toggle_soil_model(self) -> None:
        layered = self.soil_model_combo.currentData() == "layered"
        self.one_soil_box.setVisible(not layered)
        self.layers_box.setVisible(layered)
        if layered:       # there is no single backfill soil to assume under the base
            self.found_soil_grp.setChecked(True)

    def _toggle_counterfort(self) -> None:
        is_cf = self.wall_type_combo.currentData() == "counterfort"
        self.cf_spacing_field.setEnabled(is_cf)
        self.cf_thick_field.setEnabled(is_cf)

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
            "wall_type": self.wall_type_combo.currentData(),
            "soil_model": self.soil_model_combo.currentData(),
            "layers": self.layers_box.read(),
            "gamma": self.gamma_field.text(), "phi_k": self.phi_field.text(), "c_k": self.c_field.text(),
            "distinct_found": self.found_soil_grp.isChecked(),
            "gamma_found": self.gamma_found_field.text(),
            "phi_k_found": self.phi_found_field.text(),
            "c_k_found": self.c_found_field.text(),
            "H_wall": self.h_field.text(), "B_base": self.base_field.text(), "B_toe": self.toe_field.text(),
            "t_stem_base": self.stem_base_field.text(), "t_stem_top": self.stem_top_field.text(),
            "t_base": self.t_base_field.text(), "cover_front": self.cover_field.text(),
            "surcharge_kpa": self.q_field.text(),
            "delta_wall": self.delta_field.text(), "beta_backfill": self.beta_field.text(),
            "shear_key_depth": self.key_depth_field.text(), "shear_key_width": self.key_width_field.text(),
            "counterfort_spacing": self.cf_spacing_field.text(),
            "counterfort_thickness": self.cf_thick_field.text(),
        }

    def load_state(self, state: dict) -> None:
        self.invalidate_result()
        wt = state.get("wall_type")
        if wt:
            idx = self.wall_type_combo.findData(wt)
            if idx >= 0:
                self.wall_type_combo.setCurrentIndex(idx)
        self._toggle_counterfort()
        self.soil_model_combo.setCurrentIndex(int(state.get("soil_model") == "layered"))
        if state.get("layers"):
            self.layers_box.load(state["layers"])
        if "distinct_found" in state:
            self.found_soil_grp.setChecked(bool(state["distinct_found"]))
        for key, field in (
            ("gamma", self.gamma_field), ("phi_k", self.phi_field), ("c_k", self.c_field),
            ("gamma_found", self.gamma_found_field), ("phi_k_found", self.phi_found_field),
            ("c_k_found", self.c_found_field),
            ("H_wall", self.h_field), ("B_base", self.base_field), ("B_toe", self.toe_field),
            ("t_stem_base", self.stem_base_field), ("t_stem_top", self.stem_top_field),
            ("t_base", self.t_base_field), ("cover_front", self.cover_field), ("surcharge_kpa", self.q_field),
            ("delta_wall", self.delta_field), ("beta_backfill", self.beta_field),
            ("shear_key_depth", self.key_depth_field), ("shear_key_width", self.key_width_field),
            ("counterfort_spacing", self.cf_spacing_field), ("counterfort_thickness", self.cf_thick_field),
        ):
            if key in state and state[key] is not None:
                field.setText(str(state[key]))

    def _push_status(self, status: str, summary: str, passes: bool | None) -> None:
        if self._status_callback:
            self._status_callback("Wall", {"status": status, "summary": summary, "passes": passes})

    def _apply_selected_soil(self) -> None:
        soil = self.soil_picker.selected_soil()
        if not soil:
            return
        self.gamma_field.setText(str(soil.get("gamma", "")))
        self.phi_field.setText(str(soil.get("phi_k", "")))
        self.c_field.setText(str(soil.get("c_k", 0)))

    def _build_payload(self) -> dict:
        wt = self.wall_type_combo.currentData()
        payload: dict = {
            **self._design_inputs(),
            **self._numbers("H_wall", "B_base", "B_toe", "cover_front", "surcharge_kpa",
                            "delta_wall", "beta_backfill", "shear_key_depth", "shear_key_width"),
            **self._numbers("t_stem_base", "t_stem_top", "t_base", required=True),
            "wall_type": wt,
            "project": self.project_field.text() or "GeoDesignApp",
            "job_ref": self.job_ref_field.text(),
            "calc_by": self.calc_by_field.text(),
            "checked_by": self.checked_by_field.text(),
        }
        if self.soil_model_combo.currentData() == "layered":
            payload["backfill_layers"] = self.layers_box.read()
        else:
            payload["soil_name"] = self.soil_picker.currentText() if self.soil_picker.currentIndex() > 0 else "Backfill"
            payload.update(self._numbers("gamma", "phi_k", "c_k"))
        if wt == "counterfort":
            payload.update(self._numbers("counterfort_spacing", "counterfort_thickness", required=True))
        if self.found_soil_grp.isChecked():
            payload.update(self._numbers("gamma_found", "phi_k_found", required=True))
            payload["c_k_found"] = self._numbers("c_k_found").get("c_k_found", 0.0)
        return payload

    def _run_request(self, payload: dict) -> dict:
        result = api.run_wall_analysis(payload)
        if result.get("ok"):
            result["plot_png"] = api.export_wall_plot_png(result, dpi=130)
        return result

    def _clear_result(self) -> None:
        self.last_result = self.last_plot_png = None
        self.export_bar.set_enabled_state(False)
        self.results_table.clearContents()
        for label in (self.ka_label, self.kp_label, self.slide_label, self.equ_label, self.base_press_label, self.stem_label, self.warning_label):
            label.setText("-")
        self.plot_canvas.show_message("No current result.")

    def run_analysis(self) -> None:
        self.invalidate_result()
        self._clear_result()
        self.result_badge.set_pass_state(None)
        try:
            payload = self._build_payload()
            errors = api.validate_wall_params(payload)
            if errors:
                raise ValueError("\n".join(errors))
        except Exception as exc:
            self._reject_input("Wall", exc)
            return

        self.run_button.setEnabled(False)
        self.result_badge.set_running()
        self.plot_canvas.show_message("Running retaining wall stability checks…")
        self._push_status("Running", "Wall stability checks in progress.", None)

        self._start_worker(payload)

    def _on_result(self, result: dict) -> None:
        self.run_button.setEnabled(True)
        if not result.get("ok"):
            self._on_failure(result.get("error", "Analysis failed"))
            return

        self.last_result = dict(result)
        self.last_plot_png = self.last_result.pop("plot_png", None)
        status = self._show_status(result)
        layers = result.get("backfill_layers")
        ka = " | ".join(f"{a['ka_c1']:.3f}" for a in layers) + " (by layer)" if layers else (
            f"{result.get('Ka', '-')} / {result.get('Kp', '-')}")
        self.ka_label.setText(ka)
        self.kp_label.setText(str(result.get("Kp") or "-"))
        self.warning_label.setText(self._bullets(result.get("warnings")))
        c2 = result.get("comb2", {})
        self.slide_label.setText(str(c2.get("sliding", {}).get("fos_d", "-")))

        equ = result.get("equ_overturn") or {}
        if equ:
            self.equ_label.setText(
                f"FoS={equ.get('fos_d', '-')} ({'PASS' if equ.get('passes') else 'FAIL'})"
            )
        else:
            self.equ_label.setText("-")

        bp = c2.get("base_press") or {}
        if bp:
            mid3 = "OK (mid-1/3)" if bp.get("middle_third") else "OUTSIDE mid-1/3"
            self.base_press_label.setText(
                f"q_max={bp.get('q_max', '-')} / q_min={bp.get('q_min', '-')} kPa ({mid3})"
            )
        else:
            self.base_press_label.setText("-")

        stem = result.get("stem") or {}
        if stem:
            design = stem.get("design") or {}
            worst = {key: max((d[key] for d in design.values()), default="-") for key in ("M_Ed", "V_Ed")}
            self.stem_label.setText(f"M_Ed={worst['M_Ed']} kN·m/m | V_Ed={worst['V_Ed']} kN/m")
            self.stem_label.setToolTip("Factored design values at the stem base, larger of the two combinations.\n"
                                       f"Unfactored: M={stem.get('M_max', '-')}, V={stem.get('V_max', '-')}")
        else:
            self.stem_label.setText("-")

        if self.last_plot_png:
            self.plot_canvas.show_png_bytes(self.last_plot_png)
        else:
            self.plot_canvas.show_message("Plot unavailable for this result.")

        for row, key in enumerate(["comb1", "comb2"]):
            comb = result.get(key, {})
            values = [
                comb.get("label", key.upper()),
                str(comb.get("sliding", {}).get("fos_d", "-")),
                str(comb.get("overturn", {}).get("fos_d", "-")),
                str(comb.get("bearing", {}).get("utilisation", "-")).replace("inf", "∞"),
                "PASS" if comb.get("passes") else "FAIL",
            ]
            for col, value in enumerate(values):
                self.results_table.setItem(row, col, QTableWidgetItem(value))

        self.export_bar.set_enabled_state(True)
        self._push_status(
            status,
            f"Ka={'by layer' if layers else result.get('Ka', '-')}, C2 slide={c2.get('sliding', {}).get('fos_d', '-')}",
            result.get("passes"),
        )

    def _on_failure(self, message: str) -> None:
        self._clear_result()
        self.run_button.setEnabled(True)
        self.result_badge.set_pass_state(False)
        self.result_badge.setText("NO RESULT")
        self.plot_canvas.show_message("Wall analysis failed.")
        self._push_status("Error", message, False)
        QMessageBox.critical(self, "Wall Analysis Error", message)

    def export_pdf(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PDF", "retaining_wall.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        try:
            api.export_wall_pdf(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_docx(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save DOCX", "retaining_wall.docx", "Word Files (*.docx)")
        if not path:
            return
        try:
            api.export_wall_docx(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_png(self) -> None:
        if not self.last_plot_png:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PNG", "retaining_wall.png", "PNG Files (*.png)")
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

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
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import api
from api import guards
from desktop.widgets.export_bar import ExportBar
from desktop.widgets.plot_canvas import PlotCanvas
from desktop.widgets.result_badge import ResultBadge
from desktop.widgets.soil_picker import SoilPicker
from desktop.workers import AnalysisPage, cell_value


SLOPE_PRESETS = {
    "Dry Dense Sand (1V:2H) — Hand Check": {
        "soil_model": "homogeneous", "gamma": 19.0, "phi_k": 35.0, "c_k": 0.0,
        "slope_points": "0,0\n6,0\n12,3\n18,3",
        "water_mode": "ru", "ru": 0.0, "surcharge_kpa": 0.0,
        "tbdy2018_enabled": False,
        "n_cx": 14, "n_cy": 14, "n_r": 8, "num_slices": 24,
    },
    "Greco Layered Clay (GeoStudio §2.13)": {
        "soil_model": "layered",
        "slope_points": "0,70\n60,100\n80,100\n200,40\n260,40",
        "layers": [
            {"soil_name": "top", "gamma": 20.38, "phi_k": 29, "c_k": 49, "depth_bottom": 60},
            {"soil_name": "second", "gamma": 17.64, "phi_k": 30, "c_k": 0, "depth_bottom": 65},
            {"soil_name": "third", "gamma": 20.38, "phi_k": 20, "c_k": 7.84, "depth_bottom": 75},
            {"soil_name": "bottom", "gamma": 17.64, "phi_k": 30, "c_k": 0, "depth_bottom": None},
        ],
        "water_mode": "ru", "ru": 0.0, "surcharge_kpa": 0.0,
        "tbdy2018_enabled": False,
        "n_cx": 12, "n_cy": 12, "n_r": 8, "num_slices": 20,
    },
    "Arai-Tagyo Phreatic Slope (GeoStudio §2.12)": {
        "soil_model": "homogeneous", "gamma": 18.82, "phi_k": 15.0, "c_k": 41.65,
        "slope_points": "0,35\n18,35\n48,15\n66,15",
        "water_mode": "phreatic", "phreatic_points": "0,32\n18,29\n36,23\n48,15\n66,15",
        "surcharge_kpa": 0.0, "tbdy2018_enabled": False,
        "n_cx": 12, "n_cy": 12, "n_r": 8, "num_slices": 20,
    },
    "Cutting in Clay + 35 kPa Surcharge (illustrative)": {
        "soil_model": "homogeneous", "gamma": 20.0, "phi_k": 28.0, "c_k": 10.0,
        "slope_points": "0,10\n12,10\n28,0\n40,0",
        "water_mode": "ru", "ru": 0.0, "surcharge_kpa": 35.0,
        "tbdy2018_enabled": False,
        "n_cx": 12, "n_cy": 12, "n_r": 8, "num_slices": 20,
    },
    "TBDY 2018 Pseudo-Static Seismic (kh=0.10)": {
        "soil_model": "homogeneous", "gamma": 20.0, "phi_k": 32.0, "c_k": 12.0,
        "slope_points": "0,8\n12,8\n28,0\n40,0",
        "water_mode": "ru", "ru": 0.1, "surcharge_kpa": 10.0,
        "tbdy2018_enabled": True, "SDS": 0.85, "FS": 1.20, "ground_class": "ZD", "kh": 0.10, "kv": 0.0,
        "n_cx": 12, "n_cy": 12, "n_r": 8, "num_slices": 20,
    },
}


class SlopePage(AnalysisPage):
    """Full PySide6 slope stability module (Bishop/Spencer/Ordinary, layered, phreatic, TBDY 2018)."""

    def __init__(self, status_callback=None):
        super().__init__()
        self.thread_pool = QThreadPool.globalInstance()
        self.last_result: dict | None = None
        self.last_plot_png: bytes | None = None
        self.last_heatmap_png: bytes | None = None
        self._status_callback = status_callback
        self._project_meta = {"project": "GeoDesignApp", "job_ref": "", "calc_by": "", "checked_by": ""}

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        splitter = QSplitter()
        root.addWidget(splitter, 1)

        # ── Left scrollable input drawer ─────────────────────────────────────
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_inner = QWidget()
        left_scroll.setWidget(left_inner)
        left_layout = QVBoxLayout(left_inner)
        left_layout.setContentsMargins(4, 4, 8, 4)
        left_layout.setSpacing(10)

        heading = QLabel("Slope Stability (EC7 §11 & TBDY 2018)")
        heading.setObjectName("pageTitle")
        left_layout.addWidget(heading)

        # Benchmark preset selector
        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Benchmark"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Select an example…", None)
        for name, data in SLOPE_PRESETS.items():
            self.preset_combo.addItem(name, data)
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        preset_row.addWidget(self.preset_combo, 1)
        left_layout.addLayout(preset_row)
        example_note = QLabel("Dense sand: hand-check case. Other presets are illustrative, not verified reproductions.")
        example_note.setWordWrap(True)
        left_layout.addWidget(example_note)

        # 1. Soil model group
        soil_grp = QGroupBox("Soil Model")
        soil_v = QVBoxLayout(soil_grp)
        soil_v.setSpacing(8)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Profile type"))
        self.soil_model_combo = QComboBox()
        self.soil_model_combo.addItem("Homogeneous soil", "homogeneous")
        self.soil_model_combo.addItem("Multi-layer stratigraphy", "layered")
        self.soil_model_combo.currentIndexChanged.connect(self._toggle_soil_model)
        mode_row.addWidget(self.soil_model_combo, 1)
        soil_v.addLayout(mode_row)

        # Homogeneous inputs container
        self.homog_box = QWidget()
        h_form = QFormLayout(self.homog_box)
        h_form.setContentsMargins(0, 0, 0, 0)
        h_form.setSpacing(6)
        self.soil_picker = SoilPicker()
        self.soil_picker.currentIndexChanged.connect(self._apply_selected_soil)
        self.gamma_field = QLineEdit("19.0")
        self.phi_field = QLineEdit("35.0")
        self.c_field = QLineEdit("0.0")
        h_form.addRow("Library preset", self.soil_picker)
        h_form.addRow("Unit weight γ (kN/m³)", self.gamma_field)
        h_form.addRow("Friction angle φ'k (°)", self.phi_field)
        h_form.addRow("Cohesion c'k (kPa)", self.c_field)
        soil_v.addWidget(self.homog_box)

        # Layered stratigraphy container
        self.strat_box = QWidget()
        s_v = QVBoxLayout(self.strat_box)
        s_v.setContentsMargins(0, 0, 0, 0)
        s_v.setSpacing(6)
        self.strat_table = QTableWidget(0, 5)
        self.strat_table.setHorizontalHeaderLabels(["Layer", "γ", "φ'k (°)", "c'k", "z_bot (m)"])
        self.strat_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.strat_table.setMinimumHeight(115)
        s_v.addWidget(self.strat_table)
        sb_row = QHBoxLayout()
        add_l = QPushButton("+ Add Layer")
        add_l.clicked.connect(lambda: self._append_strat_row())
        rem_l = QPushButton("- Remove")
        rem_l.clicked.connect(self._remove_strat_row)
        sb_row.addWidget(add_l)
        sb_row.addWidget(rem_l)
        s_v.addLayout(sb_row)
        self._load_strat_layers(SLOPE_PRESETS["Greco Layered Clay (GeoStudio §2.13)"]["layers"])
        self.strat_box.hide()
        soil_v.addWidget(self.strat_box)
        left_layout.addWidget(soil_grp)

        # 2. Geometry & Surcharge group
        geom_grp = QGroupBox("Slope Geometry & Crest Surcharge")
        g_form = QFormLayout(geom_grp)
        g_form.setSpacing(6)
        self.points_field = QPlainTextEdit("0,0\n6,0\n12,3\n18,3")
        self.points_field.setMaximumHeight(92)
        self.surcharge_field = QLineEdit("0.0")
        self.surcharge_x0_field = QLineEdit("")
        self.surcharge_x0_field.setPlaceholderText("Auto crest start")
        self.surcharge_x1_field = QLineEdit("")
        self.surcharge_x1_field.setPlaceholderText("Auto crest end")
        g_form.addRow("Points (x, y low to high)", self.points_field)
        g_form.addRow("Crest surcharge q (kPa)", self.surcharge_field)
        self.surcharge_type_combo = QComboBox()
        self.surcharge_type_combo.addItem("Variable (A2 Q in Combination 2)", "variable")
        self.surcharge_type_combo.addItem("Permanent (× 1.0)", "permanent")
        g_form.addRow("Surcharge type", self.surcharge_type_combo)
        g_form.addRow("Surcharge x_start (m)", self.surcharge_x0_field)
        g_form.addRow("Surcharge x_end (m)", self.surcharge_x1_field)
        left_layout.addWidget(geom_grp)

        # 3. Pore Water Pressure group
        water_grp = QGroupBox("Groundwater / Pore Pressure")
        w_form = QFormLayout(water_grp)
        w_form.setSpacing(6)
        self.water_mode_combo = QComboBox()
        self.water_mode_combo.addItem("Uniform pore pressure ratio (rᵤ)", "ru")
        self.water_mode_combo.addItem("Phreatic surface polyline (x, y)", "phreatic")
        self.water_mode_combo.currentIndexChanged.connect(self._toggle_water_mode)
        self.ru_field = QLineEdit("0.0")
        self.phreatic_field = QPlainTextEdit("0,32\n18,29\n36,23\n48,15\n66,15")
        self.phreatic_field.setMaximumHeight(74)
        self.phreatic_field.hide()
        w_form.addRow("Water model", self.water_mode_combo)
        w_form.addRow("rᵤ (0 – 0.99)", self.ru_field)
        w_form.addRow("Phreatic points", self.phreatic_field)
        left_layout.addWidget(water_grp)

        # 4. TBDY 2018 Seismic Check group (checkable)
        self.seismic_grp = QGroupBox("TBDY 2018 Pseudo-Static Seismic Check")
        self.seismic_grp.setCheckable(True)
        self.seismic_grp.setChecked(False)
        eq_form = QFormLayout(self.seismic_grp)
        eq_form.setSpacing(6)
        self.sds_field = QLineEdit("0.85")
        self.fs_field = QLineEdit("1.20")
        self.ground_class_combo = QComboBox()
        for gc in ("ZA", "ZB", "ZC", "ZD", "ZE"):
            self.ground_class_combo.addItem(gc, gc)
        self.ground_class_combo.setCurrentText("ZD")
        self.kh_field = QLineEdit("0.10")
        self.kv_field = QLineEdit("0.0")
        eq_form.addRow("SDS", self.sds_field)
        eq_form.addRow("FS", self.fs_field)
        eq_form.addRow("Ground class", self.ground_class_combo)
        eq_form.addRow("Horizontal kh", self.kh_field)
        eq_form.addRow("Vertical kv", self.kv_field)
        left_layout.addWidget(self.seismic_grp)

        # 5. Search Zone & Grid Settings
        zone_grp = QGroupBox("Critical Circle Search Zone & Grid")
        z_grid = QGridLayout(zone_grp)
        z_grid.setSpacing(6)
        self.xc_min_field = QLineEdit(""); self.xc_min_field.setPlaceholderText("Auto")
        self.xc_max_field = QLineEdit(""); self.xc_max_field.setPlaceholderText("Auto")
        self.yc_min_field = QLineEdit(""); self.yc_min_field.setPlaceholderText("Auto")
        self.yc_max_field = QLineEdit(""); self.yc_max_field.setPlaceholderText("Auto")
        self.r_min_field = QLineEdit(""); self.r_min_field.setPlaceholderText("Auto")
        self.r_max_field = QLineEdit(""); self.r_max_field.setPlaceholderText("Auto")
        self.n_cx_field = QLineEdit("12")
        self.n_cy_field = QLineEdit("12")
        self.n_r_field = QLineEdit("8")
        self.num_slices_field = QLineEdit("20")

        z_grid.addWidget(QLabel("xc min / max"), 0, 0)
        z_grid.addWidget(self.xc_min_field, 0, 1)
        z_grid.addWidget(self.xc_max_field, 0, 2)
        z_grid.addWidget(QLabel("yc min / max"), 1, 0)
        z_grid.addWidget(self.yc_min_field, 1, 1)
        z_grid.addWidget(self.yc_max_field, 1, 2)
        z_grid.addWidget(QLabel("r min / max"), 2, 0)
        z_grid.addWidget(self.r_min_field, 2, 1)
        z_grid.addWidget(self.r_max_field, 2, 2)
        z_grid.addWidget(QLabel("Grid n_cx / n_cy"), 3, 0)
        z_grid.addWidget(self.n_cx_field, 3, 1)
        z_grid.addWidget(self.n_cy_field, 3, 2)
        z_grid.addWidget(QLabel("n_r / Slices"), 4, 0)
        z_grid.addWidget(self.n_r_field, 4, 1)
        z_grid.addWidget(self.num_slices_field, 4, 2)
        self.floor_field = QLineEdit()
        self.floor_field.setPlaceholderText("Auto")
        z_grid.addWidget(QLabel("Model floor elevation (m)"), 5, 0)
        z_grid.addWidget(self.floor_field, 5, 1, 1, 2)
        left_layout.addWidget(zone_grp)

        # Kept hidden-compat metadata fields synced from Dashboard
        self.project_field = QLineEdit("GeoDesignApp")
        self.job_ref_field = QLineEdit("")
        self.calc_by_field = QLineEdit("")
        self.checked_by_field = QLineEdit("")

        run_row = QHBoxLayout()
        self.run_button = QPushButton("Run Slope Analysis")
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
        self.fos_label = QLabel("-")
        self.method_label = QLabel("-")
        self.governing_label = QLabel("-")
        self.crosscheck_label = QLabel("-")
        self.seismic_label = QLabel("Off")
        self.warning_label = QLabel("None")
        self.warning_label.setWordWrap(True)

        summary_layout.addWidget(QLabel("Status"), 0, 0)
        summary_layout.addWidget(self.result_badge, 0, 1)
        summary_layout.addWidget(QLabel("Lowest modelled static FoS"), 0, 2)
        summary_layout.addWidget(self.fos_label, 0, 3)
        summary_layout.addWidget(QLabel("Method / Mechanism"), 1, 0)
        summary_layout.addWidget(self.method_label, 1, 1)
        summary_layout.addWidget(QLabel("Governing EC7 DA1 (circle)"), 1, 2)
        summary_layout.addWidget(self.governing_label, 1, 3)
        summary_layout.addWidget(QLabel("Ordinary / Spencer"), 2, 0)
        summary_layout.addWidget(self.crosscheck_label, 2, 1)
        summary_layout.addWidget(QLabel("TBDY 2018 Seismic"), 2, 2)
        summary_layout.addWidget(self.seismic_label, 2, 3)
        summary_layout.addWidget(QLabel("Boundary / Warnings"), 3, 0)
        summary_layout.addWidget(self.warning_label, 3, 1, 1, 3)
        right_layout.addLayout(summary_layout)

        # Tabbed visualization & audit area
        self.output_tabs = QTabWidget()
        self.plot_canvas = PlotCanvas()
        self.heatmap_canvas = PlotCanvas()
        self.output_tabs.addTab(self.plot_canvas, "Cross-Section")
        self.output_tabs.addTab(self.heatmap_canvas, "FoS Contour Heatmap")

        self.slice_table = QTableWidget(0, 9)
        self.slice_table.setHorizontalHeaderLabels(
            ["x (m)", "b (m)", "h (m)", "Base Soil", "W_tot (kN/m)", "α (°)", "u (kPa)", "Resist", "Drive"]
        )
        self.slice_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.output_tabs.addTab(self.slice_table, "Slice Audit Table")

        self.diag_text = QPlainTextEdit()
        self.diag_text.setReadOnly(True)
        self.output_tabs.addTab(self.diag_text, "Search Diagnostics")
        self.check_text = QPlainTextEdit()
        self.check_text.setReadOnly(True)
        self.check_text.setPlainText("Run the dense-sand example to compare a hand calculation.")
        self.output_tabs.addTab(self.check_text, "Check this result")
        right_layout.addWidget(self.output_tabs, 1)

        self.results_table = QTableWidget(2, 4)
        self.results_table.setHorizontalHeaderLabels(
            ["Combination", "FoS d", "Target", "Pass"]
        )
        self.results_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.results_table.setMaximumHeight(112)
        right_layout.addWidget(self.results_table)

        self.export_bar = ExportBar(show_png=True, extra_label="Export Heatmap PNG")
        self.export_bar.set_enabled_state(False)
        self.export_bar.set_handlers(
            on_pdf=self.export_pdf,
            on_docx=self.export_docx,
            on_png=self.export_png,
            on_extra=self.export_heatmap_png,
        )
        right_layout.addWidget(self.export_bar)

        splitter.addWidget(left_scroll)
        splitter.addWidget(right)
        splitter.setSizes([460, 880])

        self._watch_inputs(left_inner)
        self._guard_fields("slope", {
            "gamma": self.gamma_field, "phi_k": self.phi_field, "c_k": self.c_field, "ru": self.ru_field,
            "surcharge_kpa": self.surcharge_field, "surcharge_x_start": self.surcharge_x0_field,
            "surcharge_x_end": self.surcharge_x1_field,
            "SDS": self.sds_field, "FS": self.fs_field, "kh": self.kh_field, "kv": self.kv_field,
            "xc_min": self.xc_min_field, "xc_max": self.xc_max_field, "yc_min": self.yc_min_field,
            "yc_max": self.yc_max_field, "r_min": self.r_min_field, "r_max": self.r_max_field,
            "model_floor": self.floor_field, "n_cx": self.n_cx_field, "n_cy": self.n_cy_field,
            "n_r": self.n_r_field, "num_slices": self.num_slices_field,
        })
        self._push_status("Idle", "No slope run yet.", None)

    # ── UI toggling & strata helpers ─────────────────────────────────────────

    def _toggle_soil_model(self) -> None:
        layered = self.soil_model_combo.currentData() == "layered"
        self.homog_box.setVisible(not layered)
        self.strat_box.setVisible(layered)

    def _toggle_water_mode(self) -> None:
        ph = self.water_mode_combo.currentData() == "phreatic"
        self.ru_field.setEnabled(not ph)
        self.phreatic_field.setVisible(ph)

    def _append_strat_row(self, layer: dict | None = None) -> None:
        ld = layer or {"soil_name": f"Layer {self.strat_table.rowCount() + 1}", "gamma": 19.0, "phi_k": 25.0, "c_k": 10.0, "depth_bottom": None}
        r = self.strat_table.rowCount()
        self.strat_table.insertRow(r)
        self.strat_table.setItem(r, 0, QTableWidgetItem(str(ld.get("soil_name", f"Layer {r + 1}"))))
        self.strat_table.setItem(r, 1, QTableWidgetItem(str(ld.get("gamma", 19.0))))
        self.strat_table.setItem(r, 2, QTableWidgetItem(str(ld.get("phi_k", 25.0))))
        self.strat_table.setItem(r, 3, QTableWidgetItem(str(ld.get("c_k", 0.0))))
        db = ld.get("depth_bottom")
        self.strat_table.setItem(r, 4, QTableWidgetItem("" if db in (None, "", "inf") else str(db)))

    def _load_strat_layers(self, layers: list[dict]) -> None:
        self.strat_table.setRowCount(0)
        for ld in layers:
            self._append_strat_row(ld)

    def _remove_strat_row(self) -> None:
        if self.strat_table.rowCount() <= 1:
            return
        row = self.strat_table.currentRow()
        if row < 0:
            row = self.strat_table.rowCount() - 1
        self.strat_table.removeRow(row)

    def _read_strat_layers(self) -> list[dict]:
        layers = []
        for r in range(self.strat_table.rowCount()):
            name = self.strat_table.item(r, 0).text().strip() if self.strat_table.item(r, 0) else f"Layer {r + 1}"
            gamma, phi_k, c_k, bottom = (cell_value(self.strat_table.item(r, col)) for col in range(1, 5))
            layers.append({
                "soil_name": name,
                "gamma": gamma,
                "phi_k": phi_k,
                "c_k": c_k,
                "depth_bottom": None if bottom == "" else bottom,
            })
        return layers

    def _apply_preset(self) -> None:
        data = self.preset_combo.currentData()
        if data:
            self.load_state(data)

    # ── Metadata & Project State ─────────────────────────────────────────────

    def apply_project_meta(self, meta: dict) -> None:
        self._project_meta = dict(meta)
        self.project_field.setText(str(meta.get("project", "GeoDesignApp")))
        self.job_ref_field.setText(str(meta.get("job_ref", "")))
        self.calc_by_field.setText(str(meta.get("calc_by", "")))
        self.checked_by_field.setText(str(meta.get("checked_by", "")))

    def export_state(self) -> dict:
        return {
            "soil_model": self.soil_model_combo.currentData(),
            "gamma": self.gamma_field.text(),
            "phi_k": self.phi_field.text(),
            "c_k": self.c_field.text(),
            "layers": self._read_strat_layers() if self.strat_table.rowCount() else [],
            "slope_points": self.points_field.toPlainText(),
            "surcharge_kpa": self.surcharge_field.text(),
            "surcharge_x_start": self.surcharge_x0_field.text(),
            "surcharge_x_end": self.surcharge_x1_field.text(),
            "surcharge_type": self.surcharge_type_combo.currentData(),
            "water_mode": self.water_mode_combo.currentData(),
            "ru": self.ru_field.text(),
            "phreatic_points": self.phreatic_field.toPlainText(),
            "tbdy2018_enabled": self.seismic_grp.isChecked(),
            "SDS": self.sds_field.text(),
            "FS": self.fs_field.text(),
            "ground_class": self.ground_class_combo.currentData(),
            "kh": self.kh_field.text(),
            "kv": self.kv_field.text(),
            "xc_min": self.xc_min_field.text(),
            "xc_max": self.xc_max_field.text(),
            "yc_min": self.yc_min_field.text(),
            "yc_max": self.yc_max_field.text(),
            "r_min": self.r_min_field.text(),
            "r_max": self.r_max_field.text(),
            "model_floor": self.floor_field.text(),
            "n_cx": self.n_cx_field.text(),
            "n_cy": self.n_cy_field.text(),
            "n_r": self.n_r_field.text(),
            "num_slices": self.num_slices_field.text(),
        }

    def load_state(self, state: dict) -> None:
        self.invalidate_result()
        sm = state.get("soil_model", "homogeneous")
        idx = self.soil_model_combo.findData(sm)
        if idx >= 0:
            self.soil_model_combo.setCurrentIndex(idx)
        self._toggle_soil_model()

        if state.get("layers"):
            self._load_strat_layers(state["layers"])
        if "slope_points" in state:
            self.points_field.setPlainText(str(state["slope_points"]))
        wm = state.get("water_mode", "ru")
        w_idx = self.water_mode_combo.findData(wm)
        if w_idx >= 0:
            self.water_mode_combo.setCurrentIndex(w_idx)
        self._toggle_water_mode()
        if "phreatic_points" in state:
            self.phreatic_field.setPlainText(str(state["phreatic_points"]))

        self.seismic_grp.setChecked(bool(state.get("tbdy2018_enabled", False)))
        for field in (self.xc_min_field, self.xc_max_field, self.yc_min_field, self.yc_max_field,
                      self.r_min_field, self.r_max_field, self.surcharge_x0_field, self.surcharge_x1_field):
            field.clear()
        self.surcharge_type_combo.setCurrentIndex(int(state.get("surcharge_type") == "permanent"))
        self.floor_field.setText("" if state.get("model_floor") is None else str(state["model_floor"]))
        if state.get("ground_class"):
            self.ground_class_combo.setCurrentText(str(state["ground_class"]))

        for key, field in (
            ("gamma", self.gamma_field), ("phi_k", self.phi_field), ("c_k", self.c_field),
            ("ru", self.ru_field), ("surcharge_kpa", self.surcharge_field),
            ("surcharge_x_start", self.surcharge_x0_field), ("surcharge_x_end", self.surcharge_x1_field),
            ("SDS", self.sds_field), ("FS", self.fs_field), ("kh", self.kh_field), ("kv", self.kv_field),
            ("xc_min", self.xc_min_field), ("xc_max", self.xc_max_field),
            ("yc_min", self.yc_min_field), ("yc_max", self.yc_max_field),
            ("r_min", self.r_min_field), ("r_max", self.r_max_field),
            ("n_cx", self.n_cx_field), ("n_cy", self.n_cy_field),
            ("n_r", self.n_r_field), ("num_slices", self.num_slices_field),
        ):
            if key in state and state[key] is not None:
                field.setText(str(state[key]))

    # ── Analysis lifecycle ───────────────────────────────────────────────────

    def _push_status(self, status: str, summary: str, passes: bool | None) -> None:
        if self._status_callback:
            self._status_callback("Slope", {"status": status, "summary": summary, "passes": passes})

    def _apply_selected_soil(self) -> None:
        soil = self.soil_picker.selected_soil()
        if not soil:
            return
        self.gamma_field.setText(str(soil.get("gamma", "")))
        self.phi_field.setText(str(soil.get("phi_k", "")))
        self.c_field.setText(str(soil.get("c_k", 0)))

    @staticmethod
    def _parse_polyline(text: str) -> list[list[float]]:
        pts = []
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            parts = line.split(";" if ";" in line else ",")
            if len(parts) != 2:
                raise ValueError(f"Point on line {number}: enter one x and one y, such as 12.5, 3.0. "
                                 "Write decimals with a point, not a comma.")
            pts.append([guards.read_number(part, f"Point on line {number}") for part in parts])
        return pts

    def _build_payload(self) -> dict:
        points = self._parse_polyline(self.points_field.toPlainText())
        payload: dict = {
            **self._design_inputs(),
            "slope_points": points,
            "surcharge_type": self.surcharge_type_combo.currentData(),
            **self._numbers("surcharge_kpa", "surcharge_x_start", "surcharge_x_end", "n_cx", "n_cy", "n_r",
                            "num_slices", "xc_min", "xc_max", "yc_min", "yc_max", "r_min", "r_max", "model_floor"),
            "project": self.project_field.text() or "GeoDesignApp",
            "job_ref": self.job_ref_field.text(),
            "calc_by": self.calc_by_field.text(),
            "checked_by": self.checked_by_field.text(),
        }

        if self.soil_model_combo.currentData() == "layered":
            payload["stratigraphy"] = self._read_strat_layers()
            payload["soil_name"] = "Layered Profile"
        else:
            payload["soil_name"] = self.soil_picker.currentText() if self.soil_picker.currentIndex() > 0 else "Soil"
            payload.update(self._numbers("gamma", "phi_k", "c_k"))

        if self.water_mode_combo.currentData() == "phreatic":
            payload["phreatic_surface_points"] = self._parse_polyline(self.phreatic_field.toPlainText())
            payload["ru"] = 0.0
        else:
            payload.update(self._numbers("ru"))

        if self.seismic_grp.isChecked():
            payload["tbdy2018_enabled"] = True
            payload.update(self._numbers("SDS", "FS", "kh", required=True))
            payload.update(self._numbers("kv"))
            payload["ground_class"] = self.ground_class_combo.currentData()
        return payload

    def _run_request(self, payload: dict) -> dict:
        result = api.run_slope_analysis(payload)
        if result.get("ok"):
            result["plot_png"] = api.export_slope_plot_png(result, dpi=130)
            try:
                result["heatmap_png"] = api.export_heatmap_png(result, dpi=130)
            except Exception:
                result["heatmap_png"] = None
        return result

    def run_analysis(self) -> None:
        self.invalidate_result()
        self._clear_result()
        self.result_badge.set_pass_state(None)
        try:
            payload = self._build_payload()
            errors = api.validate_slope_params(payload)
            if errors:
                raise ValueError("\n".join(errors))
        except Exception as exc:
            self._reject_input("Slope", exc)
            return

        self.run_button.setEnabled(False)
        self.result_badge.set_running()
        self.plot_canvas.show_message("Running critical slip-circle search…")
        self.heatmap_canvas.show_message("Computing FoS contour surface…")
        self._push_status("Running", "Slope search in progress.", None)

        self._start_worker(payload)

    def _on_result(self, result: dict) -> None:
        self.run_button.setEnabled(True)
        if not result.get("ok"):
            self._on_failure(result.get("error", "Analysis failed"))
            return

        self.last_result = dict(result)
        self.last_plot_png = self.last_result.pop("plot_png", None)
        self.last_heatmap_png = self.last_result.pop("heatmap_png", None)
        needs_review = (
            result.get("passes") is not True
            or result.get("ec7_da_passes") is False
            or bool(result.get("boundary_warning") or result.get("warnings"))
        )
        status = "Review checks" if needs_review else "Calculated"
        if guards.result_status(result) == guards.NOT_ASSESSED:
            status = self._show_status(result)
        else:
            self.result_badge.set_pass_state(None)
            self.result_badge.setText(status)
        self.check_text.setPlainText("\n\n".join(api.slope_check_lines(result)))

        fos_char = result.get("fos_char", "-")
        mech = result.get("governing_mechanism", "circular")
        self.fos_label.setText(f"{fos_char}  (circ={result.get('fos_char_circular', fos_char)})")
        self.method_label.setText("Dry planar" if mech == "infinite_slope" else result.get("method", "-"))
        self.governing_label.setText(str(result.get("governing_combination", "-")))

        ord_v = result.get("fos_ordinary")
        sp_v = result.get("fos_spencer")
        if sp_v is not None and not (result.get("methods") or {}).get("spencer", {}).get("converged"):
            sp_v = "not converged"
        self.crosscheck_label.setText(
            f"Ord={ord_v if ord_v is not None else '-'}  |  Sp={sp_v if sp_v is not None else '-'}"
        )

        tbdy = (result.get("standards") or {}).get("TBDY2018") or {}
        if tbdy.get("enabled"):
            self.seismic_label.setText(
                f"FoS={tbdy.get('fos')} (target {'met' if tbdy.get('passes') else 'not met'}, min 1.10)\n"
                "Compliance not assessed"
            )
        else:
            self.seismic_label.setText("Off")

        bw = result.get("boundary_warning")
        warn_list = list(result.get("warnings") or [])
        if bw and bw not in warn_list:
            warn_list.insert(0, bw)
        hidden = len(warn_list) - 3
        self.warning_label.setText(self._bullets(warn_list[:3]) + (
            f"\n+ {hidden} more under Search Diagnostics" if hidden > 0 else ""))

        if self.last_plot_png:
            self.plot_canvas.show_png_bytes(self.last_plot_png)
        else:
            self.plot_canvas.show_message("Plot unavailable for this result.")

        if self.last_heatmap_png:
            self.heatmap_canvas.show_png_bytes(self.last_heatmap_png)
        else:
            self.heatmap_canvas.show_message("Heatmap unavailable for this search grid.")

        # Populate Slice Audit table
        sdata = result.get("slice_data") or []
        self.slice_table.setRowCount(len(sdata))
        for r_i, s in enumerate(sdata):
            vals = [
                f"{s.get('x', 0):.2f}", f"{s.get('width', 0):.2f}", f"{s.get('height', 0):.2f}",
                str(s.get("base_soil", "-")), f"{s.get('weight_total', s.get('weight', 0)):.1f}",
                f"{s.get('alpha', 0):.1f}", f"{s.get('u', 0):.1f}",
                f"{s.get('resisting_force', 0):.1f}", f"{s.get('driving_force', 0):.1f}",
            ]
            for c_i, v in enumerate(vals):
                self.slice_table.setItem(r_i, c_i, QTableWidgetItem(v))

        # Populate Search Diagnostics
        diag = result.get("search_diagnostics") or {}
        zone = result.get("search_zone") or {}
        cc = result.get("critical_circle") or {}
        diag_lines = [
            f"Critical Circle : cx={cc.get('cx')} m, cy={cc.get('cy')} m, r={cc.get('r')} m",
            f"Search Zone     : xc=[{zone.get('xc_min', '-')}, {zone.get('xc_max', '-')}], "
            f"yc=[{zone.get('yc_min', '-')}, {zone.get('yc_max', '-')}], "
            f"r=[{zone.get('r_min', '-')}, {zone.get('r_max', '-')}]",
            f"Model floor     : {zone.get('model_floor', 'Auto')} m",
            f"Circles Tested  : {diag.get('tested', result.get('n_circles_tested', '-'))}  |  "
            f"Valid: {diag.get('valid', '-')}",
            f"Rejections      : invalid_geom={diag.get('rejected_invalid_geometry', 0)}, "
            f"few_slices={diag.get('rejected_too_few_slices', 0)}, "
            f"tiny_mass={diag.get('rejected_tiny_mass', 0)}, "
            f"low_driving={diag.get('rejected_low_driving', 0)}, "
            f"nonconv={diag.get('rejected_nonconvergent', 0)}, "
            f"open={diag.get('rejected_open_arc', 0)}, below_floor={diag.get('rejected_below_floor', 0)}",
            f"EC7 DA2 / DA3   : DA2 FoS_d={(result.get('da2') or {}).get('fos_d', '-')}, "
            f"DA3 FoS_d={(result.get('da3') or {}).get('fos_d', '-')}",
        ]
        if warn_list:
            diag_lines.append("Warnings:")
            diag_lines.extend(f"  - {w}" for w in warn_list)
        self.diag_text.setPlainText("\n".join(diag_lines))

        for row, key in enumerate(["comb1", "comb2"]):
            comb = result.get(key, {})
            values = [
                comb.get("label", key.upper()),
                str(comb.get("fos_d", "-")),
                str(comb.get("target", "1.00")),
                "PASS" if comb.get("passes") else "FAIL",
            ]
            for col, value in enumerate(values):
                self.results_table.setItem(row, col, QTableWidgetItem(value))

        self.export_bar.set_enabled_state(True)
        summary = f"FoS={fos_char}, gov={result.get('governing_combination', '-')}"
        if bw:
            summary += " [boundary warn]"
        self._push_status(status, summary, None)

    def _clear_result(self) -> None:
        self.last_result = self.last_plot_png = self.last_heatmap_png = None
        self.export_bar.set_enabled_state(False)
        for label in (self.fos_label, self.method_label, self.governing_label,
                      self.crosscheck_label, self.seismic_label, self.warning_label):
            label.setText("-")
        self.plot_canvas.show_message("No current slope result.")
        self.heatmap_canvas.show_message("No current slope result.")
        self.slice_table.setRowCount(0)
        self.results_table.clearContents()
        self.diag_text.clear()
        self.check_text.setPlainText("No current slope result.")

    def _on_failure(self, message: str) -> None:
        self._clear_result()
        self.run_button.setEnabled(True)
        self.result_badge.set_pass_state(False)
        self.result_badge.setText("NO RESULT")
        self.warning_label.setText(message)
        self.plot_canvas.show_message("Slope analysis failed.")
        self._push_status("Error", message, False)
        QMessageBox.critical(self, "Slope Analysis Error", message)

    # ── Exports ──────────────────────────────────────────────────────────────

    def export_pdf(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PDF", "slope_stability.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        try:
            api.export_pdf(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_docx(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save DOCX", "slope_stability.docx", "Word Files (*.docx)")
        if not path:
            return
        try:
            api.export_docx(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_png(self) -> None:
        if not self.last_plot_png:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Section PNG", "slope_section.png", "PNG Files (*.png)")
        if not path:
            return
        try:
            Path(path).write_bytes(self.last_plot_png)
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_heatmap_png(self) -> None:
        if not self.last_heatmap_png:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Heatmap PNG", "slope_heatmap.png", "PNG Files (*.png)")
        if not path:
            return
        try:
            Path(path).write_bytes(self.last_heatmap_png)
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def _meta(self) -> dict:
        return {
            "project": self.project_field.text() or "GeoDesignApp",
            "job_ref": self.job_ref_field.text(),
            "calc_by": self.calc_by_field.text(),
            "checked_by": self.checked_by_field.text(),
        }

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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import api
from desktop.widgets.export_bar import ExportBar
from desktop.widgets.plot_canvas import PlotCanvas
from desktop.widgets.result_badge import ResultBadge
from desktop.workers import AnalysisPage, cell_value


PILE_PRESETS = {
    "Driven Concrete — Clay over Sand (15 m)": {
        "pile_type": "driven", "material": "concrete",
        "diameter": 0.6, "length": 15.0, "Gk": 900.0, "Qk": 250.0,
        "layers": [
            {"label": "Firm Clay", "soil_type": "clay", "thickness": 6.0, "gamma": 18.5, "phi_k": 0.0, "c_k": 55.0},
            {"label": "Dense Sand", "soil_type": "sand", "thickness": 9.0, "gamma": 19.5, "phi_k": 35.0, "c_k": 0.0},
        ],
    },
    "Bored Concrete — Stiff Clay (12 m)": {
        "pile_type": "bored", "material": "concrete",
        "diameter": 0.75, "length": 12.0, "Gk": 650.0, "Qk": 180.0,
        "layers": [
            {"label": "Made Ground", "soil_type": "clay", "thickness": 2.0, "gamma": 17.5, "phi_k": 0.0, "c_k": 25.0},
            {"label": "London Clay", "soil_type": "clay", "thickness": 10.0, "gamma": 20.0, "phi_k": 0.0, "c_k": 90.0},
        ],
    },
    "CFA Concrete — Layered Sand (14 m)": {
        "pile_type": "CFA", "material": "concrete",
        "diameter": 0.5, "length": 14.0, "Gk": 750.0, "Qk": 200.0,
        "layers": [
            {"label": "Medium Sand", "soil_type": "sand", "thickness": 5.0, "gamma": 18.0, "phi_k": 31.0, "c_k": 0.0},
            {"label": "Dense Gravelly Sand", "soil_type": "sand", "thickness": 9.0, "gamma": 20.0, "phi_k": 37.0, "c_k": 0.0},
        ],
    },
}


class PilePage(AnalysisPage):
    """Full PySide6 desktop module for EC7 §7 axial pile capacity."""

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

        # ── Left scrollable input drawer ─────────────────────────────────────
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_inner = QWidget()
        left_scroll.setWidget(left_inner)
        left_layout = QVBoxLayout(left_inner)
        left_layout.setContentsMargins(4, 4, 8, 4)
        left_layout.setSpacing(10)

        heading = QLabel("Axial Pile Capacity (EC7 §7)")
        heading.setObjectName("pageTitle")
        left_layout.addWidget(heading)

        # Presets
        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Select preset…", None)
        for pname, pdata in PILE_PRESETS.items():
            self.preset_combo.addItem(pname, pdata)
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        preset_row.addWidget(self.preset_combo, 1)
        left_layout.addLayout(preset_row)

        # Pile properties group
        pile_grp = QGroupBox("Pile Geometry && Installation")
        pile_form = QFormLayout(pile_grp)
        pile_form.setSpacing(8)

        self.pile_type_combo = QComboBox()
        for pt in ("driven", "bored", "CFA"):
            self.pile_type_combo.addItem(pt.title() if pt != "CFA" else "CFA", pt)
        self.material_combo = QComboBox()
        self.material_combo.addItem("Concrete (δ/φ' = 2/3)", "concrete")
        self.material_combo.addItem("Steel (δ/φ' = 1/2)", "steel")

        self.diameter_field = QLineEdit("0.6")
        self.length_field = QLineEdit("15.0")
        self.gamma_conc_field = QLineEdit("24.0")
        self.water_field = QLineEdit("")
        self.water_field.setPlaceholderText("Blank = no water above the toe")
        self.model_factor_field = QLineEdit("")
        self.model_factor_field.setPlaceholderText("From your National Annex")

        pile_form.addRow("Pile type", self.pile_type_combo)
        pile_form.addRow("Material", self.material_combo)
        pile_form.addRow("Diameter D (m)", self.diameter_field)
        pile_form.addRow("Embedment length L (m)", self.length_field)
        pile_form.addRow("Unit weight γ_c (kN/m³), for information", self.gamma_conc_field)
        pile_form.addRow("Groundwater depth z_w (m)", self.water_field)
        pile_form.addRow("Model factor on resistance", self.model_factor_field)
        left_layout.addWidget(pile_grp)

        # Axial loads group
        load_grp = QGroupBox("Characteristic Axial Loads")
        load_form = QFormLayout(load_grp)
        load_form.setSpacing(8)
        self.gk_field = QLineEdit("900.0")
        self.qk_field = QLineEdit("250.0")
        load_form.addRow("Permanent load Gk (kN)", self.gk_field)
        load_form.addRow("Variable load Qk (kN)", self.qk_field)
        left_layout.addWidget(load_grp)

        # Soil strata group
        strata_grp = QGroupBox("Soil Strata Along Pile Shaft")
        strata_layout = QVBoxLayout(strata_grp)
        strata_layout.setSpacing(6)

        self.layers_table = QTableWidget(0, 8)
        self.layers_table.setHorizontalHeaderLabels(
            ["Label", "Type", "h (m)", "γ", "φ'k (°)", "cu (kPa)", "K_s", "Clay alpha"]
        )
        self.layers_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.layers_table.setMinimumHeight(150)
        strata_layout.addWidget(self.layers_table)

        layer_btns = QHBoxLayout()
        add_btn = QPushButton("+ Add Layer")
        add_btn.clicked.connect(lambda: self._append_layer_row())
        rem_btn = QPushButton("- Remove")
        rem_btn.clicked.connect(self._remove_selected_layer)
        sync_btn = QPushButton("Sync L = Σh")
        sync_btn.clicked.connect(self._sync_length_from_layers)
        layer_btns.addWidget(add_btn)
        layer_btns.addWidget(rem_btn)
        layer_btns.addWidget(sync_btn)
        strata_layout.addLayout(layer_btns)
        left_layout.addWidget(strata_grp)

        # Populate default 2-layer profile
        self._load_layers(PILE_PRESETS["Driven Concrete — Clay over Sand (15 m)"]["layers"])

        run_row = QHBoxLayout()
        self.run_button = QPushButton("Run Pile Analysis")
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

        summary = QGridLayout()
        summary.setHorizontalSpacing(14)
        summary.setVerticalSpacing(6)

        self.result_badge = ResultBadge()
        self.rc_label = QLabel("-")
        self.rb_rs_label = QLabel("-")
        self.gov_label = QLabel("-")
        self.util_label = QLabel("-")
        self.warning_label = QLabel("None")
        self.warning_label.setWordWrap(True)

        summary.addWidget(QLabel("EC7 DA1 Status"), 0, 0)
        summary.addWidget(self.result_badge, 0, 1)
        summary.addWidget(QLabel("Characteristic R_c,k"), 0, 2)
        summary.addWidget(self.rc_label, 0, 3)
        summary.addWidget(QLabel("Base / Shaft (R_b,k / R_s,k)"), 1, 0)
        summary.addWidget(self.rb_rs_label, 1, 1)
        summary.addWidget(QLabel("Governing / Utilisation"), 1, 2)
        summary.addWidget(self.gov_label, 1, 3)
        summary.addWidget(QLabel("Notes / Warnings"), 2, 0)
        summary.addWidget(self.warning_label, 2, 1, 1, 3)
        right_layout.addLayout(summary)

        self.output_tabs = QTabWidget()
        self.plot_canvas = PlotCanvas()
        self.output_tabs.addTab(self.plot_canvas, "Pile Profile & Shaft Diagram")

        self.layer_results_table = QTableWidget(0, 8)
        self.layer_results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.layer_results_table.setHorizontalHeaderLabels(
            ["Layer", "Type", "z_top–z_bot (m)", "σ'_v,mean (kPa)", "α", "q_s,k (kPa)", "A_s (m²)", "R_s,k (kN)"]
        )
        self.layer_results_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.output_tabs.addTab(self.layer_results_table, "Per-Layer Shaft Breakdown")
        right_layout.addWidget(self.output_tabs, 1)

        self.results_table = QTableWidget(2, 7)
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results_table.setHorizontalHeaderLabels(
            ["Combination", "γ_b / γ_s", "F_c,d (kN)", "R_b,d (kN)", "R_s,d (kN)", "R_c,d (kN)", "η / Pass"]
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
        splitter.setSizes([470, 860])

        self._watch_inputs(left_inner)
        self._guard_fields("pile", {
            "diameter": self.diameter_field, "length": self.length_field,
            "gamma_concrete": self.gamma_conc_field, "z_w": self.water_field,
            "Gk": self.gk_field, "Qk": self.qk_field, "model_factor": self.model_factor_field,
        })
        self._push_status("Idle", "Ready for EC7 §7 axial pile analysis.", None)

    # ── Strata helpers ───────────────────────────────────────────────────────

    def _append_layer_row(self, layer: dict | None = None) -> None:
        ld = layer or {
            "label": f"Layer {self.layers_table.rowCount() + 1}",
            "soil_type": "sand",
            "thickness": 5.0,
            "gamma": 19.0,
            "phi_k": 32.0,
            "c_k": 0.0,
            "K_s": "",
        }
        row = self.layers_table.rowCount()
        self.layers_table.insertRow(row)

        self.layers_table.setItem(row, 0, QTableWidgetItem(str(ld.get("label", f"Layer {row + 1}"))))

        type_combo = QComboBox()
        type_combo.addItem("clay", "clay")
        type_combo.addItem("sand", "sand")
        idx = 0 if str(ld.get("soil_type", "sand")).lower() == "clay" else 1
        type_combo.setCurrentIndex(idx)
        type_combo.currentIndexChanged.connect(self.invalidate_result)
        self.layers_table.setCellWidget(row, 1, type_combo)

        self.layers_table.setItem(row, 2, QTableWidgetItem(str(ld.get("thickness", 5.0))))
        self.layers_table.setItem(row, 3, QTableWidgetItem(str(ld.get("gamma", 19.0))))
        self.layers_table.setItem(row, 4, QTableWidgetItem(str(ld.get("phi_k", 0.0))))
        self.layers_table.setItem(row, 5, QTableWidgetItem(str(ld.get("c_k", 0.0))))
        alpha = ld.get("alpha")
        self.layers_table.setItem(row, 7, QTableWidgetItem("" if alpha is None else str(alpha)))
        ks = ld.get("K_s")
        self.layers_table.setItem(row, 6, QTableWidgetItem("" if ks in (None, "") else str(ks)))

    def _load_layers(self, layers: list[dict]) -> None:
        self.layers_table.setRowCount(0)
        for ld in layers:
            self._append_layer_row(ld)
        self._sync_length_from_layers()

    def _remove_selected_layer(self) -> None:
        if self.layers_table.rowCount() <= 1:
            return
        row = self.layers_table.currentRow()
        if row < 0:
            row = self.layers_table.rowCount() - 1
        self.layers_table.removeRow(row)
        self._sync_length_from_layers()

    def _sync_length_from_layers(self) -> None:
        total = 0.0
        for row in range(self.layers_table.rowCount()):
            item = self.layers_table.item(row, 2)
            if item and item.text().strip():
                try:
                    total += float(item.text())
                except ValueError:
                    pass
        if total > 0:
            self.length_field.setText(f"{total:.2f}".rstrip("0").rstrip("."))

    def _read_layers(self) -> list[dict]:
        layers = []
        for row in range(self.layers_table.rowCount()):
            lbl_item = self.layers_table.item(row, 0)
            type_w = self.layers_table.cellWidget(row, 1)
            th_item = self.layers_table.item(row, 2)
            g_item = self.layers_table.item(row, 3)
            phi_item = self.layers_table.item(row, 4)
            c_item = self.layers_table.item(row, 5)
            ks_item = self.layers_table.item(row, 6)

            soil_type = type_w.currentData() if isinstance(type_w, QComboBox) else "sand"
            ld = {
                "label": lbl_item.text().strip() if lbl_item else f"Layer {row + 1}",
                "soil_type": soil_type,
                "thickness": cell_value(th_item),
                "gamma": cell_value(g_item),
                "phi_k": cell_value(phi_item),
                "c_k": cell_value(c_item),
            }
            if ks_item and ks_item.text().strip():
                ld["K_s"] = cell_value(ks_item)
            alpha_item = self.layers_table.item(row, 7)
            if alpha_item and alpha_item.text().strip():
                ld["alpha"] = cell_value(alpha_item)
            layers.append(ld)
        return layers

    def _apply_preset(self) -> None:
        data = self.preset_combo.currentData()
        if not data:
            return
        self.load_state(data)

    # ── State & Metadata ─────────────────────────────────────────────────────

    def apply_project_meta(self, meta: dict) -> None:
        self._project_meta = dict(meta)

    def export_state(self) -> dict:
        return {
            "pile_type": self.pile_type_combo.currentData(),
            "material": self.material_combo.currentData(),
            "diameter": self.diameter_field.text(),
            "length": self.length_field.text(),
            "gamma_concrete": self.gamma_conc_field.text(),
            "z_w": self.water_field.text(),
            "Gk": self.gk_field.text(),
            "Qk": self.qk_field.text(),
            "model_factor": self.model_factor_field.text(),
            "layers": self._read_layers(),
        }

    def load_state(self, state: dict) -> None:
        self.invalidate_result()
        pt = state.get("pile_type")
        if pt:
            idx = self.pile_type_combo.findData(pt)
            if idx >= 0:
                self.pile_type_combo.setCurrentIndex(idx)
        mat = state.get("material")
        if mat:
            idx = self.material_combo.findData(mat)
            if idx >= 0:
                self.material_combo.setCurrentIndex(idx)
        # Loading the table suggests a length. Explicit project values must take precedence.
        if state.get("layers"):
            self._load_layers(state["layers"])
        for key, field in (
            ("diameter", self.diameter_field),
            ("length", self.length_field),
            ("gamma_concrete", self.gamma_conc_field),
            ("Gk", self.gk_field),
            ("Qk", self.qk_field),
        ):
            if key in state and state[key] is not None:
                field.setText(str(state[key]))
        for key, field in (("z_w", self.water_field), ("model_factor", self.model_factor_field)):
            value = state.get(key)   # absent in older projects and presets
            field.setText("" if value is None else str(value))

    # ── Analysis lifecycle ───────────────────────────────────────────────────

    def _push_status(self, status: str, summary: str, passes: bool | None) -> None:
        if self._status_callback:
            self._status_callback("Pile", {"status": status, "summary": summary, "passes": passes})

    def _build_payload(self) -> dict:
        layers = self._read_layers()
        return {
            **self._design_inputs(),
            "pile_type": self.pile_type_combo.currentData(),
            "material": self.material_combo.currentData(),
            **self._numbers("diameter", "length", "gamma_concrete", "z_w", "Gk", "Qk", "model_factor"),
            "layers": layers,
        }

    def _run_request(self, payload: dict) -> dict:
        result = api.run_pile_analysis(payload)
        if result.get("ok"):
            result["plot_png"] = api.export_pile_plot_png(result, dpi=130)
        return result

    def _clear_result(self) -> None:
        self.last_result = self.last_plot_png = None
        self.export_bar.set_enabled_state(False)
        self.results_table.clearContents()
        self.layer_results_table.setRowCount(0)
        for label in (self.rc_label, self.rb_rs_label, self.gov_label, self.warning_label):
            label.setText("-")
        self.plot_canvas.show_message("No current result.")

    def run_analysis(self) -> None:
        self.invalidate_result()
        self._clear_result()
        self.result_badge.set_pass_state(None)
        try:
            payload = self._build_payload()
            errors = api.validate_pile_params(payload)
            if errors:
                raise ValueError("\n".join(errors))
        except Exception as exc:
            self._reject_input("Pile", exc)
            return

        self.run_button.setEnabled(False)
        self.result_badge.set_running()
        self.plot_canvas.show_message("Running EC7 §7 pile capacity analysis…")
        self._push_status("Running", "Axial pile capacity check in progress.", None)

        self._start_worker(payload)

    def _on_result(self, result: dict) -> None:
        self.run_button.setEnabled(True)
        if not result.get("ok"):
            self._on_failure("; ".join(result.get("errors") or [result.get("error", "Analysis failed")]))
            return

        self.last_result = dict(result)
        self.last_plot_png = self.last_result.pop("plot_png", None)
        passes = result.get("passes")
        status = self._show_status(result)

        self.rc_label.setText(f"{result.get('R_c_k', '-')} kN")
        self.rb_rs_label.setText(f"{result.get('R_b_k', '-')} / {result.get('R_s_k', '-')} kN")
        gov_k = "comb2" if result.get("governing") == "DA1-C2" else "comb1"
        gov_util = (result.get(gov_k) or {}).get("utilisation", "-")
        self.gov_label.setText(f"{result.get('governing', '-')}  (η = {gov_util})")
        self.warning_label.setText(self._bullets(result.get("warnings")))

        if self.last_plot_png:
            self.plot_canvas.show_png_bytes(self.last_plot_png)
        else:
            self.plot_canvas.show_message("Plot unavailable for this result.")

        # Layer breakdown table
        lrs = result.get("layer_results") or []
        self.layer_results_table.setRowCount(len(lrs))
        for r_i, lr in enumerate(lrs):
            vals = [
                str(lr.get("label", "-")),
                str(lr.get("soil_type", "-")),
                f"{lr.get('z_top', 0):.1f}–{lr.get('z_bot', 0):.1f}",
                str(lr.get("sigma_v_mid", "-")),
                str(lr.get("alpha", "-")),
                str(lr.get("q_s_k", "-")),
                str(lr.get("A_s", "-")),
                str(lr.get("R_s_k", "-")),
            ]
            for c_i, val in enumerate(vals):
                self.layer_results_table.setItem(r_i, c_i, QTableWidgetItem(val))

        # DA1 table
        for row, key in enumerate(("comb1", "comb2")):
            comb = result.get(key, {})
            vals = [
                comb.get("label", key.upper()),
                f"{comb.get('gamma_b', '-')} / {comb.get('gamma_s', '-')}",
                str(comb.get("F_c_d", "-")),
                str(comb.get("R_b_d", "-")),
                str(comb.get("R_s_d", "-")),
                str(comb.get("R_c_d", "-")),
                f"{comb.get('utilisation', '-')} ({'PASS' if comb.get('passes') else 'FAIL'})",
            ]
            for col, val in enumerate(vals):
                self.results_table.setItem(row, col, QTableWidgetItem(val))

        self.export_bar.set_enabled_state(True)
        self._push_status(
            status,
            f"R_c,k={result.get('R_c_k', '-')} kN, {result.get('governing', '-')}, η={gov_util}",
            passes,
        )

    def _on_failure(self, message: str) -> None:
        self._clear_result()
        self.run_button.setEnabled(True)
        self.result_badge.set_pass_state(False)
        self.result_badge.setText("NO RESULT")
        self.plot_canvas.show_message("Pile analysis failed.")
        self._push_status("Error", message, False)
        QMessageBox.critical(self, "Pile Analysis Error", message)

    # ── Exports ──────────────────────────────────────────────────────────────

    def _meta(self) -> dict:
        return {
            "project": self._project_meta.get("project") or "GeoDesignApp",
            "job_ref": self._project_meta.get("job_ref", ""),
            "calc_by": self._project_meta.get("calc_by", ""),
            "checked_by": self._project_meta.get("checked_by", ""),
            "client": self._project_meta.get("client", ""),
        }

    def export_pdf(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Pile PDF", "pile_capacity.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        try:
            api.export_pile_pdf(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_docx(self) -> None:
        if not self.last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Pile DOCX", "pile_capacity.docx", "Word Files (*.docx)")
        if not path:
            return
        try:
            api.export_pile_docx(self.last_result, path, **self._meta())
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def export_png(self) -> None:
        if not self.last_plot_png:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Pile PNG", "pile_profile.png", "PNG Files (*.png)")
        if not path:
            return
        try:
            Path(path).write_bytes(self.last_plot_png)
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

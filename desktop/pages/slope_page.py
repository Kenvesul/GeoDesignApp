"""Slope stability: Bishop, Spencer and Ordinary, layers, groundwater, EC7 DA1 and TBDY 2018."""
from PySide6.QtWidgets import QCheckBox, QGridLayout, QGroupBox, QLabel, QPlainTextEdit, QTabWidget

import api
from api import guards
from desktop.pages.analysis_page import AnalysisPage, fill_table, result_table
from desktop.project_file import parse_polyline
from desktop.widgets.plot_canvas import PlotCanvas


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
        "noncircular": True,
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
        "tbdy2018_enabled": True, "SDS": 0.85, "FS": 1.20, "ground_class": "ZD", "kh": 0.10, "kv": 0.05,
        "n_cx": 12, "n_cy": 12, "n_r": 8, "num_slices": 20,
    },
}
ZONE = ("xc_min", "xc_max", "yc_min", "yc_max", "r_min", "r_max", "model_floor")
GRID = ("n_cx", "n_cy", "n_r", "num_slices")
OTHER = ("surcharge_kpa", "surcharge_x_start", "surcharge_x_end", "crack_depth", "crack_water")


class SlopePage(AnalysisPage):
    NAME, KIND = "Slope", "slope"
    TITLE = "Slope Stability (EC7 §11 & TBDY 2018)"
    BUSY = "Searching for the critical slip surface…"
    PRESETS = SLOPE_PRESETS
    PRESET_LABELS = "Benchmark", "Select an example…"
    FILES = "slope_stability", "slope_section"
    VALUES = {"fos": "Lowest modelled static FoS", "method": "Method / Mechanism", "governing": "Governing EC7 DA1",
              "crosscheck": "Ordinary / Spencer", "seismic": "TBDY 2018 Seismic"}
    TABLE = "Combination", "FoS d", "Target", "Pass"

    def _build_inputs(self) -> None:
        field = self._field
        note = QLabel("Dense sand: hand-check case. Other presets are illustrative, not verified reproductions.")
        note.setWordWrap(True)
        self._inputs.addWidget(note)
        self._soil_profile("Soil Model", "Homogeneous soil", "Multi-layer stratigraphy", self._soil_rows("19.0", "35.0"),
                           SLOPE_PRESETS["Greco Layered Clay (GeoStudio §2.13)"]["layers"])
        self._form("Slope Geometry && Crest Surcharge", [
            ("Points (x, y low to high)", self._text("slope_points", "0,0\n6,0\n12,3\n18,3", 92)),
            ("Crest surcharge q (kPa)", field("surcharge_kpa", "0.0")),
            ("Surcharge type", self._choice("surcharge_type", {"variable": "Variable (A2 Q in Combination 2)",
                                                               "permanent": "Permanent (× 1.0)"})),
            ("Surcharge x_start (m)", field("surcharge_x_start", hint="Auto crest start")),
            ("Surcharge x_end (m)", field("surcharge_x_end", hint="Auto crest end")),
        ])
        self._water_form = self._form("Groundwater / Pore Pressure", [
            ("Water model", self._choice("water_mode", {
                "ru": "Uniform pore pressure ratio (rᵤ)", "phreatic": "Phreatic surface polyline (x, y)"},
                self._water_mode_changed)),
            ("rᵤ (0 – 0.99)", field("ru", "0.0")),
            ("Phreatic points", self._text("phreatic_points", "0,32\n18,29\n36,23\n48,15\n66,15", 74)),
        ])
        self._water_mode_changed()
        noncircular = self._flag("noncircular", QCheckBox("Also check non-circular surfaces (Spencer)"))
        noncircular.setToolTip(
            "Searches surfaces of straight pieces that can follow a weak layer, for every check on this page.")
        self._form("Tension Crack && Slip Surfaces", [
            ("Tension crack depth (m)", field("crack_depth", hint="No crack")),
            ("Water depth in crack (m)", field("crack_water", hint="Full of water")),
            noncircular,
        ])
        ground = self._choice("ground_class", {name: name for name in sorted(api.TBDY2018_GROUND_CLASSES)})
        ground.setCurrentText("ZD")
        self._form("TBDY 2018 Pseudo-Static Seismic Check", [
            ("SDS", field("SDS", "0.85")),
            ("FS", field("FS", "1.20")),
            ("Ground class", ground),
            ("Horizontal kh", field("kh", "0.10")),
            ("Vertical kv (±)", field(
                "kv", "0.05", tip="Half of kh (TBDY 2018, 16.13.9). Enter the size only. It is run upward and downward,\n"
                                  "and the lower factor is kept.")),
        ], flag="tbdy2018_enabled")

        zone = QGroupBox("Critical Circle Search Zone && Grid")
        grid = QGridLayout(zone)
        grid.setSpacing(6)
        rows = [("xc min / max", "xc_min", "xc_max"), ("yc min / max", "yc_min", "yc_max"), ("r min / max", "r_min", "r_max"),
                ("Grid n_cx / n_cy", "n_cx", "n_cy"), ("n_r / Slices", "n_r", "num_slices"),
                ("Model floor elevation (m)", "model_floor")]
        start = dict(n_cx="12", n_cy="12", n_r="8", num_slices="20")
        for row, (label, *keys) in enumerate(rows):
            grid.addWidget(QLabel(label), row, 0)
            for column, key in enumerate(keys, 1):
                widget = field(key, start.get(key, ""), hint="" if key in start else "Auto")
                grid.addWidget(widget, row, column, 1, 3 - len(keys))
        self._inputs.addWidget(zone)

    def _is_phreatic(self) -> bool:
        return self.choices["water_mode"].currentData() == "phreatic"

    def _water_mode_changed(self) -> None:
        self._water_form.setRowVisible(self.fields["ru"], not self._is_phreatic())
        self._water_form.setRowVisible(self.texts["phreatic_points"], self._is_phreatic())

    def _build_payload(self) -> dict:
        payload = {
            **self._design_inputs(),
            "slope_points": parse_polyline(self.texts["slope_points"].toPlainText()),
            "surcharge_type": self.choices["surcharge_type"].currentData(),
            **self._numbers(*OTHER, *ZONE, *GRID),
            "noncircular": self.flags["noncircular"].isChecked(),
        }
        if self._is_layered():
            payload |= {"soil_name": "Layered Profile", "stratigraphy": self.layers.read()}
        else:
            payload |= {"soil_name": self._soil_name("Soil"), **self._numbers("gamma", "phi_k", "c_k")}
        if self._is_phreatic():
            payload |= {"ru": 0.0, "phreatic_surface_points": parse_polyline(self.texts["phreatic_points"].toPlainText())}
        else:
            payload |= self._numbers("ru")
        if self.flags["tbdy2018_enabled"].isChecked():
            payload |= {"tbdy2018_enabled": True, "ground_class": self.choices["ground_class"].currentData(),
                        **self._numbers("SDS", "FS", "kh", required=True), **self._numbers("kv")}
        return payload

    # ── Results ──────────────────────────────────────────────────────────────

    def _build_output(self) -> QTabWidget:
        self.last_heatmap_png: bytes | None = None
        self.heatmap_canvas = PlotCanvas()
        self.slice_table = result_table(
            ["x (m)", "b (m)", "h (m)", "Base Soil", "W_tot (kN/m)", "α (°)", "u (kPa)", "Resist", "Drive"])
        self.diag_text = QPlainTextEdit()
        self.check_text = QPlainTextEdit("Run the dense-sand example to compare a hand calculation.")
        self.output_tabs = QTabWidget()
        for widget, name in ((self.plot_canvas, "Cross-Section"), (self.heatmap_canvas, "FoS Contour Heatmap"),
                             (self.slice_table, "Slice Audit Table"), (self.diag_text, "Search Diagnostics"),
                             (self.check_text, "Check this result")):
            self.output_tabs.addTab(widget, name)
        self.diag_text.setReadOnly(True)
        self.check_text.setReadOnly(True)
        return self.output_tabs

    def _extra_export(self) -> tuple:
        return "Export Heatmap PNG", lambda: self._save_picture(self.last_heatmap_png, "slope_heatmap")

    def _run_request(self, payload: dict) -> dict:
        result = super()._run_request(payload)
        if result.get("ok"):
            result["heatmap_png"] = self._picture(api.export_heatmap_png, result)
        return result

    def _clear_result(self) -> None:
        super()._clear_result()
        self.last_heatmap_png = None
        self.heatmap_canvas.show_message("No current result.")
        self.slice_table.setRowCount(0)
        self.diag_text.clear()
        self.check_text.setPlainText("No current slope result.")

    def _show_status(self, result: dict) -> tuple[str, bool | None]:
        status = guards.result_status(result)
        if status != guards.PASS:
            self.result_badge.set_status(status)
            return status, False if status == guards.FAIL else None
        # Every check is met, but the badge stays neutral: this is not an approval.
        status = "Review checks" if result.get("boundary_warning") or result.get("warnings") else "Calculated"
        self.result_badge.set_pass_state(None)
        self.result_badge.setText(status)
        return status, None

    def _show(self, result: dict) -> str:
        values = self.values
        self.last_heatmap_png = result.get("heatmap_png")
        self._draw(self.heatmap_canvas, self.last_heatmap_png)
        self.check_text.setPlainText("\n\n".join(api.slope_check_lines(result)))

        fos = result["fos_char"]
        methods = result.get("methods") or {}
        surface, quake = (methods.get(key) or {} for key in ("noncircular_spencer", "seismic_noncircular_tbdy2018"))
        shapes = f"circ={result.get('fos_char_circular', fos)}"
        if surface.get("enabled"):
            shapes += f", non-circ={surface['fos']}"
        values["fos"].setText(f"{fos}  ({shapes})")
        values["method"].setText({"infinite_slope": "Dry planar", "noncircular": "Spencer, non-circular"}.get(
            result.get("governing_mechanism"), result["method"]))
        values["governing"].setText(result["governing_combination"])

        ordinary, spencer = result.get("fos_ordinary"), result.get("fos_spencer")
        if spencer is not None and not methods.get("spencer", {}).get("converged"):
            spencer = "not converged"
        values["crosscheck"].setText(f"Ord={'-' if ordinary is None else ordinary}  |  Sp={'-' if spencer is None else spencer}")

        tbdy = (result.get("standards") or {}).get("TBDY2018") or {}
        if tbdy.get("enabled"):
            lowest = min(tbdy["fos"], quake.get("fos", tbdy["fos"]))
            met = tbdy.get("passes") and quake.get("passes", True)
            values["seismic"].setText(f"FoS={lowest} (target {'met' if met else 'not met'}, min 1.10)\nCompliance not assessed")
        else:
            values["seismic"].setText("Off")

        boundary, warnings = result.get("boundary_warning"), list(result.get("warnings") or [])
        if boundary and boundary not in warnings:
            warnings.insert(0, boundary)
        warnings = [f"Not met: {check}" for check in api.slope_checks_not_met(result)] + warnings
        hidden = len(warnings) - 3
        self.warning_label.setText(self._bullets(warnings[:3]) + (
            f"\n+ {hidden} more under Search Diagnostics" if hidden > 0 else ""))
        self.diag_text.setPlainText("\n".join(self._diagnostics(result) + (
            ["Warnings:", *(f"  - {w}" for w in warnings)] if warnings else [])))

        fill_table(self.slice_table, [
            (f"{s['x']:.2f}", f"{s['width']:.2f}", f"{s['height']:.2f}", s.get("base_soil", "-"), f"{s['weight_total']:.1f}",
             f"{s['alpha']:.1f}", f"{s['u']:.1f}", f"{s['resisting_force']:.1f}", f"{s['driving_force']:.1f}")
            for s in result.get("slice_data") or []])
        fill_table(self.results_table, [
            (c["label"], c["fos_d"], "1.00", "PASS" if c["passes"] else "FAIL")
            for c in (result["comb1"], result["comb2"])])
        return f"FoS={fos}, gov={result['governing_combination']}" + (" [boundary warn]" if boundary else "")

    @staticmethod
    def _diagnostics(result: dict) -> list[str]:
        search, zone, circle, da2, da3 = (result.get(key) or {} for key in (
            "search_diagnostics", "search_zone", "critical_circle", "da2", "da3"))
        limits = ", ".join(f"{name}=[{zone.get(name + '_min', '-')}, {zone.get(name + '_max', '-')}]" for name in ("xc", "yc", "r"))
        rejected = ", ".join(f"{name}={search.get('rejected_' + key, 0)}" for name, key in (
            ("invalid_geom", "invalid_geometry"), ("few_slices", "too_few_slices"), ("tiny_mass", "tiny_mass"),
            ("low_driving", "low_driving"), ("nonconv", "nonconvergent"), ("open", "open_arc"), ("below_floor", "below_floor")))
        return [
            f"Critical Circle : cx={circle.get('cx')} m, cy={circle.get('cy')} m, r={circle.get('r')} m",
            f"Search Zone     : {limits}",
            f"Model floor     : {zone.get('model_floor', 'Auto')} m",
            f"Circles Tested  : {search.get('tested', '-')}  |  Valid: {search.get('valid', '-')}",
            f"Rejections      : {rejected}",
            f"EC7 DA2 / DA3   : DA2 FoS_d={da2.get('fos_d', '-')}, DA3 FoS_d={da3.get('fos_d', '-')}",
        ]

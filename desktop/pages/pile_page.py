"""EC7 §7 axial pile capacity in layered ground."""
from PySide6.QtWidgets import QMessageBox, QTabWidget

from api import guards
from desktop.pages.analysis_page import AnalysisPage, fill_table, result_table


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
LAYER_COLUMNS = {"label": "Label", "soil_type": "Type", "thickness": "h (m)", "gamma": "γ", "phi_k": "φ'k",
                 "c_k": "cu", "K_s": "Ks", "alpha": "α"}
LAYER_HELP = {"thickness": "Thickness", "gamma": "Unit weight (kN/m³)", "phi_k": "Friction angle of sand (°)",
              "c_k": "Undrained strength of clay (kPa)", "K_s": "Earth pressure on the shaft in sand. Blank = usual value",
              "alpha": "Adhesion factor of clay, 0 to 1. Blank = from cu"}


class PilePage(AnalysisPage):
    NAME, KIND = "Pile", "pile"
    TITLE = "Axial Pile Capacity (EC7 §7)"
    PRESETS = PILE_PRESETS
    FILES = "pile_capacity", "pile_profile"
    VALUES = {"r_c": "Characteristic R_c,k", "r_b_s": "Base / Shaft (R_b,k / R_s,k)",
              "governing": "Governing / Utilisation"}
    TABLE = "Combination", "γ_b / γ_s", "F_c,d (kN)", "R_b,d (kN)", "R_s,d (kN)", "R_c,d (kN)", "η / Pass"

    def _build_inputs(self) -> None:
        field = self._field
        self._form("Pile Geometry && Installation", [
            ("Pile type", self._choice("pile_type", {"driven": "Driven", "bored": "Bored", "CFA": "CFA"})),
            ("Material", self._choice("material", {"concrete": "Concrete (δ/φ' = 2/3)", "steel": "Steel (δ/φ' = 1/2)"})),
            ("Diameter D (m)", field("diameter", "0.6")),
            ("Embedment length L (m)", field("length", "15")),
            ("Unit weight γ_c (kN/m³), for information", field("gamma_concrete", "24.0")),
            ("Groundwater depth z_w (m)", field("z_w", hint="Blank = no water above the toe")),
            ("Model factor on resistance", field("model_factor", hint="From your National Annex")),
        ])
        self._form("Characteristic Axial Loads", [
            ("Permanent load Gk (kN)", field("Gk", "900.0")),
            ("Variable load Qk (kN)", field("Qk", "250.0")),
        ])
        table = self._layer_table(
            LAYER_COLUMNS, PILE_PRESETS["Driven Concrete — Clay over Sand (15 m)"]["layers"],
            {"soil_type": "sand", "thickness": 5.0, "gamma": 19.0, "phi_k": 32.0, "c_k": 0.0}, optional=("K_s", "alpha"),
            help_texts=LAYER_HELP)
        table.table.setMinimumHeight(150)
        self.sync_button = table.add_button("Sync L = Σh", self._sync_length)
        table.removed.connect(self._sync_length)
        self._form("Soil Strata Along Pile Shaft", [table])

    def _sync_length(self) -> None:
        """Pile length = sum of the layers. An unreadable thickness must not count as zero."""
        try:
            total = sum(guards.read_number(self.layers.text(row, "thickness"), f"Layer {row + 1}: thickness")
                        for row in range(self.layers.table.rowCount()))
        except ValueError as exc:
            QMessageBox.warning(self, "Pile length not changed", str(exc))
            return
        self.fields["length"].setText(f"{total:.2f}".rstrip("0").rstrip("."))

    def _build_payload(self) -> dict:
        return {
            **self._design_inputs(),
            **{key: combo.currentData() for key, combo in self.choices.items()},
            **self._numbers(*self.fields),
            "layers": self.layers.read(),
        }

    def _build_output(self) -> QTabWidget:
        self.output_tabs = QTabWidget()
        self.output_tabs.addTab(self.plot_canvas, "Pile Profile && Shaft Diagram")
        self.layer_results_table = result_table(
            ["Layer", "Type", "z_top–z_bot (m)", "σ'_v,mean (kPa)", "α", "q_s,k (kPa)", "A_s (m²)", "R_s,k (kN)"])
        self.output_tabs.addTab(self.layer_results_table, "Per-Layer Shaft Breakdown")
        return self.output_tabs

    def _clear_result(self) -> None:
        super()._clear_result()
        self.layer_results_table.setRowCount(0)

    def _show(self, result: dict) -> str:
        both = result["comb1"], result["comb2"]
        used = next(c["utilisation"] for c in both if c["label"] == result["governing"])
        self.values["r_c"].setText(f"{result['R_c_k']} kN")
        self.values["r_b_s"].setText(f"{result['R_b_k']} / {result['R_s_k']} kN")
        self.values["governing"].setText(f"{result['governing']}  (η = {used})")
        fill_table(self.layer_results_table, [
            (layer["label"], layer["soil_type"], f"{layer['z_top']:.1f}–{layer['z_bot']:.1f}", layer["sigma_v_mid"],
             layer["alpha"], layer["q_s_k"], layer["A_s"], layer["R_s_k"]) for layer in result["layer_results"]])
        fill_table(self.results_table, [
            (c["label"], f"{c['gamma_b']} / {c['gamma_s']}", c["F_c_d"], c["R_b_d"], c["R_s_d"], c["R_c_d"],
             f"{c['utilisation']} ({'PASS' if c['passes'] else 'FAIL'})") for c in both])
        return f"R_c,k={result['R_c_k']} kN, {result['governing']}, η={used}"

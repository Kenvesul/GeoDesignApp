"""EC7 §6 spread foundations: bearing, sliding and settlement."""
from desktop.pages.analysis_page import AnalysisPage, fill_table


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
    NAME, KIND = "Foundation", "foundation"
    TITLE = "Foundation Bearing & Settlement (EC7 §6)"
    PRESETS = FOUNDATION_PRESETS
    FILES = "foundation_bearing", "foundation_section"
    VALUES = {"uls": "ULS Bearing + Sliding", "sls": "SLS Settlement", "settlement": "Settlement (Imm / Cons / Tot)",
              "t95": "t_95 Consolidation"}
    TABLE = "Combination", "Vd", "Rd", "Bearing η", "Hd", "R slide", "Sliding η", "Pass"

    def _build_inputs(self) -> None:
        field = self._field
        self._form("Foundation Soil Parameters", self._soil_rows("18.0", "30.0"))
        self._form("Footing Geometry && Characteristic Loads", [
            ("Width B (m)", field("B", "2.0")),
            ("Length L (m)", field("L", hint="Blank = infinite strip")),
            ("Embedment Df (m)", field("Df", "1.0")),
            ("Eccentricity e_B (m)", field("e_B", "0.0")),
            ("Eccentricity e_L (m)", field("e_L", "0.0")),
            ("Permanent Gk (kN or kN/m)", field("Gk", "200.0")),
            ("Variable Qk (kN or kN/m)", field("Qk", "80.0")),
            ("Horizontal Hk along B (kN or kN/m)", field("Hk", "0.0")),
            ("Height of Hk above base (m)", field(
                "Hk_height", hint="Needed if Hk is not 0",
                tip="Hk acts along the width B. Its moment, Hk times this height, is added\n"
                    "to the eccentricity e_B, which is for the vertical loads only.")),
        ])
        self._form("Elastic Settlement && SLS Limit", [
            ("Elastic modulus Es (kPa)", field("Es_kpa", "10000")),
            ("Poisson's ratio ν", field("nu", "0.3")),
            ("Settlement limit s_lim (m)", field("s_lim", "0.025")),
        ])
        self._form("Clay Consolidation Settlement (Boussinesq + Terzaghi)", [
            ("Clay thickness H below the footing (m)", field("H_layer", "4.0")),
            ("Compression index Cc", field("Cc", "0.25")),
            ("Swelling index Cs", field("Cs", "0.05")),
            ("Initial void ratio e0", field("e0", "0.85")),
            ("Initial σ'_v0 at mid-depth of the clay (kPa)", field("sigma_v0", "60.0")),
            ("Preconsolidation σ'_pc at mid-depth (kPa)", field("sigma_pc", hint="Blank = NC clay")),
            ("Consolidation cv (m²/yr)", field("cv", "2.5")),
        ], flag="consol_enabled")

    def _build_payload(self) -> dict:
        payload = {
            **self._design_inputs(),
            "soil_name": self._soil_name("Soil"),
            **self._numbers("gamma", "phi_k", "c_k", "B", "L", "Df", "e_B", "e_L",
                            "Gk", "Qk", "Hk", "Hk_height", "Es_kpa", "nu", "s_lim"),
        }
        if self.flags["consol_enabled"].isChecked():
            payload |= self._numbers("H_layer", "Cc", "e0", "sigma_v0", required=True)
            payload |= self._numbers("Cs", "sigma_pc", "cv")
        return payload

    def _show(self, result: dict) -> str:
        uls = "PASS" if result["uls_passes"] else "FAIL"
        self.values["uls"].setText(uls)
        self.values["sls"].setText({None: "NOT ASSESSED", True: "PASS", False: "FAIL"}[result["sls_passes"]])
        parts = ["-" if s is None else str(s) for s in (
            result["s_immediate_mm"], result["s_consolidation_mm"], result["s_total_mm"])]
        self.values["settlement"].setText(f"{' / '.join(parts)} mm (lim {result['s_lim_mm']} mm)")
        self.values["t95"].setText(drainage_text(result))
        fill_table(self.results_table, [
            (c["label"], c["Vd"], c["Rd"], c["utilisation"], c["Hd"], c["R_slide"], c["sliding_utilisation"],
             "PASS" if c["passes"] else "FAIL") for c in (result["comb1"], result["comb2"])])
        return f"ULS={uls}, s_tot={result['s_total_mm']} mm"

"""EC7 §9.7 embedded sheet pile walls, propped or cantilever."""
from desktop.pages.analysis_page import AnalysisPage, fill_table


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
    NAME, KIND = "Sheet Pile", "sheet_pile"
    TITLE = "Embedded Sheet Pile (EC7 §9.7)"
    PRESETS = SHEET_PILE_PRESETS
    FILES = "sheet_pile", "sheet_pile_pressure"
    VALUES = {"governing": "Governing", "depth": "Embedment d_design", "length": "Total Wall Length L",
              "prop": "Prop Force T_design", "moment": "Max Bending Moment"}
    TABLE = "Combination", "Ka_d", "Kp_d", "d_min (m)", "T_d (kN/m)", "M_max (kN·m/m)"

    def _build_inputs(self) -> None:
        field = self._field
        self._form("Soil Parameters (Cohesionless)", self._soil_rows("20.0", "38.0"))
        self._form("Excavation, Support && Water", [
            ("Retained height h (m)", field("h_retained", "6.0")),
            ("Surface surcharge q (kPa)", field("q", "0.0")),
            ("Water table depth z_w (m)", field("z_w", hint="Blank = dry on both sides")),
            ("Excavation width (m)", field(
                "excavation_width", hint="Needed if there is water",
                tip="Distance between the walls. In a narrow excavation the upward flow of water is\n"
                    "stronger and can lift the ground (hydraulic heave).")),
            ("Over-dig allowance (m)", field("overdig", hint="Blank = 10% of the free height, max 0.5 m")),
            ("Support condition", self._choice("prop_type", {
                "propped_top": "Propped at top", "propped_mid": "Propped at mid-height",
                "cantilever": "Cantilever (no prop)"}, self._support_changed)),
            ("Custom z_prop datum (m)", field("z_prop")),
        ])
        self._support_changed()

    def _is_cantilever(self) -> bool:
        return self.choices["prop_type"].currentData() == "cantilever"

    def _support_changed(self) -> None:
        self.fields["z_prop"].setEnabled(not self._is_cantilever())
        self.fields["z_prop"].setPlaceholderText(
            "No prop" if self._is_cantilever() else "Auto from support (m, neg=above dredge)")

    def _build_payload(self) -> dict:
        return {
            **self._design_inputs(),
            "label": self._soil_name("Sheet Pile"),
            **self._numbers(*self.fields),
            "prop_type": self.choices["prop_type"].currentData(),
            **({"z_prop": None} if self._is_cantilever() else {}),
        }

    def _show(self, result: dict) -> str:
        values, wall = self.values, result["wall"]
        cantilever = wall["support"] == "free"
        depth, force, moment = result["d_design"], result["T_design"], result["M_max_design"]
        values["governing"].setText(result["governing_combination"])
        values["depth"].setText(f"{depth} m (includes {wall['overdig']:.2f} m over-dig)")
        values["length"].setText(f"{wall['total_length']} m")
        values["prop"].setText("none, cantilever" if cantilever else f"{force} kN/m")
        values["moment"].setText(f"{moment} kN·m/m, {result['z_Mmax_design']} m below {'top' if cantilever else 'prop'}")
        fill_table(self.results_table, [
            (c["label"], c["Ka_d"], c["Kp_d"], c["d_min"], "no prop" if cantilever else c["T_k"], c["M_max"])
            for c in (result["comb1"], result["comb2"])])
        return f"d={depth} m, {'No prop' if cantilever else f'T={force} kN/m'}, M={moment}"

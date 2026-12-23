"""EC7 §9 retaining walls: sliding, overturning, bearing and stem forces."""
from desktop.pages.analysis_page import AnalysisPage, fill_table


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
    NAME, KIND = "Wall", "wall"
    TITLE = "Retaining Wall (EC7 §9 GEO + EQU)"
    PRESETS = WALL_PRESETS
    FILES = "retaining_wall", "retaining_wall"
    VALUES = {"ka": "Ka / Kp", "slide": "C2 Sliding FoS", "equ": "EQU Overturning", "base": "Base Pressure (C2)",
              "stem": "Stem Design M / V"}
    TABLE = "Combination", "Slide FoS", "Overturn FoS", "Bearing Util.", "Pass"

    def _build_inputs(self) -> None:
        field = self._field
        self._soil_profile("Retained Backfill Soil", "One soil", "Level layers", self._soil_rows("18.0", "30.0"),
                           WALL_PRESETS["Layered Backfill — 5 m, Fill over Sand"]["layers"])
        self.layers.table.setToolTip("Depths run from the top of the wall. Leave the last one blank.\n"
                                     "Level ground only. The soil under the base is entered below.")
        self._form("Distinct Foundation Soil (Optional)", [
            ("Found. γ (kN/m³)", field("gamma_found", "19.5")),
            ("Found. φ'k (°)", field("phi_k_found", "34.0")),
            ("Found. c'k (kPa)", field("c_k_found", "0.0")),
        ], flag="distinct_found")
        self._form("Wall Geometry && Earth Pressure", [
            ("Wall type", self._choice("wall_type", {"cantilever": "Cantilever", "L-wall": "L-wall",
                                                     "counterfort": "Counterfort"}, self._wall_type_changed)),
            ("Wall height H (m)", field("H_wall", "4.0")),
            ("Base width B (m)", field("B_base", "3.0")),
            ("Toe width (m)", field("B_toe", "0.8")),
            ("Stem base thickness (m)", field("t_stem_base", "0.4")),
            ("Stem top thickness (m)", field("t_stem_top", "0.3")),
            ("Base slab thickness (m)", field("t_base", "0.5")),
            ("Soil cover in front (m)", field(
                "cover_front", hint="Blank = none",
                tip="Depth of soil in front, from the ground surface to the underside of the base.\n"
                    "Count only ground that will always be there.")),
            ("Surcharge q (kPa)", field("surcharge_kpa", "0.0")),
            ("Wall friction δ (°)", field(
                "delta_wall", "0.0",
                tip="Counts in full only for a wall without a heel. With a heel the pressure acts on\n"
                    "a plane through the soil, where friction is limited to the backfill slope.")),
            ("Backfill slope β (°)", field("beta_backfill", "0.0")),
            ("Shear key depth (m)", field("shear_key_depth", "0.0")),
            ("Shear key width (m)", field("shear_key_width", "0.0")),
            ("Counterfort spacing (m)", field("counterfort_spacing", "3.0")),
            ("Counterfort thickness (m)", field("counterfort_thickness", "0.35")),
        ])
        self._wall_type_changed()

    def _soil_model_changed(self) -> None:
        super()._soil_model_changed()
        if self._is_layered():       # there is no single backfill soil to assume under the base
            self.flags["distinct_found"].setChecked(True)

    def _is_counterfort(self) -> bool:
        return self.choices["wall_type"].currentData() == "counterfort"

    def _wall_type_changed(self) -> None:
        for key in ("counterfort_spacing", "counterfort_thickness"):
            self.fields[key].setEnabled(self._is_counterfort())

    def _build_payload(self) -> dict:
        payload = {
            **self._design_inputs(),
            **self._numbers("H_wall", "B_base", "B_toe", "cover_front", "surcharge_kpa",
                            "delta_wall", "beta_backfill", "shear_key_depth", "shear_key_width"),
            **self._numbers("t_stem_base", "t_stem_top", "t_base", required=True),
            "wall_type": self.choices["wall_type"].currentData(),
        }
        if self._is_layered():
            payload["backfill_layers"] = self.layers.read()
        else:
            payload |= {"soil_name": self._soil_name("Backfill"), **self._numbers("gamma", "phi_k", "c_k")}
        if self._is_counterfort():
            payload |= self._numbers("counterfort_spacing", "counterfort_thickness", required=True)
        if self.flags["distinct_found"].isChecked():
            payload |= {"c_k_found": 0.0, **self._numbers("c_k_found"),
                        **self._numbers("gamma_found", "phi_k_found", required=True)}
        return payload

    def _show(self, result: dict) -> str:
        values, both = self.values, (result["comb1"], result["comb2"])
        layers = result.get("backfill_layers")
        values["ka"].setText(" | ".join(f"{layer['ka_c1']:.3f}" for layer in layers) + " (by layer)" if layers
                             else f"{result['Ka']} / {result['Kp']}")
        slide = both[1]["sliding"]["fos_d"]
        values["slide"].setText(str(slide))
        equ, base, stem = result["equ_overturn"], both[1]["base_press"], result["stem"]
        values["equ"].setText(f"FoS={equ['fos_d']} ({'PASS' if equ['passes'] else 'FAIL'})")
        middle = "OK (mid-1/3)" if base["middle_third"] else "OUTSIDE mid-1/3"
        values["base"].setText(f"q_max={base['q_max']} / q_min={base['q_min']} kPa ({middle})")
        moment, shear = (max(design[key] for design in stem["design"].values()) for key in ("M_Ed", "V_Ed"))
        values["stem"].setText(f"M_Ed={moment} kN·m/m | V_Ed={shear} kN/m")
        values["stem"].setToolTip("Factored design values at the stem base, larger of the two combinations.\n"
                                  f"Unfactored: M={stem['M_max']}, V={stem['V_max']}")
        fill_table(self.results_table, [
            (c["label"], c["sliding"]["fos_d"], c["overturn"]["fos_d"], c["bearing"]["utilisation"],
             "PASS" if c["passes"] else "FAIL") for c in both])
        return f"Ka={'by layer' if layers else result['Ka']}, C2 slide={slide}"

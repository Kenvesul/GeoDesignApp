"""Rows shared by the PDF and Word footing reports."""


def drainage_rows(analysis: dict) -> list[tuple[str, float]]:
    """Time to 95% consolidation in years for both ways the clay can drain. Half the drainage path is 4 times faster."""
    t_95 = analysis["t_95_years"]
    return [("Time to 95% consolidation, clay drained at top and bottom", t_95),
            ("The same, clay drained on one side only", 4*t_95)]


def footing_load_rows(analysis: dict) -> list[tuple[str, str, str]]:
    """(label, value, unit) for the loads, where they act, and the effective base they leave."""
    f, a = analysis["foundation"], analysis["actions"]
    unit = "kN" if f["L"] else "kN/m"
    rows = [("Loads Gk / Qk / Hk", f"{a['Gk']:g} / {a['Qk']:g} / {a['Hk']:g}", unit)]
    if a["Hk"]:
        rows.append(("Height of Hk above the base",
                     "not given, moment left out" if a["Hk_height"] is None else f"{a['Hk_height']:g}", "m"))

    def sides(row):
        return f"{row['B_eff']:.3f}" + (f" x {row['L_eff']:.3f}" if row["L_eff"] else "")

    return rows + [
        ("Eccentricity e_B / e_L of the vertical loads", f"{f['e_B']:g} / {f['e_L']:g}", "m"),
        ("Effective sides, design loads  C1; C2", f"{sides(analysis['comb1'])}; {sides(analysis['comb2'])}", "m"),
        ("Effective sides, unfactored loads", sides(f), "m"),
        ("Effective area, unfactored loads", f"{f['A_eff']:.4f}", "m²" if f["L"] else "m²/m"),
    ]

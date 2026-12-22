"""Wording and rows shared by the sheet pile reports and plot."""


def is_cantilever(analysis: dict) -> bool:
    return (analysis.get("wall") or {}).get("support") == "free"


def water_rows(analysis: dict) -> list[tuple[str, str, str]]:
    """(label, value, unit) for the water levels and the heave check."""
    wall, heave = analysis.get("wall") or {}, analysis.get("heave")
    if wall.get("z_w") is None:
        return [("Water depth behind wall", "dry both sides", "m")]
    rows = [("Water depth behind wall", f"{wall['z_w']} (front at the design level)", "m")]
    if heave:
        width = analysis.get("excavation_width")
        rows += [("Excavation width", "not given" if width is None else f"{width:g}", "m"),
                 ("Water case that needs the larger depth  C1; C2",
                  f"{analysis['comb1']['water_case']}; {analysis['comb2']['water_case']}", ""),
                 ("Hydraulic heave (HYD): depth needed / utilisation",
                  f"{heave['d_min']:.3f} / {heave['utilisation']:.3f}", "m / —")]
    return rows


def support_rows(analysis: dict) -> list[tuple[str, str, str]]:
    """(label, value, unit) for the support and the results that depend on it."""
    wall = analysis.get("wall") or {}
    if not is_cantilever(analysis):
        return [("Support", "one prop or anchor", ""),
                ("Prop level from the excavation, negative above", f"{wall.get('z_prop', '—')}", "m"),
                ("Prop force T (design)", f"{analysis.get('T_design', '—')}", "kN/m")]
    c1, c2 = analysis["comb1"], analysis["comb2"]
    return [("Support", "cantilever, no prop", ""),
            ("Depth d0 where moments balance, below the design level  C1; C2", f"{c1['d0']}; {c2['d0']}", "m"),
            ("Length added below that point  C1; C2", f"{c1['d_extra']}; {c2['d_extra']}", "m")]


def moment_level(analysis: dict) -> str:
    return "top of wall" if is_cantilever(analysis) else "prop"

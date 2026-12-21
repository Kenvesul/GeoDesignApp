"""Wording and rows shared by the sheet pile reports and plot."""


def is_cantilever(analysis: dict) -> bool:
    return (analysis.get("wall") or {}).get("support") == "free"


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

"""Input rows shared by the PDF and Word wall reports."""


def wall_input_rows(analysis: dict) -> list[tuple[str, str, str]]:
    """(label, value, unit) for each input, with one row per backfill layer."""
    s, w = analysis["soil"], analysis["wall"]
    fs = analysis.get("foundation_soil", s)
    layers = analysis.get("backfill_layers") or []
    model = analysis.get("active_model", "active")

    def strength(soil):
        return f"{soil['gamma']:.1f} / {soil['phi_k']:.1f} / {soil['c_k']:.1f}"

    if layers:
        backfill = [(f"Backfill {a['top']:g} to {a['bottom']:g} m, {a['name']}: γ / φ'k / c'k", strength(a),
                     "kN/m³ / ° / kPa") for a in layers]
        pressure = [(f"Ka C1 / C2 ({model}), {a['name']}", f"{a['ka_c1']:.4f} / {a['ka_c2']:.4f}", "—")
                    for a in layers]
    else:
        backfill = [("Backfill name", s["name"], ""), ("Backfill γ / φ'k / c'k", strength(s), "kN/m³ / ° / kPa")]
        pressure = [(f"Ka ({model})", f"{analysis['Ka']:.4f}", "—"), ("Kp (Rankine)", f"{analysis['Kp']:.4f}", "—")]
    return [
        *backfill,
        ("Foundation soil φ'k", f"{fs['phi_k']:.1f}", "°"),
        ("Retained height H", f"{w['H_wall']:.2f}", "m"),
        ("Base width B", f"{w['B_base']:.2f}", "m"),
        ("Toe projection b_toe", f"{w['B_toe']:.2f}", "m"),
        ("Heel projection b_heel", f"{w.get('b_heel', '—')}", "m"),
        ("Stem thickness (base/top)", f"{w['t_stem_base']:.2f} / {w['t_stem_top']:.2f}", "m"),
        ("Base slab thickness", f"{w['t_base']:.2f}", "m"),
        *([("Counterfort thickness / spacing", f"{w['counterfort_thickness']:g} / {w['counterfort_spacing']:g}", "m")]
          if w["wall_type"] == "counterfort" else []),
        ("Soil cover in front, ground to base underside", f"{w['cover_front']:.2f}", "m"),
        ("Backfill slope β (negative: falls away)", f"{w['beta_backfill']:g}", "°"),
        ("Wall friction δ, entered / used on the pressure plane",
         f"{analysis['delta_wall']:g} / {analysis['plane_friction']:g}", "°"),
        ("Surcharge q", f"{analysis['surcharge_kpa']:g}", "kPa"),
        *pressure,
    ]


def use_text(utilisation: float) -> str:
    """Bearing utilisation. It is infinite if the wall slides so far that nothing is left for bearing."""
    return "∞" if utilisation == float("inf") else f"{utilisation:.3f}"


def ka_text(comb: dict) -> str:
    return "by layer" if comb["ka"] is None else f"{comb['ka']:.4f}"

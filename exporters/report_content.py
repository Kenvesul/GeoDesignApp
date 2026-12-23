"""What the reports say. The PDF and the Word writer print the same blocks, so the two files cannot differ."""
import math
from typing import Callable, NamedTuple

from core.factors_of_safety import A2_GAMMA_Q, FOS_D_LIMIT
from exporters import verdict
from exporters.verdict import use_text


class Heading(NamedTuple):
    text: str


class Text(NamedTuple):
    text: str


class Check(NamedTuple):
    """Table cell in the colour of its result status."""
    status: str
    text: str


class Table(NamedTuple):
    """The first row is the heading. Widths are shares of the text width."""
    widths: tuple
    rows: list


class Stamp(NamedTuple):
    """The result in large letters, with explanations below it."""
    analysis: dict
    prefix: str = ""
    lines: tuple = ()


class Picture(NamedTuple):
    draw: Callable


def _check(passes) -> Check:
    status = verdict.PASS if passes else verdict.FAIL
    return Check(status, status)


def _mark(passes) -> Check:
    return Check(verdict.PASS if passes else verdict.FAIL, "✓" if passes else "✗")


def _inputs(rows) -> Table:
    return Table((.5, .32, .18), [("Parameter", "Value", "Unit"), *rows])


def _combinations(analysis):
    return analysis["comb1"], analysis["comb2"]


def _strength(soil) -> str:
    return f"{soil['gamma']:.1f} / {soil['phi_k']:.1f} / {soil['c_k']:.1f}"


def _soil_rows(soil) -> list:
    return [("Soil name", soil["name"], ""), ("Unit weight γ", f"{soil['gamma']:.1f}", "kN/m³"),
            ("Friction angle φ'_k", f"{soil['phi_k']:.1f}", "°"), ("Cohesion c'_k", f"{soil['c_k']:.1f}", "kPa")]


# ── Slope ─────────────────────────────────────────────────────────────────────

_SLOPE_METHODS = (("static_bishop", "Static Bishop circular"),
                  ("seismic_bishop_tbdy2018", "Pseudo-static Bishop circular"),
                  ("noncircular_spencer", "Static Spencer non-circular"),
                  ("seismic_noncircular_tbdy2018", "Pseudo-static Spencer non-circular"))


def slope_checks_not_met(analysis: dict) -> list[str]:
    """Every slope check below its limit, for the slope page and the reports."""
    methods = analysis.get("methods") or {}
    checks = [("Dry planar", analysis.get("planar_check") or {})]
    checks += [(label, methods.get(key) or {}) for key, label in _SLOPE_METHODS]
    failed = [f"{label}: FoS {check['fos']:.4f}, needs {check['min_fos_required']:.2f}"
              for label, check in checks if check.get("passes") is False]
    return failed + [f"{comb['label']}: FoS {comb['fos_d']:.4f}, needs {FOS_D_LIMIT:.2f}"
                     for comb in (analysis.get("comb1") or {}, analysis.get("comb2") or {}) if comb.get("passes") is False]


def slope_check_lines(analysis: dict) -> list[str]:
    """Same check explanation for the slope page and both report formats."""
    lines = ["Educational calculation only. No overall design approval is inferred."]
    planar = analysis.get("planar_check") or {}
    fos = planar.get("fos")
    if fos is None:
        lines.append("Dry planar hand check: not assessed. " +
                     (planar.get("reason") or "The saved result does not include this check."))
    else:
        lines.append(
            f"Dry planar hand check: tan({planar['phi_deg']:g}°) / "
            f"tan({planar['beta_deg']:.3f}°) = {fos:.4f}. "
            f"Unity check: {'BELOW 1.0' if fos < 1 else 'at or above 1.0'}; not a design criterion."
        )
        if "min_fos_required" in planar:
            lines.append(f"Dry planar app threshold {planar['min_fos_required']:.2f}: "
                         f"{'met' if planar['passes'] else 'not met'}.")
    for key, label in _SLOPE_METHODS:
        check = (analysis.get("methods") or {}).get(key) or {}
        if check.get("enabled"):
            lines.append(f"{label}: FoS {check['fos']:.4f}; "
                         f"app threshold {check['min_fos_required']:.2f}: "
                         f"{'met' if check['passes'] else 'not met'}.")
            if check.get("tensile_slices"):
                lines.append(f"{label}: review effective contact at slices {check['tensile_slices']} (1-based).")
        elif key == "seismic_bishop_tbdy2018":
            lines.append(f"{label}: not run.")
    if "ec7_da_passes" in analysis:
        lines.append(f"EC7 DA1 {'circular and non-circular' if analysis.get('noncircular_requested') else 'circular'} checks: " +
                     ("both combinations met the numerical criterion."
                      if analysis["ec7_da_passes"] else "one or both combinations did not meet the numerical criterion."))
    lines.append("Ordinary and Spencer use the Bishop-selected circle, not independent searches.")
    for name in ("comb1", "comb2"):
        comb = analysis.get(name) or {}
        if comb.get("noncircular"):
            lines.append(f"{comb['label']}: circular {comb['fos_circular']:.4f}, "
                         f"non-circular {comb['noncircular']['fos']:.4f}.")
    crack = analysis.get("crack")
    if crack:
        where = "the critical circle does not use it" if crack["x"] is None else f"critical circle ends in it at x={crack['x']:.3f} m"
        lines.append(f"Tension crack: {crack['depth']:g} m deep, {crack['water']:g} m of water; {where}. "
                     "Every surface is checked with and without it.")
    earthquake = (analysis.get("standards") or {}).get("TBDY2018", {})
    if earthquake.get("enabled"):
        lines.append("TBDY 2018 inputs (not automatic compliance): " + ", ".join(
            f"{key}={earthquake.get(key)}" for key in ("SDS", "FS", "ground_class", "kh", "kv")
        ))
        lines.append(earthquake.get("inertia_model", "Check seismic force convention."))
        circle = earthquake.get("critical_circle") or {}
        if circle:
            lines.append(f"Seismic circle: centre ({circle['cx']:.4f}, {circle['cy']:.4f}), "
                         f"radius {circle['r']:.4f} m.")
    floor = (analysis.get("search_zone") or {}).get("model_floor")
    if floor is not None:
        lines.append(f"Search floor elevation: {floor:.4f} m (model limit, not inferred rock).")
    for layer in analysis.get("stratigraphy") or []:
        bottom = layer.get("depth_bottom")
        lines.append(f"Layer {layer['soil_name']}: gamma={layer['gamma']} kN/m3, "
                     f"phi={layer['phi_k']} deg, c={layer['c_k']} kPa, "
                     f"bottom depth {str(bottom)+' m' if bottom is not None else 'open'}.")
    load = analysis.get("surcharge") or {}
    if load.get("surcharge_kpa"):
        footprint = "default crest" if load.get("surcharge_x_start") is None else (
            f"x={load['surcharge_x_start']} to {load['surcharge_x_end']} m")
        kind = load.get("surcharge_type")   # absent in results from versions that did not factor it
        factor = analysis.get("surcharge_factor_c2", {"variable": A2_GAMMA_Q, "permanent": 1.0}.get(kind))
        lines.append(f"Surcharge: {load['surcharge_kpa']} kPa, {footprint}, " + (
            f"{kind} (factor {factor} in Combination 2)." if kind else
            "not factored in Combination 2 (older result, recalculate)."))
    if analysis.get("phreatic_surface_points"):
        lines.append(f"Phreatic points (m): {analysis['phreatic_surface_points']}")
    if analysis.get("boundary_warning"):
        lines.append("Search warning: " + analysis["boundary_warning"])
    if earthquake.get("source"):
        lines.append("TBDY 2018 source: " + earthquake["source"])
    for warning in analysis.get("warnings") or []:
        if warning != analysis.get("boundary_warning"):
            lines.append("Review: " + warning)
    return lines

def _slope(a):
    circle, slices, shown = a["critical_circle"], a["slice_data"], 12
    if a.get("stratigraphy"):
        soil = [(f"Layer {layer['soil_name']}, " + ("last" if layer["depth_bottom"] is None else
                                                    f"down to {layer['depth_bottom']:g} m") + ": γ / φ'k / c'k",
                 _strength(layer), "kN/m³ / ° / kPa") for layer in a["stratigraphy"]]
    else:
        soil = _soil_rows(a["soil"])
    yield Heading("1. Input Parameters")
    yield _inputs([
        *soil,
        ("Slope points", "  →  ".join(f"({x:.1f}, {y:.1f})" for x, y in a["slope_points"]), "m"),
        ("Pore pressure ru", f"{a['ru']:.3f}", "—"),
        ("Critical cx / cy", f"{circle['cx']:.3f} / {circle['cy']:.3f}", "m"),
        ("Critical radius R", f"{circle['r']:.3f}", "m"),
        ("Analysis method", a["method"], ""),
    ])
    yield Heading("2. EC7 DA1 Verification (Slope Stability)")
    yield Table((.26, .1, .14, .16, .16, .18), [
        ("Combination", "γ_φ", "φ'_d (°)", "c'_d (kPa)", "FoS_d", "Result"),
        *((f"{c['label']} ({sets})", f"{c['gamma_phi']:.2f}", f"{c['phi_d']:.2f}", f"{c['c_d']:.2f}",
           f"{c['fos_d']:.4f}", _check(c["passes"]))
          for c, sets in zip(_combinations(a), ("A1+M1+R1", "A2+M2+R1")))])
    scope = f"DA1 {'circular and non-circular' if a.get('noncircular_requested') else 'circular'}"
    yield Text(f"{scope} numerical check only")
    yield Heading("3. Result")
    yield Stamp(a, "All checks run: ", (
        *(f"Not met: {check}" for check in slope_checks_not_met(a)),
        f"{scope} check only: {'both combinations met' if a['ec7_da_passes'] else 'not met'}. "
        f"Governing: {a['governing_combination']}, FoS_d = {a['fos_d']:.4f} "
        f"(FoS_char = {min(a['fos_char_circular'], a['comb1']['fos_d']):.4f})"))
    yield from map(Text, slope_check_lines(a))
    yield Heading("4. Slice Summary (Critical Circle)")
    yield Table((.08, .15, .13, .13, .17, .17, .17), [
        ("Slice", "x_mid (m)", "b (m)", "α (°)", "W (kN/m)", "sin α", "cos α"),
        *((str(i), f"{s['x']:.3f}", f"{s['width']:.3f}", f"{s['alpha']:.2f}", f"{s['weight_total']:.2f}",
           f"{math.sin(math.radians(s['alpha'])):.4f}", f"{math.cos(math.radians(s['alpha'])):.4f}")
          for i, s in enumerate(slices[:shown], 1))])
    if len(slices) > shown:
        yield Text(f"{len(slices) - shown} more slices not shown")
    from exporters.plot_slope import plot_slope_stability
    yield Heading("5. Cross-Section")
    yield Picture(plot_slope_stability)


# ── Footing ───────────────────────────────────────────────────────────────────

def _load_rows(a) -> list:
    """The loads, where they act, and the effective base they leave."""
    f, load = a["foundation"], a["actions"]
    unit = "kN" if f["L"] else "kN/m"
    rows = [("Loads Gk / Qk / Hk", f"{load['Gk']:g} / {load['Qk']:g} / {load['Hk']:g}", unit)]
    if load["Hk"]:
        rows.append(("Height of Hk above the base",
                     "not given, moment left out" if load["Hk_height"] is None else f"{load['Hk_height']:g}", "m"))

    def sides(row):
        return f"{row['B_eff']:.3f}" + (f" x {row['L_eff']:.3f}" if row["L_eff"] else "")

    return rows + [
        ("Eccentricity e_B / e_L of the vertical loads", f"{f['e_B']:g} / {f['e_L']:g}", "m"),
        ("Effective sides, design loads  C1; C2", f"{sides(a['comb1'])}; {sides(a['comb2'])}", "m"),
        ("Effective sides, unfactored loads", sides(f), "m"),
        ("Effective area, unfactored loads", f"{f['A_eff']:.4f}", "m²" if f["L"] else "m²/m"),
    ]


def _foundation(a):
    f = a["foundation"]
    unit = "kN" if f["L"] else "kN/m"
    yield Heading("1. Input Parameters")
    yield _inputs([*_soil_rows(a["soil"]), ("Width B", f"{f['B']:.2f}", "m"),
                   ("Length L", f"{f['L']}" if f["L"] else "∞ (strip)", "m"), ("Embedment Df", f"{f['Df']:.2f}", "m"),
                   *_load_rows(a)])
    yield Heading("2. EC7 DA1 Bearing Capacity — GEO ULS  (Annex D)")
    yield Table((.18, .1, .1, .16, .16, .15, .15), [
        ("Combination", "γ_G", "γ_Q", f"V_d ({unit})", f"R_d ({unit})", "Utilisation", "Result"),
        *((c["label"], f"{c['gG']:.2f}", f"{c['gQ']:.2f}", f"{c['Vd']:.1f}", f"{c['Rd']:.1f}",
           use_text(c["utilisation"]), _check(c["bearing_passes"])) for c in _combinations(a))])
    if a["comb1"]["Hd"]:
        yield Heading("Sliding — GEO ULS  (EC7 §6.5.3)")
        yield Table((.2,) * 5, [
            ("Combination", f"H_d ({unit})", f"R_d sliding ({unit})", "Utilisation", "Result"),
            *((c["label"], f"{c['Hd']:.1f}", f"{c['R_slide']:.1f}", use_text(c["sliding_utilisation"]),
               _check(c["sliding_passes"])) for c in _combinations(a))])
        yield Text("Vertical load taken as Gk only; base friction 2/3 of the design friction angle, "
                   "cohesion and passive resistance ignored (undrained: min(A' cu,d, 0.4 V)).")
    settlement = verdict.settlement(a)
    if a["s_total_mm"] is not None:
        s_c, t_95 = a["s_consolidation_mm"], a["t_95_years"]
        yield Heading("3. Settlement Check — SLS  (EC7 §6.6)")
        yield Table((.6, .4), [
            ("Settlement Component", "Value"),
            ("Immediate settlement s_i", f"{a['s_immediate_mm']} mm"),
            ("Consolidation settlement s_c", "Not calculated" if s_c is None else f"{s_c} mm"),
            ("Total settlement s_total", f"{a['s_total_mm']:.1f} mm"),
            ("SLS limit s_lim", f"{a['s_lim_mm']:.1f} mm"),
            ("SLS result", Check(settlement, settlement)),
            # Half the drainage path is 4 times faster.
            *([] if t_95 is None else [
                ("Time to 95% consolidation, clay drained at top and bottom", f"{t_95:.1f} years"),
                ("The same, clay drained on one side only", f"{4 * t_95:.1f} years")])])
    yield Heading("4. Verdict")
    yield Stamp(a, lines=(f"ULS: {'PASS' if a['uls_passes'] else 'FAIL'}  |  SLS: {settlement}",))


# ── Wall ──────────────────────────────────────────────────────────────────────

def _wall_uses(comb) -> list[tuple[float, str]]:
    """(load over resistance, text) for each check of a combination."""
    return [(1 / max(comb["sliding"]["fos_d"], 1e-9), f"Sliding FoS_d = {comb['sliding']['fos_d']:.3f}"),
            (1 / max(comb["overturn"]["fos_d"], 1e-9), f"Overturning FoS_d = {comb['overturn']['fos_d']:.3f}"),
            (comb["bearing"]["utilisation"], f"Bearing η = {use_text(comb['bearing']['utilisation'])}")]


def governing_wall(analysis: dict) -> dict:
    """The combination that comes closest to failure in sliding, overturning or bearing."""
    return max(reversed(_combinations(analysis)), key=lambda comb: max(_wall_uses(comb)))


def _wall_rows(a) -> list:
    """The inputs, with one row per backfill layer."""
    s, w, layers, model = a["soil"], a["wall"], a["backfill_layers"], a["active_model"]
    if layers:
        backfill = [(f"Backfill {b['top']:g} to {b['bottom']:g} m, {b['name']}: γ / φ'k / c'k", _strength(b),
                     "kN/m³ / ° / kPa") for b in layers]
        pressure = [(f"Ka C1 / C2 ({model}), {b['name']}", f"{b['ka_c1']:.4f} / {b['ka_c2']:.4f}", "—") for b in layers]
    else:
        backfill = [("Backfill name", s["name"], ""), ("Backfill γ / φ'k / c'k", _strength(s), "kN/m³ / ° / kPa")]
        pressure = [(f"Ka ({model})", f"{a['Ka']:.4f}", "—"), ("Kp (Rankine)", f"{a['Kp']:.4f}", "—")]
    return [
        *backfill,
        ("Foundation soil φ'k", f"{a['foundation_soil']['phi_k']:.1f}", "°"),
        ("Retained height H", f"{w['H_wall']:.2f}", "m"),
        ("Base width B", f"{w['B_base']:.2f}", "m"),
        ("Toe projection b_toe", f"{w['B_toe']:.2f}", "m"),
        ("Heel projection b_heel", f"{w['b_heel']}", "m"),
        ("Stem thickness (base/top)", f"{w['t_stem_base']:.2f} / {w['t_stem_top']:.2f}", "m"),
        ("Base slab thickness", f"{w['t_base']:.2f}", "m"),
        *([("Counterfort thickness / spacing", f"{w['counterfort_thickness']:g} / {w['counterfort_spacing']:g}", "m")]
          if w["wall_type"] == "counterfort" else []),
        ("Soil cover in front, ground to base underside", f"{w['cover_front']:.2f}", "m"),
        ("Backfill slope β (negative: falls away)", f"{w['beta_backfill']:g}", "°"),
        ("Wall friction δ, entered / used on the pressure plane", f"{a['delta_wall']:g} / {a['plane_friction']:g}", "°"),
        ("Surcharge q", f"{a['surcharge_kpa']:g}", "kPa"),
        *pressure,
    ]


def _wall(a):
    yield Heading("1. Input Parameters")
    yield _inputs(_wall_rows(a))
    yield Heading("2. EC7 DA1 ULS Verification — Sliding, Overturning & Bearing  (§9)")
    rows = [(c["label"], "by layer" if c["ka"] is None else f"{c['ka']:.4f}", f"{c['Pa']:.1f}",
             f"{c['sliding']['fos_d']:.3f}", _mark(c["sliding"]["passes"]),
             f"{c['overturn']['fos_d']:.3f}", _mark(c["overturn"]["passes"]),
             use_text(c["bearing"]["utilisation"]), _mark(c["bearing"]["passes"]), _check(c["passes"]))
            for c in _combinations(a)]
    equ = a["equ_overturn"]
    if equ:
        rows.append(("EQU", "—", "—", "—", "—", f"{equ['fos_d']:.3f}", _mark(equ["passes"]), "—", "—", _check(equ["passes"])))
    yield Table((.11, .1, .1, .11, .08, .11, .08, .1, .08, .13), [
        ("Comb", "Ka", "Pa (kN/m)", "Slide FoS_d", "Slide", "Overt FoS_d", "Overt", "Bear η", "Bear", "Overall"), *rows])
    design = (a["stem"] or {}).get("design") or {}
    if design:
        yield Text("Stem base, factored design actions: " + "  |  ".join(
            f"{a[key]['label']}: M_Ed = {d['M_Ed']} kN·m/m, V_Ed = {d['V_Ed']} kN/m" for key, d in design.items()))
    worst = governing_wall(a)
    yield Heading("3. Verdict")
    yield Stamp(a, lines=("  |  ".join([f"Governing combination: {worst['label']}", *(text for _, text in _wall_uses(worst))]),))


# ── Pile ──────────────────────────────────────────────────────────────────────

def _pile(a):
    p = a["pile"]
    yield Heading("1. Pile Geometry & Characteristic Resistance  (EC7 §7)")
    yield _inputs([
        ("Pile type / Material", f"{p['pile_type']} / {p['material']}", "—"),
        ("Diameter D / Length L", f"{p['diameter']} / {p['length']}", "m"),
        ("Base area A_b / Perimeter p", f"{p['area_base']} / {p['perimeter']}", "m² / m"),
        ("Self-weight / Slenderness L/D", f"{p['self_weight']} kN / {p['slenderness']}", "—"),
        ("Groundwater depth z_w", "none entered" if a["z_w"] is None else f"{a['z_w']}", "m"),
        ("Model factor on resistance", "not given (1.0 used)" if a["model_factor"] is None else f"{a['model_factor']}", "—"),
        ("Characteristic R_b,k / R_s,k / R_c,k", f"{a['R_b_k']} / {a['R_s_k']} / {a['R_c_k']}", "kN"),
    ])
    yield Heading("2. Soil Strata & Shaft Resistance Breakdown")
    yield Table((.2, .1, .14, .15, .14, .13, .14), [
        ("Layer", "Type", "Depth (m)", "σ'_v,mid (kPa)", "q_s,k (kPa)", "A_s (m²)", "R_s,k (kN)"),
        *((layer["label"], layer["soil_type"], f"{layer['z_top']:.1f}–{layer['z_bot']:.1f}", f"{layer['sigma_v_mid']:.1f}",
           f"{layer['q_s_k']:.2f}", f"{layer['A_s']:.2f}", f"{layer['R_s_k']:.1f}") for layer in a["layer_results"])])
    yield Heading("3. EC7 Design Approach 1 (DA1) ULS Checks")
    yield Table((.13, .14, .13, .13, .13, .13, .1, .11), [
        ("Comb", "γ_b / γ_s", "F_c,d (kN)", "R_b,d (kN)", "R_s,d (kN)", "R_c,d (kN)", "η", "Status"),
        *((c["label"], f"{c['gamma_b']} / {c['gamma_s']}", f"{c['F_c_d']}", f"{c['R_b_d']}", f"{c['R_s_d']}", f"{c['R_c_d']}",
           use_text(c["utilisation"]), _check(c["passes"])) for c in _combinations(a))])
    from exporters.plot_pile import plot_pile_capacity
    yield Picture(plot_pile_capacity)
    yield Heading("4. Verdict")
    yield Stamp(a)


# ── Sheet pile ────────────────────────────────────────────────────────────────

def is_cantilever(analysis: dict) -> bool:
    return analysis["wall"]["support"] == "free"


def _water_rows(a) -> list:
    """The water levels and the heave check."""
    z_w, heave, width = a["wall"]["z_w"], a["heave"], a["excavation_width"]
    if z_w is None:
        return [("Water depth behind wall", "dry both sides", "m")]
    rows = [("Water depth behind wall", f"{z_w} (front at the design level)", "m")]
    if heave:
        rows += [("Excavation width", "not given" if width is None else f"{width:g}", "m"),
                 ("Water case that needs the larger depth  C1; C2",
                  f"{a['comb1']['water_case']}; {a['comb2']['water_case']}", ""),
                 ("Hydraulic heave (HYD): depth needed / utilisation",
                  f"{heave['d_min']:.3f} / {heave['utilisation']:.3f}", "m / —")]
    return rows


def _support_rows(a) -> list:
    """The support and the results that depend on it."""
    c1, c2 = _combinations(a)
    if not is_cantilever(a):
        return [("Support", "one prop or anchor", ""),
                ("Prop level from the excavation, negative above", f"{a['wall']['z_prop']}", "m"),
                ("Prop force T (design)", f"{a['T_design']}", "kN/m")]
    return [("Support", "cantilever, no prop", ""),
            ("Depth d0 where moments balance, below the design level  C1; C2", f"{c1['d0']}; {c2['d0']}", "m"),
            ("Length added below that point  C1; C2", f"{c1['d_extra']}; {c2['d_extra']}", "m")]


def _sheet_pile(a):
    w, cantilever = a["wall"], is_cantilever(a)
    yield Heading("1. Input Parameters  (EC7 §9)")
    yield _inputs([
        ("Wall label", w["label"], ""),
        ("Retained height h", f"{w['h_retained']:.2f}", "m"),
        ("Soil γ / φ'k", f"{a['soil']['gamma']:g} / {a['soil']['phi_k']:g}", "kN/m³ / °"),
        ("Surcharge q", f"{a['surcharge_kpa']:g}", "kPa"),
        ("Over-dig allowance, included in the depth", f"{w['overdig']:.2f}", "m"),
        *_water_rows(a),
        *_support_rows(a),
        ("Characteristic Ka / Kp", f"{a['Ka_k']:.4f} / {a['Kp_k']:.4f}", "—"),
    ])
    yield Heading(f"2. {'Cantilever' if cantilever else 'Free-Earth Support'} — EC7 DA1 Results")
    yield Table((.11, .19, .1, .11, .11, .12, .15, .11), [
        ("Comb", "γ_G / γ_Q / γ_φ", "φ'_d (°)", "Ka_d", "Kp_d", "d_min (m)", "R at O (kN/m)" if cantilever else "T (kN/m)",
         "M_max (kN·m/m)"),
        *((c["label"], f"{c['gamma_G']} / {c['gamma_Q']} / {c['gamma_phi']}", f"{c['phi_d_deg']:.2f}", f"{c['Ka_d']:.4f}",
           f"{c['Kp_d']:.4f}", f"{c['d_min']:.4f}", f"{c['R_toe'] if cantilever else c['T_k']:.2f}", f"{c['M_max']:.2f}")
          for c in _combinations(a))])
    yield Text(f"Design embedment {a['d_design']} m, set by {a['governing_combination']}.")
    yield Text(f"Largest design moment {a['M_max_design']} kN·m/m, {a['z_Mmax_design']} m below the "
               f"{'top of wall' if cantilever else 'prop'}.")
    from exporters.plot_sheet_pile import plot_sheet_pile
    yield Picture(plot_sheet_pile)
    yield Heading("3. Verdict")
    yield Stamp(a)


# ── All reports ───────────────────────────────────────────────────────────────

_CONTENT = {"slope": ("Slope Stability", _slope), "foundation": ("Foundation Bearing Capacity", _foundation),
            "wall": ("Retaining Wall", _wall), "pile": ("Axial Pile Capacity", _pile),
            "sheet_pile": ("Sheet Pile", _sheet_pile)}


def title(analysis: dict) -> str:
    return _CONTENT[analysis["analysis_type"]][0]


def blocks(analysis: dict) -> list:
    """Everything below the heading of a report, in order."""
    content = list(_CONTENT[analysis["analysis_type"]][1](analysis))
    basis = (analysis.get("calculation_basis") or {}).get("lines")
    content += [Heading("Calculation basis and checks"),
                *map(Text, basis or ["Calculation basis unavailable. Recalculate before review."])]
    if analysis.get("warnings") and analysis["analysis_type"] != "slope":      # slope_check_lines has them already
        content += [Heading("Notes / Warnings"), *(Text(f"• {warning}") for warning in analysis["warnings"])]
    return content


def key_result(analysis: dict) -> str:
    """The number that comes closest to its limit, for the cover of the project report."""
    kind = analysis["analysis_type"]
    if kind == "slope":
        return f"FoS_d = {analysis['fos_d']:.3f}"
    if kind == "foundation":
        return max((c[key], f"{name} η = {use_text(c[key])}") for c in _combinations(analysis)
                   for name, key in (("Bearing", "utilisation"), ("Sliding", "sliding_utilisation")))[1]
    if kind == "wall":
        return max(_wall_uses(governing_wall(analysis)))[1]
    if kind == "pile":
        return (f"R_c,k = {analysis['R_c_k']:.0f} kN, "
                f"η = {use_text(max(c['utilisation'] for c in _combinations(analysis)))}")
    return f"d_design = {analysis['d_design']:.3f} m"

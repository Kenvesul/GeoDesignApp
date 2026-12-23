"""
guards.py - Input limits, unit-mistake checks and method limits.

One table serves the API, the desktop screens and the reports, so a value is
judged the same way everywhere.

  accepted range : outside it the run is refused. These are screening limits
                   chosen to catch typing and unit mistakes, not code limits.
  usual range    : outside it the run goes ahead with a warning.
  method limits  : the numbers can be calculated, but the method does not
                   support a PASS. The status becomes NOT ASSESSED.

A FAIL is never softened: NOT ASSESSED only ever replaces a PASS.
"""

from __future__ import annotations

import math
import re
from typing import NamedTuple

from core.design_basis import DEFAULT
from core.sheet_pile_analysis import MIN_WIDTH_RATIO

PASS, FAIL, NOT_ASSESSED = "PASS", "FAIL", "NOT ASSESSED"

MAX_SEARCH_WORK = 5_000_000   # circles x slices, roughly half a minute

# Values the API assumes when an optional entry is left out and the result depends on it.
ASSUMED = {
    "foundation": {"Es_kpa": 10_000},
    "wall": {"t_stem_base": 0.3, "t_stem_top": 0.3, "t_base": 0.4, "cover_front": 0},
}


class Limit(NamedTuple):
    label: str
    unit: str
    lo: float
    hi: float
    usual_lo: float
    usual_hi: float
    hint: str = ""
    required: bool = False
    zero: bool = False        # zero is a valid entry although it is below lo

    @property
    def u(self) -> str:
        return self.unit if self.unit in ("", "°") else f" {self.unit}"


_GAMMA = Limit("Unit weight γ", "kN/m³", 10, 25, 15, 23,
               "Enter the total unit weight in kN/m³ (18, not 1.8 t/m³ or 1800 kg/m³).", True)
_PHI = Limit("Friction angle φ'k", "°", 5, 44.9, 15, 42,
             "Enter degrees, not radians. Use 0 for undrained clay.", True, True)
_C = Limit("Cohesion c'k (cu if φ = 0)", "kPa", 0.1, 500, 0.1, 500,
           "Enter kPa (20, not 20000 Pa or 0.02 MPa).", zero=True)
_Q = Limit("Surcharge q", "kPa", 0.1, 500, 1, 100, "Enter kPa (10, not 10000 Pa).", zero=True)
_WATER = Limit("Groundwater depth z_w", "m", 0, 100, 0, 100, "Enter metres below ground level.")


def _load(label, unit="kN", hi=500_000, required=False):
    return Limit(label, unit, 1, hi, 1, hi, "Enter kN, not N or MN.", required, True)


def _length(label, lo, hi, usual_lo, usual_hi, required=False, zero=False):
    return Limit(label, "m", lo, hi, usual_lo, usual_hi, "Enter metres, not cm or mm.", required, zero)


LIMITS: dict[str, dict[str, Limit]] = {
    "foundation": {
        "gamma": _GAMMA, "phi_k": _PHI, "c_k": _C,
        "B": _length("Width B", 0.2, 60, 0.4, 12, True),
        "L": _length("Length L", 0.2, 200, 0.4, 60),
        "Df": _length("Embedment Df", 0.05, 20, 0.05, 5, True, True),
        "e_B": Limit("Eccentricity e_B", "m", -30, 30, -30, 30, "Enter metres, not mm."),
        "e_L": Limit("Eccentricity e_L", "m", -100, 100, -100, 100, "Enter metres, not mm."),
        "Gk": _load("Permanent load Gk", "kN or kN/m", required=True),
        "Qk": _load("Variable load Qk", "kN or kN/m"),
        "Hk": _load("Horizontal load Hk", "kN or kN/m"),
        "Hk_height": _length("Height of Hk above the base", 0.05, 100, 0.1, 20, zero=True),
        "Es_kpa": Limit("Elastic modulus Es", "kPa", 500, 1_000_000, 2_000, 200_000,
                        "Enter kPa (15000, not 15 MPa)."),
        "nu": Limit("Poisson's ratio ν", "", 0.01, 0.499, 0.1, 0.499, "Use 0.49 for undrained clay."),
        "s_lim": Limit("Settlement limit s_lim", "m", 0.001, 0.3, 0.005, 0.05,
                       "Enter metres (0.025, not 25 mm)."),
        "H_layer": _length("Clay thickness H", 0.1, 60, 0.3, 30),
        "Cc": Limit("Compression index Cc", "", 0.005, 10, 0.05, 1.5),
        "Cs": Limit("Swelling index Cs", "", 0.001, 3, 0.005, 0.3, zero=True),
        "e0": Limit("Initial void ratio e0", "", 0.1, 15, 0.3, 3, "Enter a ratio, not a percentage."),
        "sigma_v0": Limit("Initial σ'v0", "kPa", 1, 5_000, 5, 1_000, "Enter kPa."),
        "sigma_pc": Limit("Preconsolidation σ'pc", "kPa", 1, 10_000, 5, 3_000, "Enter kPa."),
        "cv": Limit("Consolidation cv", "m²/year", 0.01, 1_000, 0.1, 100, "Enter m²/year, not m²/s."),
        "t_target_U": Limit("Target consolidation U", "", 0.01, 0.999, 0.1, 0.99,
                            "Enter a fraction (0.95, not 95)."),
    },
    "wall": {
        "gamma": _GAMMA, "c_k": _C,
        "phi_k": _PHI._replace(hi=50),
        "gamma_found": _GAMMA._replace(label="Foundation unit weight γ", required=False),
        "phi_k_found": _PHI._replace(label="Foundation friction angle φ'k", required=False),
        "c_k_found": _C._replace(label="Foundation cohesion c'k (cu if φ = 0)"),
        "H_wall": _length("Wall height H", 0.5, 20, 1, 10, True),
        "B_base": _length("Base width B", 0.3, 30, 0.6, 12, True),
        "B_toe": _length("Toe width", 0.02, 15, 0.02, 5, True, True),
        "t_stem_base": _length("Stem base thickness", 0.1, 3, 0.2, 1.5),
        "t_stem_top": _length("Stem top thickness", 0.1, 3, 0.2, 1),
        "t_base": _length("Base slab thickness", 0.1, 3, 0.2, 1.5),
        "cover_front": _length("Soil cover in front, ground to base underside", 0.05, 15, 0.2, 4, zero=True),
        "surcharge_kpa": _Q,
        "delta_wall": Limit("Wall friction δ", "°", 0, 50, 0, 35, "Enter degrees."),
        "alpha_wall": Limit("Wall back face angle", "°", 45.1, 90, 70, 90, "90 is vertical."),
        "beta_backfill": Limit("Backfill slope β", "°", -30, 45, -5, 35, "Enter degrees, negative if the ground falls away."),
        "shear_key_depth": _length("Shear key depth", 0.05, 3, 0.1, 1.5, zero=True),
        "shear_key_width": _length("Shear key width", 0.05, 3, 0.1, 1.5, zero=True),
        "counterfort_spacing": _length("Counterfort spacing", 0.5, 15, 1.5, 6, zero=True),
        "counterfort_thickness": _length("Counterfort thickness", 0.1, 2, 0.2, 1, zero=True),
    },
    "pile": {
        "diameter": _length("Diameter D", 0.1, 4, 0.2, 2.5, True),
        "length": _length("Pile length L", 1, 120, 3, 60, True),
        "gamma_concrete": Limit("Pile unit weight", "kN/m³", 10, 80, 22, 78.5,
                                "Enter kN/m³ (24, not 2.4 t/m³)."),
        "z_w": _WATER,
        "Gk": _load("Permanent load Gk", required=True),
        "Qk": _load("Variable load Qk"),
        "model_factor": Limit("Model factor on resistance", "", 1, 3, 1, 2,
                              "Your National Annex sets it. Enter 1.0 if it asks for none."),
    },
    "pile_layer": {
        "thickness": _length("thickness", 0.001, 120, 0.2, 60, True),
        "gamma": _GAMMA._replace(label="unit weight γ"),
        "phi_k": _PHI._replace(label="friction angle φ'k", required=False),
        "c_k": _C._replace(label="undrained strength cu", hi=1_000),
        "K_s": Limit("earth pressure coefficient K_s", "", 0.1, 3, 0.4, 2),
        "alpha": Limit("adhesion factor α", "", 0.05, 1, 0.2, 1),
        "delta_factor": Limit("interface friction ratio", "", 0.2, 1, 0.4, 0.9),
    },
    "sheet_pile": {
        "gamma": _GAMMA,
        "phi_k": _PHI._replace(usual_lo=25, zero=False, hint="Enter degrees, not radians."),
        "c_k": _C,
        "h_retained": _length("Retained height h", 0.5, 30, 1.5, 12, True),
        "q": _Q,
        "z_w": _WATER,
        "excavation_width": _length("Excavation width", 0.5, 1_000, 2, 200),
        "overdig": _length("Over-dig allowance", 0.01, 3, 0.01, 1, zero=True),
        "z_prop": _length("Prop level", -30, 0, -30, 0),
    },
    "slope": {
        "gamma": _GAMMA,
        "phi_k": _PHI._replace(hi=60, usual_hi=45),
        "c_k": _C,
        "ru": Limit("Pore pressure ratio ru", "", 0, 0.99, 0, 0.6, "Enter a ratio, not a percentage."),
        "surcharge_kpa": _Q,
        "SDS": Limit("SDS", "", 0.01, 4, 0.05, 3, "Enter g units, not a percentage."),
        "FS": Limit("FS", "", 0.3, 5, 0.5, 4),
        "kh": Limit("Horizontal coefficient kh", "", 0.001, 1, 0.02, 0.5,
                    "Enter a fraction of g (0.15, not 15%).", zero=True),
        "kv": Limit("Vertical coefficient kv", "", 0.001, 0.99, 0.005, 0.35,
                    "Enter a fraction of g (0.05, not 5%).", zero=True),
        "n_cx": Limit("Grid n_cx", "", 2, 100, 6, 60),
        "n_cy": Limit("Grid n_cy", "", 2, 100, 6, 60),
        "n_r": Limit("Grid n_r", "", 1, 100, 4, 60),
        "num_slices": Limit("Number of slices", "", 5, 2_000, 10, 200),
        "crack_depth": _length("Tension crack depth", 0.1, 50, 0.3, 10, zero=True),
        "crack_water": _length("Water depth in the crack", 0.01, 50, 0.01, 10, zero=True),
    },
}
for _key, _label in (("xc_min", "Search xc min"), ("xc_max", "Search xc max"), ("yc_min", "Search yc min"),
                     ("yc_max", "Search yc max"), ("r_min", "Search r min"), ("r_max", "Search r max"),
                     ("model_floor", "Model floor elevation"), ("surcharge_x_start", "Surcharge x start"),
                     ("surcharge_x_end", "Surcharge x end")):
    LIMITS["slope"][_key] = Limit(_label, "m", -10_000, 10_000, -10_000, 10_000, "Enter metres.")
LIMITS["clay_layer"] = {
    "H": LIMITS["foundation"]["H_layer"]._replace(required=True),
    **{key: LIMITS["foundation"][key]._replace(required=key in ("Cc", "e0", "sigma_v0"))
       for key in ("Cc", "Cs", "e0", "sigma_v0", "sigma_pc", "cv")},
}
LIMITS["slope_layer"] = {
    "depth_bottom": _length("bottom depth", 0.01, 1_000, 0.1, 200),
    "gamma": _GAMMA._replace(label="unit weight γ"),
    "phi_k": LIMITS["slope"]["phi_k"]._replace(label="friction angle φ'k"),
    "c_k": _C._replace(label="cohesion c'k (cu if φ = 0)"),
}
LIMITS["wall_layer"] = {
    "depth_bottom": _length("bottom depth", 0.01, 25, 0.2, 15),
    "gamma": _GAMMA._replace(label="unit weight γ"),
    "phi_k": LIMITS["wall"]["phi_k"]._replace(label="friction angle φ'k"),
    "c_k": _C._replace(label="cohesion c'k (cu if φ = 0)"),
}


# ── Single values ─────────────────────────────────────────────────────────────

def is_blank(raw) -> bool:
    return raw is None or (isinstance(raw, str) and not raw.strip())


def read_number(raw, label: str) -> float:
    """Parse one entry, or raise ValueError naming the field in plain words."""
    if is_blank(raw):
        raise ValueError(f"{label} is required.")
    if isinstance(raw, bool):
        raise ValueError(f"{label} must be a number.")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        if isinstance(raw, str) and re.fullmatch(r"\s*[-+]?\d+,\d+\s*", raw):
            raise ValueError(f"{label}: write decimals with a point "
                             f"({raw.strip().replace(',', '.')}), not a comma.") from None
        raise ValueError(f"{label} must be a number, got {raw!r}.") from None
    if not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number.")
    return value


def range_text(limit: Limit) -> str:
    """Accepted and usual range, for tooltips."""
    text = f"Accepted: {limit.lo:.10g} to {limit.hi:.10g}{limit.u}" + (" (or 0)" if limit.zero else "")
    if (limit.usual_lo, limit.usual_hi) != (limit.lo, limit.hi):
        text += f"\nUsual: {limit.usual_lo:.10g} to {limit.usual_hi:.10g}{limit.u}"
    return f"{text}\n{limit.hint}".rstrip()


def table_row(limit: Limit) -> str:
    """One row of docs/INPUT_LIMITS.md; a test keeps the document and this table the same."""
    zero = " or 0" if limit.zero else ""
    return (f"| {limit.label} | {limit.unit or '-'} | {limit.lo:.10g} to {limit.hi:.10g}{zero} "
            f"| {limit.usual_lo:.10g} to {limit.usual_hi:.10g} |")


def check_number(limit: Limit, raw, key: str = "") -> tuple[str | None, str | None]:
    """Return (error, warning) for one entry. A blank optional entry is fine."""
    if is_blank(raw):
        return (f"{limit.label} is required" + (f" ({key})." if key else "."), None) if limit.required else (None, None)
    try:
        value = read_number(raw, limit.label)
    except ValueError as exc:
        return str(exc), None
    if value == 0 and limit.zero:
        return None, None
    if not limit.lo <= value <= limit.hi:
        return (f"{limit.label} = {value:.10g}{limit.u} is outside the accepted range "
                f"{limit.lo:.10g} to {limit.hi:.10g}{limit.u}. {limit.hint}").rstrip(), None
    if not limit.usual_lo <= value <= limit.usual_hi:
        return None, (f"Unusual value: {limit.label} = {value:.10g}{limit.u} (usual range "
                      f"{limit.usual_lo:.10g} to {limit.usual_hi:.10g}{limit.u}). Check the entry and its unit.")
    return None, None


# ── Whole input sets ──────────────────────────────────────────────────────────

def _strength(phi, c, where=""):
    """Checks that need both strength values. Returns (error, warning)."""
    if phi == 0 and c < 1:
        return f"{where}φ = 0 means undrained clay, so cu must be at least 1 kPa.", None
    if phi == 0 and not 10 <= c <= 300:
        return None, f"Unusual value: {where}cu = {c:g} kPa (usual range 10 to 300 kPa)."
    if phi > 0 and c > 200:
        return f"{where}c'k = {c:g} kPa with φ'k = {phi:g}° is not a soil strength. Use φ = 0 to enter cu.", None
    if phi > 0 and c > 30:
        return None, (f"Unusual value: {where}c'k = {c:g} kPa with φ'k = {phi:g}°. Effective cohesion "
                      "is rarely above 30 kPa. For undrained strength use φ = 0.")
    return None, None


def check_inputs(kind: str, params: dict) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for one analysis. Any error means: do not run."""
    errors: list[str] = []
    warnings: list[str] = []

    def add(result, where=""):
        for text, target in zip(result, (errors, warnings)):
            if text:
                target.append(where + text)

    for key, limit in LIMITS[kind].items():
        if key in ("gamma", "phi_k", "c_k") and params.get("backfill_layers" if kind == "wall" else "stratigraphy"):
            continue
        if kind == "slope" and (key in ("SDS", "FS", "kh", "kv") and not _truthy(params.get("tbdy2018_enabled"))):
            continue
        add(check_number(limit, params.get(key), key))

    layer_key, layer_kind = {"slope": ("stratigraphy", "slope_layer"), "wall": ("backfill_layers", "wall_layer"),
                             "pile": ("layers", "pile_layer"),
                             "foundation": ("clay_layers", "clay_layer")}.get(kind, (None, None))
    layers = params.get(layer_key) or [] if layer_key else []
    if not isinstance(layers, (list, tuple)) or not all(isinstance(layer, dict) for layer in layers):
        errors.append(f"'{layer_key}' must be a list of layers.")
        layers = []
    for i, layer in enumerate(layers, 1):
        for key, limit in LIMITS[layer_kind].items():
            if key == "depth_bottom" and str(layer.get(key)) == "inf":
                continue
            add(check_number(limit, layer.get(key), key), f"Layer {i}: ")
    if errors:
        return errors, warnings      # the checks below need valid numbers

    def num(key, default=0.0):
        return default if is_blank(params.get(key)) else float(params[key])

    for key, value in ASSUMED.get(kind, {}).items():
        if is_blank(params.get(key)):
            limit = LIMITS[kind][key]
            warnings.append(f"{limit.label} was not given: {value:g}{limit.u} assumed.")
    _CROSS_CHECKS[kind](params, num, layers, errors, warnings, add)
    return errors, warnings


def _truthy(value) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"} if isinstance(value, str) else bool(value)


def _check_clay(clay, errors, where=""):
    """Compression values that must fit together."""
    def num(key, default):
        return default if is_blank(clay.get(key)) else float(clay[key])

    if num("Cs", 0) > num("Cc", 0):
        errors.append(f"{where}Swelling index Cs is larger than compression index Cc. Check that they are not swapped.")
    if num("sigma_pc", math.inf) < num("sigma_v0", 0):
        errors.append(f"{where}Preconsolidation σ'pc is below the present σ'v0. Leave it blank for normally "
                      "consolidated clay.")


def _check_foundation(params, num, layers, errors, warnings, add):
    add(_strength(num("phi_k"), num("c_k")))
    B, L = num("B"), num("L", None)
    e_B, e_L = abs(num("e_B")), abs(num("e_L"))
    if L is not None and L < B:
        errors.append(f"Length L = {L:g} m is less than width B = {B:g} m. Enter the shorter side as B.")
    if e_B >= B / 2 or (L is not None and e_L >= L / 2):
        errors.append("The eccentricity puts the load outside the footing (it must be less than half the side).")
    if errors:
        return
    if num("Gk") + num("Qk") == 0:
        errors.append("Enter a vertical load: Gk and Qk are both zero.")
        return
    if e_B > B / 3 or (L is not None and e_L > L / 3):
        warnings.append("Eccentricity exceeds one third of the footing width. EC7 6.5.4 requires special precautions.")
    pressure = (num("Gk") + num("Qk")) / ((B - 2 * e_B) * (1 if L is None else L - 2 * e_L))
    if not 10 <= pressure <= 1_500:
        warnings.append(f"Unusual value: the loads give {pressure:.3g} kPa under the footing. Check that loads are "
                        f"in {'kN per metre of strip' if L is None else 'kN'} and dimensions in metres.")
    if num("phi_k") > 0:
        warnings.append("Groundwater is not included. Bearing resistance is too high if water can rise to "
                        "less than one footing width below the base.")
    for i, layer in enumerate(layers, 1):
        _check_clay(layer, errors, f"Layer {i}: ")
    if not layers:
        needed = {"Cc": "Cc", "e0": "e0", "sigma_v0": "σ'v0", "H_layer": "clay thickness H"}
        missing = [name for key, name in needed.items() if is_blank(params.get(key))]
        if missing and len(missing) < len(needed):
            errors.append(f"Consolidation settlement also needs: {', '.join(missing)}.")
        elif not missing:
            _check_clay(params, errors)


def _check_wall(params, num, layers, errors, warnings, add):
    if layers:
        for key in ("gamma_found", "phi_k_found"):
            if is_blank(params.get(key)):
                errors.append(f"{LIMITS['wall'][key].label} is required when the backfill has layers ({key}).")
        if num("beta_backfill"):
            errors.append("Layered backfill is calculated for level ground only. Set the backfill slope β to 0.")
        _check_backfill_layers(layers, num("H_wall") + num("t_base", 0.4), errors, warnings, add)
        if errors:
            return
        phi, c = min(float(layer["phi_k"]) for layer in layers), 0.0
    else:
        phi, c = num("phi_k"), num("c_k")
        add(_strength(phi, c, "Backfill "))
    phi_f, c_f = num("phi_k_found", phi), num("c_k_found", c)
    if layers or (phi_f, c_f) != (phi, c):
        add(_strength(phi_f, c_f, "Foundation "))
    if phi_f >= 45:
        errors.append("Foundation friction angle must be below 45°. Enter the foundation soil separately.")
    if params.get("wall_type") == "counterfort" and not (num("counterfort_spacing") and num("counterfort_thickness")):
        errors.append("A counterfort wall needs a counterfort spacing and thickness.")
    elif params.get("wall_type") == "counterfort" and num("counterfort_thickness") >= num("counterfort_spacing"):
        errors.append("The counterforts are as thick as their spacing. Enter the spacing centre to centre.")
    if num("shear_key_depth") > 0 and not num("shear_key_width"):
        errors.append("The shear key needs a width.")
    H, B = num("H_wall"), num("B_base")
    if num("B_toe") + num("t_stem_base", 0.3) > B:
        errors.append("Toe width plus stem thickness is more than the base width.")
    if num("t_base", 0.4) >= H:
        errors.append("The base slab is as thick as the wall is high. Enter metres, not cm.")
    if num("cover_front") >= H + num("t_base", 0.4):
        errors.append(f"The soil cover in front ({num('cover_front'):g} m) reaches the top of the wall.")
    factors = params.get("_basis", DEFAULT).factors
    phi_d = math.degrees(math.atan(math.tan(math.radians(phi)) / max(factors.m2_phi, factors.equ_phi)))
    if num("beta_backfill") and abs(num("beta_backfill")) >= phi_d:
        errors.append(f"Backfill slope β = {num('beta_backfill'):g}° is not flatter than the design friction angle "
                      f"{phi_d:.1f}°, so the ground behind the wall is itself unstable.")
    if num("delta_wall") > phi_d:
        errors.append(f"Wall friction δ = {num('delta_wall'):g}° cannot be more than the design friction angle "
                      f"of the backfill ({phi_d:.1f}°).")
    elif num("delta_wall") > 2 / 3 * phi + 0.1:
        warnings.append("Unusual value: wall friction δ is more than 2/3 of the backfill friction angle.")
    if errors:
        return
    if B > 1.5 * H:
        warnings.append(f"Unusual value: base width {B:g} m is more than 1.5 times the wall height {H:g} m.")
    if num("cover_front") > 0:
        warnings.append(f"Bearing counts {num('cover_front'):g} m of soil in front of the wall. Use only ground that "
                        "will always be there, less an allowance for excavation (EN 1997-1, 9.3.2.2).")
    if num("t_stem_top", 0.3) > num("t_stem_base", 0.3):
        warnings.append("Unusual value: the stem is thicker at the top than at the base.")
    warnings.append("Water pressure behind the wall is not included. The result only applies to a drained backfill.")


def _check_backfill_layers(layers, base, errors, warnings, add):
    above = 0.0
    for i, layer in enumerate(layers, 1):
        add(_strength(float(layer["phi_k"]), 0.0 if is_blank(layer.get("c_k")) else float(layer["c_k"]),
                      f"Layer {i}: "))
        bottom = math.inf if is_blank(layer.get("depth_bottom")) else float(layer["depth_bottom"])
        if i == len(layers) and bottom != math.inf:
            errors.append(f"Layer {i}: leave the bottom depth of the last layer blank. It continues to the "
                          "underside of the base.")
        elif i < len(layers) and bottom == math.inf:
            errors.append(f"Layer {i}: enter the bottom depth below the top of the wall. Only the last layer has none.")
        elif bottom <= above:
            errors.append(f"Layer {i}: the bottom depth {bottom:g} m is not below the layer above ({above:g} m).")
        elif above >= base:
            warnings.append(f"Layer {i} starts below the underside of the base ({base:g} m), so it does not press on "
                            "the wall. The soil under the base is entered separately.")
        above = bottom


def _check_pile(params, num, layers, errors, warnings, add):
    for key, allowed in (("pile_type", ("driven", "bored", "CFA")), ("material", ("concrete", "steel"))):
        if params.get(key, allowed[0]) not in allowed:
            errors.append(f"{key} must be one of {', '.join(allowed)}, got {params[key]!r}.")
    if not layers:
        errors.append("Enter at least one soil layer.")
        return
    total = 0.0
    for i, layer in enumerate(layers, 1):
        kind = layer.get("soil_type")
        phi, c = (0.0 if is_blank(layer.get(k)) else float(layer[k]) for k in ("phi_k", "c_k"))
        total += float(layer["thickness"])
        if kind == "clay":
            add(_strength(0, c, f"Layer {i}: "))
            if phi > 0:
                warnings.append(f"Layer {i}: the friction angle is ignored for clay; only cu is used.")
        elif kind == "sand":
            if phi == 0:
                errors.append(f"Layer {i}: sand needs a friction angle above 0.")
            if c > 0:
                warnings.append(f"Layer {i}: cohesion is ignored for sand; only φ'k is used.")
        else:
            errors.append(f"Layer {i}: soil_type must be 'clay' or 'sand'.")
    length = num("length")
    if abs(total - length) > 1e-3:
        errors.append(f"The layers add up to {total:g} m but the pile is {length:g} m long. They must match.")
    if num("Gk") + num("Qk") == 0:
        errors.append("Enter a load: Gk and Qk are both zero.")
    if not is_blank(params.get("z_w")) and num("z_w") > length:
        warnings.append(f"Groundwater depth {num('z_w'):g} m is below the pile toe, so the whole pile is treated as dry.")


def _check_sheet_pile(params, num, _layers, errors, warnings, add):
    h, z_prop = num("h_retained"), num("z_prop", None)
    support = params.get("support", "propped")
    if support not in ("propped", "free"):
        errors.append("Support must be a prop or a cantilever.")
    elif support == "free" and z_prop is not None:
        errors.append("A cantilever has no prop. Clear the prop level, or choose a propped wall.")
    if not is_blank(params.get("z_w")) and num("z_w") >= h:
        errors.append("Water at or below excavation level is not assessed by this model.")
    if z_prop is not None and z_prop < -h - 1e-9:
        errors.append(f"The prop is above the top of the wall. Its level must be between {-h:g} m and 0 m "
                      "(negative is above the excavation).")
    if num("c_k") > 0:
        warnings.append("Cohesion is ignored: this method covers cohesionless soil only.")


def search_size_error(params: dict) -> str | None:
    """After individual range checks, cap aggregate work for files and live inputs."""
    def num(key, default):
        return default if is_blank(params.get(key)) else float(params[key])

    if any(num(key, 1) % 1 for key in ("n_cx", "n_cy", "n_r", "num_slices")):
        return "Grid and slice counts must be whole numbers."
    work = num("n_cx", 12) * num("n_cy", 12) * num("n_r", 8) * num("num_slices", 20)
    if work > MAX_SEARCH_WORK:
        return (f"The search is too large: {work / num('num_slices', 20):,.0f} circles with "
                f"{num('num_slices', 20):g} slices. Reduce the grid or the number of slices.")
    return None


def _check_slope(params, num, layers, errors, warnings, add):
    if layers:
        for i, layer in enumerate(layers, 1):
            add(_strength(float(layer["phi_k"]), 0.0 if is_blank(layer.get("c_k")) else float(layer["c_k"]),
                          f"Layer {i}: "))
    else:
        add(_strength(num("phi_k"), num("c_k")))
    error = search_size_error(params)
    if error:
        errors.append(error)
    if _truthy(params.get("tbdy2018_enabled")):
        if num("kv") > num("kh") > 0:
            warnings.append("Unusual value: vertical coefficient kv is larger than kh.")

    ground = _points(params.get("slope_points"), "Slope", errors)
    water = _points(params.get("phreatic_surface_points") or params.get("phreatic_surface"), "Water", errors)
    if len(ground) < 2:
        return
    xs, ys = zip(*ground)
    height, width = max(ys) - min(ys), max(xs) - min(xs)
    if height > 300 or width > 3_000 or 0 < height < 0.5:
        errors.append(f"The slope is {height:g} m high and {width:g} m wide. Enter coordinates in metres "
                      "(accepted: 0.5 to 300 m high, up to 3000 m wide).")
    elif height > 60:
        warnings.append(f"Unusual value: the slope is {height:g} m high. Check that coordinates are in metres.")
    steepest = max((math.degrees(math.atan(abs((y2 - y1) / (x2 - x1)))) if x2 != x1 else 90.0
                    for (x1, y1), (x2, y2) in zip(ground, ground[1:])), default=0)
    if steepest > 60:
        warnings.append(f"A face is {steepest:.0f}° steep. Wedge and toppling failure are not checked.")
    _check_crack(params, num, layers[0] if layers else params, height, errors, warnings)
    if (params.get("surcharge_type") or "variable") not in ("variable", "permanent"):
        errors.append(f"surcharge_type must be 'variable' or 'permanent', got {params['surcharge_type']!r}.")
    if num("surcharge_kpa") > 0 and not is_blank(params.get("surcharge_x_start")) \
            and not is_blank(params.get("surcharge_x_end")):
        try:
            x0, x1 = (read_number(params[k], "Surcharge x") for k in ("surcharge_x_start", "surcharge_x_end"))
        except ValueError as exc:
            errors.append(str(exc))
        else:
            if x1 <= min(xs) or x0 >= max(xs):
                errors.append(f"The surcharge (x = {x0:g} to {x1:g} m) is outside the slope "
                              f"(x = {min(xs):g} to {max(xs):g} m).")
            elif x0 < min(xs) or x1 > max(xs):
                warnings.append("Part of the surcharge is outside the slope and is not counted.")
            if _level(sorted(ground), (x0 + x1) / 2) < (max(ys) + min(ys)) / 2:
                warnings.append("The surcharge is on the lower part of the slope, where it can raise the factor of "
                                "safety. Leave out any load that may be absent.")
    if water and (water[0][0] > min(xs) + 1e-6 or water[-1][0] < max(xs) - 1e-6):
        warnings.append("The water line does not cover the whole slope. It is continued level beyond its ends.")


def crack_depth(gamma: float, phi: float, c: float, ru: float = 0.0) -> float:
    """Depth of the tension zone behind a crest, z0 = 2c / (γ (1 - ru) √Ka). Rankine; Craig, Soil Mechanics."""
    return 2 * c * math.tan(math.radians(45 + phi / 2)) / (gamma * (1 - ru))


def _check_crack(params, num, top, height, errors, warnings):
    depth, water = num("crack_depth"), num("crack_water")
    if not depth:
        if water:
            errors.append("Enter the tension crack depth as well as the water depth in it.")
        return
    if water > depth:
        errors.append(f"The water in the crack ({water:g} m) is deeper than the crack ({depth:g} m).")
    if depth >= height:
        errors.append(f"The tension crack ({depth:g} m) is not shallower than the slope is high ({height:g} m).")
        return
    if depth > height / 2:
        warnings.append(f"Unusual value: the tension crack is deeper than half the slope height ({height / 2:g} m).")
    theory = crack_depth(float(top["gamma"]), float(top["phi_k"]), float(top.get("c_k") or 0), num("ru"))
    if theory == 0:
        warnings.append("The top layer has no cohesion, so theory gives no tension crack. Check the crack depth.")
    elif depth > 1.1 * theory:
        warnings.append(f"The tension crack is deeper than the theoretical depth for this soil (about {theory:.1f} m).")
    if is_blank(params.get("crack_water")):
        warnings.append("Water depth in the crack was not given: the crack is taken as full of water.")
    elif water == 0:
        warnings.append("The tension crack is taken as dry. Check it full of water too, unless drainage is certain.")


_CROSS_CHECKS = {"foundation": _check_foundation, "wall": _check_wall, "pile": _check_pile,
                 "sheet_pile": _check_sheet_pile, "slope": _check_slope}


def _points(raw, name, errors) -> list[tuple[float, float]]:
    if not raw:
        return []
    try:
        points = [(read_number(x, f"{name} point x"), read_number(y, f"{name} point y")) for x, y in raw]
    except (TypeError, ValueError) as exc:
        errors.append(str(exc) if "point" in str(exc) else f"{name} points must be [x, y] pairs.")
        return []
    return points


def _level(points, x):
    """Height of a line at x, continued level beyond its ends."""
    if x <= points[0][0]:
        return points[0][1]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        if x1 <= x <= x2 and x2 > x1:
            return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    return points[-1][1]


# ── Method limits and overall status ──────────────────────────────────────────

def method_limits(kind: str, params: dict, result: dict) -> list[str]:
    """Reasons why the method does not support a PASS for this case."""
    def num(key, default=0.0):
        return default if is_blank(params.get(key)) else float(params[key])

    reasons = []
    if kind == "foundation":
        if num("phi_k") == 0 and result.get("s_consolidation_mm") is None:
            reasons.append("Long-term (consolidation) settlement of the clay was not calculated. "
                           "Enter the consolidation data.")
        if num("Hk") > 0 and is_blank(params.get("Hk_height")):
            reasons.append("The height at which Hk acts above the base was not given, so its overturning moment is "
                           "left out. Enter it, or 0 if Hk acts at base level.")
    elif kind == "wall":
        if any(float(layer["phi_k"]) == 0 for layer in params.get("backfill_layers") or [params]):
            reasons.append("Undrained (φ = 0) backfill: water-filled tension cracks and long-term drained "
                           "pressure are not covered.")
    elif kind == "pile":
        if num("length") < 5 * num("diameter"):
            reasons.append("The pile is shorter than 5 diameters, so deep-foundation formulas do not apply.")
        if result.get("toe_review"):
            reasons.append("Toe resistance is unverified: the pile enters the bearing layer by less than one diameter.")
        if is_blank(params.get("model_factor")):
            reasons.append("No model factor was given. Eurocode 7 (7.6.2.3(8)) allows for one when resistance is "
                           "calculated from soil strength, and the National Annex sets it (published examples use "
                           "1.5 and 1.75). Enter it, or 1.0 if yours asks for none.")
    elif kind == "sheet_pile":
        if num("phi_k") < 20:
            reasons.append("Below φ'k = 20° the soil is probably clay. Undrained behaviour is not covered.")
        if not is_blank(params.get("z_w")):
            depth = result["d_design"] - result["wall"]["overdig"]
            if is_blank(params.get("excavation_width")):
                reasons.append("The excavation width was not given. Water flows up more strongly in a narrow "
                               "excavation, so heave cannot be judged without it.")
            elif num("excavation_width") < MIN_WIDTH_RATIO * depth:
                reasons.append(f"The excavation is narrower than {MIN_WIDTH_RATIO:g} times the depth of the wall below it "
                               f"({MIN_WIDTH_RATIO * depth:.1f} m). The upward flow of water is stronger than this method "
                               "assumes. Use a flow net or a seepage program.")
        if params.get("support") == "free" and num("h_retained") > 6:
            reasons.append("Cantilever walls higher than about 6 m are normally governed by movement, "
                           "which is not calculated. Use a prop or anchor, or a deformation analysis.")
    elif kind == "slope":
        if result.get("boundary_warning"):
            reasons.append("The lowest factor of safety is at the edge of the search, so a lower one may exist outside it.")
        if result.get("seismic_boundary_warning"):
            reasons.append("The lowest earthquake factor of safety is at the edge of the search, "
                           "so a lower one may exist outside it.")
        if _truthy(params.get("noncircular")):
            found = [(row.get("noncircular"), row["fos_circular"]) for row in (result["comb1"], result["comb2"])]
            quake = result["methods"]["seismic_bishop_tbdy2018"]
            if quake["enabled"]:
                found.append((result["methods"]["seismic_noncircular_tbdy2018"], quake["fos"]))
            # Surfaces that need much tension are left out, so the critical circle may have no valid neighbour
            if any(not f or not f.get("fos") or f["fos"] > 1.02 * circle for f, circle in found):
                reasons.append("The non-circular search found no surface as low as the critical circle, because the "
                               "soil near the crest would be in tension. Enter a tension crack and run again.")
            if quake["enabled"] and None in (found[-1][0].get("fos_by_direction") or {}).values():
                reasons.append("The non-circular earthquake search found no valid surface for one of the two vertical "
                               "directions.")
            if any(f and f.get("slices_agree") is False for f, _ in found):
                reasons.append("The non-circular factor of safety changes by more than 2 % when the number of slices is "
                               "doubled, so it is not reliable.")
            if any(f and f.get("boundary_warning") for f, _ in found):
                reasons.append("The lowest non-circular surface meets the edge of the ground profile, so a lower one "
                               "may exist outside it.")
        elif len({(float(v["phi_k"]), float(v.get("c_k") or 0)) for v in params.get("stratigraphy") or []}) > 1:
            reasons.append("The ground is layered but only circles were checked. A surface that follows a weak layer "
                           "can have a much lower factor of safety. Switch on the non-circular check.")
        if _truthy(params.get("tbdy2018_enabled")) and num("kh") == 0:
            reasons.append("The earthquake check has kh = 0, so it only repeats the static check. Enter the design kh.")
        half = 0.5 * num("kh")
        if _truthy(params.get("tbdy2018_enabled")) and num("kv") < 0.99 * half:   # 1% allows a rounded entry
            reasons.append("The earthquake check leaves out part of the vertical load. TBDY 2018, 16.13.9 asks for half "
                           f"of kh, upward and downward. Enter kv = {half:.3g}.")
        ground = _points(params.get("slope_points"), "Slope", [])
        water = _points(params.get("phreatic_surface_points") or params.get("phreatic_surface"), "Water", [])
        if ground and water:
            low, high = min(ground)[0], max(ground)[0]
            stations = [x for x, _ in ground] + [x for x, _ in water if low <= x <= high]
            if any(_level(water, x) > _level(sorted(ground), x) + 0.01 for x in stations):
                reasons.append("The water line is above ground level. The weight and pressure of standing water "
                               "are not modelled.")
    return reasons


def apply_status(result: dict, reasons: list[str]) -> None:
    """Record status, reasons and warnings. Only a PASS can become NOT ASSESSED."""
    review = result.get("verdict") == "REVIEW"
    result["not_assessed"] = reasons if result.get("passes") or review else []
    if result["not_assessed"]:
        result["passes"] = None
        result["warnings"] = [f"Not assessed: {r}" for r in reasons] + list(result.get("warnings") or [])
    result["status"] = result_status(result)


def result_status(result: dict) -> str:
    """PASS, FAIL or NOT ASSESSED. Works for results without the newer keys."""
    if result.get("not_assessed") or result.get("verdict") == "REVIEW":
        return NOT_ASSESSED
    return PASS if result.get("passes") else FAIL

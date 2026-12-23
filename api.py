"""
ui/api.py  — Adapter layer between UI and math engine.
See DesignApp_Roadmap_v2_0.docx §5 for full API reference.

ARCHITECTURE RULE:
    This is the ONLY module that desktop and command-line code may import from
    the math side.  Nothing else in ui/ may import from core/ or models/.

Data flow:
    raw dicts → [api.py] → model objects → core engines → result dicts

All public functions:
  • Accept only Python primitives / dicts / lists
  • Return only Python primitives / dicts / lists
  • Never raise — errors returned as {'ok': False, 'error': str}
  • Are independently testable without a running web server

Schema (Sprint 2 standardisation):
    Every run_*() return dict includes:
        ok            : bool
        version       : str   — e.g. "1.1"
        analysis_type : str   — "slope" | "foundation" | "wall"
        warnings      : list[str]
        errors        : list[str]   — empty on success
        status        : str   — "PASS" | "FAIL" | "NOT ASSESSED" (see core/guards.py)
        passes        : True | False | None (None = not assessed)
        not_assessed  : list[str]   — reasons, empty otherwise

References: EC7 EN 1997-1:2004, Bishop 1955, Craig 2004 Ch.9
"""

from __future__ import annotations
import functools, io, json, math, pathlib, traceback
from types import SimpleNamespace

from core import guards
from models.soil          import Soil
from models.geometry      import SlopeGeometry, SlipCircle, TensionCrack
from models.foundation    import Foundation
from models.wall_geometry import RetainingWall
from models.surcharge     import UniformSurcharge
from models.stratigraphy  import Stratigraphy, SoilLayer
from core.seepage         import PhreaticSurface

from core.search            import grid_search, SearchResult, _auto_bounds as _search_auto_bounds
from core.design_basis import AI_LABEL, parse_annex
from core.calculation_record import build_record
from core.factors_of_safety import A2_GAMMA_Q, FOS_D_LIMIT, verify_slope_da1
from core.slicer            import create_slices
from core.limit_equilibrium import (
    ordinary_method,
    spencer_method,
)
from core.settlement        import (
    immediate_settlement,
    consolidation_settlement,
    time_to_consolidation,
    time_factor,
    STRIP_SETTLEMENT_ASPECT,
)
from core.foundation_check  import check_foundation_da1, with_moment
from core.rankine_coulomb   import ka_rankine, kp_rankine
from core.wall_analysis     import analyse_wall_da1
from models.pile             import Pile, PileSoilLayer
from core.pile_capacity      import verify_pile_da1
from models.sheet_pile       import SheetPile
from core.sheet_pile_analysis import analyse_sheet_pile_da1

# B-02 FIX: resolve data files relative to this file, not the CWD.
# Both json files live in the same directory as api.py (project root).
_HERE             = pathlib.Path(__file__).parent
SOIL_LIBRARY_PATH = _HERE / "data" / "soil_library.json"
EC7_PATH          = _HERE / "data" / "ec7.json"

_VERSION = "1.1"
_SLOPE_REVISION = "signed-bishop-3"   # 3: the status counts the DA1 combinations

STATIC_BISHOP_MIN_FOS = 1.30
EARTHQUAKE_BISHOP_MIN_FOS = 1.10
TBDY2018_NOTE = (
    "kh was supplied by the user/engineer and must be verified against the "
    "project-specific TBDY 2018 seismic design data."
)
TBDY2018_SOURCE = "https://www.resmigazete.gov.tr/eskiler/2018/03/20180318M1-2-1.pdf#page=378"


def _seismic_limitations(kh, kv, surcharge):
    notes = [
        "TBDY 2018 compliance: NOT ASSESSED. The 1.10 target is a screen, not approval "
        "(16.13.11; review special risks).",
        "16.13.1-8: verify applicability, strength and pore-pressure assumptions, "
        "irregular geometry, cyclic softening, displacement and soil-structure interaction.",
        "16.13.3-6: check resistance factors and stress basis independently. "
        "Seismic analysis uses entered characteristic strengths, not EC7 design strengths.",
        "16.13.9-11: check topography ST and the seismic loads. "
        + ("kv is run upward and downward and the lower factor is kept." if kv else "No vertical load is run (kv = 0)."),
    ]
    if not math.isclose(kv, 0.5 * kh, abs_tol=1e-9):
        notes.append("Supplied kv magnitude differs from 0.5 kh (16.13.11).")
    if kh == 0:
        notes.append("Zero kh applies no horizontal earthquake inertia.")
    if surcharge["surcharge_kpa"]:
        notes.append("16.13.9: surcharge inertia is excluded. Check seismic forces on imposed loads.")
    return notes


SLOPE_DIRECTION_MESSAGE = (
    "Preferred input is low side to high side, left to right. "
    "This high-left profile was analyzed in its original coordinates."
)
TBDY2018_GROUND_CLASSES = {"ZA", "ZB", "ZC", "ZD", "ZE"}


# ── helpers ──────────────────────────────────────────────────────────────────

def _safe(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        return {"ok": False, "error": _describe(exc),
                "traceback": traceback.format_exc()}


def _guarded(kind: str):
    """Refuse bad inputs before a run and apply method limits after it (core/guards.py)."""
    def decorate(analyse):
        def failed(errors):
            return {"ok": False, "version": _VERSION, "analysis_type": kind,
                    "error": " ".join(errors), "errors": errors, "warnings": []}

        @functools.wraps(analyse)
        def run(params: dict) -> dict:
            try:
                params, errors, warnings = _check(kind, params)
                if errors:
                    return failed(errors)
                result = analyse(params)
                if not result.get("ok"):
                    return result
                reasons = guards.method_limits(kind, params, result)
                if kind == "wall":
                    reasons += _backfill_cohesion_limit(params, result, analyse, warnings)
                result["warnings"] = list(dict.fromkeys([*warnings, *(result.get("warnings") or [])]))
                guards.apply_status(result, reasons)
                if kind == "foundation" and result["not_assessed"]:
                    result["sls_passes"] = None      # only the immediate part was checked
                result["calculation_basis"] = build_record(params["_basis"], result)
                return result
            except Exception as exc:
                return failed([_describe(exc)])
        return run
    return decorate


def _describe(exc: Exception) -> str:
    """ValueErrors are written for the user; anything else keeps its type for support."""
    return str(exc) if isinstance(exc, ValueError) else f"{type(exc).__name__}: {exc}"


def _check(kind: str, params: dict) -> tuple[dict, list[str], list[str]]:
    """Return (inputs without blank entries, errors, warnings)."""
    if not isinstance(params, dict):
        return {}, ["Inputs must be given as a dict."], []
    if kind == "sheet_pile":
        params = _normalise_sheet_pile_params(params)
    try:
        basis = parse_annex(params.get("national_annex"))
    except ValueError as exc:
        return params, [str(exc)], []
    params = {key: value for key, value in params.items() if not guards.is_blank(value)}
    layer_key = {"pile": "layers", "wall": "backfill_layers", "slope": "stratigraphy"}.get(kind)
    if isinstance(params.get(layer_key), (list, tuple)):
        params[layer_key] = [{key: value for key, value in layer.items() if not guards.is_blank(value)}
                             if isinstance(layer, dict) else layer for layer in params[layer_key]]
    params["_basis"] = basis
    errors, warnings = guards.check_inputs(kind, params)
    if basis.jurisdiction == "TR":
        warnings.append("T\u00fcrkiye: project factors only. No official Turkish National Annex verified. "
                        "TBDY 2018 is a separate slope screen.")
    if basis.custom:
        warnings.append("Engineer-supplied National Annex factors. Verify source, edition and DA1 applicability independently.")
    if kind == "slope":
        errors = errors + _slope_model_errors(params)
    return params, errors, warnings


def _backfill_cohesion_limit(params: dict, result: dict, analyse, warnings: list) -> list[str]:
    """A wall may not pass only because cohesion in the backfill removes the thrust."""
    layers = params.get("backfill_layers") or [params]
    if not result["passes"] or not any(float(s.get("c_k", 0)) > 0 and float(s["phi_k"]) > 0 for s in layers):
        return []
    if params.get("backfill_layers"):
        # An undrained layer keeps its strength: guards.method_limits deals with it.
        without = {"backfill_layers": [{**s, "c_k": 0.0} if float(s["phi_k"]) > 0 else s for s in layers]}
    else:
        without = {"c_k": 0.0, "c_k_found": params.get("c_k_found", params["c_k"])}
    dry = analyse({**params, **without})
    if dry.get("passes"):
        warnings.append("Backfill cohesion lowers the calculated thrust and stem moment. The stability checks "
                        "also pass without it.")
        return []
    return ["The wall passes only because of cohesion in the backfill. Cracking, softening and water can remove "
            "it. Enter c'k = 0 for the backfill."]


def _auto_bounds(slope: SlopeGeometry) -> dict:
    """Auto-derive grid-search bounds from the core search heuristic."""
    cx_range, cy_range, r_range = _search_auto_bounds(slope)
    return dict(
        cx_range=cx_range,
        cy_range=cy_range,
        r_range=r_range,
        search_zone=dict(
            xc_min=cx_range[0],
            xc_max=cx_range[1],
            yc_min=cy_range[0],
            yc_max=cy_range[1],
            r_min=r_range[0],
            r_max=r_range[1],
        ),
    )


def _search_zone_from_params(params: dict, slope: SlopeGeometry) -> dict:
    """Build the explicit search-zone payload accepted by core/search.py."""
    auto = _auto_bounds(slope)["search_zone"]
    zone = dict(auto)
    if params.get('model_floor') not in (None, ''):
        zone['model_floor'] = float(params['model_floor'])

    alias_pairs = (
        ("xc_min", "cx_min"),
        ("xc_max", "cx_max"),
        ("yc_min", "cy_min"),
        ("yc_max", "cy_max"),
        ("r_min", "r_min"),
        ("r_max", "r_max"),
    )
    for canonical, legacy in alias_pairs:
        value = params.get(canonical)
        if value in (None, ""):
            value = params.get(legacy)
        if value not in (None, ""):
            zone[canonical] = float(value)

    zone["n_cx"] = int(params.get("n_cx", 12))
    zone["n_cy"] = int(params.get("n_cy", 12))
    zone["n_r"] = int(params.get("n_r", 8))
    return zone


def _search_zone_from_analysis(analysis: dict) -> dict | None:
    zone = analysis.get("search_zone")
    if zone:
        return dict(zone)

    cache = analysis.get("search_cache", {})
    if not cache:
        return None

    return {
        "xc_min": cache["cx_range"][0],
        "xc_max": cache["cx_range"][1],
        "yc_min": cache["cy_range"][0],
        "yc_max": cache["cy_range"][1],
        "r_min": cache["r_range"][0],
        "r_max": cache["r_range"][1],
        "n_cx": len(cache.get("cx_values", [])) or 1,
        "n_cy": len(cache.get("cy_values", [])) or 1,
        "n_r": len(cache.get("r_values", [])) or 1,
    }


def _soil_from_params(params: dict, prefix: str = "") -> Soil:
    return Soil(
        params.get(f"{prefix}soil_name", params.get("soil_name", "Soil")),
        float(params[f"{prefix}gamma"]),
        float(params[f"{prefix}phi_k"]),
        float(params.get(f"{prefix}c_k", 0.0)),
    )


def _parse_stratigraphy(params: dict, key: str = "stratigraphy") -> Stratigraphy | None:
    layers_raw = params.get(key)
    if not layers_raw:
        return None

    layers: list[SoilLayer] = []
    for i, layer in enumerate(layers_raw):
        depth_bottom_raw = layer.get("depth_bottom")
        if depth_bottom_raw in (None, "", "inf"):
            depth_bottom = float("inf")
        else:
            depth_bottom = float(depth_bottom_raw)

        layers.append(
            SoilLayer(
                soil=Soil(
                    layer.get("soil_name", f"Layer {i + 1}"),
                    float(layer["gamma"]),
                    float(layer["phi_k"]),
                    float(layer.get("c_k", 0.0)),
                ),
                depth_bottom=depth_bottom,
            )
        )

    return Stratigraphy(layers)


def _serialise_stratigraphy(stratigraphy: Stratigraphy | None) -> list[dict] | None:
    if stratigraphy is None:
        return None
    return [
        dict(
            soil_name=layer.soil.name,
            gamma=layer.soil.gamma,
            phi_k=layer.soil.phi_k,
            c_k=layer.soil.c_k,
            depth_bottom=None if layer.depth_bottom == float("inf") else layer.depth_bottom,
        )
        for layer in stratigraphy.layers
    ]


def _parse_phreatic_surface(params: dict) -> PhreaticSurface | None:
    points = params.get("phreatic_surface_points") or params.get("phreatic_surface")
    if not points:
        return None
    return PhreaticSurface(points=[(float(p[0]), float(p[1])) for p in points])


def _serialise_phreatic_surface(phreatic_surface: PhreaticSurface | None) -> list[list[float]] | None:
    if phreatic_surface is None:
        return None
    return [[float(x), float(y)] for x, y in phreatic_surface.points]


_SURCHARGE_FACTOR = {"variable": A2_GAMMA_Q, "permanent": 1.0}


def _resolve_surcharge_payload(params: dict) -> dict:
    q = float(params.get("surcharge_kpa", 0.0) or 0.0)
    x_start_raw = params.get("surcharge_x_start")
    x_end_raw = params.get("surcharge_x_end")
    if not math.isfinite(q) or q < 0:
        raise ValueError("Surcharge must be finite and nonnegative.")
    if (x_start_raw in (None, "")) != (x_end_raw in (None, "")):
        raise ValueError("Specify both surcharge limits or neither.")
    if x_start_raw not in (None, ""):
        left, right = float(x_start_raw), float(x_end_raw)
        if not math.isfinite(left) or not math.isfinite(right) or left >= right:
            raise ValueError("Surcharge limits must be finite with start < end.")
    return {
        "surcharge_kpa": q,
        "surcharge_x_start": None if x_start_raw in (None, "") else float(x_start_raw),
        "surcharge_x_end": None if x_end_raw in (None, "") else float(x_end_raw),
        "surcharge_type": params.get("surcharge_type") or "variable",
    }


def _slope_direction_warning(points: list[tuple[float, float]]) -> str | None:
    """Return a warning when the profile is not low-to-high left-to-right."""
    if len(points) < 2:
        return None
    if points[-1][1] < points[0][1]:
        return SLOPE_DIRECTION_MESSAGE
    return None


def _tbdy2018_enabled(params: dict) -> bool:
    value = params.get("tbdy2018_enabled", False)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _parse_tbdy2018_payload(params: dict) -> dict:
    """Parse user-supplied TBDY 2018 pseudo-static inputs."""
    if not _tbdy2018_enabled(params):
        return {"enabled": False}

    missing = [
        key for key in ("SDS", "FS", "ground_class", "kh")
        if params.get(key) in (None, "")
    ]
    if missing:
        raise ValueError(
            "TBDY 2018 earthquake check requires: "
            + ", ".join(missing)
            + "."
        )

    ground_class = str(params["ground_class"]).strip().upper()
    if ground_class not in TBDY2018_GROUND_CLASSES:
        raise ValueError(
            "ground_class must be one of "
            + ", ".join(sorted(TBDY2018_GROUND_CLASSES))
            + "."
        )

    sds = float(params["SDS"])
    fs = float(params["FS"])
    kh = float(params["kh"])
    kv = float(params.get("kv", 0.0) or 0.0)
    if not all(map(math.isfinite, (sds, fs, kh, kv))):
        raise ValueError("SDS, FS, kh and kv must be finite.")
    if sds <= 0.0:
        raise ValueError("SDS must be > 0 for TBDY 2018 earthquake check.")
    if fs <= 0.0:
        raise ValueError("FS must be > 0 for TBDY 2018 earthquake check.")
    if kh < 0.0:
        raise ValueError("kh must be >= 0 for TBDY 2018 earthquake check.")
    if not 0 <= kv < 1:
        raise ValueError("kv must be >= 0 and < 1 for TBDY 2018 earthquake check.")

    return {
        "enabled": True,
        "SDS": sds,
        "FS": fs,
        "ground_class": ground_class,
        "kh": kh,
        "kv": kv,
    }


def _serialise_slice_data(slice_data: list[dict]) -> list[dict]:
    serialised = []
    for item in slice_data:
        serialised.append(
            dict(
                x=round(item["x"], 6),
                width=round(item["width"], 6),
                height=round(item.get("height", 0.0), 6),
                base_soil=item.get("base_soil", ""),
                weight_soil=round(item.get("weight_soil", item["weight"]), 6),
                weight_surcharge=round(item.get("weight_surcharge", 0.0), 6),
                weight_total=round(item.get("weight_total", item["weight"]), 6),
                weight=round(item["weight"], 6),
                alpha=round(item["alpha"], 6),
                u=round(item["u"], 6),
                resisting_force=round(item["resisting_force"], 6),
                driving_force=round(item["driving_force"], 6),
                layer_segments=[
                    dict(
                        soil_name=seg.get("soil_name", ""),
                        height=round(seg.get("height", 0.0), 6),
                        gamma=round(seg.get("gamma", 0.0), 6),
                        weight=round(seg.get("weight", 0.0), 6),
                    )
                    for seg in item.get("layer_segments", [])
                ],
            )
        )
    return serialised


def _parse_crack(params: dict) -> TensionCrack | None:
    """Tension crack from the inputs. With no water depth given the crack is taken as full, the safer case."""
    depth = float(params.get("crack_depth") or 0)
    if not depth:
        return None
    water = params.get("crack_water")
    return TensionCrack(depth, depth if guards.is_blank(water) else float(water))


def _crack_notes(crack, search, soil, ru) -> list[str]:
    """What the crack did, or why one should be tried."""
    if crack is None:
        depth = guards.crack_depth(soil.gamma, soil.phi_k, soil.c_k, ru)
        if search.best_fos_result.tensile_slices and depth > 0.1:
            return [f"There is tension in the soil near the crest. Enter a tension crack and compare the results. "
                    f"The theoretical depth is about {depth:.1f} m."]
        return []
    if search.crack is None:
        return ["The crack does not lower the static circular factor of safety, so the value without a crack is given."]
    return []


def _surface_dict(found) -> dict | None:
    """Critical non-circular surface for the results, or None."""
    if not found:
        return None
    solved = found.fos_result
    return dict(fos=round(found.fos, 4), surface=[[round(x, 6), round(y, 6)] for x, y in found.surface.points],
                crack_used=found.crack is not None, theta_deg=solved.theta_deg,
                force_residual=solved.force_residual, moment_residual=solved.moment_residual,
                n_tested=found.n_tested, boundary_warning=found.boundary_warning, slices_agree=found.stable)


def _noncircular_method(found, method: str, limit: float) -> dict:
    if not found:
        return dict(enabled=False)
    return dict(_surface_dict(found), enabled=True, method=method, min_fos_required=limit, passes=found.fos >= limit)


def _dry_planar_check(slope, soil, stratigraphy, phreatic_surface, ru, surcharge):
    """Narrow educational check; never substitutes for an EC7 design check."""
    result = dict(fos=None, beta_deg=None, phi_deg=None, reason=None)
    if stratigraphy is not None or soil.c_k != 0:
        result["reason"] = "Only homogeneous, cohesionless ground is covered."
    elif phreatic_surface is not None or ru != 0:
        result["reason"] = "Only dry ground is covered; the circular search uses the specified water model."
    elif surcharge["surcharge_kpa"] != 0:
        result["reason"] = "Only zero surcharge is covered."
    else:
        gradient = max(
            abs((y2 - y1) / (x2 - x1))
            for (x1, y1), (x2, y2) in zip(slope.points, slope.points[1:])
            if x2 != x1
        )
        if gradient > 0:
            result.update(
                beta_deg=math.degrees(math.atan(gradient)),
                phi_deg=soil.phi_k,
                fos=math.tan(math.radians(soil.phi_k)) / gradient,
            )
        else:
            result["reason"] = "No inclined segment."
    return result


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
        factor = analysis.get("surcharge_factor_c2", _SURCHARGE_FACTOR.get(kind))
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


# ── 1. Library helpers ────────────────────────────────────────────────────────

def get_soil_library() -> list:
    with open(SOIL_LIBRARY_PATH) as f:
        return json.load(f).get("soils", [])

def get_design_basis(national_annex=None) -> dict:
    """Return a detached DA1 template or validate a complete engineer-supplied annex."""
    return parse_annex(national_annex).snapshot()


def get_ec7_factors() -> dict:
    with open(EC7_PATH) as f:
        return json.load(f)

def get_material_grades() -> dict:
    return {"concrete": ["C20/25","C25/30","C30/37","C35/45","C40/50"],
            "steel":    ["B500A","B500B","B500C"]}


# ── 2. Slope export plot helpers ──────────────────────────────────────────────

def export_slope_plot_png(analysis: dict, dpi: int = 120) -> bytes:
    """
    Slope cross-section + critical circle → PNG bytes.

    Uses the recorded search and slice data instead of re-running
    the full grid search. Passes stratigraphy, phreatic surface, surcharge,
    and optional seismic circle so plots reflect the full model.
    """
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from exporters.plot_slope import plot_slope_stability
    representative_soil, slope, _, _, stratigraphy, phreatic_surface, surcharge = _rebuild_context(analysis)
    sr = _rebuild_search_result(analysis)
    fig = plot_slope_stability(
        slope, sr, title=f"Critical Slip Circle: {representative_soil.name}",
        ru=analysis.get("ru", 0.0),
        **_plot_context(analysis, stratigraphy, phreatic_surface, surcharge),
    )
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    plt.close(fig); buf.seek(0)
    return buf.read()


def export_heatmap_png(analysis: dict, dpi: int = 120) -> bytes:
    """FoS heatmap over search grid → PNG bytes."""
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from exporters.plot_bishop import plot_fos_heatmap
    soil, slope, _ = _rebuild(analysis)
    sr = _rebuild_search_result(analysis)
    fig = plot_fos_heatmap(slope, sr)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    plt.close(fig); buf.seek(0)
    return buf.read()


# ── 4. Foundation analysis ────────────────────────────────────────────────────

@_guarded("foundation")
def run_foundation_analysis(params: dict) -> dict:
    """
    EC7 DA1 bearing capacity + immediate settlement + (optional) consolidation.

    Required: gamma, phi_k, B (m), Df (m), Gk (kN or kN/m)
    Optional: soil_name, c_k, L (m), e_B, e_L, Qk, Hk (along B), Hk_height (m above the base),
              Es_kpa (default 10000), nu (default 0.3), s_lim (m, default 0.025)

              Clay / consolidation inputs (all optional, all required together):
              Cc          — Compression index (NC branch)
              Cs          — Swelling index (OC branch, default 0)
              e0          — Initial void ratio
              sigma_v0    — Initial effective vertical stress at mid-layer (kPa)
              H_layer     — Compressible layer thickness (m)
              sigma_pc    — Preconsolidation pressure (kPa), omit for NC clay
              cv          — Coefficient of consolidation (m²/year), for time-rate
              t_target_U  — Target degree of consolidation (0–1, default 0.95)

    Returns (schema v1.1):
        ok, version, analysis_type, errors,
        foundation, soil, comb1, comb2, uls_passes,
        s_immediate_mm, s_consolidation_mm, s_total_mm,
        s_lim_mm, sls_passes, t_95_years, passes, warnings

    References:
        EC7 §6.6.1 (SLS: characteristic loads govern settlement).
        Das §11.7 (Terzaghi consolidation). Craig §7.4.
    """
    def _run():
        soil = Soil(params.get("soil_name", "Soil"),
                    float(params["gamma"]),
                    float(params["phi_k"]),
                    float(params.get("c_k", 0.0)))
        if params.get("z_w") not in (None, ""):
            raise ValueError("Foundation groundwater is not assessed; z_w cannot be ignored.")
        U_tgt = float(params.get("t_target_U", .95))
        target_scale = time_factor(U_tgt) / time_factor(.95)
        fdn  = Foundation(
            B   = float(params["B"]),
            Df  = float(params["Df"]),
            L   = float(params["L"]) if params.get("L") not in (None, "") else None,
            e_B = float(params.get("e_B", 0.0)),
            e_L = float(params.get("e_L", 0.0)),
        )
        Gk    = float(params["Gk"])
        Qk    = float(params.get("Qk", 0.0))
        Hk    = float(params.get("Hk", 0.0))
        # Left out: calculated without the moment, and guards.method_limits withholds a PASS
        height = None if params.get("Hk_height") in (None, "") else float(params["Hk_height"])
        Es    = float(params.get("Es_kpa", 10_000.0))
        nu    = float(params.get("nu", 0.3))
        s_lim = float(params.get("s_lim", 0.025))

        # B-03 FIX: SLS stress uses characteristic (unfactored) loads per EC7 §6.6.1.
        # q_net includes Qk — previously only Gk was used, under-predicting settlement.
        if not all(math.isfinite(x) for x in (fdn.B, fdn.Df, fdn.A_eff, Gk, Qk, Hk, Es, s_lim)):
            raise ValueError("Foundation dimensions, loads and stiffness must be finite.")
        sls = with_moment(fdn, Gk + Qk, Hk, height or 0.0, "Serviceability")
        q_net_sls = (Gk + Qk) / sls.A_eff
        L_settle = sls.L_eff or STRIP_SETTLEMENT_ASPECT * sls.B_eff
        imm = immediate_settlement(q_net=q_net_sls, B=sls.B_eff, L=L_settle, E_s=Es, nu=nu)

        # ── Settlement path selection ──────────────────────────────────────
        # Path A (Sprint 5): multi-layer clay_layers list
        # Path B (Sprint 1): single-layer legacy keys (Cc, e0, sigma_v0, H_layer)
        # Path C: immediate only
        consol      = None
        t_95        = None
        cv          = None
        clay_layers = None

        _layer_list = params.get("clay_layers")   # list of dicts
        _clay_keys  = {"Cc", "e0", "sigma_v0", "H_layer"}

        if _layer_list:
            # Path A — multi-layer Boussinesq consolidation (Sprint 5)
            from core.foundation_check import ClayLayer
            clay_layers = []
            for i, ld in enumerate(_layer_list):
                clay_layers.append(ClayLayer(
                    H         = float(ld["H"]),
                    Cc        = float(ld["Cc"]),
                    e0        = float(ld["e0"]),
                    sigma_v0  = float(ld["sigma_v0"]),
                    Cs        = float(ld.get("Cs", 0.0)),
                    sigma_pc  = float(ld["sigma_pc"]) if ld.get("sigma_pc") not in (None, "") else None,
                    cv        = float(ld["cv"])        if ld.get("cv")       not in (None, "") else None,
                    label     = ld.get("label", f"Layer {i+1}"),
                ))

        elif all(params.get(k) not in (None, "") for k in _clay_keys):
            # Path B — single-layer legacy (B-04 fix, retained for backward compat)
            Cc    = float(params["Cc"])
            Cs    = float(params.get("Cs", 0.0))
            e0    = float(params["e0"])
            sv0   = float(params["sigma_v0"])
            H_lay = float(params["H_layer"])
            sp    = float(params["sigma_pc"]) if params.get("sigma_pc") not in (None, "") else None

            # Boussinesq stress at layer mid-point (Sprint 5 upgrade; replaces 2:1)
            from core.boussinesq import stress_below_centre
            B_eff  = sls.B_eff
            L_eff  = sls.L_eff or (B_eff * 50)   # strip → large L
            z_mid  = H_lay / 2.0
            delta_sigma = stress_below_centre(q_net_sls, B_eff, L_eff, z_mid)

            consol = consolidation_settlement(
                H=H_lay, Cc=Cc, e0=e0, sigma_v0=sv0,
                delta_sigma=delta_sigma, Cs=Cs, sigma_pc=sp,
            )
            if params.get("cv") not in (None, ""):
                cv    = float(params["cv"])
                H_dr  = H_lay / 2.0
                t_95 = time_to_consolidation(U=.95, H_dr=H_dr, cv=cv).t

        res = check_foundation_da1(
            fdn, soil, Gk=Gk, Qk=Qk, Hk=Hk, Hk_height=height or 0.0,
            consolidation=consol, s_immediate_res=imm,
            clay_layers=clay_layers, s_lim=s_lim, factors=params["_basis"].factors,
        )
        if fdn.is_strip:
            res.warnings.append(
                f"Strip settlement assumes a length of {STRIP_SETTLEMENT_ASPECT:.0f} B on deep "
                "uniform ground. It grows with length; check the real length and depth to firm ground."
            )

        def _c(c):
            return dict(label=c.label,
                        gG=c.gG, gQ=c.gQ,
                        Vd=round(c.Vd, 2), Rd=round(c.Rd, 2),
                        utilisation=round(c.utilisation, 3),
                        e_B=round(abs(c.footing.e_B), 3), B_eff=round(c.footing.B_eff, 3),
                        L_eff=None if fdn.is_strip else round(c.footing.L_eff, 3),
                        Hd=round(c.Hd, 2), R_slide=round(c.R_slide, 2),
                        sliding_utilisation=round(c.sliding_utilisation, 3),
                        bearing_passes=c.bearing_passes, sliding_passes=c.sliding_passes,
                        g_c=c.g_c, g_phi=c.g_phi, phi_d=c.bearing.phi_d, c_d=c.bearing.c_d,
                        q_ult=c.bearing.q_ult, Nc=c.bearing.factors.Nc,
                        Nq=c.bearing.factors.Nq, Ng=c.bearing.factors.Ngamma, passes=c.passes)

        # Consolidation from whichever path was active
        def _consolidation_inputs(c, cv_value):
            return dict(H=c.H, Cc=c.Cc, Cs=c.Cs, e0=c.e0, sigma_v0=c.sigma_v0,
                        sigma_vf=c.sigma_vf, sigma_pc=c.sigma_pc, cv=cv_value, s_c_mm=1000*c.s_c)

        consolidation_inputs = [_consolidation_inputs(lr.consolidation, lr.layer.cv) for lr in res.layer_results]
        if consol is not None:
            consolidation_inputs.append(_consolidation_inputs(consol, cv))

        if res.layer_results:
            s_cons_mm = round(
                sum(lr.consolidation.s_c for lr in res.layer_results) * 1000, 2
            )
            t_95 = res.t_95_years
            layer_breakdown = [
                dict(
                    label       = lr.layer.label or f"Layer {i+1}",
                    H_m         = round(lr.layer.H, 3),
                    z_mid_m     = round(lr.z_mid, 3),
                    delta_sigma = round(lr.delta_sigma, 2),
                    s_c_mm      = round(lr.consolidation.s_c * 1000, 2),
                    t_95_years  = round(lr.t_95, 2) if lr.t_95 is not None else None,
                )
                for i, lr in enumerate(res.layer_results)
            ]
        elif consol is not None:
            s_cons_mm       = round(consol.s_c * 1000, 2)
            layer_breakdown = []
        else:
            s_cons_mm       = None
            layer_breakdown = []

        return dict(
            ok            = True,
            version       = _VERSION,
            analysis_type = "foundation",
            errors        = [],
            foundation    = dict(B=fdn.B, Df=fdn.Df, L=fdn.L, e_B=fdn.e_B, e_L=fdn.e_L,
                                 B_eff=round(sls.B_eff, 3),
                                 L_eff=None if fdn.is_strip else round(sls.L_eff, 3),
                                 A_eff=round(sls.A_eff, 4)),
            soil          = dict(name=soil.name, gamma=soil.gamma,
                                 phi_k=soil.phi_k, c_k=soil.c_k),
            comb1         = _c(res.comb1),
            comb2         = _c(res.comb2),
            uls_passes        = res.uls_passes,
            s_immediate_mm    = round(res.s_immediate.s_i * 1000, 2)
                                if res.s_immediate else None,
            s_consolidation_mm= s_cons_mm,
            s_total_mm        = round(res.s_total * 1000, 2)
                                if res.s_total is not None else None,
            s_lim_mm          = round(res.s_lim * 1000, 1),
            sls_passes        = res.sls_passes,
            t_95_years        = round(t_95, 2) if t_95 is not None else None,
            t_target_U        = U_tgt,
            t_target_years    = round(t_95 * target_scale, 2) if t_95 is not None else None,
            actions=dict(Gk=Gk, Qk=Qk, Hk=Hk, Hk_height=height),
            elastic=dict(q_net=imm.q_net, B=imm.B, L=imm.L, Es=Es, nu=nu,
                         I_s=imm.I_s, rigid_factor=imm.rigid_factor),
            immediate_method  = imm.formula,
            layer_breakdown   = layer_breakdown,
            consolidation_inputs = consolidation_inputs,
            passes            = res.passes,
            warnings          = list(res.warnings),
        )

    r = _safe(_run)
    if "error" in r and not r.get("ok"):
        r.update(ok=False, version=_VERSION,
                 analysis_type="foundation",
                 errors=[r.get("error", "Unknown error")])
    return r


# ── 5. Retaining wall analysis ────────────────────────────────────────────────

@_guarded("wall")
def run_wall_analysis(params: dict) -> dict:
    """
    Rankine/Coulomb earth pressure + EC7 DA1 retaining wall checks.

    Required: gamma, phi_k, H_wall (m), B_base (m), B_toe (m)
    Optional: soil_name, c_k, t_stem_base, t_stem_top, t_base,
              surcharge_kpa, gamma_found, phi_k_found, c_k_found,
              cover_front (soil in front, ground surface to base underside, m; 0 if left out)

    Layered backfill: backfill_layers = [{soil_name, gamma, phi_k, c_k, depth_bottom}]
    from the top of the wall down, instead of gamma, phi_k and c_k. The last layer
    has no depth_bottom. gamma_found and phi_k_found are then required.

    Returns (schema v1.1):
        ok, version, analysis_type, errors,
        soil (backfill), backfill_layers, foundation_soil, wall,
        Ka, Kp, comb1, comb2, passes, warnings
    soil values, Ka, Kp and each ka are None for a layered backfill; the values per
    layer are in backfill_layers. pressure lists the unfactored soil pressure of C1
    as [z_top, z_bottom, p_top, p_bottom].

    Each comb includes:
        label, ka, Pa, sliding {H_drive, R_slide, fos_d, passes},
        overturn {MR, MO, fos_d, e, e_limit, passes},
        base_press {N_total, e, B_eff, q_max, q_min, middle_third},
        bearing {B_eff, Df, q_applied, q_ult, utilisation, passes},
        passes

    References:
        EC7 §9, Tables A.3/A.4. Craig §11.4. Bond & Harris Ch.14.
    """
    def _run():
        backfill = _parse_stratigraphy(params, "backfill_layers")
        layered = backfill is not None
        if not layered:
            backfill = Soil(params.get("soil_name", "Backfill"),
                            float(params["gamma"]),
                            float(params["phi_k"]),
                            float(params.get("c_k", 0.0)))
        # Falling back on truthiness would replace a valid zero strength input.
        def foundation_value(key, fallback):
            value = params.get(key)
            return float(fallback if value in (None, "") else value)

        if layered:
            found_s = Soil("Foundation", float(params["gamma_found"]), float(params["phi_k_found"]),
                           foundation_value("c_k_found", 0.0))
        else:
            found_s = Soil("Foundation",
                           foundation_value("gamma_found", params["gamma"]),
                           foundation_value("phi_k_found", params["phi_k"]),
                           foundation_value("c_k_found", params.get("c_k", 0.0)))
        # Sprint 6: wall_type, shear key, counterfort geometry
        wall = RetainingWall(
            h_wall               = float(params["H_wall"]),
            b_base               = float(params["B_base"]),
            b_toe                = float(params["B_toe"]),
            t_stem_base          = float(params.get("t_stem_base", 0.3)),
            t_stem_top           = float(params.get("t_stem_top",  0.3)),
            t_base               = float(params.get("t_base",      0.4)),
            delta_wall           = float(params.get("delta_wall",  0.0)),
            alpha_wall           = float(params.get("alpha_wall",  90.0)),
            beta_backfill        = float(params.get("beta_backfill", 0.0)),
            wall_type            = str(params.get("wall_type", "cantilever")),
            shear_key_depth      = float(params.get("shear_key_depth", 0.0)),
            shear_key_width      = float(params.get("shear_key_width", 0.0)),
            counterfort_spacing  = float(params.get("counterfort_spacing", 0.0)),
            counterfort_thickness= float(params.get("counterfort_thickness", 0.0)),
            cover_front          = float(params.get("cover_front", 0.0) or 0.0),
        )
        q         = float(params.get("surcharge_kpa", 0.0))
        if not math.isfinite(q) or q < 0:
            raise ValueError("Wall surcharge must be finite and nonnegative.")
        surcharge = UniformSurcharge(q=q) if q > 0 else None

        res = analyse_wall_da1(wall, backfill, found_s, surcharge=surcharge, factors=params["_basis"].factors)

        def _sl(s):
            return dict(H_drive=round(s.H_drive, 2), delta_base=s.delta_base, N_total=s.N_total,
                        R_slide=round(s.R_slide, 2),
                        fos_d=round(s.fos_d, 3),
                        passes=s.passes)

        def _ov(o):
            return dict(MR=round(o.MR, 2), MO=round(o.MO, 2),
                        fos_d=round(o.fos_d, 3),
                        e=round(o.e, 4), e_limit=round(o.e_limit, 4),
                        passes=o.passes)

        def _bp(b):
            # B-05 FIX: base_press now a separate object (BasePressureResult)
            return dict(N_total=round(b.N_total, 2),
                        e=round(b.e, 4), B_eff=round(b.B_eff, 4),
                        q_max=round(b.q_max, 2), q_min=round(b.q_min, 2),
                        middle_third=b.middle_third)

        def _br(b):
            # B-05 FIX: full EC7 Annex D bearing check now returned
            return dict(B_eff=round(b.B_eff, 4), Df=round(b.Df, 3),
                        q_applied=round(b.q_applied, 2),
                        q_ult=round(b.q_ult, 2),
                        utilisation=round(b.utilisation, 4),
                        passes=b.passes)

        def _c(c):
            return dict(label=c.label,
                        ka=None if layered else round(c.ka, 4), Pa=round(c.Pa, 2), phi_d=c.phi_d, c_d=c.c_d,
                        ka_horizontal=None if layered else round(
                            c.ka * math.cos(math.radians(wall.plane_friction + wall.back_lean)), 6),
                        sliding=_sl(c.sliding),
                        overturn=_ov(c.overturn),
                        base_press=_bp(c.base_press),
                        bearing=_br(c.bearing),
                        passes=c.passes)

        # Sprint 6: EQU overturning serialisation
        eq = res.equ_overturn
        equ_dict = dict(
            MR_perm_char = round(eq.MR_perm_char, 2),
            MO_perm_char = round(eq.MO_perm_char, 2),
            MO_var_char  = round(eq.MO_var_char,  2),
            MR_equ       = round(eq.MR_equ,       2),
            MO_equ       = round(eq.MO_equ,       2),
            N_equ        = round(eq.N_equ,        2),
            fos_d        = round(eq.fos_d,        3),
            e            = round(eq.e,            4),
            e_limit      = round(eq.e_limit,      4),
            passes       = eq.passes,
        ) if eq is not None else None

        return dict(
            ok            = True,
            version       = _VERSION,
            analysis_type = "wall",
            errors        = [],
            soil          = dict(name="Layered backfill", gamma=None, phi_k=None, c_k=None) if layered else
                            dict(name=backfill.name, gamma=backfill.gamma,
                                 phi_k=backfill.phi_k, c_k=backfill.c_k),
            backfill_layers = [
                dict(name=a.soil.name, top=a.top, bottom=a.bottom, gamma=a.soil.gamma, phi_k=a.soil.phi_k,
                     c_k=a.soil.c_k, ka_c1=round(a.ka, 4), ka_c2=round(b.ka, 4))
                for a, b in zip(res.comb1.layers, res.comb2.layers)
            ] if layered else [],
            pressure      = [[round(v, 4) for v in piece] for piece in res.comb1.pressure],
            foundation_soil = dict(name=found_s.name, gamma=found_s.gamma,
                                   phi_k=found_s.phi_k, c_k=found_s.c_k),
            wall          = dict(H_wall=wall.h_wall, B_base=wall.b_base,
                                 B_toe=wall.b_toe, b_heel=round(wall.b_heel, 3),
                                 beta_backfill=wall.beta_backfill,
                                 t_stem_base=wall.t_stem_base,
                                 t_stem_top=wall.t_stem_top,
                                 t_base=wall.t_base,
                                 wall_type=wall.wall_type,
                                 shear_key_depth=wall.shear_key_depth,
                                 counterfort_spacing=wall.counterfort_spacing,
                                 counterfort_thickness=wall.counterfort_thickness,
                                 cover_front=wall.cover_front),
            Ka            = None if layered else round(res.comb1.ka, 4),
            Kp            = None if layered else round(kp_rankine(backfill.phi_k), 4),
            comb1         = _c(res.comb1),
            comb2         = _c(res.comb2),
            equ_overturn  = equ_dict,
            surcharge_kpa = q, delta_wall=wall.delta_wall, plane_friction=wall.plane_friction,
            back_lean    = round(wall.back_lean, 3),
            active_model = "Sloping-ground Rankine" if wall.plane_friction < 0 else
                           "Coulomb" if wall.plane_friction or wall.beta_backfill or wall.back_lean else "Rankine",
            stem          = dict(
                ka      = None if layered else round(res.stem.ka,    4),
                phi_d   = None if layered else round(res.stem.phi_d, 3),
                q_sur   = round(res.stem.q_sur, 2),
                M_max   = round(res.stem.M_max, 3),
                V_max   = round(res.stem.V_max, 3),
                z_M_max = round(res.stem.z_M_max, 3),
                # M_max, V_max and the diagram are unfactored; these are for design.
                design  = {key: dict(M_Ed=round(m, 2), V_Ed=round(v, 2))
                           for key, (m, v) in res.stem.design.items()},
                diagram = [
                    dict(z=round(p.z, 3), M=round(p.M, 3), V=round(p.V, 3))
                    for p in res.stem.diagram
                ],
            ) if res.stem is not None else None,
            passes        = res.passes,
            warnings      = list(res.warnings),
        )

    r = _safe(_run)
    if "error" in r and not r.get("ok"):
        r.update(ok=False, version=_VERSION,
                 analysis_type="wall",
                 errors=[r.get("error", "Unknown error")])
    return r


# ── 6. Foundation + Wall export helpers  (B-07) ──────────────────────────────

def export_foundation_pdf(analysis: dict, out_path: str,
                          project="DesignApp", job_ref="",
                          calc_by="", checked_by="", client="") -> str:
    """
    Generate PDF calculation sheet for foundation bearing capacity → out_path.

    Delegates to exporters/report_pdf.py::generate_foundation_report().

    :param analysis:   Result dict from run_foundation_analysis().
    :param out_path:   Filesystem path for the output PDF.
    :param project:    Project name for the header.
    :param job_ref:    Job reference.
    :param calc_by:    Initials of the person who ran the analysis.
    :param checked_by: Initials of the checker.
    :return:           out_path.
    """
    from exporters.report_pdf import generate_foundation_report
    generate_foundation_report(out_path, analysis,
                               project=project, job_ref=job_ref,
                               calc_by=calc_by, checked_by=checked_by, client=client)
    return out_path


def export_foundation_docx(analysis: dict, out_path: str,
                           project="DesignApp", job_ref="",
                           calc_by="", checked_by="", client="") -> str:
    """Generate Word calculation sheet for foundation → out_path."""
    from exporters.report_docx import generate_foundation_report_docx
    generate_foundation_report_docx(out_path, analysis,
                                    project=project, job_ref=job_ref,
                                    calc_by=calc_by, checked_by=checked_by, client=client)
    return out_path


def export_wall_pdf(analysis: dict, out_path: str,
                    project="DesignApp", job_ref="",
                    calc_by="", checked_by="", client="") -> str:
    """Generate PDF calculation sheet for retaining wall → out_path."""
    from exporters.report_pdf import generate_wall_report
    generate_wall_report(out_path, analysis,
                         project=project, job_ref=job_ref,
                         calc_by=calc_by, checked_by=checked_by, client=client)
    return out_path


def export_wall_docx(analysis: dict, out_path: str,
                     project="DesignApp", job_ref="",
                     calc_by="", checked_by="", client="") -> str:
    """Generate Word calculation sheet for retaining wall → out_path."""
    from exporters.report_docx import generate_wall_report_docx
    generate_wall_report_docx(out_path, analysis,
                              project=project, job_ref=job_ref,
                              calc_by=calc_by, checked_by=checked_by, client=client)
    return out_path


def export_sheet_pile_pdf(analysis: dict, out_path: str,
                          project="DesignApp", job_ref="",
                          calc_by="", checked_by="", client="") -> str:
    """Generate PDF calculation sheet for sheet pile analysis → out_path."""
    from exporters.report_pdf import generate_sheet_pile_report
    generate_sheet_pile_report(out_path, analysis,
                               project=project, job_ref=job_ref,
                               calc_by=calc_by, checked_by=checked_by, client=client)
    return out_path


def export_sheet_pile_docx(analysis: dict, out_path: str,
                           project="DesignApp", job_ref="",
                           calc_by="", checked_by="", client="") -> str:
    """Generate Word calculation sheet for sheet pile analysis → out_path."""
    from exporters.report_docx import generate_sheet_pile_report_docx
    generate_sheet_pile_report_docx(out_path, analysis,
                                    project=project, job_ref=job_ref,
                                    calc_by=calc_by, checked_by=checked_by, client=client)
    return out_path


def export_sheet_pile_plot_png(analysis: dict, dpi: int = 150) -> bytes:
    """Sheet pile wall section + earth pressure diagram → PNG bytes."""
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from exporters.plot_sheet_pile import plot_sheet_pile
    w = analysis.get("wall", {})
    lbl = w.get("label", "")
    fig = plot_sheet_pile(
        analysis,
        title=f"Sheet Pile Wall & Net Pressure — {lbl}" if lbl else "Sheet Pile Wall",
    )
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    plt.close(fig); buf.seek(0)
    return buf.read()


def export_pile_pdf(analysis: dict, out_path: str,
                    project="DesignApp", job_ref="",
                    calc_by="", checked_by="", client="") -> str:
    """Generate PDF calculation sheet for pile axial capacity → out_path."""
    from exporters.report_pdf import generate_pile_report
    generate_pile_report(out_path, analysis,
                         project=project, job_ref=job_ref,
                         calc_by=calc_by, checked_by=checked_by, client=client)
    return out_path


def export_pile_docx(analysis: dict, out_path: str,
                     project="DesignApp", job_ref="",
                     calc_by="", checked_by="", client="") -> str:
    """Generate Word calculation sheet for pile axial capacity → out_path."""
    from exporters.report_docx import generate_pile_report_docx
    generate_pile_report_docx(out_path, analysis,
                              project=project, job_ref=job_ref,
                              calc_by=calc_by, checked_by=checked_by, client=client)
    return out_path


def export_pile_plot_png(analysis: dict, dpi: int = 150) -> bytes:
    """Pile soil profile + shaft/base resistance diagram → PNG bytes."""
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from exporters.plot_pile import plot_pile_capacity
    p = analysis.get("pile", {})
    lbl = f"{p.get('pile_type', 'pile').title()} D={p.get('diameter', '?')}m L={p.get('length', '?')}m"
    fig = plot_pile_capacity(
        analysis,
        title=f"Axial Pile Capacity (EC7 §7) — {lbl}",
    )
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    plt.close(fig); buf.seek(0)
    return buf.read()


def export_wall_plot_png(analysis: dict, dpi: int = 150) -> bytes:
    """
    Retaining wall cross-section with earth pressure diagram → PNG bytes.

    Delegates to plot_wall.plot_retaining_wall().
    Returns raw PNG bytes for the desktop plot canvas.

    :param analysis: Result dict from run_wall_analysis().
    :param dpi:      Output resolution (default 150).
    :return:         PNG bytes.
    """
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from exporters.plot_wall import plot_retaining_wall
    w   = analysis.get("wall", {})
    lbl = w.get("label", "")
    fig = plot_retaining_wall(
        analysis,
        title=f"Retaining Wall Cross-Section — {lbl}" if lbl else "Retaining Wall",
    )
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    plt.close(fig); buf.seek(0)
    return buf.read()


def export_foundation_plot_png(analysis: dict, dpi: int = 150) -> bytes:
    """
    Foundation cross-section with stress bulb → PNG bytes.

    Delegates to plot_foundation.plot_foundation_bearing().
    Returns raw PNG bytes for the desktop plot canvas.

    :param analysis: Result dict from run_foundation_analysis().
    :param dpi:      Output resolution (default 150).
    :return:         PNG bytes.
    """
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from exporters.plot_foundation import plot_foundation_bearing
    s   = analysis.get("soil", {})
    lbl = s.get("name", "")
    fig = plot_foundation_bearing(
        analysis,
        title=f"Foundation Bearing Capacity — {lbl}" if lbl else "Foundation",
    )
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    plt.close(fig); buf.seek(0)
    return buf.read()


def export_project_pdf(
    analyses  : list,
    out_path  : str,
    project   : str = "DesignApp Project",
    job_ref   : str = "—",
    calc_by   : str = "DesignApp",
    checked_by: str = "—",
    client    : str = "",
) -> str:
    """
    Unified multi-section PDF combining all completed analyses.

    Delegates to report_pdf.generate_project_report().
    The report contains: cover page, table of contents, and one section
    per analysis (slope, foundation, wall, sheet pile) with sequential
    page numbers.

    :param analyses:   List of result dicts from any run_*_analysis().
    :param out_path:   Output PDF file path.
    :param project:    Project name for cover page / header.
    :param job_ref:    Job reference.
    :param calc_by:    Initials of person who ran the analyses.
    :param checked_by: Initials of checker.
    :return:           out_path.
    """
    from exporters.report_pdf import generate_project_report
    generate_project_report(
        analyses=analyses, out_path=out_path,
        project=project, job_ref=job_ref,
        calc_by=calc_by, checked_by=checked_by, client=client,
    )
    return out_path


# ── 6b. Pile analysis  ────────────────────────────────────────────────────────

@_guarded("pile")
def run_pile_analysis(params: dict) -> dict:
    """
    EC7 §7 axial pile capacity + DA1 ULS verification.

    Required
    --------
    layers : list of layer dicts (at least one), each containing:
        thickness    : float (m)
        gamma        : float (kN/m³)
        phi_k        : float (degrees) — set 0 for clay
        c_k          : float (kPa)    — set 0 for sand
        soil_type    : 'clay' | 'sand'
        K_s          : float (optional — overrides pile-type default)
        delta_factor : float (optional — interface friction ratio, default
                       2/3 for concrete piles, 1/2 for steel)
        label        : str   (optional)
    diameter   : float (m)
    length     : float (m)  — must equal sum of layer thicknesses
    Gk         : float (kN) — characteristic permanent action (compression +ve)
    Qk         : float (kN) — characteristic variable action (default 0)

    Optional
    --------
    pile_type      : 'driven' | 'bored' | 'CFA'   (default 'driven')
    material       : 'concrete' | 'steel'          (default 'concrete')
    gamma_concrete : float (kN/m³, default 24.0)
    z_w            : float (m) — depth to groundwater; omit for dry ground.
                     Layer gamma is always the total unit weight.
    model_factor   : float — divides the calculated resistance (EN 1997-1,
                     7.6.2.3(8), value from the National Annex). Omitted = 1.0
                     in the numbers, and a PASS becomes NOT ASSESSED.

    Returns (schema v1.1)
    ---------------------
    ok, version, analysis_type, errors, warnings, z_w,
    pile  : {pile_type, diameter, length, material, perimeter, area_base,
             self_weight, slenderness},
    R_b_k, R_s_k, R_c_k, q_b_k,
    layer_results : [{label, soil_type, thickness, z_top, z_bot,
                      sigma_v_mid, alpha, q_s_k, A_s, R_s_k}],
    comb1, comb2  : {label, gamma_G, gamma_Q, gamma_phi,
                     gamma_b, gamma_s, F_c_d, R_b_d, R_s_d, R_c_d,
                     utilisation, passes, model_factor},
    model_factor  : float or None when it was not given,
    governing     : str ('DA1-C1' | 'DA1-C2'),
    passes        : bool

    References
    ----------
    EC7 EN 1997-1:2004, §7.6.2; Tables A.6/A.7.
    Craig's Soil Mechanics, 9th ed., §11.
    Tomlinson (1970); Meyerhof (1976); Skempton (1951).
    """
    def _run():
        pile = Pile(
            pile_type      = str(params.get("pile_type",      "driven")),
            diameter       = float(params["diameter"]),
            length         = float(params["length"]),
            gamma_concrete = float(params.get("gamma_concrete", 24.0)),
            material       = str(params.get("material",       "concrete")),
        )
        raw_layers = params.get("layers") or []
        if not raw_layers:
            raise ValueError("'layers' is required and must be a non-empty list.")
        layers = []
        for i, ld in enumerate(raw_layers):
            lbl = ld.get("label", f"Layer {i+1}")
            kw = dict(
                thickness    = float(ld["thickness"]),
                gamma        = float(ld["gamma"]),
                phi_k        = float(ld.get("phi_k", 0.0)),
                c_k          = float(ld.get("c_k",   0.0)),
                soil_type    = str(ld["soil_type"]),
                label        = lbl,
            )
            if ld.get("alpha") not in (None, ""):
                kw["alpha"] = float(ld["alpha"])
            if ld.get("K_s") not in (None, ""):
                kw["K_s"] = float(ld["K_s"])
            if ld.get("delta_factor") not in (None, ""):
                kw["delta_factor"] = float(ld["delta_factor"])
            layers.append(PileSoilLayer(**kw))

        Gk = float(params["Gk"])
        Qk = float(params.get("Qk", 0.0))
        z_w = params.get("z_w")
        z_w = None if z_w in (None, "") else float(z_w)
        model = params.get("model_factor")
        res = verify_pile_da1(pile, layers, Gk=Gk, Qk=Qk, z_w=z_w,
                              model_factor=1.0 if model is None else float(model), factors=params["_basis"].factors)

        def _lr(lr):
            return dict(
                label=lr.label, soil_type=lr.soil_type,
                thickness=round(lr.thickness, 3),
                z_top=round(lr.z_top, 3), z_bot=round(lr.z_bot, 3),
                sigma_v_mid=round(lr.sigma_v_mid, 2),
                alpha=round(lr.alpha, 4),
                q_s_k=round(lr.q_s_k, 3),
                A_s=round(lr.A_s, 4),
                R_s_k=round(lr.R_s_k, 2),
            )

        def _comb(c):
            return dict(
                label=c.label, gamma_G=c.gamma_G, gamma_Q=c.gamma_Q,
                gamma_phi=c.gamma_phi, gamma_b=c.gamma_b, gamma_s=c.gamma_s,
                model_factor=c.model_factor, F_c_d=round(c.F_c_d, 2), R_b_d=round(c.R_b_d, 2),
                R_s_d=round(c.R_s_d, 2), R_c_d=round(c.R_c_d, 2),
                utilisation=round(c.utilisation, 4), passes=c.passes,
            )

        return dict(
            ok=True, version=_VERSION, analysis_type="pile", errors=[],
            pile=dict(
                pile_type=pile.pile_type, diameter=pile.diameter,
                length=pile.length, material=pile.material,
                perimeter=round(pile.perimeter, 4),
                area_base=round(pile.area_base, 5),
                self_weight=round(pile.self_weight, 2),
                slenderness=round(pile.slenderness, 2),
            ),
            actions=dict(Gk=Gk, Qk=Qk),
            R_b_k=round(res.R_b_k, 2), R_s_k=round(res.R_s_k, 2),
            R_c_k=round(res.R_c_k, 2), q_b_k=round(res.q_b_k, 2),
            layer_results=[dict(_lr(lr), alpha_supplied=layer.alpha is not None)
                           for lr, layer in zip(res.layer_results, layers)],
            z_w=z_w, model_factor=None if model is None else float(model),
            toe_review=res.toe_review, verdict=res.verdict,
            comb1=_comb(res.comb1), comb2=_comb(res.comb2),
            governing=res.governing.label,
            passes=res.passes,
            warnings=list(res.warnings),
        )

    r = _safe(_run)
    if "error" in r and not r.get("ok"):
        r.update(ok=False, version=_VERSION, analysis_type="pile",
                 errors=[r.get("error", "Unknown error")])
    return r



# ── 7. Input validation ───────────────────────────────────────────────────────


def validate_foundation_params(params: dict) -> list:
    """Error strings for run_foundation_analysis() inputs; empty means valid."""
    return _check("foundation", params)[1]


def validate_wall_params(params: dict) -> list:
    """Error strings for run_wall_analysis() inputs; empty means valid."""
    return _check("wall", params)[1]


def validate_pile_params(params: dict) -> list:
    """Error strings for run_pile_analysis() inputs; empty means valid."""
    return _check("pile", params)[1]


# ─────────────────────────────────────────────────────────────────────────────
#  Sprint 10 — Sheet Pile Free-Earth Support
# ─────────────────────────────────────────────────────────────────────────────

@_guarded("sheet_pile")
def run_sheet_pile_analysis(params: dict) -> dict:
    """
    Run a propped or cantilever sheet pile analysis (EC7 DA1).

    Input dict keys
    ───────────────
    Required:
        h_retained   float  Retained height above excavation (m)
        phi_k        float  Characteristic friction angle (degrees)
        gamma        float  Soil unit weight (kN/m³)

    Optional:
        z_prop       float  Prop depth from excavation datum (m).
                            Negative = above excavation (default = −h_retained,
                            i.e. prop at top of retained soil).
        support      str    'propped' (default), or 'free' for a cantilever,
                            which must not have a z_prop.
        q            float  Uniform surcharge on retained surface (kPa, default 0).
        z_w          float  Depth to water table from top of retained soil (m).
                            None / omitted = dry analysis. When given, water
                            also stands at excavation level in front.
        excavation_width  float  Width of the excavation (m). Not used in the
                            calculation, but with water a PASS needs it: see
                            guards.method_limits.
        overdig      float  Unplanned excavation allowance (m). Omitted =
                            10 % of the height below the prop (of the whole
                            height for a cantilever), max 0.5 m.
        label        str    Human-readable label for the wall (default 'Sheet Pile').
        n_diagram    int    Number of embedded-zone points in pressure diagram
                            (default 20).

    Output schema v1.1
    ──────────────────
        ok              bool
        version         '1.1'
        analysis_type   'sheet_pile'
        errors          list[str]  — empty on success
        warnings        list[str]
        wall            dict  — geometry sub-dict
        Ka_k, Kp_k      float
        comb1, comb2    dict  — per-combination results
        governing       str   — 'DA1-C1' or 'DA1-C2'
        governing_combination  str — the same, or 'HYD heave' if that sets the depth
        d_design        float
        heave           dict {d_min, utilisation}, or None without water
        T_design        float  prop force (kN/m); 0 for a cantilever
        M_max_design    float  max bending moment (kN·m/m)
        z_Mmax_design   float  depth of M_max below the prop, or below the
                               top of a cantilever (m)
        pressure_diagram list[dict]  — [{z, z_datum, p_a, p_p, u, p_net}, …]
        passes          bool

    Never raises — errors are returned in the 'errors' list.

    Reference:
        Craig §12.2; EC7 §9.7.4; Blum (1931).
    """
    try:
        h        = float(params["h_retained"])
        phi_k    = float(params["phi_k"])
        gamma    = float(params["gamma"])
        q        = float(params.get("q", 0.0))
        z_w_raw  = params.get("z_w")
        z_w      = float(z_w_raw) if z_w_raw not in (None, "") else None
        overdig  = params.get("overdig")
        overdig  = None if overdig in (None, "") else float(overdig)
        label    = str(params.get("label", "Sheet Pile"))
        support  = str(params.get("support", "propped"))

        # z_prop: stored in SheetPile as depth from top of pile (dredge datum is 0)
        # API input: depth from excavation level, negative = above excavation
        # Default: prop at top of retained soil = -h_retained
        if support == "propped":
            z_prop_api = float(params.get("z_prop", -h))
        else:
            z_prop_api = None

        pile = SheetPile(
            h_retained=h,
            support=support,
            z_prop=z_prop_api,
            label=label,
        )
        soil = Soil(label, gamma, phi_k, 0.0)

        res = analyse_sheet_pile_da1(pile, soil, q=q, z_w=z_w, overdig=overdig,
                                     factors=params["_basis"].factors)

        def _comb_dict(c):
            return {
                "label":     c.label,
                "gamma_G":   c.gamma_G,
                "gamma_Q":   c.gamma_Q,
                "gamma_phi": c.gamma_phi,
                "phi_d_deg": round(c.phi_d_deg, 4),
                "Ka_d":      round(c.Ka_d, 6),
                "Kp_d":      round(c.Kp_d, 6),
                "d_min":     round(c.d_min, 4),
                "T_k":       round(c.T_k, 4),
                "z_Mmax":    round(c.z_Mmax, 4),
                "M_max":     round(c.M_max, 4),
                "converged": c.converged,
                "d0":        None if c.d0 is None else round(c.d0, 4),
                "d_extra":   None if c.d_extra is None else round(c.d_extra, 4),
                "R_toe":     None if c.R_toe is None else round(c.R_toe, 4),
                "water_case": c.water_case,
            }

        diagram = [
            {
                "z":       p.z,
                "z_datum": p.z_datum,
                "p_a":     p.p_a,
                "p_p":     p.p_p,
                "u":       p.u,
                "p_net":   p.p_net,
            }
            for p in res.pressure_diagram
        ]

        return {
            "ok":            True,
            "version":       "1.1",
            "analysis_type": "sheet_pile",
            "errors":        [],
            "warnings":      res.warnings,
            "wall": {
                "label":        label,
                "h_retained":   h,
                "z_prop":       z_prop_api,
                "support":      support,
                "d_design":     round(res.d_design, 4),
                "overdig":      round(res.overdig, 4),
                "z_w":          z_w,
                "total_length": round(h + res.d_design, 4),
            },
            "soil":           dict(phi_k=phi_k, gamma=gamma),
            "surcharge_kpa":  q,
            "Ka_k":           round(res.Ka_k, 6),
            "Kp_k":           round(res.Kp_k, 6),
            "comb1":          _comb_dict(res.comb1),
            "comb2":          _comb_dict(res.comb2),
            "governing":      res.governing.label,
            "governing_combination": res.depth_case,
            "heave": None if res.d_heave is None else {
                "d_min": round(res.d_heave, 4), "utilisation": round(res.heave_use, 4)},
            "excavation_width": None if params.get("excavation_width") in (None, "")
                                else float(params["excavation_width"]),
            "d_design":       round(res.d_design, 4),
            "T_design":       round(res.T_design, 4),
            "M_max_design":   round(res.M_max_design, 4),
            "z_Mmax_design":  round(res.moment_case.z_Mmax, 4),
            "moment_combination": res.moment_case.label,
            "prop_combination": res.prop_case.label if pile.is_propped else None,
            "pressure_diagram": diagram,
            "passes":         res.passes,
        }

    except Exception as exc:
        return {
            "ok": False, "version": "1.1", "analysis_type": "sheet_pile",
            "error": f"Unexpected error: {exc}", "errors": [f"Unexpected error: {exc}"], "warnings": [],
        }


def validate_sheet_pile_params(params: dict) -> list:
    """Error strings for run_sheet_pile_analysis() inputs; empty means valid."""
    return _check("sheet_pile", params)[1]


def _normalise_sheet_pile_params(params: dict | None) -> dict:
    """
    Accept legacy UI field names and map them to the canonical API schema.

    This keeps the legacy Jinja form, the React SPA, and api.py aligned while
    Phase 6 stabilisation is still in progress.
    """
    if not params:
        return {}

    norm = dict(params)

    if norm.get("h_retained") in (None, "") and norm.get("h_retain") not in (None, ""):
        norm["h_retained"] = norm.get("h_retain")
    if norm.get("q") in (None, "") and norm.get("surcharge_kpa") not in (None, ""):
        norm["q"] = norm.get("surcharge_kpa")

    prop_type = norm.get("prop_type")
    if prop_type and norm.get("support") in (None, ""):
        norm["support"] = "free" if prop_type == "cantilever" else "propped"

    if prop_type and norm.get("z_prop") in (None, ""):
        try:
            h = float(norm["h_retained"])
        except (KeyError, TypeError, ValueError):
            return norm

        if prop_type == "cantilever":
            norm["z_prop"] = None
        elif prop_type == "propped_mid":
            norm["z_prop"] = -h / 2.0
        else:
            norm["z_prop"] = -h

    return norm


def _representative_soil(
    soil: Soil | None,
    stratigraphy: Stratigraphy | None,
) -> Soil:
    if soil is not None:
        return soil
    assert stratigraphy is not None
    return stratigraphy.layers[0].soil


def _plot_context(analysis, stratigraphy, phreatic_surface, surcharge):
    seismic = (analysis.get("methods") or {}).get("seismic_bishop_tbdy2018") or {}
    circle = seismic.get("critical_circle") if seismic.get("enabled") else None
    surface = (analysis.get("methods") or {}).get("noncircular_spencer") or {}
    return dict(stratigraphy=stratigraphy, phreatic_surface=phreatic_surface,
                surcharge=surcharge, seismic_circle=dict(circle, fos=seismic["fos"]) if circle else None,
                crack=analysis.get("crack"), noncircular=surface if surface.get("enabled") else None)


def _rebuild_context(analysis: dict):
    if not analysis.get("ok") or analysis.get("engine_revision") != _SLOPE_REVISION:
        raise ValueError("Missing or superseded slope result. Rerun from the saved inputs before export.")
    stratigraphy = _parse_stratigraphy({"stratigraphy": analysis.get("stratigraphy")})
    phreatic_surface = _parse_phreatic_surface({
        "phreatic_surface_points": analysis.get("phreatic_surface_points")
    })
    surcharge = _resolve_surcharge_payload(analysis.get("surcharge") or analysis)

    soil_dict = analysis.get("soil")
    soil = None
    if soil_dict:
        soil = Soil(
            soil_dict.get("name", "Soil"),
            float(soil_dict["gamma"]),
            float(soil_dict["phi_k"]),
            float(soil_dict.get("c_k", 0.0)),
        )

    representative_soil = _representative_soil(soil, stratigraphy)
    slope = SlopeGeometry([tuple(p) for p in analysis["slope_points"]])
    cc = analysis["critical_circle"]
    circle = SlipCircle(cc["cx"], cc["cy"], cc["r"], span=cc.get("span"))
    return representative_soil, slope, circle, soil, stratigraphy, phreatic_surface, surcharge


def _rebuild_search_result(analysis: dict) -> SearchResult:
    """Report projection: do not rerun a solver or infer verdicts from rounded values."""
    cc_d = analysis["critical_circle"]
    circ = SlipCircle(cc_d["cx"], cc_d["cy"], cc_d["r"], span=cc_d.get("span"))
    ru = analysis.get("ru", 0.0)
    cache = analysis.get("search_cache", {})
    search_zone = _search_zone_from_analysis(analysis) or {}
    search_surface = analysis.get("search_surface", {})
    fos_r = SimpleNamespace(fos=analysis["fos_char_circular"], method=analysis["method"])
    return SearchResult(
        critical_circle=circ,
        fos_min=fos_r.fos,
        best_fos_result=fos_r,
        fos_grid=search_surface.get("fos_grid", []),
        cx_values=cache.get("cx_values", [cc_d["cx"]]),
        cy_values=cache.get("cy_values", [cc_d["cy"]]),
        r_values=cache.get("r_values", [cc_d["r"]]),
        cx_range=tuple(cache.get("cx_range", [cc_d["cx"] - 1, cc_d["cx"] + 1])),
        cy_range=tuple(cache.get("cy_range", [cc_d["cy"] - 1, cc_d["cy"] + 1])),
        r_range=tuple(cache.get("r_range", [cc_d["r"] * 0.8, cc_d["r"] * 1.2])),
        n_circles_tested=cache.get("n_circles_tested", 1),
        n_valid=cache.get("n_valid", 1),
        method=analysis.get("method", "bishop_simplified"),
        ru=ru,
        warnings=list(analysis.get("warnings", [])),
        search_zone=search_zone,
        search_diagnostics=dict(analysis.get("search_diagnostics", {})),
        boundary_warning=analysis.get("boundary_warning"),
    )


def _rebuild(analysis: dict):
    representative_soil, slope, circle, _, _, _, _ = _rebuild_context(analysis)
    return representative_soil, slope, circle


@_guarded("slope")
def run_slope_analysis(params: dict) -> dict:
    """
    Extended slope analysis supporting layered soil, phreatic surface, and crest surcharge.
    """
    def _run():
        stratigraphy = _parse_stratigraphy(params)
        soil = None if stratigraphy is not None else _soil_from_params(params)
        representative_soil = _representative_soil(soil, stratigraphy)
        pts = [(float(p[0]), float(p[1])) for p in params["slope_points"]]
        direction_warning = _slope_direction_warning(pts)
        slope = SlopeGeometry(pts)
        ru = float(params.get("ru", 0.0))
        ns = int(params.get("num_slices", 20))
        tbdy2018 = _parse_tbdy2018_payload(params)
        kh = tbdy2018.get("kh", 0.0)
        kv = tbdy2018.get("kv", 0.0)
        if not tbdy2018["enabled"] and any(float(params.get(k) or 0) for k in ("kh", "kv")):
            raise ValueError("Nonzero kh/kv requires enabling the TBDY 2018 check and providing seismic data.")
        if not math.isfinite(ru):
            raise ValueError("ru must be finite.")
        phreatic_surface = _parse_phreatic_surface(params)
        surcharge = _resolve_surcharge_payload(params)

        crack = _parse_crack(params)
        noncircular = guards._truthy(params.get("noncircular"))

        search_zone = _search_zone_from_params(params, slope)
        ground = dict(soil=soil, stratigraphy=stratigraphy, phreatic_surface=phreatic_surface,
                      **{key: surcharge[key] for key in ("surcharge_kpa", "surcharge_x_start", "surcharge_x_end")})
        search = dict(ground, ru=ru, search_zone=search_zone, num_slices=ns, crack=crack,
                      **{key: search_zone[key] for key in ("n_cx", "n_cy", "n_r")})
        sr = grid_search(slope, **search)
        seismic_sr = seismic_surface = None
        if tbdy2018["enabled"]:
            # Both vertical directions, positive upward (TBDY 2018, 16.13.9). Each check keeps its own lower factor.
            directions = {"upward": kv, "downward": -kv} if kv else {"none": 0.0}
            seismic_runs = {name: grid_search(slope, **search, kh=kh, kv=value) for name, value in directions.items()}
            seismic_direction = min(seismic_runs, key=lambda name: seismic_runs[name].fos_min)
            seismic_sr = seismic_runs[seismic_direction]
            seismic_edge = next((run.boundary_warning for run in seismic_runs.values() if run.boundary_warning), None)
            if noncircular:
                from core.noncircular import search_noncircular
                surface_runs = {name: search_noncircular(
                    slope, **ground, ru=ru, kh=kh, kv=value, crack=crack, circle=seismic_runs[name].critical_circle,
                    model_floor=seismic_sr.search_zone["model_floor"], num_slices=max(40, ns))
                    for name, value in directions.items()}
                surface_direction = min(surface_runs, key=lambda name: surface_runs[name].fos if surface_runs[name] else math.inf)
                seismic_surface = surface_runs[surface_direction]
        factors = params["_basis"].factors
        factor = factors.a2_q if surcharge["surcharge_type"] == "variable" else 1.0
        ver = verify_slope_da1(slope, **search, surcharge_factor=factor, factors=factors,
                               noncircular=noncircular, characteristic=sr)
        static_surface = ver.comb1.noncircular
        slices = create_slices(slope, sr.critical_circle, num_slices=ns, crack=sr.crack, **ground)
        circ = sr.critical_circle

        planar_check = _dry_planar_check(slope, representative_soil, stratigraphy, phreatic_surface, ru, surcharge)
        fos_inf = planar_check["fos"]
        fos_char_circular = sr.fos_min
        if fos_inf is not None and fos_inf < fos_char_circular:
            fos_char = fos_inf
            governing_mechanism = "infinite_slope"
        else:
            fos_char = fos_char_circular
            governing_mechanism = "circular"
        if static_surface and static_surface.fos < fos_char:
            fos_char = static_surface.fos
            governing_mechanism = "noncircular"

        # Cross-check Ordinary (Fellenius) & Spencer (1967) on the critical circle
        _ru_eval = 0.0 if phreatic_surface is not None else ru
        ordinary_fos = None
        spencer_fos = None
        sp_res = None
        spencer_warning = ""
        try:
            ord_res = ordinary_method(slices, ru=_ru_eval)
            if math.isfinite(ord_res.fos) and ord_res.fos > 0:
                ordinary_fos = round(ord_res.fos, 4)
        except Exception:
            ordinary_fos = None
        try:
            sp_res = spencer_method(slices, ru=_ru_eval)
            spencer_warning = sp_res.warning
            if sp_res.converged and math.isfinite(sp_res.fos) and sp_res.fos > 0:
                spencer_fos = round(sp_res.fos, 4)
        except (ValueError, ArithmeticError) as exc:
            spencer_warning = f"Spencer unavailable: {exc}"

        def _c(c):
            return dict(
                label=c.label,
                gamma_phi=c.gamma_phi, gamma_c=c.gamma_c,
                sum_resist=c.search_result.best_fos_result.sum_resist,
                sum_driving=c.search_result.best_fos_result.sum_driving,
                fos_circular=round(c.search_result.fos_min, 4),
                noncircular=_surface_dict(c.noncircular),
                phi_d=round(c.phi_d, 3),
                c_d=round(c.c_d, 3),
                fos_d=round(c.fos_d, 4),
                passes=c.passes,
            )

        static_passes = fos_char_circular >= STATIC_BISHOP_MIN_FOS
        seismic_passes = (
            True
            if seismic_sr is None
            else seismic_sr.fos_min >= EARTHQUAKE_BISHOP_MIN_FOS
        )
        # Compatibility flag for these numerical screens only, not compliance.
        if fos_inf is not None:
            planar_check.update(min_fos_required=STATIC_BISHOP_MIN_FOS,
                                passes=fos_inf >= STATIC_BISHOP_MIN_FOS)
        overall_passes = static_passes and seismic_passes and ver.passes and planar_check.get("passes", True)
        static_noncircular = _noncircular_method(static_surface, "Spencer (1967), non-circular", STATIC_BISHOP_MIN_FOS)
        seismic_noncircular = _noncircular_method(
            seismic_surface, "Spencer (1967) pseudo-static, non-circular", EARTHQUAKE_BISHOP_MIN_FOS)
        if seismic_surface:
            seismic_noncircular.update(vertical_direction=surface_direction, fos_by_direction={
                name: round(found.fos, 4) if found else None for name, found in surface_runs.items()})
            # A doubt about either direction is a doubt about the lower value
            runs = [found for found in surface_runs.values() if found]
            seismic_noncircular.update(
                boundary_warning=next((found.boundary_warning for found in runs if found.boundary_warning), None),
                slices_agree=all(found.stable for found in runs))
        overall_passes = overall_passes and all(m.get("passes", True) for m in (static_noncircular, seismic_noncircular))

        static_circle = dict(cx=circ.cx, cy=circ.cy, r=circ.r, span=list(circ.span), crack_x=sr.crack_x)
        static_method = dict(
            enabled=True,
            method="Bishop Simplified",
            fos=round(fos_char_circular, 4),
            fos_circular=round(fos_char_circular, 4),
            passes=static_passes,
            min_fos_required=STATIC_BISHOP_MIN_FOS,
            critical_circle=static_circle,
            sum_resist=sr.best_fos_result.sum_resist,
            sum_driving=sr.best_fos_result.sum_driving,
            tensile_slices=sr.best_fos_result.tensile_slices,
            search_diagnostics=dict(sr.search_diagnostics),
            slice_data=_serialise_slice_data(sr.best_fos_result.slice_data),
        )
        seismic_method = dict(enabled=False)
        tbdy_standard = dict(enabled=False)
        if seismic_sr is not None:
            sc = seismic_sr.critical_circle
            seismic_circle = dict(cx=sc.cx, cy=sc.cy, r=sc.r, span=list(sc.span), crack_x=seismic_sr.crack_x)
            by_direction = {name: round(run.fos_min, 4) for name, run in seismic_runs.items()}
            seismic_method = dict(
                enabled=True,
                method="Bishop Simplified pseudo-static, TBDY 2018 check",
                vertical_direction=seismic_direction,
                fos_by_direction=by_direction,
                fos=round(seismic_sr.fos_min, 4),
                passes=seismic_passes,
                min_fos_required=EARTHQUAKE_BISHOP_MIN_FOS,
                critical_circle=seismic_circle,
                sum_resist=seismic_sr.best_fos_result.sum_resist,
                sum_driving=seismic_sr.best_fos_result.sum_driving,
                tensile_slices=seismic_sr.best_fos_result.tensile_slices,
                search_diagnostics=dict(seismic_sr.search_diagnostics),
                slice_data=_serialise_slice_data(seismic_sr.best_fos_result.slice_data),
            )
            tbdy_standard = dict(
                enabled=True,
                SDS=tbdy2018["SDS"],
                FS=tbdy2018["FS"],
                ground_class=tbdy2018["ground_class"],
                kh=kh,
                kv=kv,
                method="Bishop Simplified pseudo-static",
                fos=round(seismic_sr.fos_min, 4),
                min_fos_required=EARTHQUAKE_BISHOP_MIN_FOS,
                passes=seismic_passes,
                critical_circle=seismic_circle,
                note=TBDY2018_NOTE,
                source=TBDY2018_SOURCE,
                compliance_status="NOT ASSESSED",
                vertical_pair_checked=kv > 0,
                vertical_direction=seismic_direction,
                fos_by_direction=by_direction,
                scope_limitations=_seismic_limitations(kh, kv, surcharge),
                inertia_model="Downslope kh at soil centroid" + (
                    "; kv upward {upward:.4f}, downward {downward:.4f}, lower kept".format(**by_direction) if kv else
                    "; no vertical load") + ". Surcharge is vertical only.",
            )

        checks = [("static_bishop", fos_char_circular, STATIC_BISHOP_MIN_FOS), ("ec7_da1", ver.fos_d_min, FOS_D_LIMIT)]
        if fos_inf is not None:
            checks.append(("infinite_slope", fos_inf, STATIC_BISHOP_MIN_FOS))
        if seismic_sr is not None:
            checks.append(("seismic_bishop_tbdy2018", seismic_sr.fos_min, EARTHQUAKE_BISHOP_MIN_FOS))
        if static_surface:
            checks.append(("noncircular_spencer", static_surface.fos, STATIC_BISHOP_MIN_FOS))
        if seismic_surface:
            checks.append(("seismic_noncircular_tbdy2018", seismic_surface.fos, EARTHQUAKE_BISHOP_MIN_FOS))
        name, value, limit = min(checks, key=lambda row: row[1]/row[2])
        governing = dict(method=name, fos=round(value, 4), min_fos_required=limit, passes=value >= limit)

        warnings = list(dict.fromkeys(list(ver.warnings) + list(sr.warnings)))
        if spencer_warning:
            warnings.append(spencer_warning)
        if direction_warning:
            warnings.append(direction_warning)
        if seismic_sr:
            warnings.extend("Seismic: " + message for message in seismic_sr.warnings)
            if noncircular:
                warnings.extend("Seismic non-circular: " + message for message in (
                    seismic_surface.warnings if seismic_surface else ["no valid surface was found."]))
        if stratigraphy is None and soil.phi_k == 0 and static_surface and static_surface.fos < .97*sr.fos_min:
            warnings.append("In deep uniform clay the non-circular factor is on the safe side. The circle is closer to "
                            "the exact solution.")
        warnings.extend(_crack_notes(crack, sr, stratigraphy.layers[0].soil if stratigraphy else soil, ru))
        if surcharge["surcharge_kpa"] > 0.0:
            if surcharge["surcharge_x_start"] is None:
                warnings.append("Default surcharge covers the full horizontal crest.")
            warnings.append(
                f"Surcharge treated as {surcharge['surcharge_type']}: multiplied by {factor} in Combination 2, "
                "unfactored in the other checks."
            )
        if seismic_sr is not None:
            warnings.append(TBDY2018_NOTE)
            warnings.extend(tbdy_standard["scope_limitations"])

        return dict(
            ok=True,
            version=_VERSION,
            analysis_type="slope",
            engine_revision=_SLOPE_REVISION,
            errors=[],
            slope_direction_valid=True,
            slope_direction_warning=direction_warning,
            soil=dict(
                name=representative_soil.name,
                gamma=representative_soil.gamma,
                phi_k=representative_soil.phi_k,
                c_k=representative_soil.c_k,
            ),
            soil_model="layered" if stratigraphy is not None else "homogeneous",
            stratigraphy=_serialise_stratigraphy(stratigraphy),
            phreatic_surface_points=_serialise_phreatic_surface(phreatic_surface),
            surcharge=dict(surcharge),
            surcharge_factor_c2=factor,
            crack=dict(depth=crack.depth, water=crack.water, x=sr.crack_x) if crack else None,
            noncircular_requested=noncircular,
            slope_points=[list(p) for p in pts],
            ru=ru,
            kh=kh,
            kv=kv,
            num_slices=ns,
            static_min_fos_required=STATIC_BISHOP_MIN_FOS,
            earthquake_min_fos_required=EARTHQUAKE_BISHOP_MIN_FOS,
            fos_char=round(fos_char, 4),
            fos_char_circular=round(fos_char_circular, 4),
            fos_char_infinite_slope=round(fos_inf, 4) if fos_inf is not None else None,
            fos_ordinary=ordinary_fos,
            fos_spencer=spencer_fos,
            governing_mechanism=governing_mechanism,
            planar_check=planar_check,
            fos_d=round(ver.fos_d_min, 4),
            passes=overall_passes,
            static_bishop_passes=static_passes,
            ec7_da_passes=ver.passes,
            comb1=_c(ver.comb1),
            comb2=_c(ver.comb2),
            governing_combination=ver.governing.label,
            da2=dict(
                label=ver.da2.label,
                gamma_R=ver.da2.gamma_R,
                fos_char=round(ver.da2.fos_char, 4),
                fos_d=round(ver.da2.fos_d, 4),
                passes=ver.da2.passes,
            ) if ver.da2 else None,
            da3=dict(
                fos_d=round(ver.da3_fos_d, 4),
                passes=ver.da3_passes,
            ),
            critical_circle=static_circle,
            method=sr.best_fos_result.method,
            n_circles_tested=sr.n_circles_tested,
            boundary_warning=sr.boundary_warning,
            seismic_boundary_warning=seismic_edge if seismic_sr else None,
            search_zone=dict(sr.search_zone),
            search_diagnostics=dict(sr.search_diagnostics),
            search_surface=dict(
                cx_values=sr.cx_values,
                cy_values=sr.cy_values,
                fos_grid=[[v if math.isfinite(v) else None for v in row] for row in sr.fos_grid],
            ),
            slices=[
                dict(
                    x=round(s.x, 3),
                    b=round(s.b, 3),
                    width=round(s.b, 3),
                    height=round(s.height, 3),
                    alpha_deg=round(math.degrees(s.alpha), 2),
                    weight=round(s.weight, 3),
                )
                for s in slices
            ],
            slice_data=static_method["slice_data"],
            methods=dict(
                static_bishop=static_method,
                ordinary=dict(
                    enabled=ordinary_fos is not None,
                    method="Ordinary (Fellenius)",
                    fos=ordinary_fos,
                ),
                spencer=dict(
                    enabled=spencer_fos is not None,
                    method="Spencer (1967)",
                    fos=spencer_fos,
                    converged=spencer_fos is not None,
                    theta_deg=sp_res.theta_deg if sp_res else None,
                    force_residual=sp_res.force_residual if sp_res else None,
                    moment_residual=sp_res.moment_residual if sp_res else None,
                    warning=spencer_warning,
                ),
                seismic_bishop_tbdy2018=seismic_method,
                noncircular_spencer=static_noncircular,
                seismic_noncircular_tbdy2018=seismic_noncircular,
            ),
            standards=dict(
                TBDY2018=tbdy_standard,
            ),
            governing=governing,
            search_cache=dict(
                cx_values=sr.cx_values,
                cy_values=sr.cy_values,
                r_values=sr.r_values,
                cx_range=list(sr.cx_range),
                cy_range=list(sr.cy_range),
                r_range=list(sr.r_range),
                n_circles_tested=sr.n_circles_tested,
                n_valid=sr.n_valid,
            ),
            warnings=list(dict.fromkeys(warnings)),
        )

    r = _safe(_run)
    if "error" in r and not r.get("ok"):
        r["ok"] = False
        r["version"] = _VERSION
        r["analysis_type"] = "slope"
        r["errors"] = [r.get("error", "Unknown error")]
    return r


def validate_slope_params(params: dict) -> list:
    """Error strings for run_slope_analysis() inputs; empty means valid."""
    return _check("slope", params)[1]


def _slope_model_errors(params: dict) -> list:
    """Slope checks that need the geometry, water and earthquake models."""
    errs = []
    pts = params.get("slope_points")
    if not pts:
        errs.append("'slope_points' is required.")
    elif not isinstance(pts, (list, tuple)) or len(pts) < 2:
        errs.append("Slope requires ≥ 2 points.")
    else:
        try:
            SlopeGeometry([(float(p[0]), float(p[1])) for p in pts])
        except (TypeError, ValueError, IndexError) as exc:
            errs.append(f"Slope points: {exc}")

    phreatic_points = params.get("phreatic_surface_points") or params.get("phreatic_surface")
    if phreatic_points is not None and len(phreatic_points) < 2:
        errs.append("Phreatic surface requires ≥ 2 points.")

    try:
        _resolve_surcharge_payload(params)
    except (TypeError, ValueError) as exc:
        errs.append(str(exc))
    if _tbdy2018_enabled(params):
        try:
            _parse_tbdy2018_payload(params)
        except (TypeError, ValueError) as exc:
            errs.append(str(exc))
    return errs


def _export_slope_report(writer, analysis, out_path, project, job_ref, calc_by, checked_by, client):
    soil, slope, _, _, layers, water, load = _rebuild_context(analysis)
    sr = _rebuild_search_result(analysis)
    combos = [SimpleNamespace(**analysis[name]) for name in ("comb1", "comb2")]
    verification = SimpleNamespace(
        comb1=combos[0], comb2=combos[1], passes=analysis["ec7_da_passes"],
        governing=next(c for c in combos if c.label == analysis["governing_combination"]),
        fos_char=min(sr.fos_min, combos[0].fos_d), fos_d_min=analysis["fos_d"], warnings=[],
        surfaces="circular and non-circular" if analysis.get("noncircular_requested") else "circular",
        overall=analysis, not_met=slope_checks_not_met(analysis),
    )
    slices = [SimpleNamespace(x=row["x"], b=row["width"], alpha=math.radians(row["alpha"]),
                              weight=row["weight_total"]) for row in analysis["slice_data"]]
    writer(out_path, soil, slope, sr, verification, slices, ru=sr.ru, project=project,
           job_ref=job_ref, calc_by=calc_by, checked_by=checked_by, client=client,
           check_lines=slope_check_lines(analysis), calculation_basis=analysis.get("calculation_basis"),
           plot_context=_plot_context(analysis, layers, water, load))
    return out_path


def export_pdf(analysis: dict, out_path: str,
               project="DesignApp", job_ref="", calc_by="", checked_by="", client="") -> str:
    from exporters.report_pdf import generate_slope_report
    return _export_slope_report(generate_slope_report, analysis, out_path,
                                project, job_ref, calc_by, checked_by, client)


def export_docx(analysis: dict, out_path: str,
                project="DesignApp", job_ref="", calc_by="", checked_by="", client="") -> str:
    from exporters.report_docx import generate_slope_report_docx
    return _export_slope_report(generate_slope_report_docx, analysis, out_path,
                                project, job_ref, calc_by, checked_by, client)

"""
Critical slip-circle search for minimum factor of safety.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from core.limit_equilibrium import FoSResult, bishop_simplified
from core.slicer import closed_arcs, crack_station, create_slices
from models.geometry import SlipCircle, SlopeGeometry, TensionCrack
from models.soil import Soil

if TYPE_CHECKING:
    from core.seepage import PhreaticSurface
    from models.stratigraphy import Stratigraphy


_INF = float("inf")
_MIN_EFFECTIVE_SLICES = 5
_MIN_MASS_AREA_RATIO = 0.005
_MAX_BASE_ANGLE_DEG = 85.0


@dataclass
class SearchResult:
    """Complete output from a critical circle search."""

    critical_circle: SlipCircle
    fos_min: float
    best_fos_result: FoSResult
    fos_grid: list[list[float]]
    cx_values: list[float]
    cy_values: list[float]
    r_values: list[float]
    cx_range: tuple[float, float]
    cy_range: tuple[float, float]
    r_range: tuple[float, float]
    n_circles_tested: int
    n_valid: int
    method: str
    ru: float
    warnings: list[str] = field(default_factory=list)
    search_zone: dict[str, float | int] = field(default_factory=dict)
    search_diagnostics: dict[str, int] = field(default_factory=dict)
    boundary_warning: str | None = None
    crack: TensionCrack | None = None      # set when the critical circle ends in the crack
    crack_x: float | None = None

    def summary(self) -> str:
        """Human-readable search summary."""
        valid_pct = 100.0 * self.n_valid / max(self.n_circles_tested, 1)
        lines = [
            f"{'=' * 58}",
            f"  Critical Circle Search  [{self.method}]",
            f"{'-' * 58}",
            f"  FoS (min)       : {self.fos_min:.4f}",
            f"  Critical centre : ({self.critical_circle.cx:.2f}, {self.critical_circle.cy:.2f}) m",
            f"  Critical radius : {self.critical_circle.r:.2f} m",
            f"  Grid size       : {len(self.cx_values)} cx x {len(self.cy_values)} cy x {len(self.r_values)} R",
            f"  Circles tested  : {self.n_circles_tested} ({valid_pct:.1f}% valid)",
            f"  ru              : {self.ru:.3f}",
            f"{'-' * 58}",
            f"  EC7 Stable : {'YES' if self.fos_min >= 1.00 else 'NO'}",
            "  Thresholds   : see separate static and earthquake checks.",
        ]
        if self.boundary_warning:
            lines.append("  Boundary      : critical circle lies near the search edge")
        if self.warnings:
            lines.append(f"  Warnings      : {len(self.warnings)}")
        lines.append(f"{'=' * 58}")
        return "\n".join(lines)


@dataclass
class CircleEvaluation:
    """Internal container for one circle evaluation."""

    status: str
    fos: float | None = None
    fos_result: FoSResult | None = None
    n_slices: int = 0
    mass_area: float = 0.0
    total_weight: float = 0.0
    message: str = ""


def _slope_direction(slope: SlopeGeometry) -> int:
    """
    Return +1 if ground falls left to right, -1 for the preferred low-left profile.
    Uses the signed elevation change from first to last point.
    """
    dy = slope.points[-1][1] - slope.points[0][1]
    return -1 if dy > 0 else +1


def _faces(slope):
    direction = _slope_direction(slope)
    return [(a, b) for a, b in zip(slope.points, slope.points[1:])
            if (a[1]-b[1])*direction > 1e-10]


def _slope_profile_metrics(slope):
    faces = _faces(slope)
    if not faces or slope.points[0][1] == slope.points[-1][1]:
        raise ValueError("Specify a slope with distinct high and low ends.")
    left, right = faces[0][0][0], faces[-1][1][0]
    height = max(y for _, y in slope.points)-min(y for _, y in slope.points)
    # Include internal benches but not arbitrary outer profile extensions.
    return left, right, height, math.hypot(right-left, height)


def _auto_bounds(slope):
    left, right, height, scale = _slope_profile_metrics(slope)
    crest = max(y for _, y in slope.points)
    margin = max(height, .5*(right-left))
    return ((left-margin, right+margin), (crest, crest+3*scale),
            (.25*height, 3*scale))


def _resolve_search_zone(
    slope: SlopeGeometry,
    search_zone: dict[str, float | int] | None,
    cx_range: tuple[float, float] | None,
    cy_range: tuple[float, float] | None,
    r_range: tuple[float, float] | None,
    n_cx: int,
    n_cy: int,
    n_r: int,
) -> dict[str, float | int]:
    """Merge auto bounds, legacy tuple ranges, and explicit search-zone input."""
    auto_cx, auto_cy, auto_r = _auto_bounds(slope)
    zone: dict[str, float | int] = {
        "xc_min": auto_cx[0],
        "xc_max": auto_cx[1],
        "yc_min": auto_cy[0],
        "yc_max": auto_cy[1],
        "r_min": auto_r[0],
        "r_max": auto_r[1],
        "n_cx": n_cx,
        "n_cy": n_cy,
        "n_r": n_r,
    }

    if search_zone:
        alias_map = {
            "cx_min": "xc_min",
            "cx_max": "xc_max",
            "cy_min": "yc_min",
            "cy_max": "yc_max",
        }
        for key, value in search_zone.items():
            if value is None:
                continue
            zone[alias_map.get(key, key)] = value

    if cx_range is not None:
        zone["xc_min"], zone["xc_max"] = cx_range
    if cy_range is not None:
        zone["yc_min"], zone["yc_max"] = cy_range
    if r_range is not None:
        zone["r_min"], zone["r_max"] = r_range

    resolved = {
        "xc_min": float(zone["xc_min"]),
        "xc_max": float(zone["xc_max"]),
        "yc_min": float(zone["yc_min"]),
        "yc_max": float(zone["yc_max"]),
        "r_min": float(zone["r_min"]),
        "r_max": float(zone["r_max"]),
        "n_cx": int(zone["n_cx"]),
        "n_cy": int(zone["n_cy"]),
        "n_r": int(zone["n_r"]),
    }
    if search_zone and search_zone.get("model_floor") is not None:
        resolved["model_floor"] = float(search_zone["model_floor"])
    if not all(map(math.isfinite, resolved.values())):
        raise ValueError("Search bounds must be finite.")
    return resolved


def _linspace(lo: float, hi: float, n: int) -> list[float]:
    if n == 1:
        return [(lo + hi) / 2.0]
    step = (hi - lo) / (n - 1)
    return [lo + i * step for i in range(n)]


def _entry_trials(slope):
    """Seed face, toe and deep mechanisms independently of the centre grid."""
    pairs = [(a[0], b[0]) for a, b in _faces(slope)]
    if len(pairs) > 1:
        pairs.append((pairs[0][0], pairs[-1][1]))
    for left, right in pairs:
        height = abs(slope.get_y_at_x(left)-slope.get_y_at_x(right))
        for i in (0, .125, .35, .75, 1.5, 2.5):
            for j in (0, .125, .35, .75, 1.5, 2.5):
                a, b = left-i*height, right+j*height
                if a < slope.x_min or b > slope.x_max:
                    continue
                for offset in (.08, .18, .3, .5, .75, 1, 1.4, 2, 2.8):
                    yield _chord_circle(slope, a, b, offset)


def _chord_circle(slope, left, right, offset):
    y1, y2 = slope.get_y_at_x(left), slope.get_y_at_x(right)
    dx, drop = right-left, y1-y2
    k = abs(drop)/(2*dx) + offset
    cx = (left+right)/2 + k*drop
    cy = (y1+y2)/2 + k*dx
    return SlipCircle(cx, cy, math.hypot(left-cx, y1-cy))


def _tangent_circle(slope, a, b, level):
    """Lower arc through two stations with its lowest point at level."""
    u = slope.get_y_at_x(a) - level
    v = slope.get_y_at_x(b) - level
    if min(u, v) < 0 or b <= a or u + v <= 0:
        return None
    dx, drop = b-a, u-v
    chord = math.hypot(dx, drop)
    h = (u+v)/2
    # Rationalized smaller root on the perpendicular bisector. The other
    # root has its lowest point outside the interval between the stations.
    k = (chord**2 / 4 - h*h) / (h*dx + chord*math.sqrt(u*v))
    offset = k - abs(drop)/(2*dx)
    if offset <= 0:
        return None
    circle = _chord_circle(slope, a, b, offset)
    return circle if a <= circle.cx <= b else None


def _evaluate_circle(
    slope: SlopeGeometry,
    circle: SlipCircle,
    soil: "Soil | None",
    ru: float,
    num_slices: int,
    stratigraphy: "Stratigraphy | None" = None,
    phreatic_surface: "PhreaticSurface | None" = None,
    surcharge_kpa: float = 0.0,
    surcharge_x_start: float | None = None,
    surcharge_x_end: float | None = None,
    kh: float = 0.0,
    kv: float = 0.0,
    reference_area: float = 1.0,
    crack: TensionCrack | None = None,
) -> CircleEvaluation:
    """Evaluate one closed arc; no clipping or skipped base segments."""
    try:
        slices = create_slices(
            slope,
            circle,
            soil=soil,
            num_slices=num_slices,
            stratigraphy=stratigraphy,
            phreatic_surface=phreatic_surface,
            surcharge_kpa=surcharge_kpa,
            surcharge_x_start=surcharge_x_start,
            surcharge_x_end=surcharge_x_end,
            crack=crack,
        )
    except ValueError as exc:
        return CircleEvaluation(status="invalid_geometry", message=str(exc))

    if len(slices) < _MIN_EFFECTIVE_SLICES:
        return CircleEvaluation(
            status="too_few_slices",
            n_slices=len(slices),
            message=f"Only {len(slices)} effective slices.",
        )

    mass_area = sum(s.b * s.height for s in slices)
    total_weight = sum(abs(s.weight) for s in slices)
    if mass_area / max(reference_area, 1e-9) < _MIN_MASS_AREA_RATIO:
        return CircleEvaluation(
            status="tiny_mass",
            n_slices=len(slices),
            mass_area=mass_area,
            total_weight=total_weight,
            message="Sliding mass is too small to be physically meaningful.",
        )

    # ── Filter 3: extreme base angles ─────────────────────────────────────
    if any(abs(math.degrees(s.alpha)) > _MAX_BASE_ANGLE_DEG for s in slices):
        return CircleEvaluation(status="invalid_geometry", message="Near-vertical base.")

    _ru = 0.0 if phreatic_surface is not None else ru
    try:
        result = bishop_simplified(slices, ru=_ru, kh=kh, kv=kv)
    except ZeroDivisionError as exc:
        return CircleEvaluation(status="invalid_geometry", message=str(exc))
    except ValueError as exc:
        message = str(exc)
        status = "low_driving" if "meaningful sliding mass" in message else "invalid_geometry"
        return CircleEvaluation(
            status=status,
            n_slices=len(slices),
            mass_area=mass_area,
            total_weight=total_weight,
            message=message,
        )

    if not result.converged:
        return CircleEvaluation(
            status="nonconvergent",
            fos_result=result,
            n_slices=len(slices),
            mass_area=mass_area,
            total_weight=total_weight,
            message=result.warning,
        )

    if result.fos <= 0:
        return CircleEvaluation(
            status="nonpositive_fos",
            fos_result=result,
            n_slices=len(slices),
            mass_area=mass_area,
            total_weight=total_weight,
            message="FoS must be positive.",
        )

    return CircleEvaluation(
        status="valid",
        fos=result.fos,
        fos_result=result,
        n_slices=len(slices),
        mass_area=mass_area,
        total_weight=total_weight,
    )


def _boundary_warning(
    best_indices: tuple[int, int, int] | None,
    cx_values: list[float],
    cy_values: list[float],
    r_values: list[float] | None = None,
) -> str | None:
    if best_indices is None:
        return None

    i_cx, i_cy, i_r = best_indices
    near_x = i_cx <= 1 or i_cx >= len(cx_values) - 2
    near_y = i_cy <= 1 or i_cy >= len(cy_values) - 2
    near_r = bool(r_values) and len(r_values) >= 3 and (i_r == 0 or i_r == len(r_values) - 1)
    if (near_x or near_y) and near_r:
        return (
            "Critical circle center and radius are near the search boundary - "
            "expand the zone and radius limits to confirm the global minimum."
        )
    if near_x or near_y:
        return (
            "Critical circle center is near the search boundary - expand the "
            "zone to confirm the global minimum."
        )
    if near_r:
        return (
            "Critical circle radius reached the search r_min/r_max boundary - "
            "expand the radius range to confirm the global minimum."
        )
    return None


def grid_search(
    slope: SlopeGeometry,
    soil: "Soil | None" = None,
    ru: float = 0.0,
    search_zone: dict[str, float | int] | None = None,
    cx_range: tuple[float, float] | None = None,
    cy_range: tuple[float, float] | None = None,
    r_range: tuple[float, float] | None = None,
    n_cx: int = 10,
    n_cy: int = 10,
    n_r: int = 5,
    num_slices: int = 20,
    verbose: bool = False,
    stratigraphy: "Stratigraphy | None" = None,
    phreatic_surface: "PhreaticSurface | None" = None,
    surcharge_kpa: float = 0.0,
    surcharge_x_start: float | None = None,
    surcharge_x_end: float | None = None,
    kh: float = 0.0,
    kv: float = 0.0,
    crack: TensionCrack | None = None,
) -> SearchResult:
    """Grid search for the critical slip circle (minimum FoS).

    With a tension crack, every circle is checked with the crack and without it,
    and the lower factor counts. A crack can therefore never raise the result,
    whatever depth is entered.
    """
    if stratigraphy is None and soil is None:
        raise ValueError("Provide either 'soil' (uniform) or 'stratigraphy' (multi-layer).")
    if n_cx < 2 or n_cy < 2 or n_r < 1:
        raise ValueError(
            f"Grid dimensions must be n_cx>=2, n_cy>=2, n_r>=1. Got n_cx={n_cx}, n_cy={n_cy}, n_r={n_r}."
        )
    if phreatic_surface is None and not (0.0 <= ru < 1.0):
        raise ValueError(f"ru must be in [0, 1), got {ru}")
    if not math.isfinite(kh) or kh < 0.0:
        raise ValueError(f"kh must be >= 0, got {kh}")
    if not -1 < kv < 1:          # negative: downward
        raise ValueError(f"kv must be between -1 and 1, got {kv}")
    if num_slices < 5:
        raise ValueError(f"num_slices must be >= 5 for a reliable search, got {num_slices}")

    resolved_zone = _resolve_search_zone(
        slope=slope,
        search_zone=search_zone,
        cx_range=cx_range,
        cy_range=cy_range,
        r_range=r_range,
        n_cx=n_cx,
        n_cy=n_cy,
        n_r=n_r,
    )
    cx_lo, cx_hi = resolved_zone["xc_min"], resolved_zone["xc_max"]
    cy_lo, cy_hi = resolved_zone["yc_min"], resolved_zone["yc_max"]
    r_lo, r_hi = resolved_zone["r_min"], resolved_zone["r_max"]
    n_cx = int(resolved_zone["n_cx"])
    n_cy = int(resolved_zone["n_cy"])
    n_r = int(resolved_zone["n_r"])

    if n_cx < 2 or n_cy < 2 or n_r < 1:
        raise ValueError("Require n_cx, n_cy >= 2 and n_r >= 1 in the resolved zone.")
    if cx_lo >= cx_hi:
        raise ValueError(f"cx_range: min ({cx_lo}) must be < max ({cx_hi})")
    if cy_lo >= cy_hi:
        raise ValueError(f"cy_range: min ({cy_lo}) must be < max ({cy_hi})")
    if r_lo <= 0 or r_lo >= r_hi:
        raise ValueError(f"r_range: must have 0 < r_min ({r_lo}) < r_max ({r_hi})")

    cx_vals = _linspace(cx_lo, cx_hi, n_cx)
    cy_vals = _linspace(cy_lo, cy_hi, n_cy)
    r_vals = _linspace(r_lo, r_hi, n_r)
    fos_grid: list[list[float]] = [[_INF] * n_cx for _ in range(n_cy)]

    best_fos = _INF
    best_circle: SlipCircle | None = None
    best_fos_result: FoSResult | None = None
    best_indices: tuple[int, int, int] | None = None
    n_tested = 0
    n_valid = 0
    warnings: list[str] = []
    diagnostics = {
        "tested": 0,
        "valid": 0,
        "rejected_invalid_geometry": 0,
        "rejected_too_few_slices": 0,
        "rejected_tiny_mass": 0,
        "rejected_low_driving": 0,
        "rejected_nonconvergent": 0,
        "rejected_nonpositive_fos": 0,
    }
    left, right, height, scale = _slope_profile_metrics(slope)
    direction = _slope_direction(slope)
    floor = resolved_zone.get("model_floor", min(y for _, y in slope.points)-1.5*scale)
    resolved_zone["model_floor"] = floor
    diagnostics["rejected_open_arc"] = 0
    diagnostics["rejected_below_floor"] = 0
    diagnostics["extra_trials"] = 0
    seeds = {}
    best_crack_x: float | None = None

    def consider(circle, indices=None, neighbors=None):
        nonlocal best_circle, best_fos, best_fos_result, best_indices, best_crack_x
        if not (cx_lo <= circle.cx <= cx_hi and cy_lo <= circle.cy <= cy_hi
                and r_lo <= circle.r <= r_hi):
            return
        spans = closed_arcs(slope, circle)
        for span in spans or [None]:
            diagnostics["tested"] += 1
            if indices is None:
                diagnostics["extra_trials"] += 1
            if not span:
                diagnostics["rejected_open_arc"] += 1
                continue
            a, b = span
            if (slope.get_y_at_x(a)-slope.get_y_at_x(b))*direction <= 1e-9:
                diagnostics["rejected_invalid_geometry"] += 1
                continue
            bottom = circle.get_y_at_x(min(b, max(a, circle.cx)))
            if bottom < floor-1e-8:
                diagnostics["rejected_below_floor"] += 1
                continue
            trial = SlipCircle(circle.cx, circle.cy, circle.r, span=span)
            def evaluate(option):
                return _evaluate_circle(
                    slope, trial, soil, ru, num_slices, stratigraphy, phreatic_surface,
                    surcharge_kpa, surcharge_x_start, surcharge_x_end, kh, kv,
                    reference_area=(b-a)*min(height, b-a), crack=option,
                )

            result, used_x = evaluate(None), None
            station = crack_station(slope, trial, span, crack)
            if station is not None:
                cracked = evaluate(crack)
                if cracked.status == "valid" and (result.status != "valid" or cracked.fos < result.fos):
                    result, used_x = cracked, station
            if result.status != "valid":
                diagnostics["rejected_"+result.status] += 1
                continue
            diagnostics["valid"] += 1
            fos = result.fos
            if indices is not None:
                i, j, _ = indices
                fos_grid[j][i] = min(fos_grid[j][i], fos)
            if fos < best_fos:
                best_circle, best_fos = trial, fos
                best_fos_result, best_indices = result.fos_result, indices
                best_crack_x = used_x
            # Retain a separate seed for each scale and each slope face.
            key = (int((b-a)/scale*4), round(direction*(a+b-left-right)/scale*2))
            if key not in seeds or fos < seeds[key][0]:
                seeds[key] = (fos, trial)
            if neighbors is not None:
                neighbors.append((fos, trial))

    for j, cy in enumerate(cy_vals):
        for i, cx in enumerate(cx_vals):
            for k, r in enumerate(r_vals):
                consider(SlipCircle(cx, cy, r), (i, j, k))
    for trial in _entry_trials(slope):
        consider(trial)

    # Coordinate descent on the chord endpoints and normal offset. Keep
    # the grid for plotting, and report off-grid trials separately.
    for score, seed in sorted(seeds.values(), key=lambda pair: pair[0])[:4]:
        current = seed
        local = [(score, seed)]
        for iteration in range(10):
            a, b = current.span
            h = max(slope.get_y_at_x(a), slope.get_y_at_x(b))
            offset = (current.cy-h)/(b-a)
            step = .12 * .58**iteration
            for di, dj, dk in ((1,0,0), (-1,0,0), (0,1,0), (0,-1,0), (0,0,1), (0,0,-1)):
                x = max(slope.x_min, a+di*step*(b-a))
                y = min(slope.x_max, b+dj*step*(b-a))
                k = offset + dk*step*max(1, offset)
                if k > 0 and x < y:
                    consider(_chord_circle(slope, x, y, k), neighbors=local)
            current = min(local, key=lambda pair: pair[0])[1]

    # A change in base strength can produce a narrow minimum at first
    # contact. Vary both end stations while preserving tangency, rather
    # than relying on radius grid points to sample either side by chance.
    levels = {floor}
    if stratigraphy is not None:
        crest = max(y for _, y in slope.points)
        levels.update(crest-d for d in stratigraphy.layer_boundaries()[1:] if crest-d >= floor)
    for level in sorted(levels):
        if level < cy_lo-r_hi:
            continue
        tangent_seeds = []
        offsets = (0, .5, 1, 1.5, 2, 2.5, 3, 4)
        starts = sorted({max(slope.x_min, left-i*height) for i in offsets})
        ends = sorted({min(slope.x_max, right+i*height) for i in offsets})
        for a in starts:
            for b in ends:
                trial = _tangent_circle(slope, a, b, level)
                if trial:
                    consider(trial, neighbors=tangent_seeds)
        if not tangent_seeds:
            continue
        for iteration in range(10):
            current = min(tangent_seeds, key=lambda pair: pair[0])[1]
            a, b = current.span
            step = .5 * height * .6**iteration
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                x, y = a+di*step, b+dj*step
                if slope.x_min <= x < y <= slope.x_max:
                    trial = _tangent_circle(slope, x, y, level)
                    if trial:
                        consider(trial, neighbors=tangent_seeds)

    n_tested, n_valid = diagnostics["tested"], diagnostics["valid"]

    if best_circle is None or math.isinf(best_fos):
        raise ValueError(
            f"No valid slip circle was found in the search domain.\n"
            f"  cx in [{cx_lo:.2f}, {cx_hi:.2f}]  n={n_cx}\n"
            f"  cy in [{cy_lo:.2f}, {cy_hi:.2f}]  n={n_cy}\n"
            f"  R  in [{r_lo:.2f}, {r_hi:.2f}]  n={n_r}\n"
            "Suggestions: widen the search bounds, expand the search zone, "
            "or check that the slope geometry is correct."
        )

    assert best_fos_result is not None
    if best_fos_result.warning:
        warnings.append(best_fos_result.warning)
    a, b = best_circle.span
    overlap = sum(max(0, min(b, end[0])-max(a, start[0])) for start, end in _faces(slope))
    if overlap < .5*(b-a):
        warnings.append(f"Only {overlap/(b-a):.1%} of the slip span overlaps inclined faces. "
                        "Review the deep mechanism and model limits.")
    boundary_warning = _boundary_warning(best_indices, cx_vals, cy_vals, r_vals)
    if a-slope.x_min < 1e-6 or slope.x_max-b < 1e-6:
        boundary_warning = "Critical arc meets model edge. Extend terrain and recheck."
    elif not best_indices and any(min(v-lo, hi-v) < .01*(hi-lo) for v, lo, hi in (
            (best_circle.cx, cx_lo, cx_hi), (best_circle.cy, cy_lo, cy_hi),
            (best_circle.r, r_lo, r_hi))):
        boundary_warning = "Refined circle near search limit. Expand bounds and recheck."
    if boundary_warning:
        warnings.append(boundary_warning)

    if verbose:
        print(f"\n  [search] Complete - {n_tested} circles, {n_valid} valid, best FoS = {best_fos:.4f}")

    return SearchResult(
        critical_circle=best_circle,
        fos_min=best_fos,
        best_fos_result=best_fos_result,
        fos_grid=fos_grid,
        cx_values=cx_vals,
        cy_values=cy_vals,
        r_values=r_vals,
        cx_range=(cx_lo, cx_hi),
        cy_range=(cy_lo, cy_hi),
        r_range=(r_lo, r_hi),
        n_circles_tested=n_tested,
        n_valid=n_valid,
        method=f"Grid + chord refinement ({n_cx}x{n_cy}x{n_r})",
        ru=ru,
        warnings=warnings,
        search_zone=resolved_zone,
        search_diagnostics=diagnostics,
        boundary_warning=boundary_warning,
        crack=crack if best_crack_x is not None else None,
        crack_x=best_crack_x,
    )


def refine_search(
    result: SearchResult,
    slope: SlopeGeometry,
    soil: "Soil | None" = None,
    zoom: float = 0.3,
    n_cx: int = 12,
    n_cy: int = 12,
    n_r: int = 6,
    num_slices: int = 20,
    verbose: bool = False,
    stratigraphy: "Stratigraphy | None" = None,
    phreatic_surface: "PhreaticSurface | None" = None,
    surcharge_kpa: float = 0.0,
    surcharge_x_start: float | None = None,
    surcharge_x_end: float | None = None,
    kh: float = 0.0,
    kv: float = 0.0,
    crack: TensionCrack | None = None,
) -> SearchResult:
    """Refine a coarse grid result by zooming in around the critical circle."""
    if not (0.0 < zoom <= 1.0):
        raise ValueError(f"zoom must be in (0, 1], got {zoom}")

    cx_best = result.critical_circle.cx
    cy_best = result.critical_circle.cy
    r_best = result.critical_circle.r

    cx_span = (result.cx_range[1] - result.cx_range[0]) * zoom
    cy_span = (result.cy_range[1] - result.cy_range[0]) * zoom
    r_span = (result.r_range[1] - result.r_range[0]) * zoom

    return grid_search(
        slope=slope,
        soil=soil,
        ru=result.ru,
        search_zone={"model_floor": result.search_zone.get("model_floor")},
        cx_range=(cx_best - cx_span, cx_best + cx_span),
        cy_range=(cy_best - cy_span, cy_best + cy_span),
        r_range=(max(0.1, r_best - r_span), r_best + r_span),
        n_cx=n_cx,
        n_cy=n_cy,
        n_r=n_r,
        num_slices=num_slices,
        verbose=verbose,
        stratigraphy=stratigraphy,
        phreatic_surface=phreatic_surface,
        surcharge_kpa=surcharge_kpa,
        surcharge_x_start=surcharge_x_start,
        surcharge_x_end=surcharge_x_end,
        kh=kh,
        kv=kv,
        crack=crack,
    )

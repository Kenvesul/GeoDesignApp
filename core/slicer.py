"""
slicer.py – Vertical slice geometry for the Method of Slices.

Divides a sliding mass (bounded above by the slope surface and below by a
trial slip circle) into N vertical slices. Slice properties feed directly
into limit-equilibrium engines (Bishop, Spencer, Janbu).

Supports both homogeneous (single Soil) and multi-layer (Stratigraphy) soil
assignment. The Stratigraphy path queries the soil at the slice BASE depth,
consistent with the failure surface materialising within that soil layer.

Reference: USACE EM 1110-2-1902, Appendix F.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from models.geometry import SlipCircle, SlipPolyline, SlopeGeometry, TensionCrack
from models.soil import Soil

if TYPE_CHECKING:
    from models.stratigraphy import Stratigraphy
    from core.seepage import PhreaticSurface

GAMMA_W = 9.81   # kN/m³, water standing in a tension crack
ON_BOUNDARY = 1e-7   # m. A straight base this close below a layer boundary lies in the upper layer


# ---------------------------------------------------------------------------
# Slice data class
# ---------------------------------------------------------------------------

class Slice:
    """A single vertical slice of the sliding mass."""

    def __init__(
        self,
        x_mid: float,
        width: float,
        height_top: float,
        height_bottom: float,
        soil: Soil,
    ):
        """
        :param x_mid:         Horizontal centre of the slice (m).
        :param width:         Slice width b (m).
        :param height_top:    y-elevation of the ground surface at x_mid (m).
        :param height_bottom: y-elevation of the slip circle at x_mid (m).
        :param soil:          Soil object occupying this slice.
        """
        self.x      = x_mid
        self.b      = width
        self.h_top  = height_top
        self.h_bot  = height_bottom
        self.height = height_top - height_bottom   # h ≥ 0 guaranteed by caller

        # Weight: W = γ · b · h  (kN per metre run)
        self.weight_soil = soil.gamma * self.b * self.height
        self.weight_surcharge = 0.0
        self.weight = self.weight_soil
        self.surface_surcharge = 0.0
        self.layer_segments: list[dict] = [
            {
                "soil_name": soil.name,
                "height": self.height,
                "gamma": soil.gamma,
                "weight": self.weight_soil,
            }
        ]

        # Base inclination α (radians) – set by create_slices
        self.alpha  = 0.0
        self.inertia_arm = None
        # Water in a tension crack, on the uphill slice only: force and arm / radius
        self.thrust = 0.0
        self.thrust_arm = 0.0
        # Non-circular surfaces: arms of V, base normal and base shear / length scale
        self.arms: tuple[float, float, float] | None = None
        self.soil   = soil

        # Per-slice pore pressure u (kPa) at the slip surface.
        # Set by create_slices when a PhreaticSurface is provided.
        # None means "use scalar ru in the LE engine" (backward-compatible).
        # Reference: Bishop & Morgenstern (1960).
        self.u: float | None = None

    def __repr__(self) -> str:
        return (f"Slice(x={self.x:.2f}m, b={self.b:.2f}m, "
                f"h={self.height:.2f}m, W={self.weight:.1f}kN, "
                f"α={math.degrees(self.alpha):.1f}°)")


# ---------------------------------------------------------------------------
# Intersection helper
# ---------------------------------------------------------------------------

def closed_arcs(slope: SlopeGeometry, circle: SlipCircle) -> list[tuple[float, float]]:
    """Intersect each terrain segment with the lower semicircle.

    Adjacent roots delimit separate masses. A model edge is never a root
    unless it actually lies on the circle. Retain tangencies at vertices.
    """
    roots = []
    eps = 1e-9 * max(1.0, circle.r)
    for (x, y), (end, top) in zip(slope.points, slope.points[1:]):
        dx, dy = end-x, top-y
        length = math.hypot(dx, dy)
        tx, ty = dx/length, dy/length
        along = (circle.cx-x)*tx + (circle.cy-y)*ty
        normal = (circle.cy-y)*tx - (circle.cx-x)*ty
        delta = circle.r**2 - normal**2
        if delta < -1e-12 * circle.r**2:
            continue
        half = math.sqrt(delta) if delta > 1e-12 * circle.r**2 else 0.0
        for distance in (along-half, along+half):
            if -eps <= distance <= length+eps and y+distance*ty <= circle.cy+eps:
                at = min(end, max(x, x+distance*tx))
                if not roots or at-roots[-1] > eps:
                    roots.append(at)
    spans = []
    for a, b in zip(roots, roots[1:]):
        mid = (a+b)/2
        base = circle.get_y_at_x(mid)
        if base is not None and slope.get_y_at_x(mid) > base+eps:
            spans.append((a, b))
    return spans


def _find_circle_slope_intersections(slope: SlopeGeometry, circle: SlipCircle):
    spans = closed_arcs(slope, circle)
    if circle.span is not None:
        for span in spans:
            if all(math.isclose(x, y, rel_tol=0, abs_tol=1e-7) for x, y in zip(span, circle.span)):
                return span
        return None
    # Standalone circle calls select the largest elevation change. Grid
    # search evaluates every disconnected arc and records its chosen span.
    return max(spans, default=None,
               key=lambda p: abs(slope.get_y_at_x(p[0])-slope.get_y_at_x(p[1])))


def _slides_right(slope: SlopeGeometry) -> bool:
    return slope.points[0][1] > slope.points[-1][1]


def crack_station(slope: SlopeGeometry, circle: SlipCircle, span: tuple[float, float],
                  crack: TensionCrack | None) -> float | None:
    """x where an arc meets the bottom of a tension crack, or None.

    The arc leaves the crack zone where it is crack.depth below ground. That
    must be on its uphill part, where the base still dips downslope. A shallower
    arc never reaches the crack bottom and is analysed without a crack.
    """
    if crack is None:
        return None
    lowered = SlopeGeometry([(x, y - crack.depth) for x, y in slope.points])
    right = _slides_right(slope)
    ends = [arc[0] if right else arc[1] for arc in closed_arcs(lowered, circle)
            if span[0] - 1e-9 <= arc[0] and arc[1] <= span[1] + 1e-9]
    if not ends:
        return None
    x = min(ends) if right else max(ends)
    return x if (x < circle.cx if right else x > circle.cx) else None


def _default_crest_interval(slope: SlopeGeometry) -> tuple[float, float] | None:
    """
    Return the horizontal crest segment used for a default crest surcharge.

    The default surcharge footprint is the highest horizontal segment of the
    slope profile. If multiple contiguous segments share the same crest level,
    the interval spans the full combined crest width.
    """
    y_max = max(y for _, y in slope.points)
    crest_segments: list[tuple[float, float]] = []

    for (x1, y1), (x2, y2) in zip(slope.points[:-1], slope.points[1:]):
        if abs(y1 - y_max) < 1e-9 and abs(y2 - y_max) < 1e-9:
            crest_segments.append((min(x1, x2), max(x1, x2)))

    if any(a[1] != b[0] for a, b in zip(crest_segments, crest_segments[1:])):
        raise ValueError('Multiple disconnected crests: specify a surcharge footprint.')
    if not crest_segments:
        return None

    return (
        min(seg[0] for seg in crest_segments),
        max(seg[1] for seg in crest_segments),
    )


def _resolve_surcharge_interval(
    slope: SlopeGeometry,
    surcharge_kpa: float,
    surcharge_x_start: float | None,
    surcharge_x_end: float | None,
) -> tuple[float, float] | None:
    """Resolve the surcharge footprint along the slope surface projection."""
    if surcharge_kpa <= 0.0:
        return None

    if surcharge_x_start is None and surcharge_x_end is None:
        interval = _default_crest_interval(slope)
        if interval is None:
            raise ValueError(
                "A surcharge was provided, but the slope has no horizontal crest "
                "segment to apply the default surcharge footprint."
            )
        return interval

    if surcharge_x_start is None or surcharge_x_end is None:
        raise ValueError(
            "Provide both surcharge_x_start and surcharge_x_end, or omit both "
            "to load the full horizontal crest segment."
        )

    x_start = float(surcharge_x_start)
    x_end = float(surcharge_x_end)
    if not math.isfinite(x_start) or not math.isfinite(x_end):
        raise ValueError("Surcharge footprint must be finite.")
    if x_end <= x_start:
        raise ValueError(
            f"surcharge_x_end ({x_end}) must be > surcharge_x_start ({x_start})."
        )
    return x_start, x_end


def _integrate_layer_weight(
    stratigraphy: "Stratigraphy",
    *,
    y_top_reference: float,
    y_surface: float,
    y_base: float,
    width: float,
) -> tuple[float, list[dict]]:
    """
    Integrate a vertical slice's self-weight through all layers it crosses.

    Strength is still taken from the soil at the slip-surface base. This
    helper only handles the overlying weight, which must include every layer
    between the local ground surface and the trial circle.
    """
    z_surface = max(0.0, y_top_reference - y_surface)
    z_base = max(z_surface, y_top_reference - y_base)
    if z_base <= z_surface:
        return 0.0, []

    total_weight = 0.0
    segments: list[dict] = []
    previous_bottom = 0.0

    for layer in stratigraphy.layers:
        layer_top = previous_bottom
        layer_bottom = layer.depth_bottom
        segment_top = max(z_surface, layer_top)
        segment_bottom = min(z_base, layer_bottom)

        if segment_bottom > segment_top:
            height = segment_bottom - segment_top
            weight = layer.soil.gamma * width * height
            total_weight += weight
            segments.append(
                {
                    "soil_name": layer.soil.name,
                    "height": height,
                    "gamma": layer.soil.gamma,
                    "weight": weight,
                }
            )

        previous_bottom = layer_bottom
        if segment_bottom >= z_base:
            break

    return total_weight, segments


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def create_slices(
    slope: SlopeGeometry,
    circle: SlipCircle | SlipPolyline,
    soil: "Soil | None" = None,
    num_slices: int = 10,
    stratigraphy: "Stratigraphy | None" = None,
    phreatic_surface: "PhreaticSurface | None" = None,
    surcharge_kpa: float = 0.0,
    surcharge_x_start: float | None = None,
    surcharge_x_end: float | None = None,
    crack: TensionCrack | None = None,
) -> list[Slice]:
    """
    Divide the mass above a slip surface into at least num_slices columns. Extra edges at
    changes in load, terrain, water line and layer crossings prevent narrow
    regions being lost to midpoint sampling. Base soil supplies strength.

    :param slope:        Ground surface geometry.
    :param circle:       Trial slip circle, or a polyline for a non-circular surface.
    :param soil:         Uniform Soil (use this OR stratigraphy, not both).
    :param num_slices:   Number of slices N (recommend 10–20).
    :param stratigraphy: Multi-layer Stratigraphy (optional; overrides soil).
    :param surcharge_kpa: Uniform vertical surcharge applied at the ground
                          surface over the crest interval (kPa).
    :param surcharge_x_start: Start x-coordinate of the surcharge footprint.
    :param surcharge_x_end:   End x-coordinate of the surcharge footprint.
    :param crack:        Tension crack at the uphill end (optional). A polyline
                         must already start at the bottom of the crack.
    :return:             List of Slice objects, ordered left to right.
    :raises ValueError:  If neither soil nor stratigraphy is supplied, or if
                         no valid sliding mass is found.
    """
    if stratigraphy is None and soil is None:
        raise ValueError(
            "Provide either a 'soil' (uniform) or 'stratigraphy' (multi-layer)."
        )
    if num_slices < 1:
        raise ValueError("num_slices must be ≥ 1")
    if not math.isfinite(surcharge_kpa) or surcharge_kpa < 0.0:
        raise ValueError(f"surcharge_kpa must be >= 0, got {surcharge_kpa}")

    polyline = isinstance(circle, SlipPolyline)
    bounds = circle.span if polyline else _find_circle_slope_intersections(slope, circle)
    if bounds is None:
        raise ValueError(
            "No valid sliding mass found: the slip circle does not intersect "
            "the slope surface within the defined geometry."
        )

    x_start, x_end = bounds
    right_slide = _slides_right(slope)
    cracked = polyline and crack is not None
    if not polyline:
        x_crack = crack_station(slope, circle, bounds, crack)
        if x_crack is not None:
            cracked = True
            x_start, x_end = (x_crack, x_end) if right_slide else (x_start, x_crack)
    slice_width     = (x_end - x_start) / num_slices
    slices: list[Slice] = []
    surcharge_interval = _resolve_surcharge_interval(
        slope,
        surcharge_kpa=surcharge_kpa,
        surcharge_x_start=surcharge_x_start,
        surcharge_x_end=surcharge_x_end,
    )

    crest = max(y for _, y in slope.points)
    cuts = {x_start + i*slice_width for i in range(1, num_slices)}
    cuts.update(x for x, _ in slope.points)
    if surcharge_interval:
        cuts.update(surcharge_interval)
    if phreatic_surface is not None:
        cuts.update(x for x, _ in phreatic_surface.points)
    if polyline:
        cuts.update(x for x, _ in circle.points)
    if stratigraphy is not None:
        for depth in stratigraphy.layer_boundaries()[1:]:
            level = crest-depth
            if polyline:
                for (x, y), (x2, y2) in zip(circle.points, circle.points[1:]):
                    if min(y, y2) < level < max(y, y2):
                        cuts.add(x+(x2-x)*(level-y)/(y2-y))
            else:
                dy = circle.cy-level
                if math.isclose(dy, circle.r, rel_tol=1e-13, abs_tol=1e-12):
                    # Tangency has a single root, not two roundoff-width slivers.
                    cuts.add(circle.cx)
                elif 0 <= dy < circle.r:
                    dx = math.sqrt((circle.r-dy)*(circle.r+dy))
                    cuts.update((circle.cx-dx, circle.cx+dx))
            for (x, y), (x2, y2) in zip(slope.points, slope.points[1:]):
                if min(y, y2) < level < max(y, y2):
                    cuts.add(x+(x2-x)*(level-y)/(y2-y))

    direction = 1 if right_slide else -1
    if polyline:
        # Moments are taken about a point above the middle of the surface
        centre = ((x_start+x_end)/2, crest + (x_end-x_start)/2)
        radius = x_end - x_start
    edges = [x_start, *sorted(x for x in cuts if x_start < x < x_end), x_end]
    for left, right in zip(edges, edges[1:]):
        slice_width = right-left
        if slice_width <= 1e-12*(x_end-x_start):
            continue
        x_mid = (left+right)/2
        y_surf = slope.get_y_at_x(x_mid)
        y_circ = circle.get_y_at_x(x_mid)

        if y_surf is None or y_circ is None or y_surf <= y_circ:
            raise ValueError("Slice outside the closed sliding mass.")
        if stratigraphy is not None:
            z_base = max(0.0, crest - y_circ - (ON_BOUNDARY if polyline else 0.0))
            slice_soil = stratigraphy.get_soil_at_depth(z_base)
        else:
            slice_soil = soil  # type: ignore[assignment]

        s = Slice(x_mid, slice_width, y_surf, y_circ, slice_soil)

        if stratigraphy is not None:
            s.weight_soil, s.layer_segments = _integrate_layer_weight(
                stratigraphy,
                y_top_reference=crest,
                y_surface=y_surf,
                y_base=y_circ,
                width=s.b,
            )
            s.weight = s.weight_soil

        if surcharge_interval is not None:
            start, end = surcharge_interval
            s.weight_surcharge = surcharge_kpa * max(0.0, min(right, end)-max(left, start))
            s.surface_surcharge = s.weight_surcharge
            s.weight += s.weight_surcharge

        if polyline:
            drop = circle.get_y_at_x(left) - circle.get_y_at_x(right)
            s.alpha = math.atan2(direction * drop, right - left)
            x_arm = direction * (centre[0] - x_mid) / radius    # positive uphill of the centre
            y_arm = (centre[1] - y_circ) / radius
            sn, cs = math.sin(s.alpha), math.cos(s.alpha)
            s.arms = (x_arm, x_arm*cs - y_arm*sn, x_arm*sn + y_arm*cs)
            top, scale = centre[1], radius
        else:
            # Base angle α from circle geometry
            dx      = x_mid - circle.cx
            dy      = circle.cy - y_circ          # always > 0 for lower arc
            s.alpha = math.atan2(-direction * dx, dy)
            top, scale = circle.cy, circle.r
        # Moment arm of horizontal inertia / radius, not the base ordinate.
        z = y_surf
        first_moment = 0.0
        for segment in s.layer_segments:
            first_moment += segment["weight"] * (z - segment["height"]/2)
            z -= segment["height"]
        s.inertia_arm = (top - first_moment/s.weight_soil) / scale

        # ── Per-slice pore pressure (Sprint 9) ────────────────────────────
        # If a PhreaticSurface is provided, compute u at the slip circle base.
        # u = γ_w × max(0, y_ph(x_mid) − y_circ)
        # Reference: Bishop & Morgenstern (1960).
        if phreatic_surface is not None:
            s.u = phreatic_surface.u_at(x_mid, y_circ)

        slices.append(s)

    if cracked and crack.water > 0:
        x_crack = x_start if right_slide else x_end
        end = slices[0 if right_slide else -1]
        end.thrust = GAMMA_W * crack.water**2 / 2
        end.thrust_arm = (top - circle.get_y_at_x(x_crack) - crack.water/3) / scale
    return slices

"""
slicer.py – Vertical slice geometry for the Method of Slices.

Divides a sliding mass (bounded above by the slope surface and below by a
trial slip circle) into N vertical slices. Slice properties feed directly
into limit-equilibrium engines (Bishop, Spencer, Janbu).

Supports both homogeneous (single Soil) and multi-layer (Stratigraphy) soil
assignment. The Stratigraphy path queries the soil at the slice BASE depth,
consistent with the failure surface materialising within that soil layer.

Reference:
    Craig's Soil Mechanics, 9th ed., Chapter 9 — Method of Slices.
    Craig §9.4 — layered slope stability (multi-layer soil assignment).
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from models.geometry import SlopeGeometry, SlipCircle
from models.soil import Soil

if TYPE_CHECKING:
    from models.stratigraphy import Stratigraphy
    from core.seepage import PhreaticSurface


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

def _find_circle_slope_intersections(
    slope: SlopeGeometry,
    circle: SlipCircle,
    n_scan: int = 2000,
) -> tuple[float, float] | None:
    """
    Numerically locates the x-range where the slip circle lies BELOW the
    ground surface (i.e., where a valid sliding mass exists).

    Strategy: scan the circle's horizontal extent and detect sign changes of
        f(x) = y_surface(x) − y_circle(x)
    The slip mass exists where f(x) > 0.

    :param slope:   SlopeGeometry instance.
    :param circle:  SlipCircle instance.
    :param n_scan:  Number of scan points (higher → more accurate).
    :return:        (x_start, x_end) of the valid mass, or None if not found.
    """
    # Scan within the overlap of circle and slope extents
    x_lo = max(circle.x_left,  slope.x_min)
    x_hi = min(circle.x_right, slope.x_max)

    if x_lo >= x_hi:
        return None

    dx    = (x_hi - x_lo) / n_scan
    x_arr = [x_lo + i * dx for i in range(n_scan + 1)]

    def gap(x: float) -> float | None:
        y_s = slope.get_y_at_x(x)
        y_c = circle.get_y_at_x(x)
        if y_s is None or y_c is None:
            return None
        return y_s - y_c

    # Find leftmost entry (gap transitions from ≤0 to >0)
    x_start = x_end = None
    prev = gap(x_arr[0])

    # Edge case: sliding mass begins exactly at the scan boundary
    if prev is not None and prev > 0:
        x_start = x_arr[0]

    for x in x_arr[1:]:
        curr = gap(x)
        if curr is None:
            prev = curr
            continue
        if prev is not None:
            if prev <= 0 and curr > 0:          # entering the mass
                x_start = x
            elif prev > 0 and curr <= 0:        # leaving the mass
                x_end = x
        prev = curr

    # Handle case where scan ends while still inside the mass
    if x_start is not None and x_end is None:
        x_end = x_arr[-1]

    if x_start is None or x_end is None or x_start >= x_end:
        return None

    return x_start, x_end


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
    circle: SlipCircle,
    soil: "Soil | None" = None,
    num_slices: int = 10,
    stratigraphy: "Stratigraphy | None" = None,
    phreatic_surface: "PhreaticSurface | None" = None,
    surcharge_kpa: float = 0.0,
    surcharge_x_start: float | None = None,
    surcharge_x_end: float | None = None,
) -> list[Slice]:
    """
    Divides the sliding mass into *num_slices* vertical slices.

    Supports two soil assignment modes:

    1. **Homogeneous** (original behaviour, backward-compatible):
       Pass a single ``soil`` object.  Every slice gets the same Soil.

    2. **Multi-layer** (Sprint 3 — Craig §9.4 layered slopes):
       Pass a ``Stratigraphy`` object.  Each slice queries the Stratigraphy
       for the soil at the *base* mid-depth of the slice
       (y_ground − y_circle) / 2 below the ground surface.
       This is consistent with standard practice where strength parameters
       are assigned to the material at the failure surface.

    The base angle α of each slice is derived from the circle geometry:
        tan(alpha) = direction * (cx - x_mid) / (cy - y_circle)
    A positive α means the base dips in the direction of sliding.

    Reference (multi-layer):
        Craig §9.4 — layered slope stability; soil assigned at slice base.

    :param slope:        Ground surface geometry.
    :param circle:       Trial slip circle.
    :param soil:         Uniform Soil (use this OR stratigraphy, not both).
    :param num_slices:   Number of slices N (recommend 10–20).
    :param stratigraphy: Multi-layer Stratigraphy (optional; overrides soil).
    :param surcharge_kpa: Uniform vertical surcharge applied at the ground
                          surface over the crest interval (kPa).
    :param surcharge_x_start: Start x-coordinate of the surcharge footprint.
    :param surcharge_x_end:   End x-coordinate of the surcharge footprint.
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
    if surcharge_kpa < 0.0:
        raise ValueError(f"surcharge_kpa must be >= 0, got {surcharge_kpa}")

    bounds = _find_circle_slope_intersections(slope, circle)
    if bounds is None:
        raise ValueError(
            "No valid sliding mass found: the slip circle does not intersect "
            "the slope surface within the defined geometry."
        )

    x_start, x_end = bounds
    slice_width     = (x_end - x_start) / num_slices
    slices: list[Slice] = []
    surcharge_interval = _resolve_surcharge_interval(
        slope,
        surcharge_kpa=surcharge_kpa,
        surcharge_x_start=surcharge_x_start,
        surcharge_x_end=surcharge_x_end,
    )

    direction = 1 if slope.points[0][1] > slope.points[-1][1] else -1
    for i in range(num_slices):
        x_mid  = x_start + (i + 0.5) * slice_width
        y_surf = slope.get_y_at_x(x_mid)
        y_circ = circle.get_y_at_x(x_mid)

        # Both coordinates must exist and surface must be above the circle
        if y_surf is None or y_circ is None or y_surf <= y_circ:
            continue

        # ── Soil assignment ────────────────────────────────────────────────
        y_top_reference = max(p[1] for p in slope.points)
        if stratigraphy is not None:
            # Depth of slice base below the ground surface at x_mid.
            # The reference surface is the top-of-slope y at this x.
            # We use the TOP of the slope profile as z=0 (the highest point).
            z_base = max(0.0, y_top_reference - y_circ)   # depth to slip circle base
            slice_soil = stratigraphy.get_soil_at_depth(z_base)
        else:
            slice_soil = soil  # type: ignore[assignment]

        s = Slice(x_mid, slice_width, y_surf, y_circ, slice_soil)

        if stratigraphy is not None:
            s.weight_soil, s.layer_segments = _integrate_layer_weight(
                stratigraphy,
                y_top_reference=y_top_reference,
                y_surface=y_surf,
                y_base=y_circ,
                width=s.b,
            )
            s.weight = s.weight_soil

        if surcharge_interval is not None:
            load_x_start, load_x_end = surcharge_interval
            if load_x_start <= x_mid <= load_x_end:
                s.weight_surcharge = surcharge_kpa * s.b
                s.surface_surcharge = s.weight_surcharge
                s.weight += s.weight_surcharge

        # Base angle α from circle geometry
        dx      = x_mid - circle.cx
        dy      = circle.cy - y_circ          # always > 0 for lower arc
        s.alpha = math.atan2(-direction * dx, dy)
        # Moment arm of horizontal inertia / radius, not the base ordinate.
        s.inertia_arm = (circle.cy - (y_circ + y_surf) / 2) / circle.r

        # ── Per-slice pore pressure (Sprint 9) ────────────────────────────
        # If a PhreaticSurface is provided, compute u at the slip circle base.
        # u = γ_w × max(0, y_ph(x_mid) − y_circ)
        # Reference: Bishop & Morgenstern (1960).
        if phreatic_surface is not None:
            s.u = phreatic_surface.u_at(x_mid, y_circ)

        slices.append(s)

    return slices

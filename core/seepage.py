"""
seepage.py — Pore pressure from a phreatic surface.

PhreaticSurface is a piecewise-linear phreatic line given by (x, y) points.
At a point (x, z_base) in the slope the pore pressure is
    u(x, z)  = γ_w × max(0,  y_ph(x) − z_base)   [kPa]
where y_ph(x) is the interpolated phreatic elevation. The slope methods use it
for every slice.

Reference:
    Bishop, A.W. & Morgenstern, N.R. (1960). Stability coefficients
    for earth slopes. Géotechnique 10(4), 129–150.

Nomenclature:
    u         : pore water pressure at a point (kPa).
    r_u       : dimensionless pore pressure ratio = u / (γ·h).
    γ_w       : unit weight of water (kN/m³);  default 9.81.
    γ         : bulk unit weight of soil (kN/m³).
    h_soil    : height of soil above the point of interest (m).
    h_w       : height of water above the point (phreatic head, m).

Sign conventions:
    y (elevation) increases upward.
    x increases in the downstream direction.

Units:
    Lengths (m), pressures (kPa), unit weights (kN/m³).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# ── Constants ────────────────────────────────────────────────────────────────

GAMMA_W: float = 9.81   # Unit weight of water (kN/m³)


# ============================================================
#  Primitive pore-pressure functions
# ============================================================

def pore_pressure_from_phreatic(
    phreatic_y : float,
    base_y     : float,
    gamma_w    : float = GAMMA_W,
) -> float:
    """
    Pore pressure at a point from phreatic surface elevation.

    u = γ_w × max(0, y_ph − y_base)

    Tension (phreatic surface below the point) is clamped to zero;
    negative pore pressures are not modelled here.

    Reference:
        Bishop & Morgenstern (1960), eq. (1).
        Craig §9.2 (pore pressure on a slip surface).

    :param phreatic_y : Elevation of phreatic surface (m).
    :param base_y     : Elevation of the point (e.g. slip circle base) (m).
    :param gamma_w    : Unit weight of water (kN/m³).  Default 9.81.
    :return: Pore pressure u (kPa).  Always ≥ 0.
    """
    if gamma_w <= 0.0:
        raise ValueError(f"gamma_w must be > 0, got {gamma_w}")
    h_w = max(0.0, phreatic_y - base_y)
    return gamma_w * h_w


# ============================================================
#  PhreaticSurface
# ============================================================

@dataclass
class PhreaticSurface:
    """
    Piecewise-linear phreatic surface defined by (x, y) co-ordinates.

    The surface is linearly interpolated between nodes.  Outside the
    defined range, the surface is extrapolated as horizontal (clipped
    to the nearest boundary value) — this is conservative for pore
    pressure (overestimates u outside the data range).

    Attributes
    ----------
    points   : List of (x, y) tuples defining the surface.
               Must have ≥ 2 nodes, x values strictly increasing.
    gamma_w  : Unit weight of water (kN/m³).  Default 9.81.

    Methods
    -------
    y_at(x)                       → phreatic elevation at x (m)
    u_at(x, base_y)               → pore pressure at (x, base_y) (kPa)

    Reference:
        Bishop & Morgenstern (1960). Stability coefficients for earth
        slopes. Géotechnique 10(4), 129–150.
    """

    points  : list   # list of (float, float) — (x, y) in metres
    gamma_w : float = GAMMA_W

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise ValueError(
                f"PhreaticSurface requires ≥ 2 points, got {len(self.points)}"
            )
        if not all(math.isfinite(x) and math.isfinite(y) for x, y in self.points):
            raise ValueError("Phreatic surface coordinates must be finite.")
        xs = [p[0] for p in self.points]
        for i in range(len(xs) - 1):
            if xs[i + 1] <= xs[i]:
                raise ValueError(
                    f"PhreaticSurface x-values must be strictly increasing; "
                    f"got {xs[i]:.4f} then {xs[i+1]:.4f} at index {i}"
                )
        if not math.isfinite(self.gamma_w) or self.gamma_w <= 0.0:
            raise ValueError(f"gamma_w must be > 0, got {self.gamma_w}")

    # ── Geometry ─────────────────────────────────────────────────────────

    @property
    def x_min(self) -> float:
        return self.points[0][0]

    @property
    def x_max(self) -> float:
        return self.points[-1][0]

    def y_at(self, x: float) -> float:
        """
        Interpolate phreatic elevation at position x (m).

        Outside the defined range the surface is extrapolated as constant
        (horizontal extension from the nearest boundary node).

        :param x: Horizontal position (m).
        :return:  Phreatic elevation y (m).
        """
        pts = self.points
        # Clamp x to defined range (conservative horizontal extension)
        if x <= pts[0][0]:
            return pts[0][1]
        if x >= pts[-1][0]:
            return pts[-1][1]
        # Linear interpolation in the interval containing x
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            if x0 <= x <= x1:
                t = (x - x0) / (x1 - x0)
                return y0 + t * (y1 - y0)
        # Should never reach here (covered by clamp above)
        return pts[-1][1]  # pragma: no cover

    # ── Pore pressure ─────────────────────────────────────────────────────

    def u_at(self, x: float, base_y: float) -> float:
        """
        Pore water pressure at position (x, base_y).

        u = γ_w × max(0,  y_ph(x) − base_y)

        Reference:
            Bishop & Morgenstern (1960), eq. (1).

        :param x      : Horizontal position (m).
        :param base_y : Elevation of the point (m) — e.g. slip circle base.
        :return: Pore pressure u (kPa).  Always ≥ 0.
        """
        return pore_pressure_from_phreatic(self.y_at(x), base_y, self.gamma_w)

    # ── Representation ───────────────────────────────────────────────────

    def __repr__(self) -> str:
        return (
            f"PhreaticSurface({len(self.points)} nodes, "
            f"x=[{self.x_min:.2f}, {self.x_max:.2f}] m, "
            f"y=[{self.points[0][1]:.2f}, {self.points[-1][1]:.2f}] m)"
        )

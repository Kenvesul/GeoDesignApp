"""Pore pressure from a phreatic surface (core/seepage.py): u = γ_w × max(0, y_ph − y_base), hand calculations."""
import pytest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.seepage import (
    pore_pressure_from_phreatic,
    PhreaticSurface,
)

TOL_PCT = 0.01   # 0.01 % for analytical formula tests


# ── Helper ───────────────────────────────────────────────────────────────────
def _check(label, got, exp, tol_pct=TOL_PCT):
    err = abs(got - exp) / max(abs(exp), 1e-12) * 100.0
    ok  = err <= tol_pct
    assert ok, f"FAIL {label}: expected {exp}, got {got} ({err:.4f}% > {tol_pct}%)"


# ============================================================
#  Primitive functions
# ============================================================

def test_pore_pressure_standard():
    """
    Pore pressure from phreatic elevation above base point.

    u = γ_w × (y_ph − y_base)

    Case 1: y_ph=5m, y_base=3m → hw=2m → u=9.81×2=19.62 kPa
    Case 2: y_ph=8m, y_base=2m → hw=6m → u=9.81×6=58.86 kPa

    Reference: Bishop & Morgenstern (1960), eq. (1); Craig §9.2.
    """
    _check("u (y_ph=5, base=3)",  pore_pressure_from_phreatic(5.0, 3.0), 9.81 * 2.0)
    _check("u (y_ph=8, base=2)",  pore_pressure_from_phreatic(8.0, 2.0), 9.81 * 6.0)
    _check("u (y_ph=10, base=0)", pore_pressure_from_phreatic(10.0, 0.0), 9.81 * 10.0)


def test_pore_pressure_tension_clamped():
    """
    Below phreatic surface: tension pore pressure clamped to zero.

    Negative pore pressure (capillary suction) is not modelled in EC7
    stability analysis.  u is always ≥ 0.

    Reference: Craig §9.2 — negative pore pressures neglected.
    """
    _check("u=0 (base > phreatic, tight)",  pore_pressure_from_phreatic(5.0, 7.0),   0.0)
    _check("u=0 (base == phreatic)",         pore_pressure_from_phreatic(5.0, 5.0),   0.0)
    _check("u=0 (base >> phreatic)",         pore_pressure_from_phreatic(0.0, 100.0), 0.0)


def test_pore_pressure_custom_gamma_w():
    """Custom γ_w applied correctly (e.g. 10.0 kN/m³ for simplified calculation)."""
    u = pore_pressure_from_phreatic(5.0, 3.0, gamma_w=10.0)
    _check("u (γ_w=10, hw=2)", u, 20.0)


# ============================================================
#  PhreaticSurface
# ============================================================

def test_phreatic_surface_interpolation():
    """
    Piecewise linear interpolation on PhreaticSurface.

    Points: (0,10), (10,8), (20,5).
        y(0)  = 10.0
        y(5)  = 10 + (8−10)×5/10  = 9.0
        y(10) = 8.0
        y(15) = 8  + (5−8)×5/10   = 6.5
        y(20) = 5.0

    Reference: Craig §9.2 (phreatic line as input to slice method).
    """
    ps = PhreaticSurface([(0.0, 10.0), (10.0, 8.0), (20.0, 5.0)])
    cases = [(0.0, 10.0), (5.0, 9.0), (10.0, 8.0), (15.0, 6.5), (20.0, 5.0)]
    for x, exp in cases:
        _check(f"y({x})", ps.y_at(x), exp)


def test_phreatic_surface_extrapolation():
    """
    Outside range: y_at is clamped to nearest boundary (horizontal extension).

    Conservative: assumes phreatic surface does not rise beyond known points.
    """
    ps = PhreaticSurface([(2.0, 5.0), (8.0, 3.0)])
    _check("y(x < x_min) = y at x_min", ps.y_at(-5.0), 5.0)
    _check("y(x > x_max) = y at x_max", ps.y_at(50.0), 3.0)


def test_phreatic_surface_u_at():
    """
    u_at computes pore pressure at (x, base_y).

    Using points (0,10),(10,8),(20,5):
        y(5) = 9.0 → u(x=5, base=7) = 9.81 × (9−7) = 19.62 kPa
        y(5) = 9.0 → u(x=5, base=12) = 0  (base above phreatic)

    Reference: Bishop & Morgenstern (1960), eq. (1).
    """
    ps = PhreaticSurface([(0.0, 10.0), (10.0, 8.0), (20.0, 5.0)])
    _check("u(x=5, base=7)",  ps.u_at(5.0, 7.0),  9.81 * 2.0)
    _check("u(x=5, base=12)", ps.u_at(5.0, 12.0), 0.0)
    _check("u(x=10, base=0)", ps.u_at(10.0, 0.0), 9.81 * 8.0)


def test_phreatic_surface_repr():
    """PhreaticSurface repr is informative."""
    ps = PhreaticSurface([(0.0, 5.0), (10.0, 3.0), (20.0, 1.0)])
    r = repr(ps)
    assert "3 nodes" in r
    assert "x=[" in r


def test_phreatic_surface_validation():
    """PhreaticSurface raises ValueError on invalid inputs."""
    # Only one point
    with pytest.raises(ValueError):
        PhreaticSurface([(0.0, 5.0)])
    # Non-increasing x
    with pytest.raises(ValueError):
        PhreaticSurface([(0.0, 5.0), (10.0, 3.0), (8.0, 2.0)])
    # gamma_w <= 0
    with pytest.raises(ValueError):
        PhreaticSurface([(0.0, 5.0), (10.0, 3.0)], gamma_w=0.0)


# ============================================================
#  Physics / monotonicity checks
# ============================================================

def test_phreatic_surface_u_decreases_with_depth():
    """
    u decreases as base_y increases (point approaches phreatic surface).
    u=0 once base_y ≥ phreatic elevation.
    """
    ps = PhreaticSurface([(0.0, 10.0), (20.0, 10.0)])  # flat at y=10
    prev_u = 9999.0
    for base_y in [0.0, 2.0, 5.0, 8.0, 10.0, 12.0]:
        u = ps.u_at(5.0, base_y)
        assert u <= prev_u + 1e-9
        prev_u = u


# ============================================================
#  Invalid input validation
# ============================================================

def test_invalid_primitive_inputs():
    """Primitive functions raise ValueError for invalid inputs."""
    # pore_pressure: gamma_w <= 0
    with pytest.raises(ValueError):
        pore_pressure_from_phreatic(5.0, 3.0, gamma_w=-1.0)

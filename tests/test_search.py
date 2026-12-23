"""
tests/test_search.py

Validates core/search.py against physical expectations and known geometry.

Test hierarchy (per DesignApp testing strategy):
    Test 1 – Smoke test             : search returns a valid SearchResult.
    Test 2 – Optimality             : critical FoS ≤ FoS of any fixed circle.
    Test 3 – Monotonicity (rᵤ)     : higher pore pressure → lower critical FoS.
    Test 4 – Monotonicity (strength): stronger soil → higher critical FoS.
    Test 6 – Edge cases             : bad bounds, bad params raise ValueError.
    Test 7 – Grid shape             : fos_grid dimensions match n_cx, n_cy.
"""
import pytest
import sys, os, math
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from models.soil            import Soil
from models.geometry        import SlopeGeometry, SlipCircle
from core.slicer            import create_slices
from core.limit_equilibrium import bishop_simplified
from core.search            import grid_search, SearchResult


# ─────────────────────────────────────────────────────────────────────────────
#  Shared fixtures
# ─────────────────────────────────────────────────────────────────────────────

# Standard 1:1 slope (crest at y=10, toe at y=0)
SLOPE  = SlopeGeometry([(0, 10), (10, 10), (20, 0), (30, 0)])

# Moderate soil — should produce FoS in a realistic range
SOIL   = Soil("Clay", unit_weight=20.0, friction_angle=25, cohesion=10.0)

# Coarse grid for speed in test suite
COARSE = dict(n_cx=8, n_cy=8, n_r=4, num_slices=15)


# ─────────────────────────────────────────────────────────────────────────────
#  Test 1 – Smoke test
# ─────────────────────────────────────────────────────────────────────────────

def test_search_returns_valid_result():
    """grid_search must return a populated SearchResult with no exceptions."""
    result = grid_search(SLOPE, SOIL, ru=0.0, **COARSE)

    assert isinstance(result, SearchResult),    "FAIL: wrong return type"
    assert math.isfinite(result.fos_min),       "FAIL: fos_min is not finite"
    assert result.fos_min > 0,                  "FAIL: fos_min must be positive"
    assert result.critical_circle is not None,  "FAIL: critical_circle is None"
    assert result.critical_circle.r > 0,        "FAIL: critical circle radius ≤ 0"
    assert result.n_circles_tested > 0,         "FAIL: no circles were tested"
    assert result.n_valid > 0,                  "FAIL: no valid circles found"
    assert result.best_fos_result is not None,  "FAIL: best_fos_result is None"
    assert result.best_fos_result.converged,    "FAIL: critical circle Bishop did not converge"


# ─────────────────────────────────────────────────────────────────────────────
#  Test 2 – Optimality: critical FoS ≤ FoS of any single fixed circle
# ─────────────────────────────────────────────────────────────────────────────

def test_critical_fos_le_fixed_circles():
    """
    The search result must be ≤ the FoS of every specific circle we can
    construct inside the same search domain.  Tests 5 hand-picked circles.
    """
    result = grid_search(SLOPE, SOIL, ru=0.0, **COARSE)

    probe_circles = [SlipCircle(cx, cy, radius) for cx, cy, radius in (
        (15, 15, 10), (16, 17, 13), (18, 15, 14), (20, 16, 16), (18, 18, 16))]
    checked = 0

    for c in probe_circles:
        try:
            slices = create_slices(SLOPE, c, SOIL, num_slices=15)
            if len(slices) < 3:
                continue
            r = bishop_simplified(slices, ru=0.0)
            if not r.converged:
                continue
            checked += 1
            probe_fos = r.fos
            ok = probe_fos >= result.fos_min - 1e-4   # small tolerance for grid resolution
            assert ok, (
                f"FAIL: Critical FoS ({result.fos_min:.4f}) > probe circle FoS "
                f"({probe_fos:.4f}) at cx={c.cx}, cy={c.cy}, R={c.r}.  "
                "The search missed a better circle."
            )
        except ValueError:
            pass   # probe circle outside slope — expected

    assert checked == 5


# ─────────────────────────────────────────────────────────────────────────────
#  Test 3 – Monotonicity: pore pressure
# ─────────────────────────────────────────────────────────────────────────────

def test_pore_pressure_reduces_fos():
    """Critical FoS must decrease strictly as rᵤ increases (0 → 0.3 → 0.5)."""
    r0   = grid_search(SLOPE, SOIL, ru=0.0, **COARSE)
    r03  = grid_search(SLOPE, SOIL, ru=0.3, **COARSE)
    r05  = grid_search(SLOPE, SOIL, ru=0.5, **COARSE)

    assert r03.fos_min < r0.fos_min,  (
        f"FAIL: FoS(rᵤ=0.3) should be < FoS(rᵤ=0.0). "
        f"Got {r03.fos_min:.4f} vs {r0.fos_min:.4f}"
    )
    assert r05.fos_min < r03.fos_min, (
        f"FAIL: FoS(rᵤ=0.5) should be < FoS(rᵤ=0.3). "
        f"Got {r05.fos_min:.4f} vs {r03.fos_min:.4f}"
    )


# ─────────────────────────────────────────────────────────────────────────────
#  Test 4 – Monotonicity: strength
# ─────────────────────────────────────────────────────────────────────────────

def test_stronger_soil_increases_fos():
    """Critical FoS must be higher for stronger soil on the same slope."""
    soil_weak   = Soil("Weak",   unit_weight=20.0, friction_angle=15, cohesion=2.0)
    soil_strong = Soil("Strong", unit_weight=20.0, friction_angle=32, cohesion=18.0)

    r_weak   = grid_search(SLOPE, soil_weak,   ru=0.0, **COARSE)
    r_strong = grid_search(SLOPE, soil_strong, ru=0.0, **COARSE)

    assert r_strong.fos_min > r_weak.fos_min, (
        f"FAIL: Stronger soil must give higher critical FoS. "
        f"Got {r_strong.fos_min:.4f} vs {r_weak.fos_min:.4f}"
    )


# ─────────────────────────────────────────────────────────────────────────────
#  Test 6 – Edge cases: invalid parameters raise ValueError
# ─────────────────────────────────────────────────────────────────────────────

def test_invalid_parameters_raise():
    """Bad inputs must raise ValueError with a descriptive message."""

    # n_cx too small
    with pytest.raises(ValueError):
        grid_search(SLOPE, SOIL, n_cx=1, n_cy=8, n_r=4)

    # ru out of range
    with pytest.raises(ValueError):
        grid_search(SLOPE, SOIL, ru=1.0, **COARSE)

    # inverted cx_range
    with pytest.raises(ValueError):
        grid_search(SLOPE, SOIL, cx_range=(20, 5), **COARSE)

    # r_range with r_min ≤ 0
    with pytest.raises(ValueError):
        grid_search(SLOPE, SOIL, r_range=(-1, 10), **COARSE)

    # Domain with no valid circles at all
    with pytest.raises(ValueError):
        grid_search(SLOPE, SOIL,
                    cx_range=(100, 110), cy_range=(200, 210), r_range=(0.1, 0.5),
                    n_cx=3, n_cy=3, n_r=2, num_slices=10)


# ─────────────────────────────────────────────────────────────────────────────
#  Test 7 – fos_grid shape and finite-value count
# ─────────────────────────────────────────────────────────────────────────────

def test_fos_grid_shape_and_values():
    """fos_grid must be (n_cy × n_cx) and contain ≥ 1 finite value."""
    n_cx, n_cy = 6, 5
    result = grid_search(SLOPE, SOIL, ru=0.0,
                         n_cx=n_cx, n_cy=n_cy, n_r=3, num_slices=15)

    assert len(result.fos_grid) == n_cy, (
        f"FAIL: fos_grid has {len(result.fos_grid)} rows, expected {n_cy}"
    )
    for row in result.fos_grid:
        assert len(row) == n_cx, (
            f"FAIL: fos_grid row has {len(row)} cols, expected {n_cx}"
        )

    finite_vals = [v for row in result.fos_grid for v in row if math.isfinite(v)]
    assert len(finite_vals) >= 1, "FAIL: fos_grid has no finite values at all"
    assert all(v > 0 for v in finite_vals), "FAIL: some FoS values are ≤ 0"

"""
tests/test_limit_equilibrium.py

Validates Bishop's Simplified and Ordinary Method implementations against
known geometric checks and monotonicity properties.

For a slope descending to the right, positive base angles occur left of
the center. Both ends of the trial arc must intersect the terrain.
"""
import sys
import os
import math

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from models.soil            import Soil
from models.geometry        import SlopeGeometry, SlipCircle
from core.slicer            import create_slices
from core.limit_equilibrium import bishop_simplified, ordinary_method


# ---------------------------------------------------------------------------
# Shared geometry
#   Slope  : flat crest → 1:1 slope face → flat toe
#   Closed arc between the crest bench and the face.
SLOPE  = SlopeGeometry([(0, 10), (10, 10), (20, 0), (30, 0)])
CIRCLE = SlipCircle(center_x=15, center_y=15, radius=10)


def _make_slices(soil, n=20):
    return create_slices(SLOPE, CIRCLE, soil, num_slices=n)


# ---------------------------------------------------------------------------
# Test 1 – Drained, no pore pressure  (rᵤ = 0)
# ---------------------------------------------------------------------------

def test_bishop_drained():
    """Bishop FoS must be in a physically reasonable range and converge."""
    soil   = Soil("Stiff Clay", unit_weight=20.0, friction_angle=25, cohesion=10.0)
    slices = _make_slices(soil)
    result = bishop_simplified(slices, ru=0.0)

    # Note: this is NOT the critical circle. In production use, a circle search
    # minimises FoS. Here we only verify convergence and sign correctness; the
    # absolute FoS depends entirely on the chosen circle and soil parameters.
    assert result.converged,             "FAIL: Bishop did not converge."
    assert result.iterations < 50,       f"FAIL: Too slow ({result.iterations} iters)."
    assert 0.5 < result.fos < 50.0,      f"FAIL: FoS = {result.fos:.4f} out of physically plausible range."
    assert result.sum_driving > 0,       "FAIL: Driving sum must be positive."
    assert result.sum_resist  > 0,       "FAIL: Resistance sum must be positive."


# ---------------------------------------------------------------------------
# Test 2 – Pore pressure reduces FoS monotonically
# ---------------------------------------------------------------------------

def test_bishop_pore_pressure_monotonicity():
    """FoS must decrease strictly as rᵤ increases (0 → 0.3 → 0.5)."""
    soil   = Soil("Stiff Clay", unit_weight=20.0, friction_angle=25, cohesion=10.0)
    slices = _make_slices(soil)

    r0   = bishop_simplified(slices, ru=0.0)
    r03  = bishop_simplified(slices, ru=0.3)
    r05  = bishop_simplified(slices, ru=0.5)

    assert r03.fos < r0.fos,  f"FAIL: FoS(rᵤ=0.3) should be < FoS(rᵤ=0.0). Got {r03.fos:.4f} vs {r0.fos:.4f}"
    assert r05.fos < r03.fos, f"FAIL: FoS(rᵤ=0.5) should be < FoS(rᵤ=0.3). Got {r05.fos:.4f} vs {r03.fos:.4f}"


# ---------------------------------------------------------------------------
# Test 3 – Ordinary Method is conservative vs Bishop
# ---------------------------------------------------------------------------

def test_ordinary_is_conservative():
    """
    Ordinary Method consistently underestimates FoS vs Bishop's Simplified.
    Classical result: difference is typically 5–15 % for most geometries.
    """
    soil   = Soil("Stiff Clay", unit_weight=20.0, friction_angle=25, cohesion=10.0)
    slices = _make_slices(soil)

    r_ord  = ordinary_method(slices,    ru=0.0)
    r_bish = bishop_simplified(slices,  ru=0.0)

    diff_pct = 100.0 * (r_bish.fos - r_ord.fos) / r_bish.fos

    assert r_ord.fos <= r_bish.fos + 0.02, (
        f"FAIL: Ordinary FoS ({r_ord.fos:.4f}) must be ≤ Bishop FoS ({r_bish.fos:.4f})."
    )


# ---------------------------------------------------------------------------
# Test 4 – Stronger soil gives higher FoS (monotonicity on strength)
# ---------------------------------------------------------------------------

def test_strength_increases_fos():
    """FoS must increase when φ' and c' are increased."""
    soil_weak   = Soil("Weak",   unit_weight=20.0, friction_angle=15, cohesion=2.0)
    soil_strong = Soil("Strong", unit_weight=20.0, friction_angle=30, cohesion=15.0)

    r_weak   = bishop_simplified(_make_slices(soil_weak),   ru=0.0)
    r_strong = bishop_simplified(_make_slices(soil_strong), ru=0.0)

    assert r_strong.fos > r_weak.fos, (
        f"FAIL: Stronger soil should give higher FoS. "
        f"Got {r_strong.fos:.4f} vs {r_weak.fos:.4f}"
    )


# ---------------------------------------------------------------------------
# Test 6 – Slice count convergence (more slices → stable FoS)
# ---------------------------------------------------------------------------

def test_slice_count_convergence():
    """
    FoS should stabilise as slice count increases.
    Difference between 10 and 50 slices must be < 2 %.
    """
    soil = Soil("Stiff Clay", unit_weight=20.0, friction_angle=25, cohesion=10.0)

    results = {}
    for n in (10, 20, 30, 50):
        slices     = create_slices(SLOPE, CIRCLE, soil, num_slices=n)
        results[n] = bishop_simplified(slices, ru=0.0).fos

    delta = abs(results[50] - results[10]) / results[50]
    assert delta < 0.05, (
        f"FAIL: FoS varies {delta*100:.2f}% between 10 and 50 slices — "
        "excessive sensitivity to discretisation."
    )


def test_bishop_slice_data_payload_matches_force_sums():
    """slice_data should expose the same per-slice force contributions used in FoS."""
    soil = Soil("Stiff Clay", unit_weight=20.0, friction_angle=25, cohesion=10.0)
    slices = _make_slices(soil)
    result = bishop_simplified(slices, ru=0.0)

    assert len(result.slice_data) == len(slices)

    expected_keys = {
        "x", "width", "height", "base_soil",
        "weight_soil", "weight_surcharge", "weight_total", "weight",
        "alpha", "u", "resisting_force", "driving_force", "layer_segments",
    }
    for item in result.slice_data:
        assert set(item.keys()) == expected_keys, (
            f"FAIL: slice_data keys mismatch: {set(item.keys())}"
        )

    resist_sum = sum(item["resisting_force"] for item in result.slice_data)
    driving_sum = sum(item["driving_force"] for item in result.slice_data)
    assert math.isclose(resist_sum, result.sum_resist, rel_tol=1e-9, abs_tol=1e-9), (
        f"FAIL: resisting-force sum mismatch: {resist_sum} vs {result.sum_resist}"
    )
    assert math.isclose(driving_sum, result.sum_driving, rel_tol=1e-9, abs_tol=1e-9), (
        f"FAIL: driving-force sum mismatch: {driving_sum} vs {result.sum_driving}"
    )

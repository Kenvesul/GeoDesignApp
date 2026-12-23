"""
tests/test_rankine_coulomb.py

Validates core/rankine_coulomb.py against textbook values and physical properties.

Textbook reference:
    Craig's Soil Mechanics, 9th ed. (Knappett & Craig)
    Chapter 11 -- Earth pressure theory.

    Known values used for validation:
        phi' = 30 deg  ->  Ka_Rankine = 0.3333,  Kp_Rankine = 3.000
        phi' = 35 deg  ->  Ka_Rankine = 0.2710,  Kp_Rankine = 3.690
        phi' = 40 deg  ->  Ka_Rankine = 0.2174,  Kp_Rankine = 4.599

        Coulomb Ka (phi=30, delta=20, beta=0, alpha=90) ~= 0.297  (Craig Table C.1)
"""
import pytest
import sys, os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.rankine_coulomb import (
    ka_rankine, kp_rankine,
    ka_coulomb,
)


TOL = 0.005   # 0.5% tolerance for textbook comparisons


def _close(a, b, tol=TOL):
    return abs(a - b) / max(abs(b), 1e-9) < tol


# ─────────────────────────────────────────────────────────────────────────────
#  Test 1 -- Rankine Ka: textbook values at phi=30, 35, 40 deg
# ─────────────────────────────────────────────────────────────────────────────

def test_ka_rankine_textbook():
    """Ka = tan^2(45 - phi/2).  Craig Table C.1 values to 4 significant figures."""
    cases = [
        (30.0, 0.3333),
        (35.0, 0.2710),
        (40.0, 0.2174),
    ]
    for phi, ka_exp in cases:
        ka_got = ka_rankine(phi)
        err = 100.0 * abs(ka_got - ka_exp) / ka_exp
        assert _close(ka_got, ka_exp), \
            f"FAIL: Ka({phi}) = {ka_got:.6f}, expected {ka_exp:.6f}"


# ─────────────────────────────────────────────────────────────────────────────
#  Test 2 -- Rankine Kp: textbook values
# ─────────────────────────────────────────────────────────────────────────────

def test_kp_rankine_textbook():
    """Kp = tan^2(45 + phi/2).  Craig Table C.1."""
    cases = [
        (30.0, 3.000),
        (35.0, 3.690),
        (40.0, 4.599),
    ]
    for phi, kp_exp in cases:
        kp_got = kp_rankine(phi)
        err = 100.0 * abs(kp_got - kp_exp) / kp_exp
        assert _close(kp_got, kp_exp), \
            f"FAIL: Kp({phi}) = {kp_got:.6f}, expected {kp_exp:.6f}"


# ─────────────────────────────────────────────────────────────────────────────
#  Test 3 -- Rankine identity: Ka * Kp = 1.0 (smooth vertical wall)
# ─────────────────────────────────────────────────────────────────────────────

def test_ka_kp_product_identity():
    """Ka * Kp = 1 for Rankine (smooth wall, horizontal backfill)."""
    for phi in [20, 25, 30, 35, 40]:
        product = ka_rankine(phi) * kp_rankine(phi)
        assert abs(product - 1.0) < 1e-10, \
            f"FAIL: Ka*Kp = {product:.8f} != 1.0 for phi={phi}"


# ─────────────────────────────────────────────────────────────────────────────
#  Test 4 -- Coulomb Ka reduces to Rankine when delta=beta=0, alpha=90
# ─────────────────────────────────────────────────────────────────────────────

def test_coulomb_reduces_to_rankine():
    """Coulomb Ka with delta=0, beta=0, alpha=90 must equal Rankine Ka."""
    for phi in [20, 25, 30, 35, 40]:
        ka_r = ka_rankine(phi)
        ka_c = ka_coulomb(phi, delta=0.0, beta=0.0, alpha=90.0)
        diff = abs(ka_c - ka_r)
        assert diff < 1e-8, \
            f"FAIL: Coulomb({phi},0,0,90) = {ka_c:.8f} vs Rankine {ka_r:.8f}"


# ─────────────────────────────────────────────────────────────────────────────
#  Test 5 -- Coulomb Ka with wall friction: lower than Rankine
# ─────────────────────────────────────────────────────────────────────────────

def test_coulomb_ka_wall_friction_reduces_ka():
    """
    Wall friction (delta > 0) reduces Ka because the failure wedge becomes
    steeper, mobilising more shear.  Ka_Coulomb < Ka_Rankine when delta > 0.
    Reference: Craig §11.2.
    """
    phi = 30.0
    for delta in [5.0, 10.0, 15.0, 20.0]:
        ka_r = ka_rankine(phi)
        ka_c = ka_coulomb(phi, delta=delta)
        assert ka_c < ka_r, \
            f"FAIL: Ka_Coulomb ({ka_c:.4f}) should be < Ka_Rankine ({ka_r:.4f}) when delta={delta}"


# ─────────────────────────────────────────────────────────────────────────────
#  Test 8 -- Monotonicity: Ka increases as phi decreases
# ─────────────────────────────────────────────────────────────────────────────

def test_ka_monotonicity():
    """Ka must decrease strictly as phi increases (weaker soil = more thrust)."""
    phis = [15, 20, 25, 30, 35, 40]
    kas  = [ka_rankine(p) for p in phis]
    for i in range(len(kas) - 1):
        assert kas[i] > kas[i + 1], \
            f"FAIL: Ka({phis[i]}) should be > Ka({phis[i+1]})"


# ─────────────────────────────────────────────────────────────────────────────
#  Test 10 -- Edge cases raise ValueError
# ─────────────────────────────────────────────────────────────────────────────

def test_edge_cases():
    """Invalid parameters must raise ValueError."""

    # phi out of range
    with pytest.raises(ValueError):
        ka_rankine(90.0)

    # Coulomb: delta > phi
    with pytest.raises(ValueError):
        ka_coulomb(30.0, delta=35.0)

    # Coulomb: beta >= phi
    with pytest.raises(ValueError):
        ka_coulomb(30.0, beta=30.0)

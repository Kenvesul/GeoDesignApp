"""
pile_capacity.py – EC7 §7 axial pile capacity and DA1 ULS verification.

Computes the characteristic axial compression resistance of a single pile
from soil layer properties, then applies EC7 DA1 partial factors.

Resistance model
----------------
    R_c,k = R_b,k + R_s,k                         [EC7 §7.6.2.1]

Shaft resistance methods
~~~~~~~~~~~~~~~~~~~~~~~~
    Clay  – Alpha method:
        q_s,k = α(c_u) × c_u
        where α is an empirical adhesion factor: Tomlinson (1970) for driven
        piles, O'Neill & Reese (1999) for bored and CFA piles.

    Sand  – Beta method (Meyerhof 1976):
        q_s,k(z) = K_s × σ'_v(z) × tan(δ_k)
        β = K_s × tan(δ_k)
        Limited at every depth, see _sand_shaft_limit().

Base resistance methods
~~~~~~~~~~~~~~~~~~~~~~~
    Clay (undrained, Skempton 1951):
        q_b,k = 9 × c_u,base
        Reference: EC7 §7.6.2.3; Craig §11.1.

    Sand (drained, Nq method, Meyerhof 1976):
        q_b,k = σ'_v,L × N_q
        N_q   = e^(π·tan φ'_k) × tan²(45 + φ'_k/2)    [Meyerhof 1976]
        q_b,k capped at q_b,lim = 0.5 × p_a × N_q × tan(φ'_k), p_a = 100 kPa
        σ'_v is reduced by hydrostatic pore pressure below the water table.
        Reference: Das §11.4; Craig §11.2; EC7 §7.6.2.3.

EC7 DA1 partial factors
~~~~~~~~~~~~~~~~~~~~~~~
    Two combinations must both pass (EN 1997-1:2004 §2.4.7.3.2):

    Combination 1  (A1 + M1 + R1):
        γ_G  = 1.35   γ_Q = 1.50   γ_φ = 1.00
        Resistance factors from EC7 Tables A.6 to A.8 (R1 set):
            driven : γ_b = 1.00, γ_s = 1.00
            bored  : γ_b = 1.25, γ_s = 1.00
            CFA    : γ_b = 1.10, γ_s = 1.00

    Combination 2  (A2 + M1 + R4):
        γ_G  = 1.00   γ_Q = 1.30   γ_φ = 1.00
        Pile resistance is factored directly, so soil strength is not.
        Resistance factors from EC7 Tables A.6 to A.8 (R4 set):
            driven : γ_b = 1.30, γ_s = 1.30
            bored  : γ_b = 1.60, γ_s = 1.30
            CFA    : γ_b = 1.45, γ_s = 1.30

    Design resistance:
        R_b,d = R_b,k / γ_b
        R_s,d = R_s,k / γ_s
        R_c,d = R_b,d + R_s,d

    Verification:
        F_c,d = γ_G × G_k + γ_Q × Q_k   ≤   R_c,d

Default lateral earth pressure coefficients (K_s)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    driven : K_s = 1.0   (dense sand, mild overconsolidation)
    bored  : K_s = 0.5   (stress relief during installation)
    CFA    : K_s = 0.7   (intermediate; partial displacement)

    These defaults are conservative mid-range values for medium-dense
    sands.  For site-specific design the engineer should determine K_s
    from in-situ tests (e.g. CPT, pressuremeter).

    Reference: Meyerhof (1976); Craig §11.2; Das §11.4.

Alpha factor for clay shaft resistance of driven piles (Tomlinson 1970)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    c_u ≤ 25 kPa : α = 1.00
    25 < c_u ≤ 70 kPa : α = 1.00 − (c_u − 25)/(70 − 25) × 0.50
                             (linear interpolation from 1.0 → 0.5)
    c_u > 70 kPa : α = 0.50

    Reference: Tomlinson (1970); Das §11.4; Craig §11.1.

    Bored and CFA piles: see _alpha_bored().

References:
    EC7 – EN 1997-1:2004, §7, Tables A.6/A.7; Annex D.
    Craig's Soil Mechanics, 9th ed., §11.
    Das, B.M. (2019). Principles of Geotechnical Engineering, §11.
    Meyerhof, G.G. (1976). Bearing Capacity and Settlement of Pile Foundations.
    Tomlinson, M.J. (1970). Adhesion of Piles Driven in Clay.
    O'Neill, M.W. & Reese, L.C. (1999). Drilled Shafts, FHWA-IF-99-025.
    API RP 2A (2000), limits of shaft friction in sand by density.
    Skempton, A.W. (1951). The Bearing Capacity of Clays.

Units:
    Forces (kN), lengths (m), pressures (kPa).
"""

from __future__ import annotations

import math

from core.design_basis import EN, Factors
from dataclasses import dataclass, field
from itertools import pairwise

from core.rankine_coulomb import GAMMA_W
from models.pile import Pile, PileSoilLayer


# ============================================================
#  EC7 DA1 partial factor constants
# ============================================================

# Combination 1  A1 + M1 + R1
C1_G_UNFAV : float = EN.a1_g
C1_Q       : float = EN.a1_q
C1_PHI     : float = 1.00   # M1 – strength unfactored

# Combination 2  A2 + M1 + R4
C2_G_UNFAV : float = 1.00
C2_Q       : float = EN.a2_q
C2_PHI     : float = 1.00   # M1 – R4 already factors the pile resistance

# Resistance factors R1 (Combination 1, EC7 Tables A.6 to A.8)
R1_BASE = {k: EN.pile("r1", k)[0] for k in ("driven", "bored", "CFA")}
R1_SHAFT: float = EN.r1_shaft_driven

ATMOSPHERIC_PRESSURE : float = 100.0   # kPa, scales the sand base limit

# Resistance factors R4 (Combination 2, EC7 Tables A.6 to A.8)
# Keys are pile types.
R4_BASE = {k: EN.pile("r4", k)[0] for k in ("driven", "bored", "CFA")}
R4_SHAFT = {k: EN.pile("r4", k)[1] for k in ("driven", "bored", "CFA")}

# Default K_s values by pile type (Meyerhof 1976, Craig §11.2)
K_S_DEFAULT : dict[str, float] = {
    'driven': 1.00,
    'bored' : 0.50,
    'CFA'   : 0.70,
}

SAND_SHAFT_LIMIT : float = 110.0   # kPa, times tan(phi'_k), see _sand_shaft_limit()


# ============================================================
#  Result containers
# ============================================================

@dataclass
class LayerCapacityResult:
    """
    Capacity contribution from one soil layer.

    Attributes
    ----------
    label        : Layer identifier.
    soil_type    : 'sand' or 'clay'.
    thickness    : Layer thickness (m).
    z_top        : Depth to top of layer from ground surface (m).
    z_bot        : Depth to bottom of layer (m).
    sigma_v_mid  : Mean effective vertical stress over the layer (kPa).
    alpha        : Adhesion factor α (clay only, else 0).
    q_s_k        : Mean unit shaft resistance (kPa).
    A_s          : Shaft area of this layer (m²).
    R_s_k        : Characteristic shaft resistance from this layer (kN).
    limited      : True if the friction reaches its limit within the layer (sand only).
    """
    label       : str
    soil_type   : str
    thickness   : float
    z_top       : float
    z_bot       : float
    sigma_v_mid : float
    alpha       : float
    q_s_k       : float
    A_s         : float
    R_s_k       : float
    limited     : bool = False


@dataclass
class PileCombinationResult:
    """
    DA1 verification result for one EC7 combination.

    Attributes
    ----------
    label        : 'DA1-C1' or 'DA1-C2'.
    gamma_G      : Permanent action factor used.
    gamma_Q      : Variable action factor used.
    gamma_phi    : Material factor for friction angle.
    gamma_b      : Base resistance factor (Table A.6).
    gamma_s      : Shaft resistance factor (Table A.6).
    model_factor : Factor on calculated resistance, applied with gamma_b and gamma_s.
    F_c_d        : Factored design axial compression force (kN).
    R_b_d        : Design base resistance (kN).
    R_s_d        : Design shaft resistance (kN).
    R_c_d        : Design total resistance = R_b_d + R_s_d (kN).
    utilisation  : F_c_d / R_c_d.
    passes       : True if utilisation <= 1.0.
    """
    label       : str
    gamma_G     : float
    gamma_Q     : float
    gamma_phi   : float
    gamma_b     : float
    gamma_s     : float
    F_c_d       : float
    R_b_d       : float
    R_s_d       : float
    R_c_d       : float
    utilisation : float
    passes      : bool
    model_factor: float = 1.0


@dataclass
class PileResult:
    """
    Complete EC7 §7 pile axial capacity and DA1 ULS verification.

    Attributes
    ----------
    pile         : Pile geometry.
    layers       : Soil profile used.
    R_b_k        : Characteristic base resistance (kN).
    R_s_k        : Characteristic total shaft resistance (kN).
    R_c_k        : Characteristic total pile resistance (kN).
    q_b_k        : Characteristic unit base resistance (kPa).
    layer_results: Per-layer shaft capacity breakdown.
    comb1        : DA1-C1 verification result.
    comb2        : DA1-C2 verification result.
    governing    : Combination with higher utilisation (critical).
    passes       : True if both C1 and C2 pass.
    warnings     : Advisory messages.
    """
    pile         : Pile
    layers       : list[PileSoilLayer]
    R_b_k        : float
    R_s_k        : float
    R_c_k        : float
    q_b_k        : float
    layer_results: list[LayerCapacityResult]
    comb1        : PileCombinationResult
    comb2        : PileCombinationResult
    governing    : PileCombinationResult
    passes       : bool
    warnings     : list[str] = field(default_factory=list)
    toe_review   : bool = False

    @property
    def verdict(self) -> str:
        if not self.comb1.passes or not self.comb2.passes:
            return "FAIL"
        return "REVIEW" if self.toe_review else "PASS"

    def summary(self) -> str:
        lines = [
            f"{'='*65}",
            f"  EC7 §7 Pile Axial Capacity — DA1 Verification",
            f"{'-'*65}",
            f"  Pile : {self.pile.pile_type}  D={self.pile.diameter}m  "
            f"L={self.pile.length}m  ({self.pile.material})",
            f"{'-'*65}",
            f"  Characteristic Resistance:",
            f"    R_b,k  = {self.R_b_k:>8.2f} kN   (q_b,k = {self.q_b_k:.1f} kPa)",
            f"    R_s,k  = {self.R_s_k:>8.2f} kN",
            f"    R_c,k  = {self.R_c_k:>8.2f} kN",
            f"{'-'*65}",
            f"  DA1 Combinations:",
        ]
        for c in (self.comb1, self.comb2):
            tag = "PASS" if c.passes else "FAIL"
            lines.append(
                f"  {c.label}  γ_G={c.gamma_G:.2f}  γ_Q={c.gamma_Q:.2f}"
                f"  γ_b={c.gamma_b:.2f}  γ_s={c.gamma_s:.2f}  |"
                f"  F_c,d={c.F_c_d:.1f} kN"
                f"  R_c,d={c.R_c_d:.1f} kN"
                f"  η={c.utilisation:.3f}  [{tag}]"
            )
        ov = self.verdict
        lines += [
            f"{'-'*65}",
            f"  Governing: {self.governing.label}  η={self.governing.utilisation:.3f}",
            f"  Overall  : {ov}",
            f"{'='*65}",
        ]
        if self.warnings:
            lines.insert(-1, f"  WARN: {len(self.warnings)} message(s) — see .warnings")
        return "\n".join(lines)


# ============================================================
#  Private helpers
# ============================================================

def _alpha_tomlinson(c_u: float) -> float:
    """
    Adhesion factor α for alpha method shaft resistance in clay.

    Piece-wise linear interpolation:
        c_u ≤ 25 kPa  → α = 1.00
        25 < c_u ≤ 70 → α = 1.00 − 0.50 × (c_u − 25) / 45
        c_u > 70 kPa  → α = 0.50

    Reference:
        Tomlinson (1970). Adhesion of Piles Driven in Clay.
        Das, B.M. (2019). Principles of Geotechnical Engineering, §11.4.
        Craig's Soil Mechanics, 9th ed., §11.1.

    :param c_u: Undrained shear strength (kPa). Must be > 0.
    :return: Adhesion factor α (-).
    """
    if c_u <= 0:
        raise ValueError(f"c_u must be > 0, got {c_u}")
    if c_u <= 25.0:
        return 1.00
    if c_u <= 70.0:
        return 1.00 - 0.50 * (c_u - 25.0) / 45.0
    return 0.50


def _alpha_bored(c_u: float) -> float:
    """
    Adhesion factor for bored and CFA piles in clay.

    Boring softens the clay at the shaft, so the values measured on driven piles
    are too high in soft and firm clay. O'Neill & Reese (1999): 0.55 up to
    1.5 atmospheres, falling to 0.45 at 2.5. Never above the driven value, which
    is a little lower from 65 to 200 kPa.
    """
    drop = min(max(c_u / ATMOSPHERIC_PRESSURE - 1.5, 0.0), 1.0)
    return min(_alpha_tomlinson(c_u), 0.55 - 0.10 * drop)


def _sand_shaft_limit(phi_k: float) -> float:
    """
    Highest shaft friction in sand (kPa): 110 tan(phi'_k), and at most 47.8 below 28 degrees.

    Measured friction stops growing with depth. API RP 2A gives a limit for each
    density. This formula stays at or below all of them, with 28, 30, 36 and 41
    degrees as the borders between very loose, loose, medium, dense and very
    dense sand (docs/ENGINEERING_CORRECTIONS.md).
    """
    limit = SAND_SHAFT_LIMIT * math.tan(math.radians(phi_k))
    return limit if phi_k >= 28.0 else min(limit, 47.8)


def _mean_up_to(limit: float, start: float, end: float) -> float:
    """Mean of a value that runs in a straight line from start to end and counts up to limit."""
    low, high = sorted((start, end))
    if high <= limit:
        return (low + high) / 2.0
    if low >= limit:
        return limit
    share = (limit - low) / (high - low)
    return share * (low + limit) / 2.0 + (1.0 - share) * limit


def _nq_meyerhof(phi_deg: float) -> float:
    """
    Meyerhof (1976) bearing capacity factor N_q for driven piles in sand.

    Formula (same as EC7 Annex D analytical bearing capacity factor):
        N_q = e^(π·tan φ') × tan²(45 + φ'/2)

    Reference:
        Meyerhof (1976). Bearing Capacity and Settlement of Pile Foundations.
        Das, B.M. (2019). §11.4, Table 11.1.
        EC7 §7.6.2.3 (base resistance in sand).

    :param phi_deg: Design friction angle φ'_d (degrees).  Must be in (0, 45).
    :return: N_q (-).
    :raises ValueError: If phi_deg outside valid range.
    """
    if not (0.0 < phi_deg < 45.0):
        raise ValueError(f"phi_deg must be in (0, 45), got {phi_deg}")
    phi_r = math.radians(phi_deg)
    return math.exp(math.pi * math.tan(phi_r)) * math.tan(math.radians(45.0 + phi_deg / 2.0)) ** 2


def _effective_stress_profile(
    layers : list[PileSoilLayer],
    z_w    : float | None = None,
) -> tuple[list[list[tuple[float, float, float]]], float]:
    """
    Effective vertical stress along each layer, and the value at the toe (kPa).

    Each layer is a list of straight pieces (thickness, stress at the top, stress
    at the bottom). A layer has two of them if the water table lies within it.

    Uses total unit weights less hydrostatic pore pressure below z_w (m below
    ground). z_w = None means no water above the toe.

    :raises ValueError: If effective stress becomes negative (layer unit weight
                        below that of water).
    """
    profile, z, stress = [], 0.0, 0.0
    for layer in layers:
        bottom, pieces = z + layer.thickness, []
        cuts = [z, bottom] if z_w is None or not z < z_w < bottom else [z, z_w, bottom]
        for upper, lower in pairwise(cuts):
            wet = z_w is not None and upper >= z_w
            below = stress + (layer.gamma - (GAMMA_W if wet else 0.0)) * (lower - upper)
            pieces.append((lower - upper, stress, below))
            stress = below
        profile.append(pieces)
        z = bottom
        if stress < 0:
            raise ValueError(
                f"Effective stress is negative at {z:.2f} m. Enter total (saturated) "
                "unit weights below the water table."
            )
    return profile, stress


def _k_s_for_pile(pile: Pile, layer: PileSoilLayer) -> float:
    """
    Select lateral earth pressure coefficient K_s.

    Uses the layer-specific override if provided, otherwise the
    pile-type default (K_S_DEFAULT).
    """
    if layer.K_s is not None:
        return layer.K_s
    return K_S_DEFAULT[pile.pile_type]


# ============================================================
#  Characteristic capacity
# ============================================================

def characteristic_pile_capacity(
    pile   : Pile,
    layers : list[PileSoilLayer],
    z_w    : float | None = None,
) -> tuple[float, float, float, list[LayerCapacityResult]]:
    """
    Compute the characteristic axial pile resistance R_c,k.

    EC7 §7.6.2.1:
        R_c,k = R_b,k + R_s,k

    Shaft method depends on layer.soil_type:
        'clay' → alpha method (Tomlinson 1970; bored and CFA: O'Neill & Reese 1999).
        'sand' → beta method (Meyerhof 1976), limited at every depth.

    Base resistance is governed by the BOTTOM layer soil type:
        'clay' → Skempton (1951):  q_b,k = 9 × c_u,base.
        'sand' → Meyerhof (1976):  q_b,k = σ'_v,L × N_q.

    For bored and CFA piles in sand the base resistance is multiplied by a
    reduction factor of 0.5 (stress-relief factor, Craig §11.2).

    :param pile:   Pile geometry and installation type.
    :param layers: Ordered list of PileSoilLayer from ground surface
                   to pile tip.  Σ(layer.thickness) must equal pile.length.
    :param z_w:    Depth to the water table (m), or None for dry ground.
    :return: (R_b_k, R_s_k, q_b_k, layer_results)
             R_b_k — characteristic base resistance (kN).
             R_s_k — characteristic shaft resistance (kN).
             q_b_k — characteristic unit base resistance (kPa).
             layer_results — per-layer breakdown.
    :raises ValueError: If total layer thickness ≠ pile.length (numerical tolerance only).
    """
    total_thickness = sum(lay.thickness for lay in layers)
    if not layers or not math.isclose(total_thickness, pile.length, rel_tol=1e-10, abs_tol=1e-8):
        raise ValueError(
            f"Sum of layer thicknesses ({total_thickness:.4f} m) must equal "
            f"pile.length ({pile.length} m)."
        )

    profile, sigma_v_tip = _effective_stress_profile(layers, z_w)

    layer_results : list[LayerCapacityResult] = []
    R_s_k_total   : float = 0.0

    for i, layer in enumerate(layers):
        z_top = sum(la.thickness for la in layers[:i])
        z_bot = z_top + layer.thickness
        sigma_v_mid = sum(h * (a + b) / 2.0 for h, a, b in profile[i]) / layer.thickness
        limited = False

        A_s = pile.perimeter * layer.thickness

        if layer.soil_type == 'clay':
            automatic = _alpha_tomlinson if pile.pile_type == 'driven' else _alpha_bored
            alpha = layer.alpha if layer.alpha is not None else automatic(layer.c_k)
            q_s_k = alpha * layer.c_k
        else:  # sand – beta method
            k_s   = _k_s_for_pile(pile, layer)
            ratio  = pile.default_delta_factor if layer.delta_factor is None else layer.delta_factor
            delta  = ratio * layer.phi_k   # interface friction (degrees)
            beta   = k_s * math.tan(math.radians(delta))
            limit  = _sand_shaft_limit(layer.phi_k)
            q_s_k  = sum(h * _mean_up_to(limit, beta * a, beta * b) for h, a, b in profile[i]) / layer.thickness
            limited = any(beta * max(a, b) > limit for _, a, b in profile[i])
            alpha  = 0.0   # not applicable for sand

        R_s_k_layer = q_s_k * A_s
        R_s_k_total += R_s_k_layer

        layer_results.append(LayerCapacityResult(
            label       = layer.label or f"Layer {i+1}",
            soil_type   = layer.soil_type,
            thickness   = layer.thickness,
            z_top       = z_top,
            z_bot       = z_bot,
            sigma_v_mid = sigma_v_mid,
            alpha       = alpha,
            q_s_k       = q_s_k,
            A_s         = A_s,
            R_s_k       = R_s_k_layer,
            limited     = limited,
        ))

    # ── Base resistance ───────────────────────────────────────────────────
    base_layer   = layers[-1]

    if base_layer.soil_type == 'clay':
        # Skempton (1951): q_b,k = 9 × c_u  [EC7 §7.6.2.3, Craig §11.1]
        q_b_k = 9.0 * base_layer.c_k
    else:
        # Meyerhof (1976): q_b,k = σ'_v,L × N_q  [EC7 §7.6.2.3]
        # Use characteristic phi_k for capacity (unfactored at this stage)
        nq    = _nq_meyerhof(base_layer.phi_k)
        q_b_k = sigma_v_tip * nq
        # Meyerhof cap: q_b,lim = 0.5 × p_a × Nq × tan(φ')
        q_b_lim = 0.5 * ATMOSPHERIC_PRESSURE * nq * math.tan(math.radians(base_layer.phi_k))
        q_b_k   = min(q_b_k, q_b_lim)
        # Bored/CFA pile reduction (stress-relief at base, Craig §11.2)
        if pile.pile_type in ('bored', 'CFA'):
            q_b_k *= 0.50

    R_b_k = q_b_k * pile.area_base

    return R_b_k, R_s_k_total, q_b_k, layer_results


# ============================================================
#  DA1 verification
# ============================================================

def _run_pile_combination(
    label   : str,
    pile    : Pile,
    R_b_k   : float,
    R_s_k   : float,
    Gk      : float,
    Qk      : float,
    gamma_G : float,
    gamma_Q : float,
    gamma_b : float,
    gamma_s : float,
    gamma_phi: float,  # stored for traceability, not used in capacity calc here
    model_factor: float = 1.0,
) -> PileCombinationResult:
    """
    Single DA1 combination for axial pile ULS verification.

    R_b,d = R_b,k / (γ_b · γ_model)
    R_s,d = R_s,k / (γ_s · γ_model)
    R_c,d = R_b,d + R_s,d
    F_c,d = γ_G × G_k + γ_Q × Q_k
    Passes : F_c,d ≤ R_c,d

    Soil strength stays characteristic (M1) in both combinations: DA1 factors
    the pile resistance itself (R1 or R4). Applying M2 as well would factor
    the same uncertainty twice.

    Reference:
        EC7 §7.6.2.1; EN 1997-1:2004 §2.4.7.3.2.
        Bond & Harris – Decoding Eurocode 7, §15.
    """
    R_b_d = R_b_k / (gamma_b * model_factor)
    R_s_d = R_s_k / (gamma_s * model_factor)
    R_c_d = R_b_d + R_s_d
    F_c_d = gamma_G * Gk + gamma_Q * Qk
    util  = F_c_d / max(R_c_d, 1e-9)

    return PileCombinationResult(
        label       = label,
        gamma_G     = gamma_G,
        gamma_Q     = gamma_Q,
        gamma_phi   = gamma_phi,
        gamma_b     = gamma_b,
        gamma_s     = gamma_s,
        F_c_d       = F_c_d,
        R_b_d       = R_b_d,
        R_s_d       = R_s_d,
        R_c_d       = R_c_d,
        utilisation = util,
        passes      = util <= 1.0,
        model_factor= model_factor,
    )


def verify_pile_da1(
    pile   : Pile,
    layers : list[PileSoilLayer],
    Gk     : float,
    Qk     : float,
    z_w    : float | None = None,
    model_factor: float = 1.0,
    factors: Factors = EN,
) -> PileResult:
    """
    EC7 §7 pile axial capacity and DA1 ULS verification.

    Two DA1 combinations are checked (EN 1997-1:2004 §2.4.7.3.2):
        Combination 1  (A1 + M1 + R1)
        Combination 2  (A2 + M1 + R4)

    Both must pass for the overall verdict to be PASS.

    :param pile:   Pile geometry and installation type.
    :param layers: Ordered soil layers from ground surface to pile tip.
                   Must have Σ(thickness) == pile.length (tol 1 mm).
    :param Gk:    Characteristic permanent compressive action on pile (kN).
                   Positive = compression (downward).
    :param Qk:    Characteristic variable compressive action on pile (kN).
    :param z_w:   Depth to the water table below ground (m), or None for dry.
    :param model_factor: Divides resistance calculated from soil strength (EN 1997-1,
                   7.6.2.3(8)). The National Annex sets the value. 1.0 = none.
    :return:       PileResult with characteristic capacity + DA1 checks.
    :raises ValueError: If inputs are invalid (delegated from sub-functions).

    Reference:
        EC7 EN 1997-1:2004, §7.6.2; Tables A.6/A.7.
        Bond & Harris – Decoding Eurocode 7, §15.
        Craig's Soil Mechanics, 9th ed., §11.
    """
    if Gk < 0:
        raise ValueError(f"Gk must be >= 0 (compression positive), got {Gk}")
    if Qk < 0:
        raise ValueError(f"Qk must be >= 0, got {Qk}")
    if not layers:
        raise ValueError("layers must be a non-empty list of PileSoilLayer.")
    if z_w is not None and not (math.isfinite(z_w) and z_w >= 0):
        raise ValueError(f"z_w must be a depth >= 0 m below ground, got {z_w}")
    if not (math.isfinite(model_factor) and model_factor >= 1):
        raise ValueError(f"model_factor must be at least 1.0, got {model_factor}")

    warnings: list[str] = []
    if z_w is None and any(layer.soil_type == "sand" for layer in layers):
        warnings.append(
            "No groundwater depth given: sand resistance assumes dry ground and is "
            "too high if the water table is above the pile toe."
        )

    # ── Characteristic capacity ───────────────────────────────────────────
    R_b_k, R_s_k, q_b_k, layer_results = characteristic_pile_capacity(pile, layers, z_w)
    R_c_k = R_b_k + R_s_k

    # ── Advisory: R_s dominance ───────────────────────────────────────────
    if R_b_k > 0 and R_s_k / R_c_k < 0.10:
        warnings.append(
            f"Shaft resistance is only {R_s_k/R_c_k:.0%} of R_c,k. "
            "Consider increasing pile length to mobilise more shaft friction."
        )

    for layer, found in zip(layers, layer_results):
        if found.limited:
            warnings.append(f"{found.label}: shaft friction stops growing at {_sand_shaft_limit(layer.phi_k):.0f} kPa, "
                            "the limit for sand of this density.")

    if pile.pile_type != 'driven':
        reduced = []
        if any(layer.soil_type == "clay" and layer.alpha is None for layer in layers):
            reduced.append("the lower adhesion of bored piles is used in clay (at most 0.55 cu)")
        if layers[-1].soil_type == "sand":
            reduced.append("the base resistance in sand is halved, because the ground is loosened")
        warnings.append(f"{'CFA' if pile.pile_type == 'CFA' else 'Bored'} pile: "
                        + "".join(f"{text}; " for text in reduced) + "verify with a load test (EN 1997-1, 7.5).")

    replaced = sum(layer.gamma * layer.thickness for layer in layers) * pile.area_base
    warnings.append(
        f"Not included: the weight of the pile ({pile.self_weight:.0f} kN, {pile.self_weight - replaced:.0f} kN more than "
        "the soil it replaces), settlement, group effects, negative skin friction and weaker soil below the toe."
    )

    # ── DA1 Combination 1 (A1+M1+R1) ─────────────────────────────────────
    comb1 = _run_pile_combination(
        label    = "DA1-C1",
        pile     = pile,
        R_b_k    = R_b_k,
        R_s_k    = R_s_k,
        Gk       = Gk,
        Qk       = Qk,
        gamma_G  = factors.a1_g,
        gamma_Q  = factors.a1_q,
        gamma_b  = factors.pile("r1", pile.pile_type)[0],
        gamma_s  = factors.pile("r1", pile.pile_type)[1],
        gamma_phi= C1_PHI,
        model_factor = model_factor,
    )

    # ── DA1 Combination 2 (A2+M1+R4) ─────────────────────────────────────
    comb2 = _run_pile_combination(
        label    = "DA1-C2",
        pile     = pile,
        R_b_k    = R_b_k,
        R_s_k    = R_s_k,
        Gk       = Gk,
        Qk       = Qk,
        gamma_G  = C2_G_UNFAV,
        gamma_Q  = factors.a2_q,
        gamma_b  = factors.pile("r4", pile.pile_type)[0],
        gamma_s  = factors.pile("r4", pile.pile_type)[1],
        gamma_phi= C2_PHI,
        model_factor = model_factor,
    )

    governing = comb1 if comb1.utilisation >= comb2.utilisation else comb2
    # QA screen only, not a code penetration rule or a resistance adjustment.
    # Ignore subdivisions that do not change the base strength model.
    toe = layers[-1]
    penetration = 0.
    for layer in reversed(layers):
        if layer.soil_type != toe.soil_type or (
            layer.c_k != toe.c_k if toe.soil_type == "clay" else layer.phi_k != toe.phi_k
        ):
            break
        penetration += layer.thickness
    toe_review = penetration < pile.diameter and penetration < pile.length - 1e-8
    if toe_review:
        warnings.append(
            f"Toe review: only {penetration:.4g} m in the terminal material (less than one "
            "diameter, QA screen only). Raw end bearing uses the last layer. Verify "
            "seating and material below the toe before accepting resistance."
        )
    if any(layer.alpha is not None for layer in layers):
        warnings.append("User-supplied clay adhesion factor(s); verify the project basis.")
    passes = comb1.passes and comb2.passes and not toe_review

    return PileResult(
        pile         = pile,
        layers       = layers,
        R_b_k        = R_b_k,
        R_s_k        = R_s_k,
        R_c_k        = R_c_k,
        q_b_k        = q_b_k,
        layer_results= layer_results,
        comb1        = comb1,
        comb2        = comb2,
        governing    = governing,
        passes       = passes,
        warnings     = warnings,
        toe_review   = toe_review,
    )

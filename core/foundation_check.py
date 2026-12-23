"""
foundation_check.py -- EC7 DA1 ULS + SLS verification for spread foundations.

Performs the complete Eurocode 7 Design Approach 1 (DA1) foundation check:

    GEO ULS (Bearing capacity):
        Vd <= Rd   where Rd = bearing_resistance_ec7(phi_d, c_d) * A_eff / gamma_Rv
        Both DA1 Combination 1 (A1+M1+R1) and Combination 2 (A2+M2+R1) must pass.

    GEO ULS (Sliding, when a horizontal load acts):
        Hd <= V_fav * tan(2/3 phi_d)              drained, cohesion neglected
        Hd <= min(A' * cu_d, 0.4 * V_fav)         undrained (phi_k = 0)

    SLS (Settlement):
        s_d = s_i + s_c <= s_lim  (design total settlement <= serviceability limit)

EC7 DA1 partial factors (Tables A.3 / A.4 / A.5):
    +-----------+---------+--------+--------+--------+--------+--------+
    | Comb      | gG_unfav| gG_fav | gQ     | g_phi  | g_c    | gR_v   |
    +-----------+---------+--------+--------+--------+--------+--------+
    | C1 A1+M1  |  1.35   |  1.00  | 1.50   |  1.00  |  1.00  |  1.00  |
    | C2 A2+M2  |  1.00   |  1.00  | 1.30   |  1.25  |  1.25* |  1.00  |
    +-----------+---------+--------+--------+--------+--------+--------+
    * 1.40 on undrained strength, i.e. on c_k when phi_k = 0.

    Resistance factor gamma_Rv = 1.00 for both combinations in R1 set.
    Note: R2 set (gRv = 1.40 for C2) is not used unless the user selects it.

Design load on foundation:
    Vd = gG_unfav * Gk_unfav + gG_fav * Gk_fav + gQ * Qk
    Here simplified to: Vd = gG * Gk + gQ * Qk  (single permanent load assumed
    unfavourable for bearing capacity).

    With a horizontal load the check is repeated with the smallest vertical
    load, V_fav = Gk (gG_fav = 1.00, no Qk), and the worse case is reported.
    Hk is taken as variable, Hd = gQ * Hk, because its origin is not an input.
    Hk acts along B at a height h above the base. Its moment Hd * h moves the
    vertical load by Hd * h / V towards the edge, added to |e_B| in each case.
    If that is outside the footing, or Hd is more than the ground can carry,
    no bearing resistance is left: Rd = 0 and the check fails.

Pass criterion (GEO ULS):
    Vd / Rd <= 1.0 and Hd / R_slide <= 1.0  for each combination.

Reference:
    Eurocode 7 -- EN 1997-1:2004, Section 6, Tables A.3/A.4/A.5.
    Craig's Soil Mechanics, 9th ed., Chapter 8.
    Bond, A. & Harris, A. (2008). Decoding Eurocode 7, Chapters 10-11.
    Das, B.M. (2019). Principles of Geotechnical Engineering, Chapter 3.

Units:
    Forces (kN), pressures (kPa), lengths (m), settlements (m).
"""

import math

from core.design_basis import EN, Factors
from dataclasses import dataclass, field, replace
from itertools import pairwise

from models.soil       import Soil, cohesion_factor
from models.foundation import Foundation
from core.bearing_capacity import bearing_resistance_ec7, sliding_resistance, BearingResult, NoResistance
from core.settlement       import (
    consolidation_settlement, immediate_settlement,
    ConsolidationResult, ImmediateSettlementResult,
    S_LIM_ISOLATED, time_to_consolidation,
)
from core.boussinesq import stress_below_centre


# ============================================================
#  EC7 DA1 partial factor constants  (Tables A.3 / A.4 / A.5)
# ============================================================

# Combination 1  (A1 + M1 + R1)
C1_G   : float = EN.a1_g   # gamma_G permanent (unfavourable)
C1_Q   : float = EN.a1_q   # gamma_Q variable
C1_PHI : float = 1.00   # gamma_phi
C1_C   : float = 1.00   # gamma_c
C1_RV  : float = 1.00   # gamma_Rv bearing resistance

# Combination 2  (A2 + M2 + R1)
C2_G   : float = 1.00
C2_Q   : float = EN.a2_q
C2_PHI : float = EN.m2_phi
C2_C   : float = EN.m2_c
C2_RV  : float = 1.00

# Base friction as a share of phi'_d. EC7 allows 1.0 of the critical-state value
# for concrete cast on the ground; 2/3 (precast) is used as phi_k may be a peak.
BASE_FRICTION_RATIO : float = 2.0 / 3.0

# Slices per clay layer for the settlement, thin at the top where the load is felt most.
CLAY_SLICES : int = 200


# ============================================================
#  ClayLayer — input for multi-layer consolidation
# ============================================================

@dataclass
class ClayLayer:
    """
    Parameters for a single compressible clay sub-layer.

    Attributes
    ----------
    H        : Layer thickness (m).  > 0.
    Cc       : Compression index (NC branch slope).  > 0.
    e0       : Initial void ratio.  > 0.
    sigma_v0 : Initial effective vertical stress at MID-LAYER (kPa).  > 0.
    Cs       : Swelling/recompression index (OC branch).  Default 0.
    sigma_pc : Preconsolidation pressure (kPa).  None = NC clay.
    cv       : Coefficient of consolidation (m²/year).  None = no time-rate.
    label    : Optional name/identifier (e.g. 'Upper clay', 'Layer 2').

    Reference:
        Das, B.M. (2019). Principles of Geotechnical Engineering, §11.7.
        Craig's Soil Mechanics, 9th ed., §7.4.
    """
    H        : float
    Cc       : float
    e0       : float
    sigma_v0 : float
    Cs       : float       = 0.0
    sigma_pc : float | None = None
    cv       : float | None = None
    label    : str          = ""


@dataclass
class LayerConsolidationResult:
    """
    Consolidation result for one clay layer. The settlement is summed over thin
    slices; the stresses are the values at mid-depth.

    Attributes
    ----------
    layer          : The ClayLayer input.
    z_mid          : Depth to mid-layer below foundation base (m).
    delta_sigma    : Stress increase at mid-layer via Boussinesq (kPa).
    consolidation  : ConsolidationResult with the summed settlement.
    t_95           : Time to 95% consolidation (years).  None if cv not given.
    """
    layer         : ClayLayer
    z_mid         : float
    delta_sigma   : float
    consolidation : ConsolidationResult
    t_95          : float | None = None


# ============================================================
#  Result containers
# ============================================================

@dataclass
class BearingCombResult:
    """
    GEO ULS bearing and sliding check for one DA1 combination.

    Attributes
    ----------
    label       : 'DA1-C1' or 'DA1-C2'.
    gG, gQ      : Action partial factors applied.
    g_phi, g_c  : Material partial factors applied.
    gR_v        : Resistance partial factor applied.
    Vd          : Design vertical load of the governing bearing case (kN or kN/m).
    Rd          : Design bearing resistance (kN or kN/m).
    utilisation : Vd / Rd.  Must be <= 1.0 to pass.
    Hd          : Design horizontal load (kN or kN/m).
    R_slide     : Design sliding resistance (kN or kN/m).
    sliding_utilisation : Hd / R_slide.  Must be <= 1.0 to pass.
    passes      : True if bearing and sliding both pass.
    bearing     : BearingResult (pressure/factor breakdown).
    e_B, B_eff  : Design eccentricity and effective width of the governing bearing case (m).
    no_resistance : Why Rd is 0 (the footing tips over or slides). Blank if it is not.
    """
    label       : str
    gG          : float
    gQ          : float
    g_phi       : float
    g_c         : float
    gR_v        : float
    Vd          : float
    Rd          : float
    utilisation : float
    passes      : bool
    bearing     : BearingResult
    e_B         : float
    B_eff       : float
    no_resistance : str = ""
    Hd          : float = 0.0
    R_slide     : float = 0.0
    sliding_utilisation : float = 0.0

    @property
    def bearing_passes(self) -> bool:
        return self.utilisation <= 1.0

    @property
    def sliding_passes(self) -> bool:
        return self.sliding_utilisation <= 1.0

    def summary_line(self) -> str:
        ok = "PASS" if self.passes else "FAIL"
        return (
            f"  {self.label}  gG={self.gG:.2f}  gQ={self.gQ:.2f}"
            f"  g_phi={self.g_phi:.2f}  |"
            f"  Vd={self.Vd:.1f} kN  Rd={self.Rd:.1f} kN"
            f"  eta={self.utilisation:.3f}"
            + (f"  Hd={self.Hd:.1f}  R_slide={self.R_slide:.1f}" if self.Hd else "")
            + f"  [{ok}]"
        )


@dataclass
class FoundationCheckResult:
    """
    Complete EC7 DA1 foundation bearing + multi-layer settlement check.

    Attributes
    ----------
    foundation     : Foundation geometry.
    soil           : Characteristic soil used.
    Gk             : Characteristic permanent load (kN or kN/m).
    Qk             : Characteristic variable load (kN or kN/m).
    comb1          : BearingCombResult for DA1-C1.
    comb2          : BearingCombResult for DA1-C2.
    governing      : The combination with higher utilisation ratio.
    uls_passes     : True if BOTH combinations pass the GEO ULS check.
    settlement     : ConsolidationResult (single-layer, legacy).  None if multi-layer.
    s_immediate    : ImmediateSettlementResult.  None if not computed.
    layer_results  : Per-layer consolidation results (multi-layer path).  [] if single-layer.
    s_total        : Total settlement s_i + Σs_c (m).  None if not computed.
    s_lim          : Settlement serviceability limit (m).
    sls_passes     : True if s_total <= s_lim (or None if settlement not checked).
    t_95_years     : Time to 95% consolidation (years).  None if not computed.
    passes         : True if uls_passes AND (sls_passes or sls not checked).
    warnings       : Advisory messages.
    """
    foundation    : Foundation
    soil          : Soil
    Gk            : float
    Qk            : float
    comb1         : BearingCombResult
    comb2         : BearingCombResult
    governing     : BearingCombResult
    uls_passes    : bool
    settlement    : ConsolidationResult | None
    s_immediate   : ImmediateSettlementResult | None
    layer_results : list[LayerConsolidationResult] = field(default_factory=list)
    s_total       : float | None = None
    s_lim         : float = S_LIM_ISOLATED
    sls_passes    : bool | None = None
    t_95_years    : float | None = None
    passes        : bool = False
    warnings      : list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            "=" * 70,
            "  EC7 DA1 Foundation Bearing + Settlement Check",
            "-" * 70,
            f"  Foundation : {self.foundation}",
            f"  Soil       : {self.soil.name}"
            f"  phi_k={self.soil.phi_k:.1f}  c_k={self.soil.c_k:.1f} kPa"
            f"  gamma={self.soil.gamma:.1f} kN/m3",
            f"  Loading    : Gk={self.Gk:.1f} kN  Qk={self.Qk:.1f} kN",
            "-" * 70,
            "  GEO ULS Bearing Capacity:",
            self.comb1.summary_line(),
            self.comb2.summary_line(),
            "-" * 70,
            f"  Governing  : {self.governing.label}"
            f"  (utilisation = {self.governing.utilisation:.3f})",
        ]

        if self.s_total is not None:
            sls_str = "PASS" if self.sls_passes else "FAIL"
            si_mm   = self.s_immediate.s_i * 1000 if self.s_immediate else 0.0
            sc_mm   = (self.s_total - (self.s_immediate.s_i if self.s_immediate else 0.0)) * 1000
            lines += [
                "-" * 70,
                f"  SLS Settlement breakdown:",
                f"    s_immediate       = {si_mm:.1f} mm",
                f"    s_consolidation   = {sc_mm:.1f} mm"
                + (f"  ({len(self.layer_results)} layers)" if self.layer_results else ""),
                f"    s_total           = {self.s_total*1000:.1f} mm",
                f"    SLS limit         = {self.s_lim*1000:.1f} mm  [{sls_str}]",
            ]
            if self.t_95_years is not None:
                lines.append(f"    t_95 consolidation = {self.t_95_years:.2f} years")

        uls_str  = "PASS" if self.uls_passes else "FAIL"
        overall  = "PASS" if self.passes else "FAIL"
        lines += [
            "-" * 70,
            f"  ULS Bearing : {uls_str}   Overall : {overall}",
            "=" * 70,
        ]
        if self.warnings:
            lines.insert(-1, f"  WARNING: {len(self.warnings)} advisory message(s) -- see .warnings")
        return "\n".join(lines)


# ============================================================
#  Private helpers
# ============================================================

def _design_phi(phi_k: float, g_phi: float) -> float:
    """Design friction angle per EC7 §2.4.6.2: phi_d = arctan(tan(phi_k)/g_phi)."""
    return math.degrees(math.atan(math.tan(math.radians(phi_k)) / g_phi))


def _eccentricity(foundation: Foundation, V: float, H: float, height: float) -> float:
    """Eccentricity along B with the moment H * height added to that of the vertical load V."""
    return abs(foundation.e_B) + H * height / V


def with_moment(foundation: Foundation, V: float, H: float, height: float) -> Foundation:
    """The footing with the moment H * height added to the eccentricity of the vertical load V."""
    if not H * height:
        return foundation
    e = _eccentricity(foundation, V, H, height)
    if e >= foundation.B / 2:
        raise NoResistance(f"The footing tips over: the horizontal load moves the vertical load {e:.2f} m from the "
                           f"centre, outside the footing (B/2 = {foundation.B / 2:.2f} m).")
    return replace(foundation, e_B=e)


def _run_combination(
    label      : str,
    foundation : Foundation,
    soil       : Soil,
    Gk         : float,
    Qk         : float,
    Hk         : float,
    gG         : float,
    gQ         : float,
    g_phi      : float,
    g_c        : float,
    gR_v       : float,
    g_cu       : float | None = None,
    Hk_height  : float = 0.0,
) -> BearingCombResult:
    """Runs one DA1 combination and returns BearingCombResult."""
    phi_d = _design_phi(soil.phi_k, g_phi)
    g_c   = cohesion_factor(soil.phi_k, g_c, g_cu)
    c_d   = soil.c_k / g_c

    Hd    = gQ * Hk
    V_fav = Gk

    def eccentricity(V):
        return _eccentricity(foundation, V, Hd, Hk_height)

    def width(V):
        return max(0.0, foundation.B - 2 * eccentricity(V))

    def bearing_case(V):
        try:
            br = bearing_resistance_ec7(
                foundation  = with_moment(foundation, V, Hd, Hk_height),
                phi_d       = phi_d,
                c_d         = c_d,
                gamma_soil  = soil.gamma,
                V           = V if Hd > 0 else None,
                H           = Hd,
            )
        except NoResistance as reason:
            br = bearing_resistance_ec7(foundation, phi_d, c_d, soil.gamma)     # for the factors only
            return math.inf, V, 0.0, replace(br, R_ult=0.0, q_ult=0.0, q_net=0.0), str(reason)
        Rd = br.R_ult / gR_v
        return V / max(Rd, 1e-9), V, Rd, br, ""

    # A light footing resists an inclined load less well than a heavy one.
    cases = [bearing_case(gG * Gk + gQ * Qk)]
    if Hd > 0:
        cases.append(bearing_case(V_fav))
    utilisation, Vd, Rd, br, no_resistance = max(cases, key=lambda case: case[0])

    R_slide = sliding_resistance(
        V_fav, BASE_FRICTION_RATIO * phi_d, phi_d, c_d, width(V_fav) * (foundation.L_eff or 1.0))
    sliding_utilisation = Hd / R_slide if R_slide > 0 else math.inf
    passes = utilisation <= 1.0 and sliding_utilisation <= 1.0

    return BearingCombResult(
        label       = label,
        gG          = gG,
        gQ          = gQ,
        g_phi       = g_phi,
        g_c         = g_c,
        gR_v        = gR_v,
        Vd          = Vd,
        Rd          = Rd,
        utilisation = utilisation,
        passes      = passes,
        bearing     = br,
        e_B         = eccentricity(Vd),
        B_eff       = width(Vd),
        no_resistance = no_resistance,
        Hd          = Hd,
        R_slide     = R_slide,
        sliding_utilisation = sliding_utilisation,
    )


# ============================================================
#  Public API
# ============================================================

def _start_stress(clay_layers: list[ClayLayer], z_top: float, base_stress: float):
    """
    Effective stress before loading as a function of the depth below the footing.

    Straight lines from the stress at the underside of the footing through the
    values entered at mid-depth of each layer. If the first of these is lower
    than the stress at the underside (water above the base), it counts from
    the underside down.
    """
    middle, z = [], z_top
    for lay in clay_layers:
        middle.append((z + lay.H / 2.0, lay.sigma_v0))
        z += lay.H
    points = [(0.0, min(base_stress, middle[0][1])), *middle]

    def at(z):
        for (z0, s0), (z1, s1) in pairwise(points):
            if z <= z1:
                return s0 + (s1 - s0) * (z - z0) / (z1 - z0)
        return s1 + max(0.0, s1 - s0) * (z - z1) / (z1 - z0)
    return at


def multi_layer_consolidation_settlement(
    foundation  : Foundation,
    q_net       : float,
    clay_layers : list[ClayLayer],
    base_stress : float,
    z_top       : float = 0.0,
    past_ratio  : bool  = False,
) -> list[LayerConsolidationResult]:
    """
    Consolidation settlement under the centre of the footing, summed over
    thin slices of each clay layer.

    The stress from the footing falls quickly with depth, so one value at
    mid-depth is far too low for a layer that is thicker than the footing is
    wide. The preconsolidation pressure is entered at mid-depth. Over the layer
    it keeps either its distance to the stress before loading (a former load was
    removed) or, with past_ratio, its ratio to it (aged clay).

    Formula per slice of thickness h at depth z (Craig §7.4 / Das §11.7):

        Δσ_v  = stress_below_centre(q_net, B, L, z)   [Boussinesq, Fadum 1948]

        For NC clay (sigma_v0 < sigma_pc or sigma_pc is None):
            s_c = (Cc / (1+e0)) * h * log10((sigma_v0 + Δσ_v) / sigma_v0)

        For OC clay (Δσ pushes past sigma_pc):
            s_c = Cs/(1+e0) * h * log10(sigma_pc / sigma_v0)
                + Cc/(1+e0) * h * log10((sigma_v0 + Δσ_v) / sigma_pc)

        t_95 = T_v * H_dr² / cv    (Terzaghi, U=0.95 → T_v=1.129, H_dr=H/2)

    Reference:
        Craig's Soil Mechanics, 9th ed., §7.4 (layered consolidation).
        Das, B.M. (2019). Principles of Geotechnical Engineering, §11.7.
        Fadum, R.E. (1948). Proc. 2nd ICSMFE, Vol. 3 (influence factors).

    :param foundation:   Foundation geometry — B and L used for Boussinesq.
    :param q_net:        Net applied pressure at foundation level (kPa).
    :param clay_layers:  Ordered list of ClayLayer objects, shallowest first.
    :param base_stress:  Effective stress before loading at the underside of the footing (kPa).
    :param past_ratio:   How sigma_pc changes with depth, see above.
    :param z_top:        Depth to top of first layer below foundation base (m).
                         Default 0 (layer immediately below foundation).
    :return:             List of LayerConsolidationResult, one per layer.
    :raises ValueError:  If clay_layers is empty or any layer has H <= 0.
    """
    if not clay_layers:
        raise ValueError("clay_layers must not be empty.")
    for i, lay in enumerate(clay_layers):
        if lay.H <= 0:
            raise ValueError(f"Layer {i} has H={lay.H} <= 0.")

    B = foundation.B_eff
    L = foundation.L_eff or B * 50.0   # strip: a very long rectangle
    start = _start_stress(clay_layers, z_top, base_stress)

    results: list[LayerConsolidationResult] = []
    z_cursor = z_top

    for lay in clay_layers:
        z_mid = z_cursor + lay.H / 2.0

        def compress(h, z):
            now, past = start(z), lay.sigma_pc
            if past is not None:
                past = past * now / lay.sigma_v0 if past_ratio else past + now - lay.sigma_v0
            return consolidation_settlement(
                H=h, Cc=lay.Cc, e0=lay.e0, sigma_v0=now, Cs=lay.Cs, sigma_pc=past,
                delta_sigma = stress_below_centre(q_net, B, L, z),
            )

        cuts = [z_cursor + lay.H * (i / CLAY_SLICES) ** 2 for i in range(CLAY_SLICES + 1)]
        slices = [compress(low - high, (low + high) / 2.0) for high, low in pairwise(cuts)]
        middle = compress(lay.H, z_mid)
        consol = replace(middle, **{part: sum(getattr(s, part) for s in slices) for part in ("s_c", "s_c_oc", "s_c_nc")})

        # Time to 95% consolidation for this layer (if cv given)
        t_95 = None
        if lay.cv is not None and lay.cv > 0:
            H_dr  = lay.H / 2.0   # double drainage assumed
            t_res = time_to_consolidation(U=0.95, H_dr=H_dr, cv=lay.cv)
            t_95  = t_res.t

        results.append(LayerConsolidationResult(
            layer        = lay,
            z_mid        = z_mid,
            delta_sigma  = middle.sigma_vf - middle.sigma_v0,
            consolidation= consol,
            t_95         = t_95,
        ))

        z_cursor += lay.H

    return results


def check_foundation_da1(
    foundation       : Foundation,
    soil             : Soil,
    Gk               : float,
    Qk               : float                       = 0.0,
    Hk               : float                       = 0.0,
    Hk_height        : float                       = 0.0,
    consolidation    : ConsolidationResult | None  = None,
    s_immediate_res  : ImmediateSettlementResult | None = None,
    clay_layers      : list[ClayLayer] | None      = None,
    s_lim            : float                       = S_LIM_ISOLATED,
    factors: Factors = EN,
) -> FoundationCheckResult:
    """
    EC7 DA1 foundation bearing capacity (GEO ULS) + full settlement (SLS) check.

    Supports three settlement paths (in order of precedence):
        1. Multi-layer (clay_layers supplied):
           - Boussinesq stress in thin slices of each layer (Fadum 1948).
           - s_c = Σ consolidation_settlement(slice_i).
           - t_95 = max(t_95 per layer) — governing (largest drainage path).
        2. Single-layer (consolidation pre-computed externally):
           - Legacy path; consolidation ConsolidationResult passed directly.
        3. Immediate only (neither of the above):
           - s_total = s_i; no consolidation component.

    Immediate settlement (s_immediate_res) is combined with whichever
    consolidation path is active:  s_total = s_i + s_c.

    :param foundation:      Foundation geometry (Foundation object).
    :param soil:            Characteristic bearing soil (Soil object).
    :param Gk:              Characteristic permanent vertical load (kN or kN/m).
    :param Qk:              Characteristic variable vertical load (kN or kN/m).
    :param Hk:              Characteristic horizontal load along B (kN or kN/m).
    :param Hk_height:       Height of Hk above the base (m), for its overturning moment.
    :param consolidation:   Pre-computed ConsolidationResult (single-layer legacy path).
    :param s_immediate_res: Pre-computed ImmediateSettlementResult.
    :param clay_layers:     List of ClayLayer for multi-layer Boussinesq path.
                            Overrides single-layer `consolidation` if both supplied.
    :param s_lim:           SLS settlement limit (m). Default 0.025 m (25 mm).
    :return:                FoundationCheckResult with full breakdown.
    :raises ValueError:     If Gk <= 0, Qk < 0, or layer geometry invalid.

    Reference:
        EC7 §6.6 (SLS). Craig §7.4. Das §11.7. Fadum (1948).
    """
    warnings: list[str] = []

    if Gk <= 0:
        raise ValueError(f"Gk must be > 0 (self-weight), got {Gk}")
    if Qk < 0:
        raise ValueError(f"Qk must be >= 0, got {Qk}")
    if Hk < 0:
        raise ValueError(f"Hk must be >= 0, got {Hk}")
    if not Hk_height >= 0:
        raise ValueError(f"Hk_height must be >= 0, got {Hk_height}")

    # ── DA1 Combination 1  (A1 + M1 + R1) ────────────────────────────────
    comb1 = _run_combination(
        "DA1-C1", foundation, soil, Gk, Qk, Hk,
        gG=factors.a1_g, gQ=factors.a1_q, g_phi=C1_PHI, g_c=C1_C, gR_v=C1_RV, Hk_height=Hk_height,
    )

    # ── DA1 Combination 2  (A2 + M2 + R1) ────────────────────────────────
    comb2 = _run_combination(
        "DA1-C2", foundation, soil, Gk, Qk, Hk,
        gG=C2_G, gQ=factors.a2_q, g_phi=factors.m2_phi, g_c=factors.m2_c,
        g_cu=factors.m2_cu, gR_v=C2_RV, Hk_height=Hk_height,
    )

    governing  = max((comb1, comb2), key=lambda c: max(c.utilisation, c.sliding_utilisation))
    uls_passes = comb1.passes and comb2.passes
    warnings += [f"{c.label}: {c.no_resistance} No bearing resistance is left, so its use is shown as ∞."
                 for c in (comb1, comb2) if c.no_resistance]
    lean = max(c.e_B for c in (comb1, comb2))
    if Hk * Hk_height and foundation.B / 2 > lean > foundation.B / 3 >= abs(foundation.e_B):
        warnings.append(
            f"With the moment of Hk the design eccentricity is {lean:.2f} m, more than one third of the footing "
            "width. EC7 6.5.4 requires special precautions."
        )

    # ── Settlement SLS — resolve active path ──────────────────────────────
    s_total     : float | None = None
    sls_passes  : bool  | None = None
    layer_res   : list[LayerConsolidationResult] = []
    t_95_years  : float | None = None
    active_consol : ConsolidationResult | None = consolidation  # legacy default

    # Settlement uses characteristic (unfactored) loads — EC7 §6.6.1
    try:
        sls = with_moment(foundation, Gk + Qk, Hk, Hk_height)
    except NoResistance:
        sls, sls_passes = None, False

    if sls is None:
        warnings.append("The footing also tips over under the unfactored loads, so no settlement is calculated.")

    elif clay_layers:
        # Path 1: multi-layer Boussinesq (Sprint 5)
        def settle(past_ratio):
            layers = multi_layer_consolidation_settlement(
                sls, (Gk + Qk) / sls.A_eff, clay_layers, soil.gamma * foundation.Df, past_ratio=past_ratio)
            return sum(lr.consolidation.s_c for lr in layers), layers

        # Only one preconsolidation pressure is known per layer: the less favourable change with depth counts.
        (other, _), (s_c_total, layer_res) = sorted(map(settle, (False, True)), key=lambda case: case[0])
        if s_c_total > 1.1 * other:
            warnings.append(
                f"Clay settlement depends on how the preconsolidation pressure changes with depth: {1000*s_c_total:.0f} mm "
                f"or {1000*other:.0f} mm for the two usual assumptions. The larger value is used."
            )
        active_consol = None   # superseded by layer_res

        # Governing t_95 = worst layer (maximum time)
        t95_vals = [lr.t_95 for lr in layer_res if lr.t_95 is not None]
        if t95_vals:
            t_95_years = max(t95_vals)

        if s_immediate_res is not None or s_c_total > 0:
            s_i     = s_immediate_res.s_i if s_immediate_res else 0.0
            s_total = s_i + s_c_total
            sls_passes = s_total <= s_lim

    elif consolidation is not None or s_immediate_res is not None:
        # Path 2 / 3: single-layer or immediate-only (legacy)
        s_c = consolidation.s_c if consolidation is not None else 0.0
        s_i = s_immediate_res.s_i if s_immediate_res is not None else 0.0
        s_total    = s_i + s_c
        sls_passes = s_total <= s_lim

    if s_total is not None and not sls_passes:
        warnings.append(
            f"SLS settlement EXCEEDED: s_total={s_total*1000:.1f} mm > "  # type: ignore[operator]
            f"s_lim={s_lim*1000:.1f} mm."
        )

    if not (comb1.sliding_passes and comb2.sliding_passes):
        warnings.append(
            "GEO ULS sliding FAILED. The horizontal load exceeds the base friction "
            "available under the permanent vertical load alone."
        )

    if not (comb1.bearing_passes and comb2.bearing_passes):
        warnings.append(
            "GEO ULS bearing capacity FAILED.  Increase foundation dimensions, "
            "embedment depth, or improve soil conditions."
        )

    passes = uls_passes and (sls_passes is None or sls_passes)

    return FoundationCheckResult(
        foundation    = foundation,
        soil          = soil,
        Gk            = Gk,
        Qk            = Qk,
        comb1         = comb1,
        comb2         = comb2,
        governing     = governing,
        uls_passes    = uls_passes,
        settlement    = active_consol,
        s_immediate   = s_immediate_res,
        layer_results = layer_res,
        s_total       = s_total,
        s_lim         = s_lim,
        sls_passes    = sls_passes,
        t_95_years    = t_95_years,
        passes        = passes,
        warnings      = warnings,
    )

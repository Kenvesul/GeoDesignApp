"""
wall_analysis.py -- EC7 DA1 (GEO) + EQU retaining wall ULS verification.

Checks a gravity, cantilever, L-wall, or counterfort retaining wall against
three ULS failure modes under Eurocode 7 Design Approach 1 (DA1) and the
equilibrium limit state (EQU):

    1. SLIDING   (GEO) -- horizontal translation along wall base.
    2. BEARING   (GEO) -- base bearing capacity per EC7 Annex D.
    3. OVERTURNING (EQU) -- rigid-body rotation about toe.

EQU vs GEO — action partial factor sets (EC7 EN 1997-1:2004)
-------------------------------------------------------------
    ┌──────────────────────────────────────────────────────────────┐
    │ Limit   │ Table  │ γ_G,unfav │ γ_G,fav │ γ_Q  │ Applies to │
    ├──────────────────────────────────────────────────────────────┤
    │ EQU     │ A.2    │   1.10    │  0.90   │ 1.50  │ Overturning│
    │ GEO C1  │ A.3    │   1.35    │  1.00   │ 1.50  │ Sliding /  │
    │ GEO C2  │ A.4    │   1.00    │  1.00   │ 1.30  │ Bearing    │
    └──────────────────────────────────────────────────────────────┘

    KEY DISTINCTION: EQU uses γ_G,fav = 0.90 (penalises restoring actions
    more than GEO's 1.00).  EC7 §2.4.7.2 requires overturning to be verified
    with the EQU factor set.  Sliding and bearing use the GEO DA1 set.

    Variable restoring actions are excluded (γ_Q,fav = 0): surcharge over the
    heel never helps sliding or overturning. Bearing takes the worst of the
    surcharge on or off the heel and of light or heavy self-weight.

    Earth pressure acts on a vertical plane through the rear of the heel, from
    the ground surface to the underside of the base (JRC EC7 example A.4). That
    plane runs through soil, so wall friction counts only up to the slope of the
    ground (RetainingWall.plane_friction). If the ground falls away from the wall, the
    thrust is taken parallel to it and lifts the wall. That is a safe limit: with a
    short heel the true thrust is lower (verification/wall_wedges.py).

    A tapered stem has a vertical front and a sloping back with soil on it. Without a
    heel the pressure acts on that back.

    Reference: Bond & Harris – Decoding Eurocode 7, §14.3.

Material partial factors — DA1 combinations (EC7 Tables A.3 / A.4)
-------------------------------------------------------------------
    ┌─────────┬───────┬───────┐
    │ Comb    │ γ_phi │  γ_c  │
    ├─────────┼───────┼───────┤
    │ C1 M1   │  1.00 │  1.00 │
    │ C2 M2   │  1.25 │  1.25 │
    │ EQU     │  1.25 │   --  │  Table A.2; cohesion gets no credit
    └─────────┴───────┴───────┘

Resistance factors R1 (EC7 Table A.13 — both DA1 combinations)
---------------------------------------------------------------
    γ_R,h (sliding)  = 1.00   (R1 set; included but = 1.0 so no change)
    γ_R,v (bearing)  = 1.00

Pass criteria
-------------
    GEO  Sliding    : Rd / Ed >= 1.0  (both C1 and C2)
    GEO  Bearing    : q_applied / q_ult <= 1.0  (both C1 and C2)
    EQU  Overturning: MR_equ / MO_equ >= 1.0  AND  e_equ <= B/3

References:
    Craig's Soil Mechanics, 9th ed., §11.2–11.4.
    Eurocode 7 – EN 1997-1:2004, §9; Tables A.2/A.3/A.4/A.13; Annex D.
    Bond & Harris – Decoding Eurocode 7, §14.
    Das, B.M. (2019). Principles of Geotechnical Engineering, §11.

Sign conventions:
    Moments taken about the TOE (front-bottom corner of base slab).
    Clockwise moments are RESTORING (positive MR).
    Anti-clockwise moments are OVERTURNING (positive MO).
    Horizontal forces positive = acting toward toe (destabilising).
    Depth z measured downward from top of retained soil.

Units:
    Lengths (m), forces (kN/m), moments (kN·m/m), pressures (kPa).
"""

import math

from core.design_basis import EN, Factors
from dataclasses import dataclass, field
from typing import NamedTuple

from models.soil         import Soil
from models.stratigraphy import Stratigraphy
from models.wall_geometry import RetainingWall
from models.surcharge    import UniformSurcharge
from models.foundation   import Foundation

from core.rankine_coulomb import (
    ka_rankine, ka_rankine_sloping, ka_coulomb,
    kp_rankine,
)
from core.bearing_capacity import (
    bearing_resistance_ec7,
    sliding_resistance,
    BearingResult as _BearingCapacityResult,  # aliased to avoid name clash
)


# ============================================================
#  EC7 DA1 partial factor constants  (Tables A.3 / A.4)
# ============================================================

# Combination 1  (A1 + M1 + R1)
C1_G_UNFAV : float = EN.a1_g   # gamma_G unfavourable permanent actions
C1_G_FAV   : float = 1.00   # gamma_G favourable permanent actions
C1_Q       : float = EN.a1_q   # gamma_Q variable actions (surcharge)
C1_PHI     : float = 1.00   # gamma_phi friction angle
C1_C       : float = 1.00   # gamma_c  cohesion

# Combination 2  (A2 + M2 + R1)
C2_G_UNFAV : float = 1.00
C2_G_FAV   : float = 1.00
C2_Q       : float = EN.a2_q
C2_PHI     : float = EN.m2_phi
C2_C       : float = EN.m2_c

# Resistance factors R1 — EC7 Table A.13 (both DA1 combinations)
# γ_R,h = 1.00 (sliding horizontal), γ_R,v = 1.00 (bearing vertical)
R1_SLIDING  : float = 1.00   # gamma_R,h — resistance to sliding (Table A.13 R1 set)
R1_BEARING  : float = 1.00   # gamma_R,v — bearing resistance   (Table A.13 R1 set)

# EQU partial factors — EC7 Table A.2 (overturning equilibrium check)
# Used ONLY for the overturning check; NOT for sliding or bearing.
#   γ_G,unfav = 1.10  permanent destabilising (earth pressure)
#   γ_G,fav   = 0.90  permanent stabilising  (self-weight, backfill)
#   γ_Q       = 1.50  variable destabilising (surcharge lateral)
#   Variable stabilising = 0.00 (surcharge on heel excluded conservatively)
EQU_G_UNFAV : float = EN.equ_g_unfav
EQU_G_FAV   : float = EN.equ_g_fav
EQU_Q       : float = EN.equ_q

# Minimum design FoS (all limit states)
FOS_LIMIT   : float = 1.00

# Eccentricity limit for base pressure distribution (EC7 §6.5.4)
ECCENTRICITY_LIMIT_RATIO : float = 1.0 / 3.0   # e <= B/3


# ============================================================
#  Result containers
# ============================================================

@dataclass
class SlidingResult:
    """
    ULS sliding check for one DA1 combination.

    Attributes
    ----------
    H_drive    : Factored horizontal driving force (kN/m).
    R_slide    : Factored sliding resistance (kN/m).
    fos_d      : Design FoS = R_slide / H_drive.
    passes     : True if fos_d >= 1.0.
    delta_base : Base friction angle used (degrees).
    N_total    : Factored total vertical load (kN/m).
    """
    H_drive    : float
    R_slide    : float
    fos_d      : float
    passes     : bool
    delta_base : float
    N_total    : float


@dataclass
class OverturningResult:
    """
    GEO overturning check for one DA1 combination (computed for reference).

    NOTE: EC7 requires overturning to be verified using the EQU factor set
    (Table A.2), not the GEO set.  This result uses GEO factors from the
    DA1 combination and is reported for reference only.  The definitive
    overturning check is EquOverturningResult (in WallResult.equ_overturn).

    Attributes
    ----------
    MR         : Factored restoring moment about toe (kN·m/m) — GEO factors.
    MO         : Factored overturning moment about toe (kN·m/m) — GEO factors.
    fos_d      : Design FoS = MR / MO.
    e          : Eccentricity of resultant from base centre (m).
    e_limit    : Eccentricity limit = B/3 (m).
    passes     : True if fos_d >= 1.0 AND e <= e_limit.
    """
    MR         : float
    MO         : float
    fos_d      : float
    e          : float
    e_limit    : float
    passes     : bool


@dataclass
class EquOverturningResult:
    """
    EQU overturning check using EC7 Table A.2 partial factors.

    EC7 §2.4.7.2 requires the overturning limit state to be verified with
    the EQU factor set, which distinguishes it from the GEO factor sets used
    for sliding and bearing.

    EQU factors (Table A.2):
        γ_G,unfav = 1.10  — permanent destabilising (earth pressure)
        γ_G,fav   = 0.90  — permanent stabilising   (self-weight, backfill)
        γ_Q       = 1.50  — variable destabilising  (surcharge lateral thrust)
        γ_Q,fav   = 0.00  — variable restoring excluded conservatively

    Note: EQU with γ_G,fav = 0.90 is MORE ONEROUS for restoring actions
    than GEO DA1-C1 (γ_G,fav = 1.00).  A wall passing the GEO overturning
    check may still fail the EQU check.

    Material factors for EQU: Table A.2 divides tan phi' by 1.25, so Ka uses the
    reduced friction angle. Cohesion gets no credit.

    Reference:
        EC7 EN 1997-1:2004, Table A.2; §2.4.7.2.
        Bond & Harris – Decoding Eurocode 7, §14.3.

    Attributes
    ----------
    MR_perm_char : Characteristic permanent restoring moment (kN·m/m).
    MO_perm_char : Permanent overturning moment, action factor 1 (kN·m/m).
    MO_var_char  : Variable overturning moment, action factor 1 (kN·m/m).
    MR_equ       : EQU-factored restoring: 0.90 × MR_perm_char (kN·m/m).
    MO_equ       : EQU-factored overturning: 1.10×MO_perm + 1.50×MO_var (kN·m/m).
    N_equ        : EQU-factored permanent vertical force: 0.90 × N_perm_char (kN/m).
    fos_d        : Design FoS = MR_equ / MO_equ.  Must be >= 1.0.
    e            : Eccentricity with EQU factored forces (m).
    e_limit      : Eccentricity limit = B/3 (m).
    passes       : True if fos_d >= 1.0 AND e <= e_limit.
    """
    MR_perm_char : float
    MO_perm_char : float
    MO_var_char  : float
    MR_equ       : float
    MO_equ       : float
    N_equ        : float
    fos_d        : float
    e            : float
    e_limit      : float
    passes       : bool


@dataclass
class BasePressureResult:
    """
    Base pressure distribution for one DA1 combination (applied stress only).

    Attributes
    ----------
    N_total    : Factored total vertical load (kN/m).
    e          : Eccentricity of resultant from base centre (m).
    B_eff      : Effective base width B' = B - 2e (m).
    q_max      : Maximum base pressure at toe (kPa).
    q_min      : Minimum base pressure at heel (kPa).  May be 0 when e > B/6.
    middle_third : True if e <= B/6 (no tension zone, trapezoidal distribution).
    """
    N_total      : float
    e            : float
    B_eff        : float
    q_max        : float
    q_min        : float
    middle_third : bool


@dataclass
class WallBearingCheck:
    """
    GEO bearing capacity verification for the retaining wall base.

    Compares the applied base pressure against the EC7 Annex D ultimate
    bearing resistance of the foundation soil.

    EC7 Annex D formula (D.2) applied as a strip foundation (L → ∞):
        R/A' = c'·Nc·sc·ic·bc·gc
             + q·Nq·sq·iq·bq·gq
             + 0.5·γ'·B'·Nγ·sγ·iγ·bγ·gγ

    The effective width B' = B_base − 2·e accounts for eccentricity.
    Embedment Df = soil cover in front of the wall (an input, 0 if not given).
    Horizontal load H = H_drive is passed to inclination factor calculations.

    Reference:
        EC7 Annex D / Craig §11.4 / Bond & Harris Ch.14.

    Attributes
    ----------
    B_eff        : Effective base width B' = B - 2e (m).
    Df           : Soil cover in front of the wall (m).
    N_total      : Factored vertical load on base (kN/m).
    H_drive      : Factored horizontal driving force (kN/m).
    q_applied    : Applied base pressure = N_total / B_eff (kPa).
    q_ult        : Ultimate bearing resistance from EC7 Annex D (kPa).
    utilisation  : q_applied / q_ult.  Must be <= 1.0 to pass.
    passes       : True if utilisation <= 1.0.
    """
    B_eff       : float
    Df          : float
    N_total     : float
    H_drive     : float
    q_applied   : float
    q_ult       : float
    utilisation : float
    passes      : bool


@dataclass
class StemPoint:
    """One node in the stem bending/shear diagram."""
    z          : float   # depth below top of retained soil (m)
    M          : float   # bending moment (kN·m/m)  — positive = tension on back face
    V          : float   # shear force (kN/m)        — positive = acting toward toe


@dataclass
class StemStructuralResult:
    """
    Structural action demands on the cantilever stem under ULS loading.

    The stem is treated as a vertical cantilever fixed at the base–stem
    junction.  Active earth pressure (triangular) + surcharge (uniform)
    produce a horizontal distributed load which is integrated to give
    shear V(z) and bending moment M(z) at every point on the stem.

    Sign convention (Craig §11.2):
        z   = depth below top of retained soil (0 at crest, h_wall at base).
        V   = horizontal shear in the stem cross-section (kN/m).
        M   = bending moment about the stem centroid (kN·m/m).
              Positive M = tension on the back (earth-side) face.
        M_max is at the fixed base (z = h_wall) for pure triangular load.

    Formula (Craig §11.2 / Das §11.5):
        Horizontal pressure at depth z:
            p(z) = Ka·γ·z + Ka·q_surcharge    [kPa]

        Shear at depth z (integrating from top):
            V(z) = ∫₀ᶻ p(t) dt
                 = Ka·γ·z²/2 + Ka·q·z

        Moment at depth z about the stem-base junction:
            M(z) = ∫₀ᶻ p(t)·(z−t) dt
                 = Ka·γ·z³/6 + Ka·q·z²/2

        Maximum shear  : V_max = V(h_wall) at fixed end.
        Maximum moment : M_max = M(h_wall) at fixed end.

    Reference:
        Craig's Soil Mechanics, 9th ed., §11.2 (cantilever wall analysis).
        Das, B.M. (2019). Principles of Geotechnical Engineering, §11.5.

    Attributes
    ----------
    ka         : Active pressure coefficient used.
    phi_d      : Design friction angle used (degrees).
    q_sur      : Design surcharge pressure (kPa).  0 if no surcharge.
    M_max      : Maximum bending moment at fixed base (kN·m/m).
    V_max      : Maximum shear force at fixed base (kN/m).
    z_M_max    : Depth of M_max below top of retained soil (m) = h_wall.
    diagram    : List of StemPoint giving (z, M, V) at intervals.
    n_points   : Number of diagram points.
    design     : {'comb1' | 'comb2': (M_Ed, V_Ed)} at the stem base with factored
                 actions. M_max, V_max and the diagram use unfactored actions.

    ka and phi_d are None for a layered backfill, which has one value per layer.
    """
    ka       : float | None
    phi_d    : float | None
    q_sur    : float
    M_max    : float
    V_max    : float
    z_M_max  : float
    diagram  : list[StemPoint]
    n_points : int
    design   : dict = field(default_factory=dict)


class BackfillPressure(NamedTuple):
    """One backfill layer in one combination. Depths run from the top of the wall (m)."""
    soil   : Soil
    top    : float
    bottom : float
    phi_d  : float
    c_d    : float
    ka     : float


@dataclass
class WallCombinationResult:
    """
    All three ULS checks for one DA1 combination.

    Attributes
    ----------
    label      : 'DA1-C1' or 'DA1-C2'.
    gG_unfav   : Permanent unfavourable action factor applied.
    gQ         : Variable action factor applied.
    g_phi      : Friction angle material factor applied.
    g_c        : Cohesion material factor applied.
    phi_d      : Design friction angle of backfill (degrees). None if layered.
    c_d        : Design cohesion of backfill (kPa). None if layered.
    ka         : Active pressure coefficient used. None if layered.
    layers     : BackfillPressure for each layer, one entry for a single soil.
    pressure   : Unfactored soil pressure as straight pieces
                 (z_top, z_bottom, p_top, p_bottom), without surcharge.
    Pa         : Total active thrust (kN/m) -- unfactored for reference.
    sliding    : SlidingResult.
    overturn   : OverturningResult.
    base_press : BasePressureResult (applied stress distribution).
    bearing    : WallBearingCheck (EC7 Annex D capacity check).
    passes     : True if sliding, overturning AND bearing all pass.
    """
    label      : str
    gG_unfav   : float
    gQ         : float
    g_phi      : float
    g_c        : float
    phi_d      : float | None
    c_d        : float | None
    ka         : float | None
    Pa         : float
    sliding    : SlidingResult
    overturn   : OverturningResult
    base_press : BasePressureResult
    bearing    : WallBearingCheck
    passes     : bool
    layers     : list[BackfillPressure] = field(default_factory=list)
    pressure   : list[tuple[float, float, float, float]] = field(default_factory=list)

    def summary_line(self) -> str:
        sl = "PASS" if self.sliding.passes  else "FAIL"
        ot = "PASS" if self.overturn.passes else "FAIL"
        br = "PASS" if self.bearing.passes  else "FAIL"
        return (
            f"  {self.label}  gG={self.gG_unfav:.2f}  gQ={self.gQ:.2f}"
            f"  g_phi={self.g_phi:.2f}  |"
            f"  Sliding FoS_d={self.sliding.fos_d:.3f} [{sl}]"
            f"  Overturn FoS_d={self.overturn.fos_d:.3f} (e={self.overturn.e:.3f}m) [{ot}]"
            f"  Bearing eta={self.bearing.utilisation:.3f} [{br}]"
        )


@dataclass
class WallResult:
    """
    Complete EC7 DA1 (GEO) + EQU wall stability + stem structural verification.

    Limit-state split (Sprint 6):
        GEO  DA1-C1 & C2 : sliding (comb1/comb2.sliding) + bearing (comb1/comb2.bearing)
        EQU  (Table A.2) : overturning (equ_overturn) — separate factor set, see §2.4.7.2
        REF  overturning : comb1/comb2.overturn computed with GEO factors for reference.

    Overall PASS:
        comb1 GEO passes  AND  comb2 GEO passes  AND  equ_overturn passes

    Attributes
    ----------
    wall         : RetainingWall geometry used.
    backfill     : Characteristic backfill Soil, or a Stratigraphy of level layers.
    foundation   : Characteristic foundation Soil.
    surcharge    : UniformSurcharge applied, or None.
    comb1        : WallCombinationResult for DA1-C1 (GEO).
    comb2        : WallCombinationResult for DA1-C2 (GEO).
    governing    : Combination with the lower sliding FoS_d (worst GEO).
    equ_overturn : EquOverturningResult — normative overturning check (EQU Table A.2).
    stem         : StemStructuralResult for ULS stem demands (governing comb).
    passes       : True if BOTH GEO combs pass AND equ_overturn passes.
    warnings     : Advisory messages.
    """
    wall         : RetainingWall
    backfill     : Soil | Stratigraphy
    foundation   : Soil
    surcharge    : UniformSurcharge | None
    comb1        : WallCombinationResult
    comb2        : WallCombinationResult
    governing    : WallCombinationResult
    equ_overturn : "EquOverturningResult | None" = field(default=None)
    stem         : "StemStructuralResult | None" = field(default=None)
    passes       : bool = False
    warnings     : list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"{'='*70}",
            f"  EC7 DA1+EQU Retaining Wall Verification",
            f"{'-'*70}",
            f"  Wall       : {self.wall.wall_type}  h={self.wall.h_wall}m"
            f"  B={self.wall.b_base}m  b_heel={self.wall.b_heel:.3f}m",
            *(f"  Backfill   : {p.soil.name}  {p.top:g}-{p.bottom:g} m"
              f"  phi_k={p.soil.phi_k:.1f}°  gamma={p.soil.gamma:.1f} kN/m³" for p in self.comb1.layers),
            f"  Foundation : {self.foundation.name}"
            f"  phi_k={self.foundation.phi_k:.1f}°  c_k={self.foundation.c_k:.1f} kPa",
            f"  Surcharge  : {self.surcharge.q if self.surcharge else 'None'} kPa",
            f"{'-'*70}",
            f"  GEO (DA1) — Sliding + Bearing:",
            self.comb1.summary_line(),
            self.comb2.summary_line(),
        ]
        if self.equ_overturn is not None:
            eq = self.equ_overturn
            eq_tag = "PASS" if eq.passes else "FAIL"
            lines += [
                f"{'-'*70}",
                f"  EQU (Table A.2) — Overturning  [normative per EC7 §2.4.7.2]:",
                f"    MR_equ = {eq.MR_equ:.1f} kN·m/m   MO_equ = {eq.MO_equ:.1f} kN·m/m",
                f"    FoS_d = {eq.fos_d:.3f}   e = {eq.e:.3f} m"
                f"  (limit B/3 = {eq.e_limit:.3f} m)   [{eq_tag}]",
            ]
        lines += [
            f"{'-'*70}",
            f"  Governing GEO : {self.governing.label}"
            f"  (sliding FoS_d = {self.governing.sliding.fos_d:.3f})",
            f"  Base e = {self.governing.base_press.e:.3f} m"
            f"  q_max = {self.governing.base_press.q_max:.1f} kPa"
            f"  Bearing η = {self.governing.bearing.utilisation:.3f}"
            f"  {'PASS' if self.governing.bearing.passes else 'FAIL'}",
        ]
        if self.stem is not None:
            lines += [
                f"{'-'*70}",
                "  Stem (Craig §11.2) :"
                f"  M_max={self.stem.M_max:.2f} kN·m/m"
                f"  V_max={self.stem.V_max:.2f} kN/m",
            ]
        ov_tag  = "PASS" if self.passes else "FAIL"
        lines += [
            f"{'-'*70}",
            f"  Overall : {ov_tag}",
            f"{'='*70}",
        ]
        if self.warnings:
            lines.insert(-1, f"  WARNING: {len(self.warnings)} message(s) — see .warnings")
        return "\n".join(lines)


# ============================================================
#  Private helpers
# ============================================================

def _design_phi(phi_k: float, g_phi: float) -> float:
    """Design friction angle per EC7 SS2.4.6.2."""
    return math.degrees(math.atan(math.tan(math.radians(phi_k)) / g_phi))


def _select_ka(wall: RetainingWall, phi_d: float, friction: float) -> float:
    """Resultant coefficient for a thrust at the given friction angle, negative if it lifts the wall."""
    if wall.alpha_wall != 90:
        raise ValueError("Battered back faces are not assessed; alpha_wall must be 90.")
    if friction < 0:
        return ka_rankine_sloping(phi_d, wall.beta_backfill)
    if friction or wall.beta_backfill or wall.back_lean:
        return ka_coulomb(phi_d, friction, wall.beta_backfill, 90 - wall.back_lean)
    return ka_rankine(phi_d)


def _backfill_layers(backfill: Soil | Stratigraphy, height: float) -> list[tuple[Soil, float, float]]:
    """(soil, top, bottom) from the backfill surface down to height."""
    if isinstance(backfill, Soil):
        return [(backfill, 0.0, height)]
    spans, top = [], 0.0
    for layer in backfill.layers:
        bottom = min(layer.depth_bottom, height)
        if bottom > top:
            spans.append((layer.soil, top, bottom))
            top = bottom
    return spans


def _soil_pressure(layers: list[BackfillPressure]) -> list[tuple[float, float, float, float]]:
    """
    Active pressure as straight pieces (z_top, z_bottom, p_top, p_bottom).

    In each layer p = Ka sigma_v - 2 c sqrt(Ka), with sigma_v the weight of all
    soil above. Tension is left out, so no layer can pull on the wall.
    """
    pieces, stress = [], 0.0
    for soil, top, bottom, _phi, c, ka in layers:
        cohesion = 2 * c * math.sqrt(ka)
        p_top = ka * stress - cohesion
        stress += soil.gamma * (bottom - top)
        p_bottom = ka * stress - cohesion
        if p_bottom <= 0:
            continue
        if p_top < 0:
            top += (bottom - top) * p_top / (p_top - p_bottom)
            p_top = 0.0
        pieces.append((top, bottom, p_top, p_bottom))
    return pieces


def _above(pieces: list[tuple[float, float, float, float]], z: float) -> tuple[float, float]:
    """Force and moment at depth z from the pressure above it (exact for straight pieces)."""
    force = moment = 0.0
    for top, bottom, p_top, p_bottom in pieces:
        if top >= z:
            continue
        if bottom > z:
            p_bottom = p_top + (p_bottom - p_top) * (z - top) / (bottom - top)
            bottom = z
        h, arm = bottom - top, z - bottom
        force += (p_top + p_bottom) / 2 * h
        moment += p_top * h * (arm + h/2) + (p_bottom - p_top) * h/2 * (arm + h/3)
    return force, moment


def _heel_fill(wall: RetainingWall, backfill: Soil | Stratigraphy) -> tuple[float, float, float]:
    """Pressure-plane height to the base underside, soil weight above the heel, its moment about the toe."""
    if wall.beta_backfill and not isinstance(backfill, Soil):
        raise ValueError("Layered backfill is calculated for level ground only (beta_backfill = 0).")
    width, ground = wall.b_heel, wall.b_ground
    rise = ground * math.tan(math.radians(wall.beta_backfill))
    height = wall.h_wall + rise
    if height <= 0:
        raise ValueError("Backfill must cover the heel.")
    layers = _backfill_layers(backfill, wall.h_wall)
    block = width * sum(soil.gamma * (bottom - top) for soil, top, bottom in layers)
    wedge = layers[0][0].gamma * ground * rise / 2
    moment = block * wall.x_heel_soil_centroid + wedge * (wall.b_base - ground/3)
    face, h = wall.b_toe + wall.t_stem_base, wall.h_wall
    # Soil on the sloping back of a tapered stem. At depth z it is taper*(1 - z/h) wide, measured from the face.
    taper = wall.t_stem_base - wall.t_stem_top
    for soil, top, bottom in layers if taper and width >= 1e-9 else ():
        u, v = 1 - top/h, 1 - bottom/h
        weight = soil.gamma * taper * h * (u*u - v*v) / 2
        block += weight
        moment += weight * face - soil.gamma * taper**2 * h * (u**3 - v**3) / 6
    # Counterforts replace soil. At depth z each is width*z/h wide, measured from the face.
    for soil, top, bottom in layers if wall.rib_share else ():
        weight = wall.rib_share * soil.gamma * width * (bottom**2 - top**2) / (2*h)
        block -= weight
        moment -= weight * face + wall.rib_share * soil.gamma * width**2 * (bottom**3 - top**3) / (6*h*h)
    return height + wall.t_base, block + wedge, moment


def _base_friction_angle(wall: RetainingWall, phi_d_foundation: float) -> float:
    """
    Selects the base friction angle delta_b.

    EC7 SS6.5.3: for cast-in-situ concrete on soil, delta_b = phi'_d
    is acceptable.  For conservative design or pre-cast, delta_b = 2/3 phi'_d.
    If the wall specifies delta_base explicitly, that value is used.
    Otherwise 2/3 phi'_d_foundation is applied.
    """
    if wall.delta_base is not None:
        return wall.delta_base
    return (2.0 / 3.0) * phi_d_foundation


def _assemble_forces(
    wall         : RetainingWall,
    backfill     : Soil | Stratigraphy,
    foundation   : Soil,
    surcharge    : UniformSurcharge | None,
    gG_unfav     : float,
    gG_weight    : float,
    gQ           : float,
    g_phi        : float,
    g_c          : float,
    heel_load    : bool = False,
    g_cu         : float | None = None,
) -> dict:
    """
    Assembles all factored forces and moments for one DA1 combination.

    gG_weight factors the self-weight (favourable or unfavourable). heel_load
    places the surcharge above the heel as well as behind the pressure plane.

    Also computes characteristic (unfactored) moment components required
    by the separate EQU overturning check (Table A.2).  These are always
    present in the returned dict regardless of which combination is being
    assembled.

    Returns a dict with keys:
        layers, pressure, phi_d_found, c_d_found,
        Pa_char, Pa_q_char,
        H_drive, N_total, MR, MO,
        -- EQU characteristic components --
        N_perm_char, MR_perm_char, MR_var_char,
        MO_perm_char, MO_var_char
    """
    # ── Design strength values ────────────────────────────────────────────
    phi_d_found = _design_phi(foundation.phi_k, g_phi)
    c_d_found   = foundation.get_design_cohesion(g_c, g_cu)

    height, heel_weight, heel_moment = _heel_fill(wall, backfill)
    layers = []
    for soil, top, bottom in _backfill_layers(backfill, height):
        phi_d = _design_phi(soil.phi_k, g_phi)
        layers.append(BackfillPressure(soil, top, bottom, phi_d, soil.get_design_cohesion(g_c, g_cu),
                                       _select_ka(wall, phi_d, wall.plane_friction)))
    pressure = _soil_pressure(layers)
    Pa_char, M_char = _above(pressure, height)
    q = surcharge.q if surcharge is not None else 0.
    Pa_q_char, M_q_char = _above([(p.top, p.bottom, p.ka*q, p.ka*q) for p in layers], height)
    delta = math.radians(wall.plane_friction + wall.back_lean)
    horizontal, vertical = math.cos(delta), math.sin(delta)

    # The components of each inclined thrust carry the same action factor.
    H_drive = horizontal * (gG_unfav*Pa_char + gQ*Pa_q_char)
    MO_perm_char = horizontal * M_char
    MO_var_char = horizontal * M_q_char
    MO = gG_unfav * MO_perm_char + gQ * MO_var_char

    dead = wall.w_stem + wall.w_base + heel_weight + wall.w_counterforts
    dead_moment = (wall.w_stem * wall.x_stem_centroid + wall.w_base * wall.x_base_centroid
                   + heel_moment + wall.w_counterforts * wall.x_counterfort_centroid)
    V_q = q * wall.b_ground if heel_load else 0.
    N_perm_char = dead + vertical * Pa_char
    MR_perm_char = dead_moment + vertical * Pa_char * wall.x_thrust
    MR_var_char = V_q * (wall.b_base - wall.b_ground/2) + vertical * Pa_q_char * wall.x_thrust
    N_total = gG_weight*dead + gG_unfav*vertical*Pa_char + gQ*(V_q + vertical*Pa_q_char)
    MR = gG_weight*dead_moment + gG_unfav*vertical*Pa_char*wall.x_thrust + gQ*MR_var_char

    return dict(
        layers       = layers,
        pressure     = pressure,
        phi_d_found  = phi_d_found,
        c_d_found    = c_d_found,
        Pa_char      = Pa_char,
        Pa_q_char    = Pa_q_char,
        H_drive      = H_drive,
        N_total      = N_total,
        MR           = MR,
        MO           = MO,
        # EQU characteristic components (always present)
        N_perm_char  = N_perm_char,
        MR_perm_char = MR_perm_char,
        MR_var_char  = MR_var_char,
        MO_perm_char = MO_perm_char,
        MO_var_char  = MO_var_char,
    )


def _check_sliding(
    f            : dict,
    wall         : RetainingWall,
    B_eff        : float,
) -> SlidingResult:
    """
    EC7 GEO sliding check.

    Formula (EC7 §6.5.3):
        Drained   : Rd = N_total * tan(delta_b), effective cohesion neglected
        Undrained : Rd = min(B' * cu_d, 0.4 * N_total)   [foundation phi_k = 0]
        FoS_d = Rd / H_drive >= 1.0

    delta_b is the base-soil friction angle.
    """
    delta_b = _base_friction_angle(wall, f["phi_d_found"])

    R_slide = sliding_resistance(
        f["N_total"], delta_b, f["phi_d_found"], f["c_d_found"], B_eff) / R1_SLIDING

    fos_d  = R_slide / max(f["H_drive"], 1e-9)
    passes = fos_d >= FOS_LIMIT

    return SlidingResult(
        H_drive    = f["H_drive"],
        R_slide    = R_slide,
        fos_d      = fos_d,
        passes     = passes,
        delta_base = delta_b,
        N_total    = f["N_total"],
    )


def _check_overturning(
    f    : dict,
    wall : RetainingWall,
) -> OverturningResult:
    """
    EQU overturning check about the toe.

    Formula (Craig §11.4):
        FoS_d = MR / MO >= 1.0
        e     = B/2 - (MR - MO) / N_total
        Pass  : FoS_d >= 1.0  AND  e <= B/3

    EC7 §6.5.4: resultant must lie within the base (e <= B/2).
    Conventional practice requires e <= B/3 (middle-third rule).
    """
    MR = f["MR"]
    MO = f["MO"]
    N  = f["N_total"]
    B  = wall.b_base

    fos_d = MR / max(MO, 1e-9)

    # Eccentricity: distance of resultant from base centre
    # x_resultant from toe = (MR - MO) / N
    x_res = (MR - MO) / max(N, 1e-9)
    e = abs(B / 2.0 - x_res)

    e_limit = B * ECCENTRICITY_LIMIT_RATIO
    passes  = (fos_d >= FOS_LIMIT) and (e <= e_limit)

    return OverturningResult(
        MR      = MR,
        MO      = MO,
        fos_d   = fos_d,
        e       = e,
        e_limit = e_limit,
        passes  = passes,
    )


def _check_base_pressure(
    f    : dict,
    wall : RetainingWall,
) -> BasePressureResult:
    """
    Base pressure distribution (applied stress, Meyerhof effective-area method).

    Formula (Craig §11.4 / Meyerhof effective area):
        x_res    = (MR - MO) / N      -- resultant x from toe
        e        = |B/2 - x_res|      -- eccentricity from centre
        q_max    = N/B * (1 + 6e/B)   if e <= B/6  (trapezoidal)
        q_min    = N/B * (1 - 6e/B)
        if e > B/6 (partial lift-off):
            q_max = 2N / (3*(B/2 - e))
            q_min = 0  (tension not transmitted)
    """
    N   = f["N_total"]
    MR  = f["MR"]
    MO  = f["MO"]
    B   = wall.b_base

    if not N > 0:
        raise ValueError("No compressive base contact: nonpositive normal force.")
    x_res = (MR - MO) / N
    if not 0 < x_res < B:
        raise ValueError("The wall tips over: the resultant force falls outside the base, so there is no base contact "
                         "to calculate pressures for. Check the dimensions or widen the base.")
    e     = abs(B / 2.0 - x_res)
    B_eff = B - 2.0 * e

    middle_third = e <= B / 6.0

    if middle_third:
        q_max = (N / B) * (1.0 + 6.0 * e / B)
        q_min = (N / B) * (1.0 - 6.0 * e / B)
    else:
        q_max = (2.0 * N) / (3.0 * (B / 2.0 - e))
        q_min = 0.0

    return BasePressureResult(
        N_total      = N,
        e            = e,
        B_eff        = B_eff,
        q_max        = q_max,
        q_min        = q_min,
        middle_third = middle_third,
    )


def _check_bearing_capacity(
    f             : dict,
    wall          : RetainingWall,
    foundation    : Soil,
    base_press    : BasePressureResult,
    g_phi         : float,
    g_c           : float,
    g_cu          : float | None = None,
) -> WallBearingCheck:
    """
    GEO bearing capacity check for the wall base using EC7 Annex D.

    The wall base is treated as an infinitely long strip foundation
    (L → ∞, per-unit-run analysis).  Effective width B' = B - 2e
    accounts for load eccentricity from the overturning check.

    Design friction/cohesion of the FOUNDATION soil are factored:
        phi_d_found = arctan(tan(phi_k_found) / g_phi)  [EC7 §2.4.6.2]
        c_d_found   = c_k_found / g_c

    Embedment Df = soil cover in front of the wall, above the base underside.

    Reference:
        EC7 Annex D (analytical method), §D.2.
        Craig §11.4 (base bearing for retaining walls).
        Bond & Harris — Decoding Eurocode 7, Ch.14.

    :param f:          Force assembly dict (N_total, H_drive).
    :param wall:       RetainingWall geometry.
    :param foundation: Characteristic foundation soil (Soil).
    :param base_press: BasePressureResult (supplies B_eff, eccentricity).
    :param g_phi:      Material factor for friction angle.
    :param g_c:        Material factor for cohesion.
    :return:           WallBearingCheck.
    """
    import math as _math

    # Design strength of foundation soil
    phi_d = _math.degrees(_math.atan(_math.tan(_math.radians(foundation.phi_k)) / g_phi))
    c_d   = foundation.get_design_cohesion(g_c, g_cu)

    # Effective base as strip foundation; clamp e_B to safe range
    B_base  = wall.b_base
    Df      = wall.cover_front

    fdn = Foundation(B=B_base, Df=Df, L=None, e_B=base_press.e)   # strip (L=None)

    N_total = f["N_total"]
    H_drive = f["H_drive"]
    q_applied = N_total / base_press.B_eff

    # Beyond this load the ground under the base slides and Annex D gives no bearing resistance at all.
    cohesion = base_press.B_eff * c_d
    if H_drive > (N_total + cohesion / _math.tan(_math.radians(phi_d)) if phi_d > 0 else cohesion) > 0:
        return WallBearingCheck(B_eff=base_press.B_eff, Df=Df, N_total=N_total, H_drive=H_drive, q_applied=q_applied,
                                q_ult=0.0, utilisation=_math.inf, passes=False)

    br = bearing_resistance_ec7(
        foundation  = fdn,
        phi_d       = phi_d,
        c_d         = c_d,
        gamma_soil  = foundation.gamma,
        V           = N_total if H_drive > 0 else None,
        H           = H_drive,
        beta_ground = 0.0,
    )

    utilisation = q_applied / max(br.q_ult, 1e-9)
    passes      = utilisation <= 1.0

    return WallBearingCheck(
        B_eff       = base_press.B_eff,
        Df          = Df,
        N_total     = N_total,
        H_drive     = H_drive,
        q_applied   = q_applied,
        q_ult       = br.q_ult,
        utilisation = utilisation,
        passes      = passes,
    )


def _check_equ_overturning(
    wall      : RetainingWall,
    backfill  : Soil | Stratigraphy,
    surcharge : UniformSurcharge | None,
    factors: Factors = EN,
) -> EquOverturningResult:
    """
    EQU overturning check using EC7 Table A.2 partial factors.

    This is the NORMATIVE overturning check per EC7 §2.4.7.2.
    It uses:
        γ_G,unfav = 1.10  for permanent destabilising (active thrust)
        γ_G,fav   = 0.90  for permanent stabilising  (self-weight, backfill)
        γ_Q       = 1.50  for variable destabilising (surcharge lateral)
        Variable restoring = 0.00 (conservative: surcharge on heel excluded)

    Material factors: Table A.2 divides tan phi' by 1.25 (factors.equ_phi).

    Formula (Bond & Harris §14.3, EC7 Table A.2):
        Ka        = Ka(phi_d),  tan phi_d = tan phi_k / 1.25
        Pa_char   = ½ · Ka · γ · h²   [action factor 1]
        Pa_q_char = Ka · q · h        [surcharge lateral thrust]

        MR_perm_char = Σ (permanent stabilising forces × lever arms)
        MO_perm_char = Pa_char · y_Pa   [from toe]
        MO_var_char  = Pa_q_char · y_Pa_q

        MR_equ = 0.90 × MR_perm_char
        MO_equ = 1.10 × MO_perm_char + 1.50 × MO_var_char
        N_equ  = 0.90 × N_perm_char

        FoS_d = MR_equ / MO_equ  (must be >= 1.0)
        e_equ = |B/2 − (MR_equ − MO_equ) / N_equ|  (must be <= B/3)

    Reference:
        EC7 EN 1997-1:2004, §2.4.7.2, Table A.2.
        Bond & Harris – Decoding Eurocode 7, §14.3.
        Craig's Soil Mechanics, 9th ed., §11.4.

    :param wall:      RetainingWall geometry.
    :param backfill:  Characteristic backfill Soil or layers. Cohesion gets no credit.
    :param surcharge: Applied surface surcharge, or None.
    :return:          EquOverturningResult.
    """
    height, heel_weight, heel_moment = _heel_fill(wall, backfill)
    layers = []
    for soil, top, bottom in _backfill_layers(backfill, height):
        phi_d = _design_phi(soil.phi_k, factors.equ_phi)
        layers.append(BackfillPressure(soil, top, bottom, phi_d, 0.0, _select_ka(wall, phi_d, wall.plane_friction)))
    q = surcharge.q if surcharge is not None else 0.
    Pa_char, M_char = _above(_soil_pressure(layers), height)
    _, M_q_char = _above([(p.top, p.bottom, p.ka*q, p.ka*q) for p in layers], height)
    delta = math.radians(wall.plane_friction + wall.back_lean)
    V_active_char = Pa_char * math.sin(delta)
    N_perm_char = (wall.w_stem + wall.w_base + heel_weight
                   + wall.w_counterforts + V_active_char)
    MR_perm_char = (
        wall.w_stem * wall.x_stem_centroid + wall.w_base * wall.x_base_centroid
        + heel_moment + wall.w_counterforts * wall.x_counterfort_centroid
        + V_active_char * wall.x_thrust
    )
    # No credit for stabilising variable loads in the EQU check.
    MO_perm_char = M_char * math.cos(delta)
    MO_var_char = M_q_char * math.cos(delta)

    MR_equ = factors.equ_g_fav * MR_perm_char
    MO_equ = factors.equ_g_unfav * MO_perm_char + factors.equ_q * MO_var_char
    N_equ  = factors.equ_g_fav * N_perm_char

    fos_d  = MR_equ / max(MO_equ, 1e-9)
    x_res  = (MR_equ - MO_equ) / max(N_equ, 1e-9)
    e      = abs(wall.b_base / 2.0 - x_res)
    e_limit= wall.b_base * ECCENTRICITY_LIMIT_RATIO
    passes = (fos_d >= FOS_LIMIT) and (e <= e_limit)

    return EquOverturningResult(
        MR_perm_char = MR_perm_char,
        MO_perm_char = MO_perm_char,
        MO_var_char  = MO_var_char,
        MR_equ       = MR_equ,
        MO_equ       = MO_equ,
        N_equ        = N_equ,
        fos_d        = fos_d,
        e            = e,
        e_limit      = e_limit,
        passes       = passes,
    )


def _stem_ka(wall: RetainingWall, phi_d: float) -> float:
    """Horizontal pressure coefficient on the stem."""
    return (_select_ka(wall, phi_d, wall.stem_friction)
            * math.cos(math.radians(wall.stem_friction + wall.back_lean)))


def _stem_pressure(wall, backfill, surcharge, layers, gamma_G=1.0, gamma_Q=1.0) -> list:
    """Horizontal pressure on the stem from soil and surcharge, without cohesion credit."""
    # The stem starts at the backfill level at the wall, not at the higher level above the heel.
    spans = [BackfillPressure(soil, top, bottom, 0.0, 0.0, _stem_ka(wall, p.phi_d))
             for (soil, top, bottom), p in zip(_backfill_layers(backfill, wall.h_wall), layers)]
    q = surcharge.q if surcharge is not None else 0.0
    return ([(a, b, gamma_G*p, gamma_G*r) for a, b, p, r in _soil_pressure(spans)]
            + [(p.top, p.bottom, gamma_Q*p.ka*q, gamma_Q*p.ka*q) for p in spans])


def _compute_stem_structural(
    wall      : RetainingWall,
    backfill  : Soil | Stratigraphy,
    surcharge : "UniformSurcharge | None",
    comb      : WallCombinationResult,
    n_points  : int = 20,
) -> StemStructuralResult:
    """
    Computes the bending moment and shear force distribution along the
    cantilever stem under the horizontal component of the active pressure.
    Use design strength but unfactored actions, excluding cohesion. This is
    a load diagram, not a factored structural design envelope.

    Reference:
        Craig's Soil Mechanics, 9th ed., §11.2.
        Das, B.M. (2019). Principles of Geotechnical Engineering, §11.5.

    :param wall:      RetainingWall geometry.
    :param backfill:  Characteristic backfill Soil or layers (gamma used for weight).
    :param surcharge: Applied surcharge, or None.
    :param comb:      Combination whose Ka is used in each layer.
    :param n_points:  Number of diagram nodes (default 20).
    :return:          StemStructuralResult with M_max, V_max and full diagram.
    """
    h = wall.h_wall
    pressure = _stem_pressure(wall, backfill, surcharge, comb.layers)

    diagram: list[StemPoint] = []
    dz = h / max(n_points - 1, 1)

    for i in range(n_points):
        z = i * dz
        V, M = _above(pressure, z)
        diagram.append(StemPoint(z=round(z, 6), M=round(M, 6), V=round(V, 6)))

    # Peak values at fixed end z = h
    V_max, M_max = _above(pressure, h)

    return StemStructuralResult(
        ka      = None if comb.ka is None else _stem_ka(wall, comb.phi_d),
        phi_d   = comb.phi_d,
        q_sur   = surcharge.q if surcharge is not None else 0.0,
        M_max   = M_max,
        V_max   = V_max,
        z_M_max = h,
        diagram = diagram,
        n_points= n_points,
    )


def _stem_design(wall, backfill, surcharge, comb) -> tuple[float, float]:
    """Design moment and shear at the stem base, per metre run, with factored actions."""
    shear, moment = _above(_stem_pressure(wall, backfill, surcharge, comb.layers,
                                          comb.gG_unfav, comb.gQ), wall.h_wall)
    return moment, shear


def _run_combination(
    label    : str,
    wall     : RetainingWall,
    backfill : Soil | Stratigraphy,
    foundation: Soil,
    surcharge : UniformSurcharge | None,
    gG_unfav : float,
    gG_fav   : float,
    gQ       : float,
    g_phi    : float,
    g_c      : float,
    g_cu     : float | None = None,
) -> WallCombinationResult:
    """Runs one complete DA1 combination and returns WallCombinationResult."""
    def forces(weight, heel_load):
        return _assemble_forces(wall, backfill, foundation, surcharge,
                                gG_unfav, weight, gQ, g_phi, g_c, heel_load, g_cu)

    # Sliding and overturning: light wall, no surcharge standing on the heel.
    f        = forces(gG_fav, False)
    sliding  = _check_sliding(f, wall, _check_base_pressure(f, wall).B_eff)
    overturn = _check_overturning(f, wall)

    # Bearing: more load raises N but reduces eccentricity, so try each arrangement.
    trials = []
    for weight in sorted({gG_fav, gG_unfav}):
        for heel_load in (False, True):
            trial = forces(weight, heel_load)
            pressure = _check_base_pressure(trial, wall)
            trials.append((_check_bearing_capacity(
                trial, wall, foundation, pressure, g_phi, g_c, g_cu), pressure))
    bearing, base_press = max(trials, key=lambda t: t[0].utilisation)

    # All three checks must pass (sliding + overturning + bearing)
    passes = sliding.passes and overturn.passes and bearing.passes
    single = f["layers"][0] if isinstance(backfill, Soil) else None

    return WallCombinationResult(
        label      = label,
        gG_unfav   = gG_unfav,
        gQ         = gQ,
        g_phi      = g_phi,
        g_c        = g_c,
        phi_d      = single.phi_d if single else None,
        c_d        = single.c_d if single else None,
        ka         = single.ka if single else None,
        Pa         = f["Pa_char"],
        sliding    = sliding,
        overturn   = overturn,
        base_press = base_press,
        bearing    = bearing,
        passes     = passes,
        layers     = f["layers"],
        pressure   = f["pressure"],
    )


# ============================================================
#  Public API
# ============================================================

def analyse_wall_da1(
    wall       : RetainingWall,
    backfill   : Soil | Stratigraphy,
    foundation : Soil,
    surcharge  : UniformSurcharge | None = None,
    factors: Factors = EN,
) -> WallResult:
    """
    EC7 DA1 (GEO) + EQU retaining wall ULS verification.

    Failure modes checked:
        GEO  C1 & C2 — Sliding   (Tables A.3/A.4, R1 set, Table A.13)
        GEO  C1 & C2 — Bearing   (Tables A.3/A.4, R1 set; EC7 Annex D)
        EQU          — Overturning (Table A.2; §2.4.7.2)
        REF  C1 & C2 — Overturning with GEO factors (reference only)

    Counterfort walls: the ribs are triangles and the soil they replace is
    deducted from the soil above the heel.

    Shear key: geometry accepted; passive resistance on the key is a future
    upgrade (Sprint 7). A warning is issued advising that the shear-key
    passive contribution is not yet included in the sliding check.

    Stem structural check (Sprint 5): bending moment diagram produced using
    the governing combination's Ka and phi_d (Craig §11.2).

    Overall PASS = GEO C1 slides + GEO C2 slides
                 + GEO C1 bearing + GEO C2 bearing
                 + EQU overturning

    :param wall:       RetainingWall geometry (cantilever / L-wall / counterfort).
    :param backfill:   Characteristic soil behind the wall, or a Stratigraphy of level
                       layers with depths from the top of the wall. Each layer uses its
                       own Ka on the weight of all soil above it.
    :param foundation: Characteristic soil beneath the base slab.
    :param surcharge:  Optional surface surcharge on backfill.
    :return:           WallResult with DA1 combinations + EQU check.

    Reference:
        EC7 §2.4.7.2, §9; Tables A.2/A.3/A.4/A.13; Annex D.
        Bond & Harris – Decoding Eurocode 7, §14.
        Craig's Soil Mechanics, 9th ed., §11.2–11.4.
    """
    warnings: list[str] = []

    if wall.plane_friction < 0:
        warnings.append(
            f"The ground falls away behind the wall. The earth pressure at the rear of the heel is taken parallel to it, "
            f"at {wall.plane_friction:g}°, so it pushes and lifts the wall. This is the safe limit for a wall with a heel; "
            "the entered wall friction is not used."
        )
    elif wall.plane_friction < wall.delta_wall:
        warnings.append(
            f"Wall friction δ = {wall.delta_wall:g}° is counted as {wall.plane_friction:g}°. The earth pressure acts on "
            "a vertical plane through the soil at the rear of the heel, where friction is limited to the slope of "
            "the backfill."
        )
    if wall.beta_backfill or wall.plane_friction:
        warnings.append(
            f"Earth pressure acts on a vertical plane at the rear of the heel, down to the base underside, inclined at "
            f"{wall.plane_friction:g}°. Check this angle and height for the project."
        )
    if wall.b_heel <= 0:
        warnings.append(
            f"Heel b_heel = {wall.b_heel:.3f} m ≤ 0. "
            "Soil weight above heel is zero; overturning resistance may be very low."
        )

    if wall.shear_key_depth > 0:
        warnings.append(
            f"Shear key specified (depth={wall.shear_key_depth:.2f} m, "
            f"width={wall.shear_key_width:.2f} m). "
            "Passive resistance on the key face is NOT yet included in the sliding check "
            "(Sprint 6 geometry only — passive key contribution deferred to Sprint 7). "
            "Result is conservative."
        )

    if wall.wall_type == 'counterfort':
        warnings.append(
            f"Counterforts are taken as triangles, {wall.b_heel:g} m wide at the base and zero at the top: "
            f"{wall.w_counterforts:.1f} kN/m of concrete, with the soil they replace deducted."
        )

    # ── GEO DA1 Combination 1  (A1 + M1 + R1) ────────────────────────────
    comb1 = _run_combination(
        "DA1-C1", wall, backfill, foundation, surcharge,
        gG_unfav = factors.a1_g, gG_fav = C1_G_FAV,
        gQ = factors.a1_q, g_phi = C1_PHI, g_c = C1_C,
    )

    # ── GEO DA1 Combination 2  (A2 + M2 + R1) ────────────────────────────
    comb2 = _run_combination(
        "DA1-C2", wall, backfill, foundation, surcharge,
        gG_unfav = C2_G_UNFAV, gG_fav = C2_G_FAV,
        gQ = factors.a2_q, g_phi = factors.m2_phi, g_c = factors.m2_c, g_cu = factors.m2_cu,
    )

    governing = comb1 if comb1.sliding.fos_d <= comb2.sliding.fos_d else comb2
    if not min(comb1.bearing.q_ult, comb2.bearing.q_ult) > 0:
        warnings.append(
            "The wall slides: the horizontal force is more than the ground under the base can carry, so there is no "
            "bearing resistance. Bearing is shown as ∞."
        )

    # ── EQU Overturning (Table A.2 — normative per EC7 §2.4.7.2) ─────────
    equ_overturn = _check_equ_overturning(wall, backfill, surcharge, factors)

    # Issue advisory if GEO passes but EQU fails (common mistake).
    if comb1.overturn.passes and comb2.overturn.passes and not equ_overturn.passes:
        warnings.append(
            "GEO overturning check passes, but EQU overturning (Table A.2) FAILS. "
            "EQU uses γ_G,fav=0.90 (vs 1.00 for GEO) — normative check governs."
        )

    # ── Stem structural check (Craig §11.2) ──────────────────────────────
    stem = _compute_stem_structural(
        wall=wall, backfill=backfill, surcharge=surcharge, comb=governing)
    stem.design = {key: _stem_design(wall, backfill, surcharge, comb)
                   for key, comb in (("comb1", comb1), ("comb2", comb2))}

    # ── Overall pass (GEO sliding/bearing both combs + EQU overturn) ──────
    geo_passes = comb1.passes and comb2.passes
    passes     = geo_passes and equ_overturn.passes

    return WallResult(
        wall         = wall,
        backfill     = backfill,
        foundation   = foundation,
        surcharge    = surcharge,
        comb1        = comb1,
        comb2        = comb2,
        governing    = governing,
        equ_overturn = equ_overturn,
        stem         = stem,
        passes       = passes,
        warnings     = warnings,
    )

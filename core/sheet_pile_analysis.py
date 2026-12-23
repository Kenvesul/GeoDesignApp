"""
sheet_pile_analysis.py — Propped and cantilever sheet piles.

Propped walls use the classical Blum (1931) free-earth support method as
presented in Craig's Soil Mechanics, 9th ed., §12.2. Cantilever walls use the
simplified fixed-earth method. Both apply the EC7 DA1 partial factors.

Scope
-----
  • Propped/anchored or cantilever sheet pile in homogeneous cohesionless soil.
  • Rankine earth pressure coefficients (Ka, Kp).
  • Optional uniform surcharge on the retained surface.
  • Optional water table on the retained side, with water at the excavation
    level in front and submerged passive soil. Solved with still water and with
    seepage around the toe; the larger depth, prop force and moment are used.
  • Hydraulic heave of the ground in front (EC7 §10.3, HYD).
  • Unplanned excavation allowance (EC7 §9.3.2.2).
  • EC7 DA1: combination C1 (A1+M1+R1) and C2 (A2+M2+R1).
  • Outputs: minimum embedment depth d_min, prop force T, pressure diagram,
    maximum bending moment and its depth, full DA1 result.

NOT in scope:
  • Fixed-earth support of propped walls; wall movement.
  • Cohesive soils (c' > 0) in the embedded zone.
  • Interface friction (δ ≠ 0); Coulomb Ka/Kp.
  • Rowe's moment reduction.
  • Seismic forces.

Free-earth support method (Craig §12.2)
----------------------------------------
For a propped wall with prop at depth z_prop from the top of the retained
soil (z_prop = 0 means prop at the very top):

  1. Compute active pressure on retained side and passive on embedded side.
  2. Take moments about the prop location.
  3. Solve the resulting cubic equation in d (embedment depth) numerically.
  4. Compute prop force from horizontal equilibrium.
  5. Find maximum bending moment from the shear-force diagram.

Cantilever walls: simplified fixed-earth method (Craig §12.1; Padfield & Mair 1984)
-----------------------------------------------------------------------------------
A cantilever turns about a point O near its toe. Below O the pressures reverse.

  1. Replace the pressures below O by one force R acting at O.
  2. Moments about O of the pressures above it give the depth d0 to O.
  3. Horizontal equilibrium gives R.
  4. Add 20 % of d0 below O, or more if the reversed pressure over that length
     cannot supply R.
  5. The largest moment is where the shear is zero, above O.

Seepage and hydraulic heave
---------------------------
With water at z_w behind and at the design excavation level in front, the head
difference is Δh. Uniform ground loses it along the path down behind the wall
and up in front. Half is taken as lost on each side of the toe, d below the
design level:

    water pressure at the toe   γ_w (d + Δh/2), linear on both sides
    upward gradient in front    i = Δh / (2 d)
    heave (EC7 eq. 2.9b)        γ_G;dst · i · γ_w · d  <=  γ_G;stb · γ' · d

verification/flow.py solves the flow equation: the mean head in front stays below
half if the excavation is at least MIN_WIDTH_RATIO times d wide. Upward flow
is stronger in a narrower one, so guards.method_limits withholds a PASS there.

EC7 DA1 partial factors (Table A.4 — GEO)
-----------------------------------------
  C1 (A1+M1+R1):  γ_G=1.35, γ_Q=1.50, γ_φ=1.00  (actions factored, strength char.)
  C2 (A2+M2+R1):  γ_G=1.00, γ_Q=1.30, γ_φ=1.25  (strength factored)

  γ_G applies to active, water and passive pressure alike: they come from the
  same ground and water (single source, EC7 §2.4.2(9)P note). γ_Q applies to the
  pressure from the surcharge.

For embedded walls, EC7 §9.7.4 specifies that the partial factor γ_φ is
applied to tan φ', giving:
    tan φ'_d = tan φ'_k / γ_φ
    Ka_d, Kp_d derived from φ'_d.

C2 with γ_φ=1.25 governs the embedment depth for dense sands (φ'>30°).
C1 with factored actions can govern the prop force.

Geometry sign convention
------------------------
    z  = 0      : prop level (top of wall or anchor point)
    z  = h_prop : excavation level  (= h_retained - |z_prop_from_top|)
    z  > h_prop : embedded section  (d = z − h_prop)

References
----------
Blum, H. (1931). Einspannungsverhältnisse bei Bohlwerken. Wilhelm Ernst
    & Sohn, Berlin.
Craig's Soil Mechanics, 9th ed., §12.2 (Knappett & Craig).
EC7 EN 1997-1:2004, §9.7, Tables A.4/A.13.
Bond, A. & Harris, A. (2008). Decoding Eurocode 7. Taylor & Francis, §12.
Das, B.M. (2019). Principles of Geotechnical Engineering, §11.6.
"""

from __future__ import annotations

import math

from core.design_basis import EN, Factors
from dataclasses import dataclass, field

from models.sheet_pile import SheetPile
from models.soil import Soil


# ── Constants ─────────────────────────────────────────────────────────────────

GAMMA_W: float = 9.81   # Unit weight of water (kN/m³)

# EC7 DA1 partial factors that no National Annex changes. The others come from core/design_basis.py.
# C1 (A1 + M1 + R1): actions factored, characteristic strength
DA1_C1_GAMMA_PHI: float = 1.00   # M1 — characteristic

# C2 (A2 + M2 + R1): characteristic actions, factored strength
DA1_C2_GAMMA_G:   float = 1.00   # A2 permanent unfavourable

_DEPTH_TOL: float = 1e-10   # bisection tolerance on toe depth (m)

# Least excavation width, as a multiple of the wall depth below the design level, for which
# half the head difference at the toe is on the safe side (about exact with kh = 4 kv).
MIN_WIDTH_RATIO: float = 4.0


# ── Result containers ─────────────────────────────────────────────────────────

@dataclass
class PressurePoint:
    """
    A single point on the earth pressure diagram.

    Attributes
    ----------
    z       : Depth below the TOP of the wall (m), not from prop.
    z_datum : Depth relative to the excavation (dredge) level (m).
              Negative = above excavation.  Positive = embedded.
    p_a     : Effective active earth pressure at this depth (kPa).
    p_p     : Effective passive earth pressure at this depth (kPa).
    u       : Net water pressure at this depth (kPa): retained side less front.
    p_net   : Net pressure = p_a − p_p + u (kPa).
              Positive → towards excavation side (active dominates).
    """
    z       : float
    z_datum : float
    p_a     : float
    p_p     : float
    u       : float = 0.0
    p_net   : float = 0.0


@dataclass
class SheetPileCombResult:
    """
    EC7 DA1 result for one combination (C1 or C2).

    Attributes
    ----------
    label        : 'DA1-C1' or 'DA1-C2'.
    gamma_G      : Partial factor on permanent actions (soil and water).
    gamma_Q      : Partial factor on the surcharge.
    gamma_phi    : Partial factor on tan φ'.
    phi_d_deg    : Design friction angle φ'_d (degrees).
    Ka_d         : Design active earth pressure coefficient.
    Kp_d         : Design passive earth pressure coefficient.
    d_min        : Minimum toe depth below the planned excavation level (m),
                   including the over-dig allowance.
    T_k          : Design prop force per unit width (kN/m). The name is kept
                   for saved projects; the value includes the action factors.
    z_Mmax       : Depth of maximum bending moment below the prop (m), or below
                   the top of a cantilever.
    M_max        : Maximum design bending moment per unit width (kN·m/m).
    converged    : True if the moment equation solver converged.
    d0           : Cantilever only: depth of the turning point O below the
                   design excavation level (m).
    d_extra      : Cantilever only: length added below O (m).
    R_toe        : Cantilever only: force R at O from the soil below it (kN/m).
    water_case   : 'still' or 'seepage', whichever needs the larger depth. T_k and M_max are
                   the largest of the two. None without water.
    """
    label     : str
    gamma_phi : float
    phi_d_deg : float
    Ka_d      : float
    Kp_d      : float
    d_min     : float
    T_k       : float
    z_Mmax    : float
    M_max     : float
    converged : bool = True
    gamma_G   : float = 1.0
    gamma_Q   : float = 1.0
    d0        : float | None = None
    d_extra   : float | None = None
    R_toe     : float | None = None
    water_case: str | None = None


@dataclass
class SheetPileResult:
    """
    Complete result from analyse_sheet_pile_da1().

    Attributes
    ----------
    pile          : The input SheetPile model (with d_embed set to d_design).
    soil          : The input Soil.
    Ka_k, Kp_k    : Characteristic Ka, Kp (γ_φ=1.00).
    comb1, comb2  : DA1 combination results.
    governing     : The governing combination (higher d_min).
    d_design      : Governing design embedment depth (m), the largest of d_min in C1 and C2
                    and d_heave.
    d_heave       : Depth needed against hydraulic heave (m), measured like d_min. None if dry.
    heave_use     : Heave utilisation at d_design. None if dry.
    T_design      : Governing prop force (kN/m).
    M_max_design  : Governing maximum bending moment (kN·m/m).
    pressure_diagram : List of PressurePoint objects for the characteristic
                       (unfactored) pressure diagram.
    passes        : True if the wall passes both combinations.
    overdig       : Unplanned excavation allowance used (m).
    warnings      : List of informational/advisory strings.
    """
    pile             : SheetPile
    soil             : Soil
    Ka_k             : float
    Kp_k             : float
    comb1            : SheetPileCombResult
    comb2            : SheetPileCombResult
    governing        : SheetPileCombResult
    d_design         : float
    T_design         : float
    M_max_design     : float
    pressure_diagram : list[PressurePoint] = field(default_factory=list)
    passes           : bool = True
    overdig          : float = 0.0
    d_heave          : float | None = None
    heave_use        : float | None = None
    warnings         : list[str] = field(default_factory=list)

    @property
    def depth_case(self) -> str:
        """What sets d_design."""
        heave = self.d_heave is not None and self.d_heave > self.governing.d_min
        return "HYD heave" if heave else self.governing.label

    @property
    def moment_case(self) -> SheetPileCombResult:
        return max((self.comb1, self.comb2), key=lambda case: case.M_max)

    @property
    def prop_case(self) -> SheetPileCombResult:
        return max((self.comb1, self.comb2), key=lambda case: case.T_k)

    def summary(self) -> str:
        cantilever = self.pile.is_cantilevered
        lines = [
            f"SheetPile — {'Cantilever' if cantilever else 'Free-Earth Support'} (EC7 DA1)",
            f"  Pile:        {self.pile.label}  h={self.pile.h_retained:.2f}m",
            f"  Soil:        {self.soil.name}  φ'={self.soil.phi_k:.1f}°  γ={self.soil.gamma:.1f} kN/m³",
            f"  Ka_k={self.Ka_k:.4f}  Kp_k={self.Kp_k:.4f}",
            f"  Governing:   {self.governing.label}  (φ'_d={self.governing.phi_d_deg:.2f}°)",
            f"  d_design:    {self.d_design:.4f} m  (includes over-dig {self.overdig:.2f} m)",
            f"  T (prop):    {self.T_design:.3f} kN/m",
            f"  M_max:       {self.M_max_design:.3f} kN·m/m  @ z={self.moment_case.z_Mmax:.3f} m "
            f"below {'top' if cantilever else 'prop'}",
            f"  Passes:      {'✅ YES' if self.passes else '❌ NO'}",
        ]
        if self.warnings:
            lines += [f"  ⚠ {w}" for w in self.warnings]
        return "\n".join(lines)


# ── Pressure coefficient helpers ──────────────────────────────────────────────

def ka_rankine(phi_deg: float) -> float:
    """
    Rankine active earth pressure coefficient.

    Ka = tan²(45° − φ'/2)

    Reference: Craig §11.3, eq. (11.1). Rankine (1857).

    :param phi_deg: Friction angle φ' (degrees).
    :return: Ka (dimensionless).
    """
    if not (0.0 <= phi_deg < 90.0):
        raise ValueError(f"phi_deg must be in [0, 90), got {phi_deg}")
    return math.tan(math.radians(45.0 - phi_deg / 2.0)) ** 2


def kp_rankine(phi_deg: float) -> float:
    """
    Rankine passive earth pressure coefficient.

    Kp = tan²(45° + φ'/2)

    Reference: Craig §11.3, eq. (11.2). Rankine (1857).

    :param phi_deg: Friction angle φ' (degrees).
    :return: Kp (dimensionless).
    """
    if not (0.0 <= phi_deg < 90.0):
        raise ValueError(f"phi_deg must be in [0, 90), got {phi_deg}")
    return math.tan(math.radians(45.0 + phi_deg / 2.0)) ** 2


def _design_phi(phi_k: float, gamma_phi: float) -> float:
    """
    Factored design friction angle.

    tan φ'_d = tan φ'_k / γ_φ

    Reference: EC7 §2.4.6.2(3)P; Table A.4 M1/M2.

    :param phi_k:     Characteristic friction angle (degrees).
    :param gamma_phi: Partial factor on tan φ' (1.00 for C1, 1.25 for C2).
    :return: Design friction angle φ'_d (degrees).
    """
    tan_phi_d = math.tan(math.radians(phi_k)) / gamma_phi
    return math.degrees(math.atan(tan_phi_d))


# ── Net design pressure ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class _NetPressure:
    """
    Net horizontal pressure on the wall (kPa), positive toward the excavation.

        p(z) = uniform + Σ slope × (z − start)   over ramps with start < z

    z is depth below the top of the retained soil.
    """
    uniform : float
    ramps   : tuple[tuple[float, float], ...]   # (start depth, slope)

    def at(self, z: float) -> float:
        return self.uniform + sum(m * max(0.0, z - a) for a, m in self.ramps)

    def force_above(self, z: float) -> float:
        return self.uniform * z + sum(m * max(0.0, z - a)**2 / 2.0 for a, m in self.ramps)

    def moment_above(self, z: float) -> float:
        """Moment about depth z of the pressure acting above it."""
        return self.uniform * z**2 / 2.0 + sum(m * max(0.0, z - a)**3 / 6.0 for a, m in self.ramps)


def _net_pressure(
    Ka: float, Kp: float, gamma: float, q: float, z_w: float | None,
    dredge: float, gamma_w: float, gamma_G: float, gamma_Q: float,
    front_w: float | None = None,
) -> _NetPressure:
    """
    Assemble the factored net pressure for one combination.

    Active soil, water and passive soil come from one source, so γ_G applies to
    all of them. The surcharge takes γ_Q. With water behind the wall, water also
    stands at the dredge level in front, where the passive soil is submerged.

    gamma_w is the rise of water pressure per metre of depth behind the wall and
    front_w in front. Both are the unit weight of water if it stands still.
    """
    front_w = gamma_w if front_w is None else front_w
    ramps = [(0.0, gamma_G * Ka * gamma)]
    if z_w is None:
        ramps.append((dredge, -gamma_G * Kp * gamma))
    else:
        ramps.append((z_w, gamma_G * (1.0 - Ka) * gamma_w))
        ramps.append((dredge, -gamma_G * (Kp * (gamma - front_w) + front_w)))
    return _NetPressure(gamma_Q * Ka * q, tuple(ramps))


def _seepage(z_w: float, dredge: float, toe: float, gamma_w: float) -> tuple[float, float]:
    """Rise of water pressure per metre behind and in front of the wall, half the head lost on each side."""
    head, d = dredge - z_w, toe - dredge
    return gamma_w * (1 - head / (2 * (head + d))), gamma_w * (1 + head / (2 * d))


def default_overdig(h: float, z_prop: float) -> float:
    """
    Unplanned excavation allowance Δa (EC7 §9.3.2.2).

    10 % of the height between the prop and the excavation, at most 0.5 m. A
    cantilever takes 10 % of its whole retained height: use z_prop = 0.

    :param h:      Retained height (m).
    :param z_prop: Prop depth below the top of the retained soil (m).
    """
    return min(0.5, 0.10 * (h - z_prop))


# ── Core solver ───────────────────────────────────────────────────────────────

def _solve_toe(
    load   : _NetPressure,
    dredge : float,
    z_prop : float,
    d_max  : float = 50.0,
    tol    : float = _DEPTH_TOL,
) -> tuple[float, bool]:
    """
    Toe depth (m below top) at which moments about the prop balance.

    Reference: Craig §12.2, eq. (12.1).

    :return: (toe depth, converged).
    """
    def moment_about_prop(toe: float) -> float:
        return load.force_above(toe) * (toe - z_prop) - load.moment_above(toe)

    lo, hi, limit = dredge, dredge + 0.5, dredge + d_max
    while moment_about_prop(hi) > 0 and hi < limit:
        hi = min(dredge + 2.0 * (hi - dredge), limit)
    if moment_about_prop(lo) < 0 or moment_about_prop(hi) > 0:
        return hi, False
    while hi - lo > tol:
        mid = (lo + hi) / 2.0
        if moment_about_prop(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0, True


def _solve_cantilever(
    load   : _NetPressure,
    below  : _NetPressure,
    dredge : float,
    d_max  : float = 50.0,
    tol    : float = _DEPTH_TOL,
) -> tuple[float, float, float, float, float] | None:
    """
    Simplified fixed-earth solution for a wall with no prop.

    Net pressure falls steadily below the dredge level, so the moment about a
    depth z rises once and then falls: there is one turning point O.

    :param load:   Net pressure above O.
    :param below:  Net pressure below O, where the wall presses back into the
                   retained soil. Also positive toward the excavation.
    :return: (depth of O, length added below O, R at O, depth of peak moment,
             peak moment), depths below top; None if O is deeper than d_max.
    """
    def crossing(f, lo: float, hi: float) -> float:
        while hi - lo > tol:
            mid = (lo + hi) / 2.0
            if f(mid) > 0:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2.0

    limit = dredge + d_max
    if load.moment_above(limit) > 0:
        return None
    pivot = crossing(load.moment_above, dredge, limit)
    reaction = -load.force_above(pivot)

    # 20 % of the depth to O, or the length whose reversed pressure supplies R
    start, extra = below.force_above(pivot), 0.20 * (pivot - dredge)
    if below.force_above(pivot + extra) - start < reaction:
        extra = crossing(lambda x: reaction - below.force_above(pivot + x) + start, extra, d_max)

    peak = crossing(load.force_above, dredge, pivot)
    return pivot, extra, reaction, peak, load.moment_above(peak)


def _max_bending_moment(
    load: _NetPressure, T: float, z_prop: float, toe: float,
) -> tuple[float, float]:
    """Integrate the full wall, returning peak depth below prop and absolute M."""
    cuts = sorted({0.0, z_prop, toe, *(a for a, _ in load.ramps)})
    shear = moment = peak = depth = 0.
    for a, b in zip(cuts, cuts[1:]):
        if a == z_prop:
            shear -= T
        length = b - a
        p = load.at(a)
        slope = (load.at(b) - p) / length
        # Shear is quadratic between load breaks. Include the prop cusp.
        candidates = [length]
        disc = p*p - 2*slope*shear
        if slope and disc >= 0:
            candidates.extend((sign*math.sqrt(disc) - p)/slope for sign in (-1, 1))
        elif not slope and p:
            candidates.append(-shear/p)
        for t in candidates:
            if 0 <= t <= length:
                value = abs(moment + shear*t + p*t*t/2 + slope*t**3/6)
                if value > peak:
                    peak, depth = value, a+t
        moment += shear*length + p*length**2/2 + slope*length**3/6
        shear += p*length + slope*length**2/2
    if not (abs(shear) <= 1e-6*max(1, T) and abs(moment) <= 1e-6*max(1, peak)):
        raise ValueError("Free toe force or moment equilibrium failed.")
    return depth-z_prop, peak


def _build_pressure_diagram(
    Ka      : float,
    Kp      : float,
    gamma   : float,
    h       : float,
    overdig : float,
    toe     : float,
    q       : float = 0.0,
    z_w     : float | None = None,
    gamma_w : float = GAMMA_W,
    n_embed : int   = 20,
    front_w : float | None = None,
) -> list[PressurePoint]:
    """
    Characteristic pressure diagram for reporting, over the design wall length.

    Depths are relative to the TOP of the retained soil.
    """
    dredge = h + overdig
    wet    = z_w is not None
    load   = _net_pressure(Ka, Kp, gamma, q, z_w, dredge, gamma_w, 1.0, 1.0, front_w)
    front_w = gamma_w if front_w is None else front_w
    depths = {0.0, h, dredge, *(dredge + i * (toe - dredge) / n_embed for i in range(1, n_embed + 1))}
    if wet:
        depths.add(z_w)

    points = []
    for z in sorted(depths):
        u_back  = gamma_w * max(0.0, z - z_w) if wet else 0.0
        u_front = front_w * max(0.0, z - dredge) if wet else 0.0
        points.append(PressurePoint(
            z=round(z, 4), z_datum=round(z - h, 4),
            p_a=round(Ka * (gamma * z + q - u_back), 4),
            p_p=round(Kp * (gamma * max(0.0, z - dredge) - u_front), 4),
            u=round(u_back - u_front, 4),
            p_net=round(load.at(z), 4),
        ))
    return points


# ── Public API ────────────────────────────────────────────────────────────────

def analyse_sheet_pile_da1(
    pile       : SheetPile,
    soil       : Soil,
    q          : float = 0.0,
    z_w        : float | None = None,
    gamma_w    : float = GAMMA_W,
    overdig    : float | None = None,
    factors: Factors = EN,
) -> SheetPileResult:
    """
    Propped (free-earth) or cantilever (fixed-earth) analysis + EC7 DA1 verification.

    The minimum embedment depth is the larger of the DA1-C1 and DA1-C2 values.
    Envelope embedment, prop force and absolute peak moment separately.

    EC7 DA1 approach for embedded walls (§9.7.4):
      C1 (A1+M1+R1): γ_φ=1.00 → characteristic Ka, Kp; factored actions.
      C2 (A2+M2+R1): γ_φ=1.25 → factored Ka, Kp; only the surcharge factored.
    For cohesionless soils, C2 almost always governs the embedment depth.

    Limitations:
      • Rankine Ka/Kp only (no wall friction δ).
      • Homogeneous single-layer soil.
      • Cohesionless soil in the embedded zone (c_k ignored for passive).
      • Water at the excavation level in front. Seepage and heave assume uniform
        ground and an excavation at least MIN_WIDTH_RATIO times as wide as the
        wall is deep below it. Uplift of a less permeable layer is not checked.
      • Prop at fixed depth z_prop from top of retained soil, or no prop.
      • Wall movement is not calculated.

    Reference:
        Craig §12.2 — free-earth support method.
        EC7 EN 1997-1:2004, §9.7, Tables A.4/A.13.

    :param pile:    SheetPile model: support='propped', or support='free' with
                    no prop for a cantilever.
    :param soil:    Soil with phi_k (degrees) and gamma (kN/m³).
    :param q:       Uniform surcharge on retained surface (kPa). Default 0.
    :param z_w:     Depth to water table from top of retained soil (m).
                    None = dry analysis. Must be ≥ 0 if given.
    :param gamma_w: Unit weight of water (kN/m³). Default 9.81.
    :param overdig: Unplanned excavation allowance (m). None = EC7 default,
                    see default_overdig().
    :return:        SheetPileResult.
    :raises ValueError: If input is geometrically invalid.
    """
    # ── Validation ────────────────────────────────────────────────────────
    if soil.phi_k <= 0.0:
        raise ValueError(
            f"The method requires cohesionless soil (φ'_k > 0), "
            f"got φ'_k={soil.phi_k}"
        )
    cantilever = pile.is_cantilevered
    if not (cantilever or pile.is_propped):
        raise ValueError("Support must be one prop, or a cantilever without a prop.")
    if q < 0.0:
        raise ValueError(f"Surcharge q must be ≥ 0, got {q}")
    if z_w is not None and z_w < 0.0:
        raise ValueError(f"z_w must be ≥ 0, got {z_w}")

    h       = pile.h_retained
    if z_w is not None and z_w >= h:
        raise ValueError("Water at or below excavation level is not assessed by this model.")
    # z_prop in SheetPile uses the dredge-level datum (z=0 at excavation).
    # The analysis engine measures prop depth from the TOP of the retained soil.
    # Conversion: z_prop_from_top = z_prop_dredge + h_retained
    # Example: prop at top (z_prop_dredge = -h) → z_prop_from_top = 0.
    _z_prop_dredge = pile.z_prop if pile.z_prop is not None else -h
    z_prop = _z_prop_dredge + h   # depth from top of retained soil (0 = at top)
    # Ensure prop is at or above dredge
    if not all(map(math.isfinite, (h, q, z_prop, soil.gamma, soil.phi_k, gamma_w, z_w or 0, overdig or 0))):
        raise ValueError("Sheet pile inputs must be finite.")
    if not 0 <= z_prop < h:
        raise ValueError("Prop must be between ground level and the excavation, above dredge.")
    if z_w is not None and not 0 < gamma_w < soil.gamma:
        raise ValueError("Submerged unit weight must be positive.")
    if overdig is None:
        overdig = default_overdig(h, z_prop)
    elif overdig < 0:
        raise ValueError(f"Over-dig allowance must be ≥ 0, got {overdig}")

    gamma   = soil.gamma
    phi_k   = soil.phi_k
    dredge  = h + overdig

    Ka_k = ka_rankine(phi_k)
    Kp_k = kp_rankine(phi_k)

    warnings_out: list[str] = []

    head = 0.0 if z_w is None else dredge - z_w     # water level difference
    submerged = gamma - gamma_w

    def solve(label, gamma_G, gamma_Q, Ka_d, Kp_d, water):
        """(toe, T, depth of peak moment, peak moment, d0, d_extra, R_toe), or None beyond 50 m."""
        behind, front = water
        load = _net_pressure(Ka_d, Kp_d, gamma, q, z_w, dredge, behind, gamma_G, gamma_Q, front)
        if cantilever:
            # Below O the passive side is behind the wall. The surcharge would
            # help there, so it is left out.
            below = _net_pressure(Kp_d, Ka_d, gamma, 0.0, z_w, dredge, behind, gamma_G, gamma_Q, front)
            solved = _solve_cantilever(load, below, dredge)
            if solved is None:
                return None
            pivot, extra, reaction, z_M, M_max = solved
            return pivot + extra, 0.0, z_M, M_max, pivot - dredge, extra, reaction
        toe, converged = _solve_toe(load, dredge, z_prop)
        if not converged:
            return None
        T = load.force_above(toe)   # horizontal equilibrium
        if T < 0:
            raise ValueError(f"{label}: negative prop reaction is outside the supported model.")
        return (toe, T, *_max_bending_moment(load, T, z_prop, toe), None, None, None)

    def solve_seepage(*case):
        """The gradients depend on the depth: find the depth that is just enough for its own flow."""
        def attempt(d):
            return solve(*case, _seepage(z_w, dredge, dredge + d, gamma_w))

        # At lo the upward flow carries the whole weight of the soil in front.
        lo, hi = gamma_w * head / (2 * submerged), 50.0
        while hi - lo > _DEPTH_TOL:
            mid = (lo + hi) / 2.0
            found = attempt(mid)
            if found is None or found[0] - dredge > mid:
                lo = mid
            else:
                hi = mid
        return attempt(hi)

    # ── Solve each DA1 combination ────────────────────────────────────────
    results = []
    for label, gamma_G, gamma_Q, gamma_phi in [
        ("DA1-C1", factors.a1_g, factors.a1_q, DA1_C1_GAMMA_PHI),
        ("DA1-C2", DA1_C2_GAMMA_G, factors.a2_q, factors.m2_phi),
    ]:
        phi_d   = _design_phi(phi_k, gamma_phi)
        Ka_d    = ka_rankine(phi_d)
        Kp_d    = kp_rankine(phi_d)

        case = (label, gamma_G, gamma_Q, Ka_d, Kp_d)
        found = {"still": solve(*case, (gamma_w, gamma_w))}
        if head:
            found["seepage"] = solve_seepage(*case)
        if None in found.values():
            raise ValueError(f"{label}: no converged embedment within 50 m; design withheld.")
        water_case = max(found, key=lambda name: found[name][0])
        toe, _, _, _, d0, d_extra, R_toe = found[water_case]
        T_k = max(row[1] for row in found.values())
        z_M, M_max = max((row[2:4] for row in found.values()), key=lambda peak: peak[1])

        results.append(SheetPileCombResult(
            label=label, gamma_phi=gamma_phi,
            phi_d_deg=phi_d, Ka_d=Ka_d, Kp_d=Kp_d,
            d_min=toe - h, T_k=T_k, z_Mmax=z_M, M_max=M_max,
            converged=True, gamma_G=gamma_G, gamma_Q=gamma_Q,
            d0=d0, d_extra=d_extra, R_toe=R_toe, water_case=water_case if head else None,
        ))

    comb1, comb2 = results
    # Governing = combination requiring the larger embedment
    governing = comb2 if comb2.d_min >= comb1.d_min else comb1

    # Hydraulic heave (HYD, EC7 eq. 2.9b) can need more depth than equilibrium does
    d_heave = heave_use = None
    d_design = governing.d_min
    if head:
        needed = factors.hyd_g_dst * gamma_w * head / 2 / (factors.hyd_g_stb * submerged)
        d_heave = overdig + needed
        d_design = max(d_design, d_heave)
        heave_use = needed / (d_design - overdig)
    T_design = max(comb1.T_k, comb2.T_k)
    M_max_d = max(comb1.M_max, comb2.M_max)

    if phi_k < 20.0:
        warnings_out.append(
            f"φ'_k={phi_k:.1f}° is low; passive resistance may be unreliable. "
            "Clay with undrained strength cannot be modelled here."
        )
    if z_w is None:
        warnings_out.append(
            "No groundwater depth given: both sides assumed dry. Water behind the wall "
            f"greatly increases the required depth and {'bending moment' if cantilever else 'prop force'}."
        )
    else:
        warnings_out.append(
            "Water assumed at the excavation level in front of the wall. Seepage and heave are checked for uniform "
            "ground. A less permeable layer can raise the water pressure under the excavation (uplift); that is "
            "not checked."
        )
    if d_design > governing.d_min:
        warnings_out.append(
            f"Hydraulic heave sets the depth: {d_design:.2f} m instead of the {governing.d_min:.2f} m needed for equilibrium. "
            f"The {'' if cantilever else 'prop force and the '}bending moment {'is' if cantilever else 'are'} calculated for "
            f"{governing.d_min:.2f} m, while the pressure diagram {'stops at the pivot' if cantilever else 'shows the longer wall'}. "
            "Check the forces in the longer wall separately."
        )
    if overdig < default_overdig(h, z_prop) - 1e-9:
        warnings_out.append(
            f"Over-dig allowance of {overdig:.2f} m is below the usual EC7 value of "
            f"{default_overdig(h, z_prop):.2f} m. Excavation level must be controlled on site."
        )
    if cantilever:
        warnings_out.append(
            "Cantilever: wall movement and ground settlement are not calculated. They often "
            "control the design, so check them separately."
        )
    # A cantilever's pressures reverse below O, so its diagram stops there.
    diagram_end = dredge + governing.d0 if cantilever else h + d_design
    behind, front = gamma_w, gamma_w
    if governing.water_case == "seepage":
        behind, front = _seepage(z_w, dredge, h + d_design, gamma_w)
    diagram = _build_pressure_diagram(
        Ka_k, Kp_k, gamma, h, overdig, diagram_end, q=q, z_w=z_w, gamma_w=behind, front_w=front,
    )

    # Update pile with design embedment
    pile.d_embed = d_design

    return SheetPileResult(
        pile=pile, soil=soil,
        Ka_k=Ka_k, Kp_k=Kp_k,
        comb1=comb1, comb2=comb2,
        governing=governing,
        d_design=d_design,
        T_design=T_design,
        M_max_design=M_max_d,
        pressure_diagram=diagram,
        passes=True,
        overdig=overdig,
        d_heave=d_heave,
        heave_use=heave_use,
        warnings=warnings_out,
    )

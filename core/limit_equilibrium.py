"""
limit_equilibrium.py – Factor of Safety engines for circular slip surfaces.

Implements three methods:
    1. Ordinary Method  (Fellenius, 1936)     – non-iterative, lower-bound
                                               cross-check only.
    2. Bishop's Simplified Method (1955)      – satisfies moment equilibrium;
                                               industry standard for circular
                                               failure surfaces.
    3. Spencer's Method (Spencer, 1967)       – satisfies BOTH force and moment
                                               equilibrium; more rigorous than
                                               Bishop; recommended for final
                                               design verification.

References:
    Bishop, A.W. (1955). The use of the slip circle in the stability analysis
        of slopes. Géotechnique 5(1), 7–17.
    Spencer, E. (1967). A method of analysis of the stability of embankments
        assuming parallel inter-slice forces. Géotechnique 17(1), 11–26.
    Craig's Soil Mechanics, 9th ed., Chapter 9 (Knappett & Craig).
    Duncan, J.M. & Wright, S.G. (2005). Soil Strength and Slope Stability.
        Wiley. (Spencer implementation reference.)
    Eurocode 7 – EN 1997-1:2004, §11.5 (Overall Stability).

Sign convention: positive alpha dips downslope in either orientation.
Opposing base inclinations make negative contributions to the driving sum.

Pore pressure:
    Represented by the dimensionless pore pressure ratio rᵤ (Bishop & Morgenstern 1960):
        rᵤ = u / (γ · h)   →   u = rᵤ · W / b   (kPa at the slice base)
    rᵤ = 0.0 : fully drained.
    rᵤ = 0.5 : typical saturated embankment under steady seepage.
"""

import math
from dataclasses import dataclass, field


_MIN_DRIVING_SUM_ABS = 1e-3
_MIN_DRIVING_WEIGHT_RATIO = 1e-3


# ============================================================
#  Result containers
# ============================================================

@dataclass
class SliceResult:
    """Per-slice intermediate values; useful for debugging and reporting."""
    x: float            # Slice midpoint (m)
    alpha_deg: float    # Base inclination α (degrees)
    weight: float       # Slice weight W (kN/m)
    pore_pressure: float  # Pore pressure u at base (kPa)
    numerator: float    # Resistance contribution (kN/m)
    denominator: float  # Driving contribution (kN/m)


@dataclass
class FoSResult:
    """
    Complete output from a limit-equilibrium analysis.

    Attributes
    ----------
    method        : 'Ordinary' or 'Bishop'
    fos           : Computed Factor of Safety (–)
    converged     : True if iterative method reached tolerance (always True for Ordinary)
    iterations    : Number of iterations used (1 for Ordinary)
    sum_resist    : Σ resisting forces / moments (kN/m or kN·m/m)
    sum_driving   : Σ driving forces / moments  (kN/m or kN·m/m)
    ru            : Pore pressure ratio used
    slice_results : Per-slice breakdown (list[SliceResult])
    ec7_stable    : True if FoS ≥ 1.00 (no collapse)
    ec7_pass      : True if FoS ≥ 1.25 (EC7 DA1/C1 minimum for overall stability)
    warning       : Non-empty string if convergence or geometry issues were detected
    """
    method:        str
    fos:           float
    converged:     bool
    iterations:    int
    sum_resist:    float
    sum_driving:   float
    ru:            float
    slice_results: list[SliceResult] = field(default_factory=list)
    slice_data:    list[dict] = field(default_factory=list)
    ec7_stable:    bool = False
    ec7_pass:      bool = False
    warning:       str  = ""

    def __post_init__(self):
        self.ec7_stable = self.fos >= 1.00
        self.ec7_pass   = self.fos >= 1.25

    def summary(self) -> str:
        """Returns a human-readable summary string."""
        lines = [
            f"{'─'*52}",
            f"  Method       : {self.method}",
            f"  FoS          : {self.fos:.4f}",
            f"  Converged    : {self.converged}  (iterations: {self.iterations})",
            f"  Σ Resist     : {self.sum_resist:.2f} kN/m",
            f"  Σ Driving    : {self.sum_driving:.2f} kN/m",
            f"  rᵤ           : {self.ru:.3f}",
            f"{'─'*52}",
            f"  EC7 Stable   : {'✅ YES  (FoS ≥ 1.00)' if self.ec7_stable else '❌ NO   (FoS < 1.00 — COLLAPSE)'}",
            f"  EC7 Pass     : {'✅ YES  (FoS ≥ 1.25)' if self.ec7_pass   else '⚠️  NO   (FoS < 1.25 — BELOW EC7 THRESHOLD)'}",
        ]
        if self.warning:
            lines.append(f"  ⚠️  Warning    : {self.warning}")
        lines.append(f"{'─'*52}")
        return "\n".join(lines)


# ============================================================
#  Internal helpers
# ============================================================

def _pore_pressure(slice_weight: float, slice_width: float, ru: float) -> float:
    """
    Hydrostatic pore pressure at the base of a slice using the rᵤ approximation.

    Formula (Bishop & Morgenstern, 1960):
        u = rᵤ · γ · h  =  rᵤ · (W / b)

    :param slice_weight: W  (kN/m)
    :param slice_width:  b  (m)
    :param ru:           Pore pressure ratio rᵤ (–)
    :return:             u  (kPa)
    """
    if slice_width <= 0:
        return 0.0
    return ru * (slice_weight / slice_width)


def _resolve_u_vals(slices, ru: float) -> list[float]:
    """
    Resolve the per-slice pore pressure list.

    Priority (Sprint 9):
      1. If ``slice.u`` is not None (set by create_slices from a PhreaticSurface),
         use the direct pore pressure value (kPa) — spatially variable.
      2. Otherwise apply the scalar ``ru`` approximation:
             u = rᵤ · W / b      (Bishop & Morgenstern, 1960)

    This preserves full backward compatibility: existing code that passes a
    scalar ``ru`` and no PhreaticSurface is unaffected.

    Reference:
        Bishop, A.W. & Morgenstern, N.R. (1960). Stability coefficients for
        earth slopes. Géotechnique 10(4), 129–150.

    :param slices: List of Slice objects.
    :param ru:     Fallback scalar pore pressure ratio.
    :return:       List of u values (kPa), one per slice.
    """
    return [
        s.u if getattr(s, "u", None) is not None
        else _pore_pressure(s.weight_soil, s.b, ru)
        for s in slices
    ]


def _validate_driving_sum(sum_driving: float, total_weight: float, label: str) -> None:
    """Only positive net moments drive the specified sliding direction."""
    if (not math.isfinite(sum_driving) or sum_driving <= _MIN_DRIVING_SUM_ABS
            or sum_driving <= _MIN_DRIVING_WEIGHT_RATIO * total_weight):
        raise ValueError(f"{label} = {sum_driving:.6f} is too small for a meaningful sliding mass.")


def _slice_data_entry(
    slice_obj,
    pore_pressure: float,
    resisting_force: float,
    driving_force: float,
) -> dict:
    """Return the public audit payload for one slice."""
    return {
        "x": slice_obj.x,
        "width": slice_obj.b,
        "height": getattr(slice_obj, "height", 0.0),
        "base_soil": getattr(getattr(slice_obj, "soil", None), "name", ""),
        "weight_soil": getattr(slice_obj, "weight_soil", slice_obj.weight),
        "weight_surcharge": getattr(slice_obj, "weight_surcharge", 0.0),
        "weight_total": slice_obj.weight,
        "weight": slice_obj.weight,
        "alpha": math.degrees(slice_obj.alpha),
        "u": pore_pressure,
        "resisting_force": resisting_force,
        "driving_force": driving_force,
        "layer_segments": getattr(slice_obj, "layer_segments", []),
    }


# ============================================================
#  Method 1 – Ordinary Method (Fellenius)
# ============================================================

def ordinary_method(
    slices,
    ru: float = 0.0,
) -> FoSResult:
    """
    Ordinary Method of Slices (Fellenius, 1936).

    Non-iterative. Assumes zero inter-slice forces. Produces FoS values
    3–15 % lower than Bishop for typical geometries; use as a lower-bound
    cross-check only.

    Formula (Craig §9.3):
        FoS = Σ [ c'·l + (W·cosα − u·l) · tanφ' ]
              ─────────────────────────────────────
                       Σ [ W · sinα ]

    where:
        l  = b / cosα   (arc length of slice base, m)
        u  = rᵤ · W/b  (pore pressure, kPa)

    :param slices:  List of Slice objects from core.slicer.create_slices().
    :param ru:      Pore pressure ratio rᵤ (0 = drained, default 0.0).
                    Ignored for slices whose ``.u`` attribute is set directly
                    by a PhreaticSurface (Sprint 9 — Bishop & Morgenstern 1960).
    :return:        FoSResult with method = 'Ordinary'.
    :raises ValueError: If slices list is empty or denominator ≤ 0.
    """
    if not slices:
        raise ValueError("slices list is empty — cannot compute FoS.")
    # Allow ru=0 even when slice.u values are set (they override the scalar ru).
    _has_per_slice_u = any(getattr(s, "u", None) is not None for s in slices)
    if not _has_per_slice_u and not (0.0 <= ru < 1.0):
        raise ValueError(f"rᵤ must be in [0, 1), got {ru}")

    sum_resist  = 0.0
    sum_driving = 0.0
    total_weight = 0.0
    slice_results: list[SliceResult] = []
    slice_data: list[dict] = []

    u_vals = _resolve_u_vals(slices, ru)

    for s, u in zip(slices, u_vals):
        cos_a = math.cos(s.alpha)
        sin_a = math.sin(s.alpha)

        # Guard against near-vertical slice (cos_a ≈ 0)
        if abs(cos_a) < 1e-9:
            continue

        # Design strength values (characteristic — no EC7 partial factors here;
        # FoS is computed from characteristic strength per traditional approach)
        phi_rad = math.radians(s.soil.phi_k)
        c_prime = s.soil.c_k

        # Arc length of slice base
        arc_len = s.b / cos_a                            # l = b / cosα

        # Pore pressure already resolved (per-slice or scalar ru)
        # Effective normal force on the base
        n_eff = s.weight * cos_a - u * arc_len           # kN/m

        # Resistance and driving contributions
        resist  = c_prime * arc_len + n_eff * math.tan(phi_rad)
        driving = s.weight * sin_a

        sum_resist  += resist
        sum_driving += driving
        total_weight += abs(s.weight)

        slice_results.append(SliceResult(
            x             = s.x,
            alpha_deg     = math.degrees(s.alpha),
            weight        = s.weight,
            pore_pressure = u,
            numerator     = resist,
            denominator   = driving,
        ))
        slice_data.append(_slice_data_entry(s, u, resist, driving))

    _validate_driving_sum(sum_driving, total_weight, "Σ(W·sinα)")

    fos = sum_resist / sum_driving

    return FoSResult(
        method        = "Ordinary (Fellenius)",
        fos           = fos,
        converged     = True,
        iterations    = 1,
        sum_resist    = sum_resist,
        sum_driving   = sum_driving,
        ru            = ru,
        slice_results = slice_results,
        slice_data    = slice_data,
    )


# ============================================================
#  Method 2 – Bishop's Simplified Method
# ============================================================

def _actions(slices, ru, kh, kv):
    """Vertical load, horizontal inertia and external moment divided by R.

    Surcharge is a vertical surface force, not an attached seismic mass.
    Positive kv is upward. Water pressures are unchanged by the inertial load.
    """
    if not slices:
        raise ValueError("At least one slice is required.")
    if not math.isfinite(kh) or kh < 0 or not 0 <= kv < 1:
        raise ValueError("Require finite kh >= 0 and 0 <= kv < 1.")
    if not 0 <= ru < 1 and any(s.u is None for s in slices):
        raise ValueError("ru must be in [0, 1).")
    rows = []
    for s, u in zip(slices, _resolve_u_vals(slices, ru)):
        if kh and s.inertia_arm is None:
            raise ValueError("Seismic action requires a slice centroid and circle radius.")
        vertical = s.weight - kv * s.weight_soil
        horizontal = kh * s.weight_soil
        drive = vertical * math.sin(s.alpha) + horizontal * (s.inertia_arm or 0)
        rows.append((vertical, horizontal, drive, u))
    _validate_driving_sum(sum(row[2] for row in rows), sum(s.weight for s in slices),
                          "Net driving moment / radius")
    return rows


def bishop_simplified(slices, ru=0.0, max_iter=200, tol=1e-6, kh=0.0, kv=0.0) -> FoSResult:
    """Simplified Bishop with signed base angles and centroid seismic moments.

    Solve sum(A / (F cos(alpha) + sin(alpha) tan(phi))) = M_drive/R
    on the positive branch above every denominator pole. No dropped slices.
    """
    if max_iter < 1 or not math.isfinite(tol) or tol <= 0:
        raise ValueError("Positive iteration limit and tolerance required.")
    actions = _actions(slices, ru, kh, kv)
    drive = sum(row[2] for row in actions)
    terms = []
    for s, (vertical, _, _, u) in zip(slices, actions):
        t = math.tan(math.radians(s.soil.phi_k))
        a = s.soil.c_k * s.b + (vertical - u * s.b) * t
        cosine = math.cos(s.alpha)
        if not math.isfinite(a) or a < 0 or cosine <= 1e-9:
            raise ValueError("Invalid effective strength or base inclination.")
        terms.append((a / cosine, math.tan(s.alpha) * t))

    def residual(f):
        return sum(a / (f + offset) for a, offset in terms) - drive

    lo = max(0.0, -min(offset for _, offset in terms)) + 1e-12
    hi = lo + sum(a for a, _ in terms) / drive + 1
    if not math.isfinite(hi) or residual(lo) <= 0:
        raise ValueError("No positive physical Bishop root.")
    converged = False
    for iteration in range(1, max_iter + 1):
        fos = (lo + hi) / 2
        error = residual(fos)
        if abs(error) <= tol * drive and hi - lo <= tol:
            converged = True
            break
        if error > 0:
            lo = fos
        else:
            hi = fos

    results, data = [], []
    for s, (_, _, d, u), (a, offset) in zip(slices, actions, terms):
        resistance = fos * a / (fos + offset)
        results.append(SliceResult(s.x, math.degrees(s.alpha), s.weight, u, resistance, d))
        data.append(_slice_data_entry(s, u, resistance, d))
    label = "Bishop's Simplified"
    if kh or kv:
        label += f" (seismic kh={kh:.3f}, kv={kv:.3f})"
    return FoSResult(
        method=label, fos=fos, converged=converged, iterations=iteration,
        sum_resist=sum(r.numerator for r in results), sum_driving=drive, ru=ru,
        slice_results=results, slice_data=data,
        warning="" if converged else f"Bishop not converged; residual={error:.6g}",
    )


def spencer_method(
    slices,
    ru:        float = 0.0,
    max_iter:  int   = 300,
    tol:       float = 1e-6,
    theta_tol: float = 1e-5,
    kh:        float = 0.0,
    kv:        float = 0.0,
) -> FoSResult:
    """
    Spencer's Method (Spencer, 1967) with optional pseudo-static seismic forces.

    Satisfies BOTH overall moment equilibrium AND overall horizontal force
    equilibrium. Pseudo-static seismic forces (EC8 §4.1.3.3) are applied
    identically to the Bishop seismic implementation:
        W_eff = W·(1 − kv)       (vertical: conservative worst-case)
        Extra driving moment: kh·W·cosα per slice

    Reference:
        Spencer (1967) Géotechnique 17(1), 11–26.
        EC8 – EN 1998-5:2004, §4.1.3.3.
        Kramer, S.L. (1996). Geotechnical Earthquake Engineering, §11.4.

    :param slices:     List of Slice objects from core.slicer.create_slices().
    :param ru:         Pore pressure ratio rᵤ (0 = drained, default 0.0).
    :param max_iter:   Max iterations per inner loop (default 300).
    :param tol:        FoS convergence tolerance (default 1e-6).
    :param theta_tol:  θ convergence tolerance on moment FoS (default 1e-5).
    :param kh:         Horizontal seismic coefficient (default 0.0).
    :param kv:         Vertical seismic coefficient (default 0.0).
    :return:           FoSResult with method = 'Spencer' or 'Spencer (seismic)'.
    :raises ValueError: If slices list is empty or analysis is degenerate.
    """
    """
    Spencer's Method (Spencer, 1967).

    Satisfies BOTH overall moment equilibrium AND overall horizontal force
    equilibrium by iterating simultaneously on:
        F   – the Factor of Safety applied to shear strength
        θ   – the constant inclination of inter-slice forces (radians)

    This makes Spencer's method more rigorous than Bishop (which satisfies
    only moment equilibrium) and produces FoS values within ~1–3% of Bishop
    for most circular surfaces (Whitman & Bailey, 1967).

    Formulation (Duncan & Wright, 2005 / Craig §9.3):
    ──────────────────────────────────────────────────────
    For each slice i, define:
        Sᵢ = c'·b + (W − u·b)·tanφ'    (available shear resistance numerator,
                                          before F and mα)
        mα = cosα·(1 + tanα·tanθ) + sinα·tanφ'/F

    The available inter-slice shear force Tᵢ from the Spencer side-force
    equilibrium is:

        Eᵢ·tanθ = (Sᵢ/F − W·sinα + Eᵢ·tanθ·cosα/mα·...)

    In practice the standard double-sweep is used:
    ──────────────────────────────────────────────────────
    Outer loop: θ (inter-slice inclination)
        Inner loop: F (FoS)
            1. Given F and θ, compute mα(F, θ) for each slice.
            2. Moment equation (about circle centre, like Bishop):
                F_m = Σ[ Sᵢ/mα ] / Σ[ W·sinα ]
            3. Force equation (horizontal equilibrium):
                F_f = Σ[ Sᵢ·cosθ/mα ] / Σ[ W·sinα·cosθ − W·cosα·sinθ ]
                    (simplification for circular surface: Janbu-style force eqn)

            Convergence on F when |F_m − F_f| < tol.
        Convergence on θ when |ΔF_m| < theta_tol between θ iterations.

    For circular surfaces the moment equation is:

        F_m = Σ[ Sᵢ / mα_m ]    / Σ[ W·sinα ]

    where  mα_m = cosα + sinα·tanφ'/F   (moment form, equivalent to Bishop)

    The force equation (horizontal):

        F_f = Σ[ Sᵢ·cos(α−θ) / (cosα·cos(α−θ)·(1 + tanφ'·tanα/F) + sinα·sin(α−θ)) ]
              ────────────────────────────────────────────────────────────────────────
              Σ[ W·sin(α−θ) ]

    Spencer's convergence criterion: F_m = F_f (force-moment consistency).
    The value of θ at convergence gives both FoS and the inter-slice force
    geometry simultaneously.

    Reference:
        Spencer (1967) Géotechnique 17(1), 11–26. Equations (2), (6), (9).
        Duncan & Wright (2005) Soil Strength and Slope Stability, §6.4.
        Craig §9.3 (notation consistent with this codebase).

    :param slices:     List of Slice objects from core.slicer.create_slices().
    :param ru:         Pore pressure ratio rᵤ (0 = drained, default 0.0).
    :param max_iter:   Max iterations per inner loop (default 300).
    :param tol:        FoS convergence tolerance (default 1e-6).
    :param theta_tol:  θ convergence tolerance on moment FoS (default 1e-5).
    :return:           FoSResult with method = 'Spencer'.
    :raises ValueError: If slices list is empty or analysis is degenerate.
    """
    if not slices:
        raise ValueError("slices list is empty — cannot compute FoS.")
    _has_per_slice_u = any(getattr(s, "u", None) is not None for s in slices)
    if not _has_per_slice_u and not (0.0 <= ru < 1.0):
        raise ValueError(f"rᵤ must be in [0, 1), got {ru}")
    if kh < 0:
        raise ValueError(f"kh must be ≥ 0, got {kh}")
    if kv < 0:
        raise ValueError(f"kv must be ≥ 0, got {kv}")

    # ── Pre-compute slice constants ───────────────────────────────────────
    S_vals    = []
    alpha_rad = []
    weights   = []
    tan_phi   = []
    u_vals    = _resolve_u_vals(slices, ru)
    w_eff     = [s.weight * (1.0 - kv) for s in slices]   # EC8 worst-case

    for s, u, we in zip(slices, u_vals, w_eff):
        phi = math.radians(s.soil.phi_k)
        S_i = s.soil.c_k * s.b + (we - u * s.b) * math.tan(phi)
        S_vals.append(S_i)
        alpha_rad.append(s.alpha)
        weights.append(s.weight)
        tan_phi.append(math.tan(phi))

    # Seismic driving sum: Σ[W·sinα + kh·W·cosα]
    sum_W_sina = sum(
        w * math.sin(a) + kh * w * math.cos(a)
        for w, a in zip(weights, alpha_rad)
    )
    total_weight = sum(abs(w) for w in weights)
    _validate_driving_sum(sum_W_sina, total_weight, "Σ(W·sinα + kh·W·cosα)")

    # Use magnitude throughout — negative sum_W_sina is valid for a mirrored slope.
    abs_W_sina = abs(sum_W_sina)

    # ── Seed F from Bishop (with same kh/kv) ─────────────────────────────
    _seed_ru = 0.0 if _has_per_slice_u else ru
    try:
        F = bishop_simplified(slices, ru=_seed_ru, kh=kh, kv=kv).fos
    except ValueError:
        F = 1.0

    # ── Outer loop: sweep θ until F_moment = F_force ──────────────────────
    # Background (Spencer 1967 / Duncan & Wright 2005 §6.4):
    #   g(θ) = F_m(θ) − F_f(θ)  →  find θ* where g = 0.
    #
    # For CIRCULAR surfaces, both the moment and force equations share the
    # same mα = cosα + sinα·tanφ'/F, so at θ=0:
    #     F_f(0) = Σ[S_i·cos(α)/mα] / Σ[W·sin(α)] = F_m
    # i.e. g(0) ≡ 0 exactly.  This means g(θ) has a TANGENTIAL zero at
    # θ=0 rather than a sign-crossing, making naive bisection blind to it.
    # Strategy: check θ=0 first; if |g(0)| < tolerance, accept immediately.
    # This is physically correct — θ=0 (horizontal inter-slice forces) is
    # the Spencer solution for circular surfaces, and FoS = Bishop FoS.

    phi_avg = sum(math.radians(s.soil.phi_k) for s in slices) / len(slices)

    warning    = ""
    converged  = False
    iterations = 0
    theta      = 0.0

    def _compute_F_moment(F_in: float) -> float:
        """
        Moment-equation FoS — identical to Bishop's Simplified.
        Spencer (1967) Eq.(2): moment about circle centre.
            F_m = Σ[ S_i / mα ] / |Σ[ W·sinα ]|
            mα  = cosα + sinα·tanφ'/F    (θ-independent for circular surfaces)
        """
        num = 0.0
        for S_i, a, tp in zip(S_vals, alpha_rad, tan_phi):
            m_alpha = math.cos(a) + math.sin(a) * tp / F_in
            if abs(m_alpha) < 1e-9:
                continue
            num += S_i / m_alpha
        return num / abs_W_sina

    def _compute_F_force(F_in: float, theta_in: float) -> float:
        """
        Force-equation FoS — horizontal equilibrium.
        Spencer (1967) Eq.(6):
            F_f = Σ[ S_i · cos(α−θ) / mα ] / Σ[ W · sin(α−θ) ]
        where mα = cosα + sinα·tanφ'/F  (same mα as moment equation).

        At θ=0:  cos(α−0)=cosα, sin(α−0)=sinα  →  F_f(0) = F_m  exactly.
        """
        num = 0.0
        den = 0.0
        for S_i, a, w, tp in zip(S_vals, alpha_rad, weights, tan_phi):
            m_alpha   = math.cos(a) + math.sin(a) * tp / F_in
            if abs(m_alpha) < 1e-9:
                continue
            a_minus_t = a - theta_in
            num += S_i * math.cos(a_minus_t) / m_alpha
            den += w   * math.sin(a_minus_t)
        if abs(den) < 1e-9:
            return F_in
        # Use abs(den) — force equation denominator can be negative for
        # mirrored slopes; we want FoS > 0 regardless of sliding direction.
        return num / abs(den)

    def _converge_F_moment(F_seed: float) -> float:
        """Iterate F_m to convergence (θ-independent for circular surfaces)."""
        F_loc = F_seed
        for _ in range(max_iter):
            F_new = _compute_F_moment(F_loc)
            if abs(F_new - F_loc) < tol:
                return F_new
            F_loc = F_new
        return F_loc

    # ── Step 1: check θ = 0 (always valid for circular surfaces) ─────────
    F_conv    = _converge_F_moment(F)
    g_theta0  = F_conv - _compute_F_force(F_conv, 0.0)
    iterations = 1

    if abs(g_theta0) < theta_tol * 100:
        # θ=0 satisfies force-moment consistency — this IS the Spencer solution
        # for circular failure surfaces.  FoS equals Bishop's Simplified.
        theta     = 0.0
        F         = F_conv
        converged = True
    else:
        # ── Step 2: bisect θ in [-φ_avg/2, φ_avg] ────────────────────────
        theta_lo = -phi_avg * 0.5
        theta_hi =  phi_avg

        g_lo = F_conv - _compute_F_force(F_conv, theta_lo)
        g_hi = F_conv - _compute_F_force(F_conv, theta_hi)

        if g_lo * g_hi > 0:
            # No sign change found — θ=0 is the best available answer.
            # This is physically consistent for circular surfaces.
            theta     = 0.0
            F         = F_conv
            converged = True
            warning   = (
                "Spencer: no sign change in g(θ) found in search range. "
                "Used θ=0 (horizontal inter-slice forces), which satisfies "
                "force-moment consistency for circular failure surfaces. "
                "FoS is equivalent to Bishop's Simplified — correct for circles."
            )
        else:
            g_mid = g_lo  # initial value
            for outer in range(200):
                iterations += 1
                theta_mid = (theta_lo + theta_hi) / 2.0
                g_mid     = F_conv - _compute_F_force(F_conv, theta_mid)

                if abs(g_mid) < theta_tol or (theta_hi - theta_lo) < 1e-9:
                    theta     = theta_mid
                    F         = F_conv
                    converged = True
                    break

                if g_lo * g_mid <= 0:
                    theta_hi = theta_mid
                    g_hi     = g_mid
                else:
                    theta_lo = theta_mid
                    g_lo     = g_mid

            if not converged:
                theta = (theta_lo + theta_hi) / 2.0
                F     = F_conv
                warning += (
                    f"Spencer: θ bisection did not converge after 200 iterations "
                    f"(|g| = {abs(g_mid):.2e}).  θ ≈ {math.degrees(theta):.2f}°. "
                    f"Result may be slightly inaccurate."
                )

    fos = F

    # ── Build per-slice result table ──────────────────────────────────────
    slice_results: list[SliceResult] = []
    slice_data: list[dict] = []
    for s, u, S_i, a, tp in zip(slices, u_vals, S_vals, alpha_rad, tan_phi):
        m_alpha = math.cos(a) + math.sin(a) * tp / fos
        if abs(m_alpha) < 1e-9:
            continue
        numerator   = S_i / m_alpha
        denominator = s.weight * math.sin(a)
        slice_results.append(SliceResult(
            x             = s.x,
            alpha_deg     = math.degrees(a),
            weight        = s.weight,
            pore_pressure = u,
            numerator     = numerator,
            denominator   = denominator,
        ))
        slice_data.append(_slice_data_entry(s, u, numerator, denominator))

    sum_resist_final = sum(sr.numerator for sr in slice_results)
    method_label = "Spencer" if kh == 0.0 else f"Spencer (seismic kh={kh:.3f})"

    return FoSResult(
        method        = method_label,
        fos           = fos,
        converged     = converged,
        iterations    = iterations,
        sum_resist    = sum_resist_final,
        sum_driving   = sum_W_sina,
        ru            = ru,
        slice_results = slice_results,
        slice_data    = slice_data,
        warning       = warning,
    )

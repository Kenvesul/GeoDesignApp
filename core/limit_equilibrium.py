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
    USACE EM 1110-2-1902, Appendices C and F.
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
    ec7_pass      : Legacy 1.25 comparison, not a code verdict or an app threshold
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
    tensile_slices: list[int] = field(default_factory=list)
    theta_deg: float | None = None
    force_residual: float | None = None
    moment_residual: float | None = None

    def __post_init__(self):
        self.ec7_stable = self.converged and self.fos >= 1.00
        self.ec7_pass   = self.converged and self.fos >= 1.25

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
            "  Criteria     : see the separate static, seismic and DA1 checks.",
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
    if slices[0].arms is not None:
        raise ValueError("The Ordinary method needs a circular surface.")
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
        if cos_a < 1e-9:
            raise ValueError("Ordinary: invalid slice inclination.")

        # Design strength values (characteristic — no EC7 partial factors here;
        # FoS is computed from characteristic strength per traditional approach)
        phi_rad = math.radians(s.soil.phi_k)
        c_prime = s.soil.c_k

        # Arc length of slice base
        arc_len = s.b / cos_a                            # l = b / cosα

        # Pore pressure already resolved (per-slice or scalar ru)
        # Effective normal force on the base
        n_eff = s.weight * cos_a - u * arc_len           # kN/m
        if s.thrust:                                     # water in a tension crack
            n_eff -= s.thrust * sin_a

        # Resistance and driving contributions
        resist  = c_prime * arc_len + n_eff * math.tan(phi_rad)
        driving = s.weight * sin_a
        if s.thrust:
            driving += s.thrust * s.thrust_arm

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
    """Vertical load, horizontal load, driving term, pore pressure and external moment / R.

    Horizontal loads are inertia and the water in a tension crack. On a circle
    the driving term is the external moment. On a polyline it is the load along
    the base. Surcharge is a vertical surface force, not an attached seismic mass.
    Positive kv is upward, negative downward. Water pressures are unchanged by the inertial load.
    """
    if not slices:
        raise ValueError("At least one slice is required.")
    if not math.isfinite(kh) or kh < 0 or not -1 < kv < 1:
        raise ValueError("Require finite kh >= 0 and -1 < kv < 1.")
    if not 0 <= ru < 1 and any(s.u is None for s in slices):
        raise ValueError("ru must be in [0, 1).")
    rows = []
    for s, u in zip(slices, _resolve_u_vals(slices, ru)):
        if kh and s.inertia_arm is None:
            raise ValueError("Seismic action requires a slice centroid and circle radius.")
        vertical = s.weight - kv * s.weight_soil
        horizontal = kh * s.weight_soil
        moment = horizontal * (s.inertia_arm or 0)
        if s.thrust:
            horizontal += s.thrust
            moment += s.thrust * s.thrust_arm
        if s.arms is None:
            drive = moment = vertical * math.sin(s.alpha) + moment
        else:
            drive = vertical * math.sin(s.alpha) + horizontal * math.cos(s.alpha)
            moment += vertical * s.arms[0]
        rows.append((vertical, horizontal, drive, u, moment))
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
    if slices and slices[0].arms is not None:
        raise ValueError("Bishop's method needs a circular surface.")
    actions = _actions(slices, ru, kh, kv)
    drive = sum(row[2] for row in actions)
    terms = []
    for s, (vertical, _, _, u, _) in zip(slices, actions):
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

    results, data, tensile = [], [], []
    for s, (vertical, _, d, u, _), (a, offset) in zip(slices, actions, terms):
        resistance = fos * a / (fos + offset)
        # Vertical equilibrium: N' cos(alpha) = V - u*b - T sin(alpha).
        effective = (vertical - u*s.b - resistance/fos*math.sin(s.alpha)) / math.cos(s.alpha)
        if effective < -1e-8:
            tensile.append(len(results) + 1)
        results.append(SliceResult(s.x, math.degrees(s.alpha), s.weight, u, resistance, d))
        data.append(_slice_data_entry(s, u, resistance, d))
    label = "Bishop's Simplified"
    if kh or kv:
        label += f" (seismic kh={kh:.3f}, kv={kv:.3f})"
    return FoSResult(
        method=label, fos=fos, converged=converged, iterations=iteration,
        sum_resist=sum(r.numerator for r in results), sum_driving=drive, ru=ru,
        slice_results=results, slice_data=data,
        tensile_slices=tensile,
        warning=(f"Bishop not converged; residual={error:.6g}" if not converged else
                 "Bishop: tensile effective normal force; review contact." if tensile else ""),
    )


def spencer_method(slices, ru=0.0, max_iter=100, tol=1e-7, theta_tol=1e-7,
                   kh=0.0, kv=0.0) -> FoSResult:
    """Parallel interslice forces on a specified circular or polyline surface.

    Positive x is downslope, y upwards. The interslice imbalance is
    X*(1, -lambda), lambda=tan(theta). Eliminate X between the horizontal
    and vertical slice equations to obtain N. Solve global horizontal force
    and moment about the centre simultaneously, independently of Bishop. On a
    polyline the base normals also have a moment about the chosen centre.
    """
    if max_iter < 1 or min(tol, theta_tol) <= 0:
        raise ValueError("Positive iteration limit and tolerances required.")
    actions = _actions(slices, ru, kh, kv)
    drive = sum(row[2] for row in actions)
    scale = sum(row[0] for row in actions)
    polyline = slices[0].arms is not None
    external = sum(row[4] for row in actions)
    moment_scale = scale if polyline else drive
    terms = []
    for s, (vertical, horizontal, _, u, _) in zip(slices, actions):
        sn, cs = math.sin(s.alpha), math.cos(s.alpha)
        if cs <= 1e-9:
            raise ValueError("Spencer: near-vertical slice base.")
        length = s.b/cs
        t = math.tan(math.radians(s.soil.phi_k))
        terms.append((sn, cs, vertical, horizontal, t, (s.soil.c_k-u*t)*length))

    def balance(f, lam, detail=None):
        force = moment = 0.0
        for i, (sn, cs, vertical, horizontal, t, strength) in enumerate(terms):
            # N*(cos + lambda*sin) + T*(sin - lambda*cos) = V - lambda*H
            # T = (c*l + (N-u*l)*tan(phi)) / F
            arm = sn-lam*cs
            denominator = cs+lam*sn + arm*t/f
            if denominator <= 1e-9:
                return None
            normal = (vertical-lam*horizontal-arm*strength/f)/denominator
            shear = (strength+normal*t)/f
            force += horizontal+normal*sn-shear*cs
            if polyline:
                _, normal_arm, shear_arm = slices[i].arms
                moment += shear*shear_arm + normal*normal_arm
            else:
                moment += shear
            if detail is not None:
                detail.append((normal, shear))
        return force/scale, (moment-external)/moment_scale

    # Start from ordinary resistance, keeping away from the initial poles.
    estimate = sum(a + t*(v*cs-h*sn) for sn, cs, v, h, t, a in terms)/drive
    f = max(.1, estimate, max(-sn*t/cs for sn, cs, _, _, t, _ in terms)+.05)
    lam = 0.0
    for iteration in range(1, max_iter+1):
        residual = balance(f, lam)
        if residual is None:
            break
        fx, mx = residual
        if abs(fx) <= theta_tol and abs(mx) <= tol:
            break
        df, dl = f*1e-6, 1e-6
        rf, rl = balance(f+df, lam), balance(f, lam+dl)
        if rf is None or rl is None:
            break
        a, b = (rf[0]-fx)/df, (rl[0]-fx)/dl
        c, d = (rf[1]-mx)/df, (rl[1]-mx)/dl
        det = a*d-b*c
        if abs(det) < 1e-14:
            break
        step_f, step_l = (b*mx-d*fx)/det, (c*fx-a*mx)/det
        for j in range(24):
            trial_f, trial_l = f+step_f/2**j, lam+step_l/2**j
            if trial_f <= 0 or not math.isfinite(trial_f+trial_l):
                continue
            next_pair = balance(trial_f, trial_l)
            if next_pair is not None and math.hypot(*next_pair) < math.hypot(fx, mx):
                f, lam = trial_f, trial_l
                break
        else:
            break

    detail = []
    residual = balance(f, lam, detail)
    if (residual is None or not all(map(math.isfinite, residual))
            or abs(residual[0]) > theta_tol or abs(residual[1]) > tol):
        raise ValueError("Spencer force and moment residuals did not converge.")
    results, data = [], []
    tension = False
    for s, (_, _, driving, u, _), (normal, shear) in zip(slices, actions, detail):
        resistance = f*shear
        effective = normal-u*s.b/math.cos(s.alpha)
        tension |= effective < -1e-8
        results.append(SliceResult(s.x, math.degrees(s.alpha), s.weight, u, resistance, driving))
        row = _slice_data_entry(s, u, resistance, driving)
        row.update(normal=normal, shear=shear, normal_effective=effective)
        data.append(row)
    return FoSResult(
        method="Spencer", fos=f, converged=True, iterations=iteration,
        sum_resist=sum(r.numerator for r in results), sum_driving=drive, ru=ru,
        slice_results=results, slice_data=data, theta_deg=math.degrees(math.atan(lam)),
        force_residual=residual[0], moment_residual=residual[1],
        warning="Spencer: tensile effective normal force; review contact." if tension else "",
    )

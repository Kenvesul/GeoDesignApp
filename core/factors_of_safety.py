"""
factors_of_safety.py – EC7 Design Approach 1 (DA1) verification gate.

Applies Eurocode 7 Design Approach 1 to slope stability analysis on circular
and, when requested, non-circular slip surfaces.
DA1 requires TWO calculation combinations; the governing (lower FoS_d)
combination controls the design decision.

EC7 approach for overall slope stability (§11.5.1):
    The "material factoring approach" is used.  Partial factors γ_M are
    applied to the characteristic soil strength parameters to produce design
    values.  The analysis is then run with the factored (design) soil, and
    the result must satisfy FoS_design ≥ 1.0.  This is consistent with the
    fundamental EC7 requirement E_d ≤ R_d, expressed in terms of FoS as:

        FoS_d = R_d / E_d ≥ 1.0

    where both resistance and driving are evaluated using design values.

Combination summary (EC7 Tables A.3 / A.4):
    ┌──────────────┬───────────┬────────┬────────────────────────────┐
    │ Combination  │  Set      │  γ_φ   │  γ_c                       │
    ├──────────────┼───────────┼────────┼────────────────────────────┤
    │ DA1 – Comb 1 │  M1       │  1.00  │  1.00  (char. strength)    │
    │ DA1 – Comb 2 │  M2       │  1.25  │  1.25  (reduced strength)  │
    └──────────────┴───────────┴────────┴────────────────────────────┘

    Undrained strength (soil with φ_k = 0) takes 1.40 in set M2, not 1.25.

    Comb 1 with M1 uses characteristic strength → FoS_d(C1) = FoS_char.
    Comb 2 with M2 reduces strength → FoS_d(C2) is always lower.
    Comb 2 governs for GEO slope stability in virtually all practical cases.
    The software evaluates and reports both; the engineer signs off on both.

Pass criterion:
    Each combination independently passes if FoS_d ≥ 1.0.
    The overall verification passes only if BOTH combinations pass.

Reference:
    Eurocode 7 – EN 1997-1:2004, §2.4.7.3, §11.5, Tables A.3–A.4.
    Craig's Soil Mechanics, 9th ed., §9.6 (EC7 application to slopes).
    Bond & Harris – Decoding Eurocode 7, Chapter 12.

Units:
    All lengths in metres (m), stresses in kPa, angles in degrees.
    Partial factors are dimensionless.
"""

import math

from core.design_basis import EN, Factors
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from models.soil   import Soil, cohesion_factor
from models.geometry import SlopeGeometry, TensionCrack
from core.search   import grid_search, SearchResult
from models.stratigraphy import Stratigraphy, SoilLayer

from core.seepage import PhreaticSurface

if TYPE_CHECKING:
    from core.noncircular import NoncircularResult


# ============================================================
#  EC7 Partial factor constants  (EC7 Tables A.3 / A.4)
# ============================================================
#  M1 set – Combination 1 (A1+M1+R1)
M1_GAMMA_PHI : float = 1.00   # γ_φ  – friction angle partial factor
M1_GAMMA_C   : float = 1.00   # γ_c  – cohesion partial factor

#  M2 set – DA1-C2, DA3
M2_GAMMA_PHI : float = EN.m2_phi   # γ_φ
M2_GAMMA_C   : float = EN.m2_c   # γ_c

#  A2 set – DA1-C2, DA3 (soil weight and permanent loads take 1.0)
A2_GAMMA_Q   : float = EN.a2_q   # γ_Q, variable unfavourable load

#  R1 set – overall stability resistance (EC7 Table A.14)
R1_GAMMA_R   : float = 1.00

#  R2 set – overall stability resistance (EC7 Table A.14)
R2_GAMMA_R   : float = 1.10   # DA2 applies this to the characteristic FoS

#  R3 set – overall stability resistance (EC7 Table A.14)
R3_GAMMA_R   : float = 1.00   # same as R1 for overall stability

#  Minimum acceptable FoS_d (all DAs)
FOS_D_LIMIT  : float = 1.00   # E_d ≤ R_d  →  FoS_d ≥ 1.0


# ============================================================
#  CombinationResult – single combination output
# ============================================================

@dataclass
class CombinationResult:
    """
    Outcome of a single DA1 combination.

    Attributes
    ----------
    label          : 'DA1-C1' or 'DA1-C2'.
    gamma_phi      : Partial factor applied to tan φ'_k (–).
    gamma_c        : Partial factor applied to c_k (–); 1.40 for undrained strength.
                     Layered profiles report the top layer.
    phi_d          : Design friction angle φ'_d (degrees).
    c_d            : Design cohesion c'_d (kN/m²).
    search_result  : Full SearchResult from grid_search() with design soil.
    fos_d          : Design Factor of Safety (–): the lower of search_result.fos_min
                     and, when it was requested, the non-circular factor.
    passes         : True if fos_d ≥ FOS_D_LIMIT (1.0).
    noncircular    : Lowest non-circular surface, or None when not requested or not found.
    """
    label         : str
    gamma_phi     : float
    gamma_c       : float
    phi_d         : float
    c_d           : float
    search_result : SearchResult
    fos_d         : float
    passes        : bool
    noncircular   : "NoncircularResult | None" = None

    def summary_line(self) -> str:
        tick = '✅ PASS' if self.passes else '❌ FAIL'
        return (
            f"  {self.label}  γ_φ={self.gamma_phi:.2f}  γ_c={self.gamma_c:.2f}"
            f"  →  φ'_d={self.phi_d:.2f}°  c'_d={self.c_d:.3f} kPa"
            f"  |  FoS_d={self.fos_d:.4f}  {tick}"
        )


# ============================================================
#  DA2Result
# ============================================================

@dataclass
class DA2Result:
    """
    Outcome of the EC7 DA2 verification for slope stability.

    DA2 uses characteristic material strengths (M1 set) and applies
    a resistance factor γ_R = 1.10 (R2 set, EC7 Table A.14) post-search:
        FoS_d(DA2) = FoS_char / γ_R

    Pass criterion equivalent: FoS_char ≥ 1.10.

    Reference: Bond & Harris (2008). Decoding Eurocode 7, §14.3.

    Attributes
    ----------
    label    : 'DA2'.
    gamma_R  : Resistance partial factor (R2_GAMMA_R = 1.10).
    fos_char : Characteristic FoS (grid search with M1 factors).
    fos_d    : Design FoS = fos_char / gamma_R.
    passes   : True if fos_d ≥ FOS_D_LIMIT.
    """
    label    : str
    gamma_R  : float
    fos_char : float
    fos_d    : float
    passes   : bool

    def summary_line(self) -> str:
        tick = '✅ PASS' if self.passes else '❌ FAIL'
        return (
            f"  {self.label}  γ_R={self.gamma_R:.2f}  (M1 strengths)  "
            f"FoS_char={self.fos_char:.4f}  →  FoS_d={self.fos_d:.4f}  {tick}"
        )


# ============================================================
#  VerificationResult – DA1 + DA2 + DA3 output
# ============================================================

@dataclass
class VerificationResult:
    """
    Complete output of the EC7 slope stability verification (DA1 + DA2 + DA3).

    Attributes
    ----------
    soil_char  : Characteristic Soil passed by the caller.
    slope      : SlopeGeometry used.
    ru         : Pore pressure ratio rᵤ used.
    comb1      : CombinationResult for DA1-C1 (M1, R1).
    comb2      : CombinationResult for DA1-C2 (M2, R1).
    governing  : The DA1 CombinationResult with the lower FoS_d.
    fos_char   : Characteristic FoS (Comb 1, γ_M = 1.0).
    fos_d_min  : Governing design FoS (lowest DA1 combo).
    passes     : True if BOTH DA1 combinations pass.
    da2        : DA2Result (characteristic FoS ÷ γ_R = 1.10).
    da3_fos_d  : DA3 FoS_d (= DA1-C2 fos_d; Bond & Harris 2008 §14.4).
    da3_passes : True if DA3 passes (FoS_d ≥ 1.0).
    warnings   : Aggregated warnings from both searches.
    """
    soil_char  : Soil | None
    slope      : SlopeGeometry
    ru         : float
    comb1      : CombinationResult
    comb2      : CombinationResult
    governing  : CombinationResult
    fos_char   : float
    fos_d_min  : float
    passes     : bool
    stratigraphy_char: "Stratigraphy | None" = field(default=None)
    da2        : "DA2Result | None"  = field(default=None)
    da3_fos_d  : float               = field(default=0.0)
    da3_passes : bool                = field(default=False)
    warnings   : list[str]           = field(default_factory=list)

    def summary(self) -> str:
        """Formatted multi-line verification report (DA1 + DA2 + DA3)."""
        da2_line = (self.da2.summary_line() if self.da2 is not None
                    else "  DA2: not computed")
        da3_tick = '✅ PASS' if self.da3_passes else '❌ FAIL'
        da3_line = (
            f"  DA3  γ_φ={self.comb2.gamma_phi:.2f}  γ_c={self.comb2.gamma_c:.2f}  "
            f"γ_R={R3_GAMMA_R:.2f}  (≡ DA1-C2 for slopes)  "
            f"FoS_d={self.da3_fos_d:.4f}  {da3_tick}"
        )
        if self.stratigraphy_char is not None:
            top_soil = self.stratigraphy_char.layers[0].soil
            soil_label = f"Layered profile ({self.stratigraphy_char.n_layers} layers)"
            soil_line = (
                f"  Top layer      : {top_soil.name}  "
                f"φ'_k = {top_soil.phi_k:.1f}°   c'_k = {top_soil.c_k:.2f} kPa   "
                f"γ = {top_soil.gamma:.1f} kN/m³"
            )
        else:
            assert self.soil_char is not None
            soil_label = self.soil_char.name
            soil_line = (
                f"  φ'_k = {self.soil_char.phi_k:.1f}°   "
                f"c'_k = {self.soil_char.c_k:.2f} kPa   "
                f"γ = {self.soil_char.gamma:.1f} kN/m³"
            )

        lines = [
            f"{'═'*70}",
            f"  EC7 Slope Stability Verification — DA1 / DA2 / DA3",
            f"{'─'*70}",
            f"  Soil (char.)   : {soil_label}",
            soil_line,
            f"  rᵤ             : {self.ru:.3f}",
            f"  FoS_char       : {self.fos_char:.4f}  (γ_M = 1.0)",
            f"{'─'*70}",
            f"  EC7 DA1 — both combinations must pass (EN 1997-1 §2.4.7.3.2):",
            self.comb1.summary_line(),
            self.comb2.summary_line(),
            f"  Governing DA1  : {self.governing.label}  "
            f"(FoS_d = {self.fos_d_min:.4f})",
            f"{'─'*70}",
            f"  EC7 DA2 — M1 strengths + R2 resistance factor (§2.4.7.3.3):",
            da2_line,
            f"{'─'*70}",
            f"  EC7 DA3 — M2 factors + R3 (§2.4.7.3.4):",
            da3_line,
            f"{'─'*70}",
            f"  DA1 Overall    : "
            f"{'✅ PASS' if self.passes else '❌ FAIL'}",
            f"{'═'*70}",
        ]
        if self.warnings:
            lines.insert(-1, f"  ⚠️  {len(self.warnings)} warning(s) — see .warnings")
        return "\n".join(lines)


# ============================================================
#  Private helper
# ============================================================

def _factored_soil(char_soil: Soil,
                   gamma_phi: float,
                   gamma_c:   float,
                   gamma_cu: float | None = None) -> Soil:
    """
    Returns a new Soil whose strength parameters are design values per EC7.

    Formula (EC7 §2.4.6.2):
        tan(φ'_d) = tan(φ'_k) / γ_φ   →   φ'_d = arctan(tan(φ'_k) / γ_φ)
        c'_d      = c'_k / γ_c
        c_u,d     = c_u,k / 1.40 instead, when φ_k = 0 and set M2 applies

    Unit weight γ is NOT factored — EC7 §2.4.6.1 explicitly states that
    γ_γ = 1.0 in both combinations for self-weight calculations.

    :param char_soil:  Original Soil with characteristic parameters.
    :param gamma_phi:  Partial factor for friction angle (–).
    :param gamma_c:    Partial factor for cohesion (–).
    :return:           New Soil instance with design values.
    :raises ValueError: If gamma_phi or gamma_c < 1.0.
    """
    if gamma_phi < 1.0:
        raise ValueError(f"gamma_phi must be ≥ 1.0, got {gamma_phi}")
    if gamma_c < 1.0:
        raise ValueError(f"gamma_c must be ≥ 1.0, got {gamma_c}")

    phi_d = math.degrees(
        math.atan(math.tan(math.radians(char_soil.phi_k)) / gamma_phi)
    )
    c_d   = char_soil.c_k / cohesion_factor(char_soil.phi_k, gamma_c, gamma_cu)

    return Soil(
        name          = f"{char_soil.name} [design γ_φ={gamma_phi:.2f}]",
        unit_weight   = char_soil.gamma,   # γ_γ = 1.0 always
        friction_angle= phi_d,
        cohesion      = c_d,
        gamma_s       = char_soil.gamma_s,
    )


def _factored_stratigraphy(
    char_stratigraphy: Stratigraphy,
    gamma_phi: float,
    gamma_c: float,
    gamma_cu: float | None = None,
) -> Stratigraphy:
    """Apply EC7 strength reduction to every layer in a stratigraphy."""
    return Stratigraphy([
        SoilLayer(
            soil=_factored_soil(layer.soil, gamma_phi, gamma_c, gamma_cu),
            depth_bottom=layer.depth_bottom,
        )
        for layer in char_stratigraphy.layers
    ])


# ============================================================
#  Public API
# ============================================================


def verify_slope_da1(
    slope      : SlopeGeometry,
    soil       : Soil | None = None,
    ru         : float = 0.0,
    search_zone: dict[str, float | int] | None = None,
    cx_range   : tuple[float, float] | None = None,
    cy_range   : tuple[float, float] | None = None,
    r_range    : tuple[float, float] | None = None,
    n_cx       : int   = 10,
    n_cy       : int   = 10,
    n_r        : int   = 5,
    num_slices : int   = 20,
    verbose    : bool  = False,
    stratigraphy: Stratigraphy | None = None,
    phreatic_surface: PhreaticSurface | None = None,
    surcharge_kpa: float = 0.0,
    surcharge_x_start: float | None = None,
    surcharge_x_end: float | None = None,
    surcharge_factor: float | None = None,
    factors: Factors = EN,
    crack: TensionCrack | None = None,
    noncircular: bool = False,
    characteristic: SearchResult | None = None,
) -> VerificationResult:
    """EC7 DA1 verification for homogeneous or layered circular slope analyses.

    Combination 2 multiplies the surcharge by ``surcharge_factor``: 1.3 for a
    variable load, 1.0 for a permanent one. Combination 1 keeps characteristic
    actions, so its result is also the characteristic factor of safety. Pass
    ``characteristic`` to reuse that search when it has already been run.

    A tension crack and the water in it are not factored. ``noncircular`` also
    searches surfaces of straight pieces and keeps the lower factor.
    """
    if stratigraphy is None and soil is None:
        raise ValueError("Provide either 'soil' (uniform) or 'stratigraphy' (multi-layer).")
    if phreatic_surface is None and not (0.0 <= ru < 1.0):
        raise ValueError(f"rᵤ must be in [0, 1), got {ru}")

    search_kwargs = dict(
        ru=ru,
        search_zone=search_zone,
        cx_range=cx_range,
        cy_range=cy_range,
        r_range=r_range,
        n_cx=n_cx,
        n_cy=n_cy,
        n_r=n_r,
        num_slices=num_slices,
        verbose=verbose,
        phreatic_surface=phreatic_surface,
        surcharge_kpa=surcharge_kpa,
        surcharge_x_start=surcharge_x_start,
        surcharge_x_end=surcharge_x_end,
        crack=crack,
    )

    def combination(label, gamma_phi, gamma_c, soils, search):
        found = None
        if noncircular:
            from core.noncircular import search_noncircular   # NumPy is only loaded when this is used
            found = search_noncircular(
                slope, **soils, circle=search.critical_circle, ru=ru, phreatic_surface=phreatic_surface,
                surcharge_kpa=search_kwargs["surcharge_kpa"], surcharge_x_start=surcharge_x_start,
                surcharge_x_end=surcharge_x_end, crack=crack,
                model_floor=search.search_zone.get("model_floor"), num_slices=max(40, num_slices),
            )
        fos_d = min(search.fos_min, found.fos) if found else search.fos_min
        top = soils["stratigraphy"].layers[0].soil if "stratigraphy" in soils else soils["soil"]
        return CombinationResult(label=label, gamma_phi=gamma_phi, gamma_c=gamma_c, phi_d=top.phi_k, c_d=top.c_k,
                                 search_result=search, fos_d=fos_d, passes=fos_d >= FOS_D_LIMIT, noncircular=found)

    if stratigraphy is not None:
        soils = dict(stratigraphy=_factored_stratigraphy(stratigraphy, M1_GAMMA_PHI, M1_GAMMA_C))
        soils_c2 = dict(stratigraphy=_factored_stratigraphy(stratigraphy, factors.m2_phi, factors.m2_c, factors.m2_cu))
        top_phi = stratigraphy.layers[0].soil.phi_k
    else:
        assert soil is not None
        soils = dict(soil=_factored_soil(soil, M1_GAMMA_PHI, M1_GAMMA_C))
        soils_c2 = dict(soil=_factored_soil(soil, factors.m2_phi, factors.m2_c, factors.m2_cu))
        top_phi = soil.phi_k

    search_c1 = characteristic or grid_search(slope, **soils, **search_kwargs)
    comb1 = combination("DA1-C1", M1_GAMMA_PHI, M1_GAMMA_C, soils, search_c1)

    search_kwargs["surcharge_kpa"] = surcharge_kpa * (factors.a2_q if surcharge_factor is None else surcharge_factor)
    search_c2 = grid_search(slope, **soils_c2, **search_kwargs)
    comb2 = combination("DA1-C2", factors.m2_phi, cohesion_factor(top_phi, factors.m2_c, factors.m2_cu),
                        soils_c2, search_c2)

    governing = comb2 if comb2.fos_d <= comb1.fos_d else comb1
    fos_char = comb1.fos_d

    fos_d_da2 = fos_char / R2_GAMMA_R
    da2 = DA2Result(
        label="DA2",
        gamma_R=R2_GAMMA_R,
        fos_char=fos_char,
        fos_d=fos_d_da2,
        passes=fos_d_da2 >= FOS_D_LIMIT,
    )

    da3_fos_d = comb2.fos_d
    da3_passes = da3_fos_d >= FOS_D_LIMIT

    all_warnings: list[str] = []
    for w in search_c1.warnings:
        all_warnings.append(f"[C1] {w}")
    for w in search_c2.warnings:
        all_warnings.append(f"[C2] {w}")
    for comb, tag in ((comb1, "C1"), (comb2, "C2")):
        if comb.noncircular:
            all_warnings.extend(f"[{tag}] Non-circular: {w}" for w in comb.noncircular.warnings)
        elif noncircular:
            all_warnings.append(f"[{tag}] No valid non-circular surface was found. Only circles were checked.")

    return VerificationResult(
        soil_char=soil,
        slope=slope,
        ru=ru,
        comb1=comb1,
        comb2=comb2,
        governing=governing,
        fos_char=fos_char,
        fos_d_min=governing.fos_d,
        passes=comb1.passes and comb2.passes,
        stratigraphy_char=stratigraphy,
        da2=da2,
        da3_fos_d=da3_fos_d,
        da3_passes=da3_passes,
        warnings=all_warnings,
    )

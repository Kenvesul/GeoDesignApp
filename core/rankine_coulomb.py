"""
rankine_coulomb.py -- Earth pressure coefficients.

Implements both Rankine (1857) and Coulomb (1776) theories for active and
passive earth pressure coefficients. The pressures are calculated in
core/wall_analysis.py and core/sheet_pile_analysis.py.

Theory summary:
    Rankine (smooth wall, horizontal backfill, vertical wall):
        Ka = tan^2(45 - phi'/2) = (1 - sin phi') / (1 + sin phi')
        Kp = tan^2(45 + phi'/2) = (1 + sin phi') / (1 - sin phi')

    Coulomb (general: wall friction delta, backfill slope beta, wall angle alpha):
        Ka from Coulomb (1776) as cited in EC7 Annex C and Craig Ch.11.
        More accurate when wall friction is mobilised (delta > 0).

    The coefficients apply to EFFECTIVE vertical stress; water pressure is added separately.

Reference:
    Rankine, W.J.M. (1857). On the stability of loose earth. Phil. Trans. R. Soc.
    Coulomb, C.A. (1776). Essai sur une application des regles... Mem. Acad. Roy.
    Craig's Soil Mechanics, 9th ed., Chapter 11 (Earth pressure).
    Eurocode 7 -- EN 1997-1:2004, Annex C (Earth pressure coefficients).
    Das, B.M. (2019). Principles of Geotechnical Engineering, Chapter 11.

Sign conventions:
    Angles in degrees at function boundaries; converted to radians internally.
    phi  = friction angle phi' (degrees)
    delta = wall friction angle delta (degrees); 0 <= delta <= phi
    beta  = backfill inclination from horizontal (degrees); 0 = horizontal
    alpha = wall back face angle from horizontal (degrees); 90 = vertical wall
    All coefficients Ka, Kp >= 0.
    Compressive stresses are positive (geotechnical convention).

Units:
    Depths (m), unit weights (kN/m^3), pressures (kPa).
    Partial factors are dimensionless.
"""

import math


# ============================================================
#  Module constants
# ============================================================

GAMMA_W : float = 9.81   # Unit weight of water (kN/m^3)


# ============================================================
#  1.  Rankine coefficients  (smooth wall, horizontal backfill, vertical wall)
# ============================================================

def ka_rankine(phi_d: float) -> float:
    """
    Rankine active earth pressure coefficient for a smooth, vertical wall
    with horizontal backfill.

    Formula (Rankine, 1857 / Craig §11.1):
        Ka = tan^2(45 - phi'/2) = (1 - sin phi') / (1 + sin phi')

    :param phi_d: Design friction angle phi'_d (degrees).  Must be in [0, 90).
    :return:      Ka (dimensionless).  Range (0, 1].
    :raises ValueError: If phi_d is out of [0, 90).
    """
    if not (0.0 <= phi_d < 90.0):
        raise ValueError(f"phi_d must be in [0, 90), got {phi_d}")
    return math.tan(math.radians(45.0 - phi_d / 2.0)) ** 2


def ka_rankine_sloping(phi_d: float, beta: float) -> float:
    """
    Rankine active coefficient on a vertical plane in soil whose surface slopes at beta (degrees, either sign).

        Ka = cos b (cos b - r) / (cos b + r),  r = sqrt(cos^2 b - cos^2 phi)

    It gives the resultant pressure Ka gamma z, which acts parallel to the ground surface.

    :raises ValueError: If the ground is not flatter than phi_d.
    """
    if not abs(beta) < phi_d < 90:
        raise ValueError(f"Sloping ground: beta = {beta} must be flatter than phi_d = {phi_d}.")
    cb = math.cos(math.radians(beta))
    root = math.sqrt(cb * cb - math.cos(math.radians(phi_d)) ** 2)
    return cb * (cb - root) / (cb + root)


def kp_rankine(phi_d: float) -> float:
    """
    Rankine passive earth pressure coefficient for a smooth, vertical wall
    with horizontal backfill.

    Formula (Rankine, 1857 / Craig §11.1):
        Kp = tan^2(45 + phi'/2) = (1 + sin phi') / (1 - sin phi')

    :param phi_d: Design friction angle phi'_d (degrees).  Must be in [0, 90).
    :return:      Kp (dimensionless).  Range [1, inf).
    :raises ValueError: If phi_d is out of [0, 90).
    """
    if not (0.0 <= phi_d < 90.0):
        raise ValueError(f"phi_d must be in [0, 90), got {phi_d}")
    return math.tan(math.radians(45.0 + phi_d / 2.0)) ** 2


# ============================================================
#  2.  Coulomb coefficients  (general: wall friction, inclined backfill)
# ============================================================

def ka_coulomb(
    phi_d : float,
    delta : float = 0.0,
    beta  : float = 0.0,
    alpha : float = 90.0,
) -> float:
    """
    Coulomb active earth pressure coefficient (general case).

    Formula (Coulomb 1776, EC7 Annex C / Craig §11.2):

        Ka = sin^2(alpha + phi') /
             [ sin^2(alpha) * sin(alpha - delta) *
               ( 1 + sqrt( sin(phi'+delta)*sin(phi'-beta) /
                           (sin(alpha-delta)*sin(alpha+beta)) ) )^2 ]

    For a vertical wall (alpha=90), horizontal backfill (beta=0), smooth (delta=0):
        Reduces exactly to Rankine Ka.

    :param phi_d: Design friction angle phi'_d (degrees).  [0, 90).
    :param delta: Wall friction angle delta (degrees).  [0, phi_d].
                  Recommended: delta = 2/3 * phi' for concrete-on-soil.
    :param beta:  Backfill surface inclination from horizontal (degrees).
                  Positive = slopes upward away from wall.  beta < phi_d.
    :param alpha: Angle of wall BACK FACE from horizontal (degrees).
                  90 = vertical wall.  (45, 90].
    :return:      Ka (dimensionless).
    :raises ValueError: If parameters are out of valid range or geometry is
                        impossible (e.g. beta >= phi_d).
    """
    _validate_coulomb_params(phi_d, delta, beta, alpha, "Ka")

    phi_r   = math.radians(phi_d)
    delta_r = math.radians(delta)
    beta_r  = math.radians(beta)
    alpha_r = math.radians(alpha)

    num = math.sin(alpha_r + phi_r) ** 2

    sin_a_minus_d = math.sin(alpha_r - delta_r)
    sin_a_plus_b  = math.sin(alpha_r + beta_r)

    inner = (
        math.sin(phi_r + delta_r) * math.sin(phi_r - beta_r) /
        (sin_a_minus_d * sin_a_plus_b)
    )
    if inner < 0:
        raise ValueError(
            "Coulomb Ka: impossible geometry — "
            f"phi_d={phi_d}, beta={beta}, alpha={alpha}.  "
            "Ensure beta < phi_d and alpha > delta."
        )

    denom = (
        math.sin(alpha_r) ** 2 *
        sin_a_minus_d *
        (1.0 + math.sqrt(inner)) ** 2
    )

    if abs(denom) < 1e-12:
        raise ValueError(
            "Coulomb Ka: denominator is zero — check wall angle alpha and delta."
        )

    return num / denom


# ============================================================
#  3.  Private validation helper
# ============================================================

def _validate_coulomb_params(
    phi_d : float,
    delta : float,
    beta  : float,
    alpha : float,
    label : str,
) -> None:
    """Validates Coulomb parameter ranges and raises ValueError if invalid."""
    if not (0.0 <= phi_d < 90.0):
        raise ValueError(f"Coulomb {label}: phi_d must be in [0, 90), got {phi_d}")
    if not (0.0 <= delta <= phi_d):
        raise ValueError(
            f"Coulomb {label}: delta must be in [0, phi_d={phi_d}], got {delta}"
        )
    if not (-30.0 <= beta < phi_d):
        raise ValueError(
            f"Coulomb {label}: beta must be in [-30, phi_d), got {beta}"
        )
    if not (45.0 < alpha <= 90.0):
        raise ValueError(
            f"Coulomb {label}: alpha must be in (45, 90], got {alpha}"
        )

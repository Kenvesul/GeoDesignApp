"""
plot_foundation.py -- Matplotlib cross-section of a spread foundation with
                      pressure bulb and EC7 bearing capacity annotation.

Renders:
    1. Soil profile (natural ground + embedment fill).
    2. Foundation block (concrete rectangle) at embedment depth Df.
    3. Lines of equal vertical stress below the footing, from elastic theory.
    4. Dimension annotations: B, L (if finite), Df.
    5. Annotation box: the worse combination, utilisation, PASS/FAIL from EC7 DA1.

Returns a matplotlib Figure; never displays or saves (caller decides).

References:
    Eurocode 7 EN 1997-1:2004, Annex D — Bearing capacity formulae.
    Craig's Soil Mechanics, 9th ed., Ch.8 — Stress distribution.
    Das, B.M. (2019). Principles of Geotechnical Engineering, §3.6.

Units: metres (m), kPa, kN.
"""

import matplotlib.patches as mpatches
import numpy as np

from exporters import verdict
from exporters.figure import Figure, subplots

# ── Colour constants ──────────────────────────────────────────────────────────

_C_SOIL      = "#C8A96E"   # tan — natural soil
_C_FILL      = "#A0875A"   # darker tan — overburden fill
_C_CONC      = "#9E9E9E"   # grey — concrete footing
_C_LOAD      = "#1A3A5C"   # dark blue — applied load arrow
_C_BULB      = "#2E6DA4"   # mid blue — stress contour
_C_DIM       = "#555555"   # grey — dimensions
_ALPHA_FILL  = 0.55


def stress_ratio(B, L, x, z):
    """Vertical stress over base pressure at depth z, in the section through the middle of the length.

    Rectangle with uniform pressure on elastic ground: Fadum (1948), from the corner of the four rectangles
    that meet at the point. A strip is given as a very long rectangle. core/boussinesq.py has the centre line.
    """
    def corner(m, n):
        root = np.sqrt(m*m + n*n + 1)
        return (np.arctan(m*n/root) + m*n/root*(1/(m*m + 1) + 1/(n*n + 1))) / (2*np.pi)
    n = (L or 1e4*B) / (2*z)
    return 2*(corner((x + B/2)/z, n) - corner((x - B/2)/z, n))


def plot_foundation_bearing(
    analysis: dict,
    title: str = "",
    figsize: tuple = (9, 7),
) -> Figure:
    """
    Cross-section plot of an isolated/strip footing with EC7 results.

    :param analysis: Result dict from api.run_foundation_analysis().
    :param title:    Figure title.
    :param figsize:  (width, height) in inches.
    :return:         matplotlib Figure object.

    Reference: Craig §8.1 — stress distribution beneath foundations.
    """
    f       = analysis["foundation"]
    s       = analysis["soil"]
    B       = float(f["B"])
    Df      = float(f["Df"])
    gov     = max((analysis["comb2"], analysis["comb1"]), key=lambda comb: comb["utilisation"])

    # ── Figure / axes setup ───────────────────────────────────────────────────
    fig, ax = subplots(figsize)
    ax.set_title(title or f"Foundation Bearing Capacity — {s['name']}", fontsize=11, fontweight="bold", color="#1A3A5C", pad=10)

    # ── Coordinate system ─────────────────────────────────────────────────────
    # y=0 at ground surface; y=-Df at base of footing; y negative = below ground.
    half_B  = B / 2.0
    depth_show = max(Df + 2.0 * B, Df + 1.5)   # how deep to draw
    x_ext   = max(B * 2.0, 2.0)                  # horizontal extent each side

    # ── Natural soil body ─────────────────────────────────────────────────────
    soil_xs = [-x_ext - 0.2, -x_ext - 0.2, x_ext + 0.2, x_ext + 0.2]
    soil_ys = [0.3, -depth_show, -depth_show, 0.3]
    ax.fill(soil_xs, soil_ys, color=_C_SOIL, alpha=_ALPHA_FILL, zorder=1)

    # ── Overburden fill (above footing base, beside footing) ──────────────────
    # Left side
    ax.fill([-x_ext - 0.2, -x_ext - 0.2, -half_B, -half_B],
            [0.2, -Df,      -Df,   0.2],
            color=_C_FILL, alpha=0.65, zorder=2)
    # Right side
    ax.fill([half_B,  half_B,  x_ext + 0.2, x_ext + 0.2],
            [0.2,    -Df,     -Df,         0.2],
            color=_C_FILL, alpha=0.65, zorder=2)

    # ── Ground surface line ───────────────────────────────────────────────────
    ax.axhline(0.0, color="#5D4037", linewidth=1.5, zorder=3)
    # Hatch marks
    for xi in [x * 0.35 for x in range(-5, 6)]:
        ax.plot([xi, xi - 0.15], [0.0, 0.12],
                color="#5D4037", linewidth=0.8, zorder=3)

    # ── Footing rectangle ─────────────────────────────────────────────────────
    footing = mpatches.FancyBboxPatch(
        (-half_B, -Df),
        B, Df * 0.35,
        boxstyle="square,pad=0",
        linewidth=1.5, edgecolor="#333333", facecolor=_C_CONC,
        zorder=4,
    )
    ax.add_patch(footing)

    # ── Applied load arrow ────────────────────────────────────────────────────
    arrow_top  = Df * 0.35 + 0.25
    arrow_tip  = Df * 0.22
    ax.annotate(
        "", xy=(0, -Df + arrow_tip), xytext=(0, arrow_top),
        arrowprops=dict(arrowstyle="-|>", color=_C_LOAD, lw=2.0),
        zorder=5,
    )
    vd_str = f"V_d = {gov['Vd']:.1f} {'kN' if f['L'] else 'kN/m'}"
    ax.text(0.12, (arrow_top - Df * 0.05) / 2,
            vd_str, fontsize=7.5, color=_C_LOAD, va="center", zorder=5)

    # ── Lines of equal stress below the base ──────────────────────────────────
    grid_x = np.linspace(-x_ext - 0.2, x_ext + 0.2, 161)
    grid_z = np.linspace(0.01 * B, depth_show - Df, 120)
    lines = ax.contour(grid_x, -Df - grid_z, stress_ratio(B, f["L"], *np.meshgrid(grid_x, grid_z)),
                       levels=[0.1, 0.25, 0.5], colors=_C_BULB, linewidths=0.8, linestyles="--", alpha=0.7, zorder=3)
    ax.clabel(lines, fmt=lambda level: f"{level:g}q", fontsize=6)

    # ── Dimension annotations ─────────────────────────────────────────────────
    # B dimension (horizontal)
    dim_y = 0.35
    ax.annotate("", xy=(-half_B, dim_y), xytext=(half_B, dim_y),
                arrowprops=dict(arrowstyle="<->", color=_C_DIM, lw=1.0))
    ax.text(0, dim_y + 0.06, f"B = {B:.2f} m",
            ha="center", fontsize=7.5, color=_C_DIM)

    # Df dimension (vertical, left side)
    dim_x = -x_ext + 0.1
    ax.annotate("", xy=(dim_x, 0.0), xytext=(dim_x, -Df),
                arrowprops=dict(arrowstyle="<->", color=_C_DIM, lw=1.0))
    ax.text(dim_x - 0.15, -Df / 2, f"Df\n{Df:.2f} m",
            ha="right", va="center", fontsize=7, color=_C_DIM)

    # ── Result annotation box ─────────────────────────────────────────────────
    c_result = verdict.colour(analysis)
    L_val = f.get("L")
    geom_str = f"B = {B:.2f} m × L = {float(L_val):.2f} m" if L_val else f"Strip B = {B:.2f} m"
    notes = [
        geom_str,
        f"φ'_k = {s['phi_k']:.1f}°   c'_k = {s.get('c_k', 0):.1f} kPa",
        f"γ = {s['gamma']:.1f} kN/m³",
    ]
    notes.append(f"Bearing, {gov['label']}: q_ult,d = {gov['q_ult']:.1f} kPa")
    notes.append(f"Utilisation η = {verdict.use_text(gov['utilisation'])}")
    s_tot = analysis.get("s_total_mm")
    s_lim = analysis.get("s_lim_mm")
    if s_tot is not None and s_lim is not None:
        notes.append(f"Settlement = {s_tot:.1f} / {s_lim:.0f} mm")
    notes.append(verdict.mark(analysis))

    box_txt = "\n".join(notes)
    ax.text(
        x_ext - 0.05, -depth_show + 0.2, box_txt,
        ha="right", va="bottom", fontsize=7.5,
        bbox=dict(boxstyle="round,pad=0.4", facecolor="white",
                  edgecolor=c_result, linewidth=1.5),
        color="#333333" if verdict.result_status(analysis) == verdict.PASS else c_result,
        zorder=6,
    )

    # ── Soil label ────────────────────────────────────────────────────────────
    ax.text(-x_ext + 0.05, -depth_show + 0.2,
            f"{s['name']}\nγ = {s['gamma']:.1f} kN/m³\nφ' = {s['phi_k']:.1f}°",
            fontsize=7, color="#5D4037", va="bottom",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#FFF9F0",
                      edgecolor="#C8A96E", alpha=0.85))

    # ── Axes tidying ──────────────────────────────────────────────────────────
    ax.set_xlim(-x_ext - 0.3, x_ext + 0.3)
    ax.set_ylim(-depth_show - 0.1, 0.8)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("Horizontal distance (m)", fontsize=8)
    ax.set_ylabel("Elevation (m, 0 = ground surface)", fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(True, linestyle=":", linewidth=0.4, alpha=0.5)

    fig.tight_layout()
    return fig

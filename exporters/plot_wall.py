"""
plot_wall.py -- Matplotlib cross-section of a gravity/cantilever retaining wall
                with active earth pressure diagram and EC7 DA1 annotation.

Renders:
    1. Natural soil (retained fill and foundation soil).
    2. Wall body: base slab + tapered stem.
    3. Active earth pressure diagram (triangular, from run_wall_analysis).
    4. Result annotation: governing combination, sliding FoS_d, bearing η,
       PASS/FAIL verdict.
    5. Dimension annotations: H, B, toe/heel projection.

Returns a matplotlib Figure; never displays or saves (caller decides).

References:
    Eurocode 7 EN 1997-1:2004, §9 — Retaining structures.
    Craig's Soil Mechanics, 9th ed., Ch.11 — Gravity walls.
    Bond, A. & Harris, A. (2008). Decoding Eurocode 7. Taylor & Francis.

Units: metres (m), kPa, kN/m.
"""

import math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import Polygon

from exporters import verdict
from exporters.wall_rows import use_text

# ── Colour constants ──────────────────────────────────────────────────────────

_C_SOIL_RET  = "#C8A96E"    # tan  — retained fill
_C_SOIL_FND  = "#A0875A"    # dark tan — foundation soil
_C_CONC      = "#9E9E9E"    # grey — concrete wall
_C_ACTIVE    = "#D62728"    # red  — active pressure diagram
_C_PASSIVE   = "#2CA02C"    # green — passive pressure (if shown)
_C_DIM       = "#555555"    # grey  — dimensions
_C_ARROW     = "#1A3A5C"    # dark blue — force arrow
_ALPHA_FILL  = 0.55


def plot_retaining_wall(\
    analysis: dict,
    title: str = "Retaining Wall — EC7 DA1",
    figsize: tuple = (10, 8),
) -> plt.Figure:
    """
    Cross-section plot of a retaining wall with earth pressure diagram.

    :param analysis: Result dict from api.run_wall_analysis().
    :param title:    Figure title.
    :param figsize:  (width, height) in inches.
    :return:         matplotlib Figure.

    Reference: Craig §11.2 — retaining wall geometry; §11.4 — pressure diagrams.
    """
    w       = analysis["wall"]
    s       = analysis["soil"]
    H       = float(w["H_wall"])
    B       = float(w["B_base"])
    B_toe   = float(w["B_toe"])
    t_base  = float(w.get("t_base", 0.3))
    t_bot   = float(w.get("t_stem_base", 0.35))
    t_top   = float(w.get("t_stem_top", 0.25))
    layers  = analysis.get("backfill_layers") or []
    gov     = analysis.get("comb2", analysis.get("comb1", {}))

    # ── Coordinate system ─────────────────────────────────────────────────────
    # y=0 at top of base slab; y increases upward; wall stem goes from 0 to H.
    # Toe is at x=0; heel at x=B.
    x_stem_left  = B_toe
    x_stem_right = B_toe + t_bot           # base of stem, right face
    x_stem_rtop  = B_toe + t_top           # top of stem, right face

    # Retain soil starts at x=x_stem_right and extends right
    x_fill_right = B + 0.8
    slope = math.tan(math.radians(float(w.get("beta_backfill") or 0.0)))
    y_fill_right = H + (x_fill_right - x_stem_rtop) * slope      # the ground starts at the rear top edge of the stem

    # Foundation soil goes below y=0
    depth_fnd = max(0.6, t_base + 0.3)

    # ── Figure ────────────────────────────────────────────────────────────────
    fig, ax = plt.subplots(figsize=figsize)
    ax.set_title(title, fontsize=11, fontweight="bold", color="#1A3A5C", pad=10)

    # ── Foundation soil ───────────────────────────────────────────────────────
    fnd_xs = [-0.5, -0.5, x_fill_right, x_fill_right]
    fnd_ys = [0.0,  -(depth_fnd), -(depth_fnd), 0.0]
    ax.fill(fnd_xs, fnd_ys, color=_C_SOIL_FND, alpha=_ALPHA_FILL, zorder=1)

    # ── Retained fill ─────────────────────────────────────────────────────────
    fill_xs = [x_stem_right, x_stem_rtop, x_stem_rtop, x_fill_right, x_fill_right, x_stem_right]
    fill_ys = [0.0,          H,            H,            y_fill_right, 0.0,          0.0]
    ax.fill(fill_xs, fill_ys, color=_C_SOIL_RET, alpha=_ALPHA_FILL, zorder=2)
    for a in layers[:-1]:
        if a["bottom"] < H:
            ax.plot([x_stem_rtop + (x_stem_right - x_stem_rtop) * a["bottom"] / H, x_fill_right],
                    [H - a["bottom"]] * 2, color="#5D4037", linewidth=1.0, linestyle="--", zorder=4)

    # ── Ground surface line (retained side) ───────────────────────────────────
    ax.plot([x_stem_rtop, x_fill_right], [H, y_fill_right],
            color="#5D4037", linewidth=1.5, zorder=4, label="ground")
    for xi in [x_stem_rtop + i * 0.3 for i in range(int((x_fill_right - x_stem_rtop) / 0.3) + 1)]:
        yi = H + (xi - x_stem_rtop) * slope
        ax.plot([xi, xi - 0.12], [yi, yi + 0.1], color="#5D4037", linewidth=0.8, zorder=4)

    # ── Ground surface (excavation / toe side) ────────────────────────────────
    ax.plot([-0.5, x_stem_left], [0.0, 0.0], color="#5D4037", linewidth=1.5, zorder=4)

    # ── Base slab ─────────────────────────────────────────────────────────────
    base = mpatches.Rectangle(
        (0.0, -t_base), B, t_base,
        linewidth=1.5, edgecolor="#333333", facecolor=_C_CONC, zorder=5,
    )
    ax.add_patch(base)

    # ── Stem (tapered) ────────────────────────────────────────────────────────
    stem_xs = [x_stem_left, x_stem_left,      x_stem_rtop, x_stem_right]
    stem_ys = [0.0,          H,                H,            0.0]
    stem_poly = Polygon(
        list(zip(stem_xs, stem_ys)),
        closed=True,
        linewidth=1.5, edgecolor="#333333", facecolor=_C_CONC, zorder=5,
    )
    ax.add_patch(stem_poly)

    # ── Active earth pressure diagram ─────────────────────────────────────────
    # Unfactored soil pressure of Combination 1 on the plane at the heel, down to the
    # base underside. That plane is higher or lower than the wall if the ground slopes; the diagram is fitted to the wall.
    rise = (B - x_stem_rtop if w.get("b_heel") else 0.0) * slope
    H_plane = H + t_base + rise
    pieces = analysis["pressure"]    # [z_top, z_bottom, p_top, p_bottom], z down from the backfill surface
    pa_base = pieces[-1][3] if pieces else 0.0
    pa_max = max((max(p[2:]) for p in pieces), default=0.0)

    # The largest pressure is drawn 0.35 H wide, to the LEFT of the stem (toward the excavation).
    pressure_scale = 0.35 * H / pa_max if pa_max > 0 else 0.01   # m/kPa
    pa_x_base = x_stem_left - pa_max * pressure_scale

    pres_xs, pres_ys = [x_stem_left], [H]
    for z1, z2, p1, p2 in pieces:
        pres_xs += [x_stem_left - p1 * pressure_scale, x_stem_left - p2 * pressure_scale]
        pres_ys += [H - z * (H + t_base) / H_plane for z in (z1, z2)]
    pres_xs.append(x_stem_left)
    pres_ys.append(-t_base)
    ax.fill(pres_xs, pres_ys, color=_C_ACTIVE, alpha=0.25, zorder=3)
    ax.plot(pres_xs, pres_ys, color=_C_ACTIVE, linewidth=1.5, zorder=4)

    # Pressure label
    ax.text(pa_x_base - 0.05, 0.08,
            f"p_a = {pa_base:.1f} kPa\nat {H_plane:.2f} m",
            ha="right", va="bottom", fontsize=7, color=_C_ACTIVE,
            bbox=dict(boxstyle="round,pad=0.2", facecolor="white",
                      edgecolor=_C_ACTIVE, alpha=0.85))

    # Resultant force arrow
    Pa = analysis["comb1"]["Pa"]   # kN/m, soil only
    turning = sum((z2 - z1) * (p1 * (H_plane - (z1 + z2) / 2) + (p2 - p1) / 2 * (H_plane - z1 / 3 - 2 * z2 / 3))
                  for z1, z2, p1, p2 in pieces)
    arm = (turning / Pa if Pa > 0 else H_plane / 3.0) - t_base
    ax.annotate(
        "", xy=(x_stem_left, arm),
        xytext=(x_stem_left - pa_max * pressure_scale * 0.66, arm),
        arrowprops=dict(arrowstyle="-|>", color=_C_ARROW, lw=1.5),
        zorder=5,
    )
    ax.text(x_stem_left - pa_max * pressure_scale * 0.33, arm + 0.08,
            f"Pa = {Pa:.1f} kN/m", ha="center", fontsize=7, color=_C_ARROW)

    # ── Dimension annotations ─────────────────────────────────────────────────
    dim_clr = _C_DIM

    # H — wall height
    ax.annotate("", xy=(x_fill_right + 0.35, 0.0), xytext=(x_fill_right + 0.35, H),
                arrowprops=dict(arrowstyle="<->", color=dim_clr, lw=1.0))
    ax.text(x_fill_right + 0.45, H / 2, f"H = {H:.2f} m",
            ha="left", va="center", fontsize=7.5, color=dim_clr)

    # B — base width
    dim_y_base = -t_base - 0.18
    ax.annotate("", xy=(0, dim_y_base), xytext=(B, dim_y_base),
                arrowprops=dict(arrowstyle="<->", color=dim_clr, lw=1.0))
    ax.text(B / 2, dim_y_base - 0.12, f"B = {B:.2f} m",
            ha="center", va="top", fontsize=7.5, color=dim_clr)

    # ── Result annotation box ─────────────────────────────────────────────────
    c_result = verdict.colour(analysis)
    sl  = gov.get("sliding", {})
    ov  = gov.get("overturn", {})
    br  = gov.get("bearing", {})
    lines = [
        f"Governing: {gov.get('label', '?')}",
        "Ka by layer" if layers else f"Ka = {gov['ka']:.4f}",
        f"Sliding  FoS_d = {sl.get('fos_d', '?'):.3f}" if isinstance(sl.get('fos_d'), float) else "Sliding FoS_d = ?",
        f"Overturn FoS_d = {ov.get('fos_d', '?'):.3f}" if isinstance(ov.get('fos_d'), float) else "Overturn FoS_d = ?",
        f"Bearing  η     = {use_text(br['utilisation'])}" if isinstance(br.get('utilisation'), float) else "Bearing η = ?",
        verdict.mark(analysis),
    ]
    ax.text(
        x_fill_right - 0.05, H - 0.1,
        "\n".join(lines),
        ha="right", va="top", fontsize=7.5,
        bbox=dict(boxstyle="round,pad=0.4", facecolor="white",
                  edgecolor=c_result, linewidth=1.5),
        zorder=6,
    )

    # ── Soil label ────────────────────────────────────────────────────────────
    if layers:
        for a in layers:
            if a["top"] < H:
                low = min(a["bottom"], H)
                ax.text(x_fill_right - 0.1, H - (a["top"] + 3 * low) / 4,
                        f"{a['name']}: γ {a['gamma']:.1f}, φ' {a['phi_k']:.1f}°, c' {a['c_k']:.1f}",
                        ha="right", va="center", fontsize=7, color="#5D4037", alpha=0.9, zorder=7)
    else:
        ax.text(x_fill_right - 0.1, H / 2,
                f"{s['name']}\nγ = {s['gamma']:.1f} kN/m³\nφ' = {s['phi_k']:.1f}°",
                ha="right", va="center", fontsize=7, color="#5D4037", alpha=0.8)

    # ── Axes tidying ──────────────────────────────────────────────────────────
    x_min = min(pa_x_base - 0.3, -0.6)
    ax.set_xlim(x_min, x_fill_right + 0.7)
    ax.set_ylim(-t_base - 0.45, max(H, y_fill_right) + 0.55)
    ax.set_xlabel("Horizontal distance (m)", fontsize=8)
    ax.set_ylabel("Elevation (m, 0 = top of base slab)", fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(True, linestyle=":", linewidth=0.4, alpha=0.5)

    fig.tight_layout()
    return fig


def save_wall_plot(analysis: dict, filepath: str, **kwargs) -> None:
    """
    Save the retaining wall cross-section plot to a file.

    :param analysis: Result dict from api.run_wall_analysis().
    :param filepath: Output file path (PNG, PDF, SVG — any matplotlib format).
    :param kwargs:   Forwarded to plot_retaining_wall().
    """
    fig = plot_retaining_wall(analysis, **kwargs)
    fig.savefig(filepath, dpi=150, bbox_inches="tight")
    plt.close(fig)

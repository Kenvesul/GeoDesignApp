"""
plot_sheet_pile.py -- Two-panel Matplotlib figure for sheet pile walls.

Renders:
    Left panel  : Embedded sheet pile cross-section showing retained soil,
                  excavation level (z=0), optional prop/anchor force T,
                  embedded depth d_design, total length L, and M_max depth.
    Right panel : Active (p_a), passive (-p_p), and net earth pressure (p_net)
                  diagrams with EC7 DA1 summary box.

References:
    Eurocode 7 EN 1997-1:2004, §9.7 (Embedded walls).
    Blum (1931); Craig's Soil Mechanics, 9th ed., §12.2.
"""

from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

from exporters import verdict
from exporters.sheet_pile_rows import is_cantilever


_C_SOIL_RET = "#D4B483"
_C_SOIL_EMB = "#B89768"
_C_WALL = "#334155"
_C_ACTIVE = "#DC2626"
_C_PASSIVE = "#16A34A"
_C_NET = "#0F766E"
_C_WATER = "#2563EB"
_C_PROP = "#1D4ED8"


def plot_sheet_pile(
    analysis: dict,
    title: str = "Sheet Pile Wall & Earth Pressure — EC7 DA1",
    figsize: tuple = (10.2, 6.2),
) -> plt.Figure:
    """Render a two-panel sheet pile geometry + earth pressure diagram."""
    wall = analysis.get("wall", {})
    diagram = analysis.get("pressure_diagram", [])

    h_ret = float(wall.get("h_retained", 6.0))
    d_des = float(analysis.get("d_design", wall.get("d_design", 2.0)))
    total_l = h_ret + d_des
    z_prop = wall.get("z_prop")
    support = str(wall.get("support", "propped"))
    cantilever = is_cantilever(analysis)
    overdig = float(wall.get("overdig") or 0.0)
    z_w = wall.get("z_w")
    t_des = float(analysis.get("T_design", 0.0))
    m_max = float(analysis.get("M_max_design", 0.0))
    z_mmax_rel = analysis.get("z_Mmax_design")
    gov_label = str(analysis.get("governing_combination") or analysis.get("governing") or "—")

    fig, (ax_sec, ax_prs) = plt.subplots(
        1, 2, figsize=figsize, gridspec_kw={"width_ratios": [1.0, 1.2]}, sharey=True,
    )
    fig.suptitle(title, fontsize=11.5, fontweight="bold", color="#1A3A5C", y=0.98)

    y_top = -h_ret - 0.12 * total_l
    y_bot = d_des + 0.18 * total_l

    # ── Left panel: wall cross-section (z_datum: -h_ret at top, 0 = dredge, +d = toe)
    # Retained soil (left of wall: x in [-3.5, 0])
    ax_sec.add_patch(mpatches.Rectangle(
        (-3.5, -h_ret), 3.5, h_ret + d_des + 0.15 * total_l,
        facecolor=_C_SOIL_RET, edgecolor="none", alpha=0.55, zorder=1,
    ))
    # Passive soil starts at the design level, below any over-dig allowance
    ax_sec.add_patch(mpatches.Rectangle(
        (0.0, overdig), 3.5, d_des - overdig + 0.15 * total_l,
        facecolor=_C_SOIL_EMB, edgecolor="none", alpha=0.60, zorder=1,
    ))

    # Ground surface lines
    ax_sec.plot([-3.5, 0.0], [-h_ret, -h_ret], color="#5D4037", linewidth=1.8, zorder=3)
    ax_sec.plot([0.0, 3.5], [0.0, 0.0], color="#5D4037", linewidth=1.8, zorder=3)
    if overdig:
        ax_sec.plot([0.0, 3.5], [overdig, overdig], color="#5D4037", linewidth=1.1, linestyle="--", zorder=3)
        ax_sec.text(3.45, overdig, f"design level, over-dig {overdig:.2f} m", ha="right", va="top",
                    fontsize=6.5, color="#5D4037", zorder=6)
    if z_w is not None:
        for xs, level in (((-3.5, 0.0), float(z_w) - h_ret), ((0.0, 3.5), overdig)):
            ax_sec.plot(xs, [level, level], color=_C_WATER, linewidth=1.3, linestyle="-.", zorder=4)
    ax_sec.text(1.75, -0.04 * total_l, "Excavation / Dredge\n(z = 0)", ha="center", va="bottom",
                fontsize=7.2, color="#475569")

    # Sheet pile wall bar
    wall_w = 0.24
    ax_sec.add_patch(mpatches.Rectangle(
        (-wall_w / 2.0, -h_ret), wall_w, total_l,
        facecolor=_C_WALL, edgecolor="#0F172A", linewidth=1.2, zorder=5,
    ))

    # Prop / anchor arrow if propped
    if support == "propped" and z_prop is not None:
        zp = float(z_prop)
        ax_sec.annotate(
            "", xy=(wall_w / 2.0, zp), xytext=(2.2, zp),
            arrowprops=dict(arrowstyle="-|>", color=_C_PROP, lw=2.2), zorder=6,
        )
        ax_sec.text(
            2.3, zp, f"Prop\nT={t_des:.1f} kN/m",
            ha="left", va="center", fontsize=7.5, fontweight="bold", color=_C_PROP, zorder=6,
        )

    # A cantilever turns about O. The pressures below O are replaced by the force R.
    if cantilever:
        combs = (analysis["comb1"], analysis["comb2"])
        gov = next(c for c in combs if c["label"] == analysis["governing"])
        pivot = overdig + gov["d0"]
        for ax, x in ((ax_sec, 0.0), (ax_prs, 0.0)):
            ax.plot(x, pivot, marker="o", color="white", markeredgecolor="#7C3AED", markersize=7, zorder=8)
        ax_sec.annotate("", xy=(-0.12, pivot), xytext=(-1.7, pivot),
                        arrowprops=dict(arrowstyle="-|>", color="#7C3AED", lw=2.0), zorder=7)
        ax_sec.text(0.35, pivot, f"O, d0 = {gov['d0']:.2f} m\nR = {gov['R_toe']:.0f} kN/m",
                    fontsize=7.2, color="#7C3AED", fontweight="bold", va="center", zorder=7)
        ax_prs.text(0.02, pivot + 0.02 * total_l, "Below O the pressures reverse (force R)",
                    transform=ax_prs.get_yaxis_transform(), fontsize=7, color="#7C3AED", va="top", zorder=7)

    # Mark M_max depth
    if z_mmax_rel is not None:
        z_anchor = float(z_prop) if z_prop is not None else -h_ret
        z_mmax_datum = z_anchor + float(z_mmax_rel)
        ax_sec.plot(0.0, z_mmax_datum, marker="o", color="#DC2626", markersize=7, zorder=7)
        ax_sec.text(
            0.35, z_mmax_datum, f"M_max = {m_max:.1f} kN·m/m",
            fontsize=7.2, color="#DC2626", fontweight="bold", va="center", zorder=7,
        )

    # Dimension arrows for h_retained and d_design
    ax_sec.annotate("", xy=(-2.8, -h_ret), xytext=(-2.8, 0.0),
                    arrowprops=dict(arrowstyle="<->", color="#334155", lw=1.0))
    ax_sec.text(-2.95, -h_ret / 2.0, f"h={h_ret:.2f}m", ha="right", va="center", fontsize=7.5)

    ax_sec.annotate("", xy=(-2.8, 0.0), xytext=(-2.8, d_des),
                    arrowprops=dict(arrowstyle="<->", color="#0F766E", lw=1.0))
    ax_sec.text(-2.95, d_des / 2.0, f"d={d_des:.2f}m", ha="right", va="center",
                fontsize=7.5, fontweight="bold", color="#0F766E")

    ax_sec.set_xlim(-3.7, 3.6)
    ax_sec.set_ylim(y_bot, y_top)
    ax_sec.set_xlabel("Cross-section (m)", fontsize=8.5)
    ax_sec.set_ylabel("Depth relative to excavation z (m)", fontsize=8.5)
    ax_sec.set_title(f"Wall Section (L = {total_l:.2f} m)", fontsize=9.5, fontweight="bold", color="#1E293B")
    ax_sec.grid(True, linestyle=":", alpha=0.4)
    ax_sec.tick_params(labelsize=8)

    # ── Right panel: earth pressure diagrams ─────────────────────────────────
    if diagram:
        depths = [float(pt.get("z_datum", pt.get("z", 0.0))) for pt in diagram]
        p_a = [float(pt.get("p_a", 0.0)) for pt in diagram]
        p_p = [-float(pt.get("p_p", 0.0)) for pt in diagram]
        p_net = [float(pt.get("p_net", 0.0)) for pt in diagram]

        ax_prs.axvline(0.0, color="#64748B", linewidth=1.0, zorder=2)
        ax_prs.axhline(0.0, color="#475569", linewidth=1.0, linestyle=":", zorder=2)
        ax_prs.plot(p_a, depths, color=_C_ACTIVE, linewidth=1.2, linestyle="--", alpha=0.7, label="Active (+p_a)")
        ax_prs.plot(p_p, depths, color=_C_PASSIVE, linewidth=1.2, linestyle="--", alpha=0.7, label="Passive (-p_p)")
        ax_prs.plot(p_net, depths, color=_C_NET, linewidth=2.2, label="Net pressure (p_net)", zorder=4)
        ax_prs.fill_betweenx(depths, 0.0, p_net, color="#99F6E4", alpha=0.45, zorder=3)

    verdict_col = verdict.colour(analysis)
    info = [
        f"Governing : {gov_label}",
        f"Ka_k / Kp_k: {analysis.get('Ka_k', 0):.3f} / {analysis.get('Kp_k', 0):.3f}",
        f"d_design  : {d_des:.3f} m (over-dig {overdig:.2f})",
        f"L_total   : {total_l:.3f} m",
        *([] if cantilever else [f"T_design  : {t_des:.2f} kN/m"]),
        f"M_max     : {m_max:.2f} kN·m/m",
        verdict.mark(analysis),
    ]
    ax_prs.text(
        *((0.03, 0.96) if cantilever else (0.97, 0.04)), "\n".join(info),
        transform=ax_prs.transAxes,
        ha="left" if cantilever else "right", va="top" if cantilever else "bottom", fontsize=7.5, family="monospace",
        bbox=dict(boxstyle="round,pad=0.4", facecolor="white", edgecolor=verdict_col, linewidth=1.6, alpha=0.92),
        color="#0F172A", zorder=7,
    )

    ax_prs.set_xlabel("Lateral earth pressure (kPa)", fontsize=8.5)
    ax_prs.set_title("Active, Passive & Net Pressure", fontsize=9.5, fontweight="bold", color="#1E293B")
    ax_prs.grid(True, linestyle=":", alpha=0.4)
    ax_prs.legend(loc="upper right", fontsize=7.5)
    ax_prs.tick_params(labelsize=8)

    fig.tight_layout(rect=[0, 0, 1, 0.94])
    return fig


def save_sheet_pile_plot(analysis: dict, filepath: str, dpi: int = 150, **kwargs) -> None:
    """Render and save sheet pile figure to disk."""
    fig = plot_sheet_pile(analysis, **kwargs)
    fig.savefig(filepath, dpi=dpi, bbox_inches="tight")
    plt.close(fig)

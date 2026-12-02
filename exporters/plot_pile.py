"""
plot_pile.py -- Matplotlib geotechnical pile profile & capacity breakdown figure.

Renders a two-panel engineering figure from an api.run_pile_analysis() dict:
    Left panel  : Stratified soil profile with pile shaft, applied axial load,
                  embedment depth L, diameter D, and bearing stratum.
    Right panel : Depth-aligned shaft friction (q_s,k / R_s,k) and base
                  capacity (R_b,k) summary with EC7 DA1 PASS/FAIL verdict.

References:
    Eurocode 7 EN 1997-1:2004, §7 (Pile Foundations).
    Tomlinson (1970); Meyerhof (1976); Skempton (1951).
"""

from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches


_C_CLAY = ["#C49A6C", "#B08558", "#9B7349"]
_C_SAND = ["#E6CC99", "#D9B97E", "#CCA766"]
_C_PILE_CONC = "#94A3B8"
_C_PILE_STEEL = "#64748B"
_C_SHAFT = "#0284C7"
_C_BASE = "#D97706"
_C_PASS = "#16A34A"
_C_FAIL = "#DC2626"


def plot_pile_capacity(
    analysis: dict,
    title: str = "Axial Pile Capacity — EC7 §7 DA1",
    figsize: tuple = (10, 6.2),
) -> plt.Figure:
    """Render a two-panel pile soil profile + shaft/base capacity figure."""
    pile = analysis.get("pile", {})
    layers = analysis.get("layer_results", [])
    diameter = float(pile.get("diameter", 0.5))
    length = float(pile.get("length", 10.0))
    pile_type = str(pile.get("pile_type", "driven"))
    material = str(pile.get("material", "concrete"))
    passes = bool(analysis.get("passes", False))
    gov_key = "comb2" if analysis.get("governing") == "DA1-C2" else "comb1"
    gov = analysis.get(gov_key, analysis.get("comb2", {}))

    fig, (ax_prof, ax_res) = plt.subplots(
        1, 2, figsize=figsize, gridspec_kw={"width_ratios": [1.15, 1.0]},
    )
    fig.suptitle(title, fontsize=11.5, fontweight="bold", color="#1A3A5C", y=0.98)

    # ── Left panel: soil stratigraphy + pile schematic ───────────────────────
    x_half = max(2.2, diameter * 3.5)
    y_bot_plot = length * 1.18
    clay_i = 0
    sand_i = 0

    for lr in layers:
        z_top = float(lr.get("z_top", 0.0))
        z_bot = float(lr.get("z_bot", z_top + float(lr.get("thickness", 1.0))))
        st = str(lr.get("soil_type", "sand")).lower()
        if st == "clay":
            color = _C_CLAY[clay_i % len(_C_CLAY)]
            clay_i += 1
        else:
            color = _C_SAND[sand_i % len(_C_SAND)]
            sand_i += 1

        rect = mpatches.Rectangle(
            (-x_half, z_top), 2.0 * x_half, z_bot - z_top,
            facecolor=color, edgecolor="#6B5335", linewidth=0.8, alpha=0.55, zorder=1,
        )
        ax_prof.add_patch(rect)

        lbl = lr.get("label") or st.title()
        qs = float(lr.get("q_s_k", 0.0))
        rs = float(lr.get("R_s_k", 0.0))
        ax_prof.text(
            -x_half + 0.08 * x_half, 0.5 * (z_top + z_bot),
            f"{lbl} ({st})\nq_s={qs:.1f} kPa\nR_s={rs:.0f} kN",
            fontsize=7.2, va="center", ha="left", color="#3E2723", zorder=4,
            bbox=dict(boxstyle="round,pad=0.2", facecolor="white", alpha=0.72, edgecolor="none"),
        )

    # Bearing stratum below tip
    below = mpatches.Rectangle(
        (-x_half, length), 2.0 * x_half, y_bot_plot - length,
        facecolor="#CBD5E1", edgecolor="#64748B", linewidth=0.6, alpha=0.35, hatch="..", zorder=1,
    )
    ax_prof.add_patch(below)

    # Ground surface line
    ax_prof.axhline(0.0, color="#4E342E", linewidth=1.8, zorder=3)

    # Pile shaft
    pile_w = max(diameter, 0.18 * x_half)
    pile_color = _C_PILE_CONC if material == "concrete" else _C_PILE_STEEL
    pile_rect = mpatches.Rectangle(
        (-pile_w / 2.0, 0.0), pile_w, length,
        facecolor=pile_color, edgecolor="#1E293B", linewidth=1.6, zorder=5,
    )
    ax_prof.add_patch(pile_rect)

    # Applied design axial load arrow
    fcd = gov.get("F_c_d")
    ax_prof.annotate(
        "", xy=(0.0, 0.0), xytext=(0.0, -0.14 * length),
        arrowprops=dict(arrowstyle="-|>", color="#1A3A5C", lw=2.2), zorder=6,
    )
    load_lbl = f"F_c,d = {fcd:.0f} kN" if isinstance(fcd, (int, float)) else "F_c,d"
    ax_prof.text(
        0.06 * x_half, -0.09 * length, load_lbl,
        fontsize=8, fontweight="bold", color="#1A3A5C", va="center", zorder=6,
    )

    # Base resistance arrow
    rbk = float(analysis.get("R_b_k", 0.0))
    ax_prof.annotate(
        "", xy=(0.0, length), xytext=(0.0, length + 0.13 * length),
        arrowprops=dict(arrowstyle="-|>", color=_C_BASE, lw=2.0), zorder=6,
    )
    ax_prof.text(
        0.0, length + 0.15 * length, f"R_b,k = {rbk:.0f} kN",
        fontsize=7.5, fontweight="bold", color=_C_BASE, ha="center", va="top", zorder=6,
    )

    # Dimensions D and L
    ax_prof.text(
        0.0, 0.5 * length, f"{pile_type.title()}\nD={diameter:.2f}m\nL={length:.1f}m",
        ha="center", va="center", fontsize=7.2, fontweight="bold", color="white", zorder=6,
    )

    ax_prof.set_xlim(-x_half, x_half)
    ax_prof.set_ylim(y_bot_plot, -0.20 * length)
    ax_prof.set_xlabel("Cross-section width (m)", fontsize=8.5)
    ax_prof.set_ylabel("Depth below ground level z (m)", fontsize=8.5)
    ax_prof.set_title("Soil Strata & Pile Profile", fontsize=9.5, fontweight="bold", color="#1E293B")
    ax_prof.grid(True, linestyle=":", alpha=0.4)
    ax_prof.tick_params(labelsize=8)

    # ── Right panel: shaft resistance profile + DA1 capacity summary ─────────
    if layers:
        y_centers = [0.5 * (float(lr["z_top"]) + float(lr["z_bot"])) for lr in layers]
        heights = [max(0.25, float(lr["thickness"]) * 0.78) for lr in layers]
        qs_vals = [float(lr.get("q_s_k", 0.0)) for lr in layers]
        rs_vals = [float(lr.get("R_s_k", 0.0)) for lr in layers]

        bars = ax_res.barh(
            y_centers, qs_vals, height=heights,
            color=_C_SHAFT, alpha=0.72, edgecolor="#0369A1", linewidth=1.0, zorder=3,
            label="Unit shaft friction q_s,k (kPa)",
        )
        max_q = max(qs_vals) if qs_vals else 1.0
        for bar, rs in zip(bars, rs_vals):
            ax_res.text(
                bar.get_width() + 0.03 * max(max_q, 1.0),
                bar.get_y() + bar.get_height() / 2.0,
                f"{bar.get_width():.1f} kPa\n({rs:.0f} kN)",
                va="center", ha="left", fontsize=7.2, color="#0F172A",
            )
        ax_res.set_xlim(0.0, max(max_q * 1.48, 10.0))

    ax_res.set_ylim(y_bot_plot, -0.20 * length)
    ax_res.axhline(0.0, color="#4E342E", linewidth=1.2)
    ax_res.axhline(length, color=_C_BASE, linewidth=1.2, linestyle="--", label="Pile toe")
    ax_res.set_xlabel("Unit shaft resistance q_s,k (kPa)", fontsize=8.5)
    ax_res.set_title("Shaft Friction & EC7 DA1 Summary", fontsize=9.5, fontweight="bold", color="#1E293B")
    ax_res.grid(True, linestyle=":", alpha=0.4)
    ax_res.tick_params(labelsize=8)

    # Summary verdict box
    verdict_color = _C_PASS if passes else _C_FAIL
    summary_lines = [
        f"R_s,k = {analysis.get('R_s_k', 0.0):.1f} kN",
        f"R_b,k = {analysis.get('R_b_k', 0.0):.1f} kN",
        f"R_c,k = {analysis.get('R_c_k', 0.0):.1f} kN",
        f"Governing: {analysis.get('governing', '—')}",
        f"F_c,d / R_c,d = {gov.get('F_c_d', 0.0):.1f} / {gov.get('R_c_d', 0.0):.1f} kN",
        f"Utilisation η = {gov.get('utilisation', 0.0):.3f}",
        "PASS ✓" if passes else "FAIL ✗",
    ]
    ax_res.text(
        0.97, 0.04, "\n".join(summary_lines),
        transform=ax_res.transAxes,
        ha="right", va="bottom", fontsize=7.5, family="monospace",
        bbox=dict(boxstyle="round,pad=0.4", facecolor="white", edgecolor=verdict_color, linewidth=1.6, alpha=0.92),
        color="#1E293B", zorder=7,
    )
    ax_res.legend(loc="upper right", fontsize=7.5)

    fig.tight_layout(rect=[0, 0, 1, 0.94])
    return fig


def save_pile_plot(analysis: dict, filepath: str, dpi: int = 150, **kwargs) -> None:
    """Render and save pile capacity figure to disk."""
    fig = plot_pile_capacity(analysis, **kwargs)
    fig.savefig(filepath, dpi=dpi, bbox_inches="tight")
    plt.close(fig)

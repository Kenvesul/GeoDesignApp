"""
plot_slope.py -- Matplotlib cross-section plot of a slope with critical slip circle.

Renders the slope geometry (ground surface polyline), the critical slip circle,
the slice discretisation, and an annotation box with the governing FoS result.
Returns a matplotlib Figure object; does NOT display or save to disk
(the caller decides what to do with the figure).

Reference:
    Craig's Soil Mechanics, 9th ed., Chapter 9 (slope stability figures).
    Bishop, A.W. (1955) -- critical circle visualisation convention.

Sign conventions / coordinates:
    x  -- horizontal, positive right.
    y  -- vertical, positive up.
    All distances in metres.

Units:
    All spatial inputs in metres (m).  FoS dimensionless.
"""

import math
import matplotlib
matplotlib.use("Agg")   # non-interactive backend -- safe for server/test environments
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import Arc, FancyArrowPatch

from models.geometry        import SlopeGeometry, SlipCircle
from core.search            import SearchResult
from core.slicer            import _find_circle_slope_intersections


# ============================================================
#  Colour / style constants
# ============================================================

_C_GROUND   = "#8B6914"   # brown -- soil fill
_C_GROUND_L = "#6E4F1D"   # dark tan -- ground surface line
_C_CIRCLE   = "#D62728"   # red -- critical slip circle
_C_SEISMIC  = "#9333EA"   # purple -- seismic critical circle
_C_SURFACE  = "#15803D"   # green -- critical non-circular surface
_C_SLICE    = "#4C72B0"   # blue -- slice borders
_C_WATER    = "#2563EB"   # blue -- phreatic surface
_C_SURCH    = "#B91C1C"   # crimson -- crest surcharge
_ALPHA_FILL = 0.35
_LAYER_PALETTE = [
    "#C8A96E", "#A68A5B", "#8F7A5A", "#7A6F5D", "#9B8366", "#B39977",
]


def _ground_y_at_x(slope: SlopeGeometry, x: float) -> float:
    """Piecewise-linear ground interpolation with end clamping."""
    pts = slope.points
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]

    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        lo = min(x1, x2)
        hi = max(x1, x2)
        if lo <= x <= hi:
            if abs(x2 - x1) < 1e-9:
                return max(y1, y2)
            t = (x - x1) / (x2 - x1)
            return y1 + t * (y2 - y1)
    return pts[-1][1]


def _draw_crack(ax, slope, x, crack, label=None):
    """Tension crack from ground level down, with the water standing in it."""
    top = _ground_y_at_x(slope, x)
    bottom = top - crack["depth"]
    ax.plot([x, x], [bottom, top], color="black", linewidth=1.8, zorder=5, label=label)
    if crack["water"]:
        ax.plot([x, x], [bottom, bottom + crack["water"]], color=_C_WATER, linewidth=4.5, alpha=0.6, zorder=4.9)


def plot_slope_stability(
    slope   : SlopeGeometry,
    result  : SearchResult,
    title   : str  = "Slope Stability Analysis",
    n_slices: int  = 20,
    ru      : float = 0.0,
    figsize : tuple = (10, 6),
    stratigraphy=None,
    phreatic_surface=None,
    surcharge: dict | None = None,
    seismic_circle: dict | None = None,
    crack: dict | None = None,
    noncircular: dict | None = None,
) -> plt.Figure:
    """
    Produces a cross-section plot of the slope with the critical slip circle.

    Draws:
        1. Ground surface polyline (uniform soil or horizontal stratigraphy bands).
        2. Optional phreatic surface line and crest surcharge arrows.
        3. Critical slip circle arc (below-ground portion only) + optional seismic arc,
           non-circular surface and tension crack.
        4. Vertical slice borders within the slip mass.
        5. Annotation box: FoS, method, circle centre and radius.
        6. Axes labels, grid, and title.
    """
    import numpy as _np

    circle: SlipCircle = result.critical_circle
    fos   : float      = result.best_fos_result.fos

    fig, ax = plt.subplots(figsize=figsize)

    # ── 1. Ground surface and filled soil body ─────────────────────────────
    xs = [p[0] for p in slope.points]
    ys = [p[1] for p in slope.points]

    x_min = min(xs) - 1.0
    x_max = max(xs) + 1.0
    y_max_slope = max(ys)
    arc_bottom = circle.cy - circle.r
    if seismic_circle:
        arc_bottom = min(arc_bottom, seismic_circle["cy"] - seismic_circle["r"])
    if noncircular:
        arc_bottom = min(arc_bottom, *(y for _, y in noncircular["surface"]))
    y_min = min(min(ys), arc_bottom) - 0.5

    # Ground profile clip polygon for clean stratigraphy rendering
    fill_x = [x_min] + list(xs) + [x_max, x_max, x_min]
    fill_y = [ys[0]]  + list(ys) + [ys[-1], y_min,  y_min]

    if stratigraphy is not None and getattr(stratigraphy, "layers", None):
        sample_x = _np.linspace(x_min, x_max, 240)
        ground_y = _np.array([_ground_y_at_x(slope, float(x)) for x in sample_x])
        prev_depth = 0.0
        for idx, layer in enumerate(stratigraphy.layers):
            y_layer_top = y_max_slope - prev_depth
            y_layer_bot = y_min if math.isinf(layer.depth_bottom) else max(y_min, y_max_slope - layer.depth_bottom)
            y_upper = _np.minimum(ground_y, y_layer_top)
            y_lower = _np.full_like(sample_x, y_layer_bot)
            mask = y_upper > y_lower
            if _np.any(mask):
                color = _LAYER_PALETTE[idx % len(_LAYER_PALETTE)]
                ax.fill_between(
                    sample_x, y_lower, y_upper, where=mask,
                    color=color, alpha=0.45, zorder=1,
                    label=f"Layer {idx + 1}: {layer.soil.name}",
                )
                if not math.isinf(layer.depth_bottom) and y_layer_bot > y_min:
                    # Horizontal stratum interface clipped to ground
                    iface_mask = ground_y >= y_layer_bot
                    if _np.any(iface_mask):
                        ax.plot(
                            sample_x[iface_mask],
                            _np.full(_np.count_nonzero(iface_mask), y_layer_bot),
                            color="#5D4037", linewidth=0.9, linestyle="-.", alpha=0.65, zorder=2,
                        )
            prev_depth = layer.depth_bottom
            if y_layer_bot <= y_min:
                break
    else:
        ax.fill(fill_x, fill_y, color=_C_GROUND, alpha=_ALPHA_FILL, zorder=1)

    ax.plot(xs, ys, color=_C_GROUND_L, linewidth=2.5, zorder=2, label="Ground surface")

    # ── 1b. Optional phreatic surface ──────────────────────────────────────
    if phreatic_surface is not None and getattr(phreatic_surface, "points", None):
        ph_x = _np.linspace(x_min, x_max, 180)
        ph_y = _np.array([
            min(_ground_y_at_x(slope, float(x)), phreatic_surface.y_at(float(x)))
            for x in ph_x
        ])
        ax.fill_between(ph_x, y_min, ph_y, color=_C_WATER, alpha=0.10, zorder=1.5)
        ax.plot(ph_x, ph_y, color=_C_WATER, linewidth=1.8, linestyle="--",
                zorder=3.5, label="Phreatic surface")
        mid_idx = len(ph_x) // 3
        ax.plot(ph_x[mid_idx], ph_y[mid_idx], marker="v", color=_C_WATER,
                markersize=7, zorder=4)

    # ── 1c. Optional crest surcharge arrows ──────────────────────────────────
    surcharge_q = float((surcharge or {}).get("surcharge_kpa", 0.0) or 0.0)
    top_pad = 0.5
    if surcharge_q > 0.0:
        sx0 = (surcharge or {}).get("surcharge_x_start")
        sx1 = (surcharge or {}).get("surcharge_x_end")
        if sx0 is None or sx1 is None:
            # Default horizontal crest interval
            crest_segs = [
                (min(x1, x2), max(x1, x2))
                for (x1, y1), (x2, y2) in zip(slope.points[:-1], slope.points[1:])
                if abs(y1 - y_max_slope) < 1e-9 and abs(y2 - y_max_slope) < 1e-9
            ]
            if crest_segs:
                sx0 = min(s[0] for s in crest_segs)
                sx1 = max(s[1] for s in crest_segs)
        if sx0 is not None and sx1 is not None and sx1 > sx0:
            arrow_h = max(0.6, 0.14 * max(y_max_slope - min(ys), 2.0))
            top_pad = max(top_pad, arrow_h + 0.65)
            y_bar = _ground_y_at_x(slope, 0.5 * (sx0 + sx1)) + arrow_h
            ax.plot([sx0, sx1], [y_bar, y_bar], color=_C_SURCH, linewidth=2.0,
                    zorder=5, label=f"Surcharge q={surcharge_q:.1f} kPa")
            for ax_x in _np.linspace(sx0, sx1, 6):
                y_g = _ground_y_at_x(slope, float(ax_x))
                ax.annotate(
                    "", xy=(float(ax_x), y_g + 0.04), xytext=(float(ax_x), y_bar),
                    arrowprops=dict(arrowstyle="-|>", color=_C_SURCH, lw=1.1),
                    zorder=5,
                )
            ax.text(
                0.5 * (sx0 + sx1), y_bar + 0.08 * arrow_h,
                f"q = {surcharge_q:.1f} kPa",
                ha="center", va="bottom", fontsize=7.5, fontweight="bold",
                color=_C_SURCH, zorder=6,
            )

    # ── 2. Critical slip circle (arc below ground surface only) ───────────
    cx, cy, r = circle.cx, circle.cy, circle.r

    bounds = _find_circle_slope_intersections(slope, circle)
    if bounds is not None:
        x_entry, x_exit = bounds
    else:
        x_entry = max(circle.x_left,  slope.x_min)
        x_exit  = min(circle.x_right, slope.x_max)
    right = slope.points[0][1] > slope.points[-1][1]      # slides to the right, so the crack is on the left
    crack_x = (crack or {}).get("x")
    if crack_x is not None:
        x_entry, x_exit = (crack_x, x_exit) if right else (x_entry, crack_x)
        _draw_crack(ax, slope, crack_x, crack, "Tension crack")

    n_arc = 300
    arc_xs = _np.linspace(x_entry, x_exit, n_arc)
    arc_ys = []
    for arc_x in arc_xs:
        disc = r**2 - (arc_x - cx)**2
        if disc < 0:
            arc_ys.append(None)
        else:
            arc_ys.append(cy - math.sqrt(disc))

    seg_x, seg_y = [], []
    for arc_x, arc_y in zip(arc_xs, arc_ys):
        if arc_y is None:
            if seg_x:
                ax.plot(seg_x, seg_y, color=_C_CIRCLE, linewidth=2.0,
                        linestyle="--", zorder=4)
                seg_x, seg_y = [], []
        else:
            seg_x.append(arc_x)
            seg_y.append(arc_y)

    if seg_x:
        ax.plot(seg_x, seg_y, color=_C_CIRCLE, linewidth=2.5, linestyle="--",
                zorder=4, label=f"Critical circle (FoS={fos:.3f})")

    ax.plot(cx, cy, marker="+", color=_C_CIRCLE, markersize=12,
            markeredgewidth=2.0, zorder=5)
    theta_full = [math.radians(t) for t in range(0, 361, 2)]
    full_x = [cx + r * math.cos(t) for t in theta_full]
    full_y = [cy + r * math.sin(t) for t in theta_full]
    ax.plot(full_x, full_y, color=_C_CIRCLE, linewidth=0.5,
            linestyle=":", alpha=0.35, zorder=3)

    # ── 2b. Optional seismic critical circle (TBDY 2018) ──────────────────
    if seismic_circle:
        scx, scy, sr_rad = seismic_circle["cx"], seismic_circle["cy"], seismic_circle["r"]
        s_circ_obj = SlipCircle(scx, scy, sr_rad, span=seismic_circle.get("span"))
        s_bounds = _find_circle_slope_intersections(slope, s_circ_obj)
        if s_bounds is not None:
            sx_e, sx_x = s_bounds
            s_xs = _np.linspace(sx_e, sx_x, 220)
            s_ys = [scy - math.sqrt(max(0.0, sr_rad**2 - (x - scx)**2)) for x in s_xs]
            s_fos = seismic_circle.get("fos")
            s_crack = seismic_circle.get("crack_x")
            if s_crack is not None:
                keep = [(x, y) for x, y in zip(s_xs, s_ys) if (x >= s_crack if right else x <= s_crack)]
                s_xs, s_ys = zip(*keep)
                _draw_crack(ax, slope, s_crack, crack)
            s_lbl = f"Seismic circle (FoS={s_fos:.3f})" if isinstance(s_fos, (int, float)) else "Seismic circle"
            ax.plot(s_xs, s_ys, color=_C_SEISMIC, linewidth=2.0, linestyle="-.",
                    zorder=4.5, label=s_lbl)

    # ── 2c. Optional critical non-circular surface ────────────────────────
    if noncircular:
        n_xs, n_ys = zip(*noncircular["surface"])
        ax.plot(n_xs, n_ys, color=_C_SURFACE, linewidth=2.2, zorder=4.6,
                label=f"Non-circular surface (FoS={noncircular['fos']:.3f})")
        if noncircular.get("crack_used"):
            _draw_crack(ax, slope, n_xs[0] if right else n_xs[-1], crack)

    # ── 3. Slice borders ──────────────────────────────────────────────────
    if bounds is not None and x_exit > x_entry and n_slices > 0:
        dx_slice = (x_exit - x_entry) / n_slices
        for i in range(1, n_slices):
            xi = x_entry + i * dx_slice
            y_top = _ground_y_at_x(slope, xi)
            disc = r**2 - (xi - cx)**2
            if disc < 0:
                continue
            y_bot = cy - math.sqrt(disc)
            if y_bot < y_top:
                ax.plot([xi, xi], [y_bot, y_top],
                        color=_C_SLICE, linewidth=0.6, alpha=0.5, zorder=3)

    # ── 4. Annotation box ────────────────────────────────────────────────
    method = result.best_fos_result.method.replace("_", " ").title()
    ann_lines = [
        f"Method : {method}",
        f"FoS    : {fos:.4f}",
        f"Centre : ({cx:.2f}, {cy:.2f}) m",
        f"Radius : {r:.2f} m",
        f"Water  : {'Phreatic line' if phreatic_surface is not None else f'ru = {ru:.2f}'}",
    ]
    if noncircular:
        ann_lines.append(f"Non-circ: FoS = {noncircular['fos']:.4f}")
    if seismic_circle and isinstance(seismic_circle.get("fos"), (int, float)):
        ann_lines.append(f"Seismic: FoS = {seismic_circle['fos']:.4f}")
    ann_text = "\n".join(ann_lines)
    ax.text(
        0.02, 0.97, ann_text,
        transform=ax.transAxes,
        fontsize=8, verticalalignment="top",
        bbox=dict(boxstyle="round,pad=0.4", facecolor="white", alpha=0.88, edgecolor="grey"),
        family="monospace",
        zorder=6,
    )

    # ── 5. Formatting ──────────────────────────────────────────────────────
    ax.set_xlim(x_min, x_max)
    ax.set_ylim(y_min, y_max_slope + top_pad)
    ax.set_aspect("equal")
    ax.set_xlabel("Horizontal distance (m)", fontsize=9)
    ax.set_ylabel("Elevation (m)", fontsize=9)
    ax.set_title(title, fontsize=11, fontweight="bold")
    ax.legend(loc="upper right", fontsize=7.5, framealpha=0.88)
    ax.grid(True, linestyle=":", linewidth=0.5, alpha=0.6)
    ax.tick_params(labelsize=8)

    fig.tight_layout()
    return fig


def save_slope_plot(
    slope   : SlopeGeometry,
    result  : SearchResult,
    filepath: str,
    title   : str  = "Slope Stability Analysis",
    dpi     : int  = 150,
    **kwargs,
) -> None:
    """
    Convenience wrapper: renders and saves the slope plot to a file.

    :param slope:    SlopeGeometry.
    :param result:   SearchResult.
    :param filepath: Output file path (e.g. 'output/slope.png' or 'slope.pdf').
    :param title:    Figure title.
    :param dpi:      Resolution (dots per inch).  Default 150.
    :param kwargs:   Passed to plot_slope_stability().
    :raises OSError: If the output directory does not exist.
    """
    fig = plot_slope_stability(slope, result, title=title, **kwargs)
    fig.savefig(filepath, dpi=dpi, bbox_inches="tight")
    plt.close(fig)

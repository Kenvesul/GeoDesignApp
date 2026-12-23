"""FoS heatmap plot helpers for the slope search surface."""

import numpy as np

from exporters.figure import Figure, subplots


def plot_fos_heatmap(analysis: dict, title: str = "FoS Heatmap - Bishop Simplified", figsize: tuple = (10, 7),
                     fos_clip: float = 3.0) -> Figure:
    """Lowest FoS for each circle centre of a stored slope result."""
    surface, crit = analysis["search_surface"], analysis["critical_circle"]
    fos_grid = np.asarray(surface["fos_grid"], dtype=float)
    cx_values, cy_values = surface["cx_values"], surface["cy_values"]

    masked = np.ma.masked_invalid(np.clip(fos_grid, None, fos_clip))
    if masked.count() == 0:
        raise ValueError("No circle of the search has a factor of safety.")

    cx_mesh, cy_mesh = np.meshgrid(cx_values, cy_values)
    fig, ax = subplots(figsize)

    # Shade rejected / invalid grid cells so valid vs rejected regions are clear
    ax.set_facecolor("#e2e8f0")
    invalid_mask = ~np.isfinite(fos_grid)
    if np.any(invalid_mask):
        ax.contourf(
            cx_mesh, cy_mesh, invalid_mask.astype(float),
            levels=[0.5, 1.5], colors=["#cbd5e1"], hatches=["///"], alpha=0.55, zorder=1,
        )

    finite_min = float(masked.min())
    level_min = max(0.5, min(finite_min, fos_clip))
    if abs(fos_clip - level_min) < 1e-6:
        levels = np.linspace(level_min, level_min + 0.5, 12)
    else:
        levels = np.linspace(level_min, fos_clip, 20)

    contour = ax.contourf(cx_mesh, cy_mesh, masked, levels=levels, cmap="RdYlGn", extend="both", zorder=2)
    isolines = ax.contour(cx_mesh, cy_mesh, masked, levels=levels, colors="black", linewidths=0.3, alpha=0.4, zorder=3)
    ax.clabel(isolines, levels[::4], inline=True, fontsize=7, fmt="%.2f")

    cbar = fig.colorbar(contour, ax=ax, label="Factor of Safety (FoS)")
    cbar.ax.tick_params(labelsize=8)

    ax.plot(crit["cx"], crit["cy"], "r*", markersize=14, zorder=5, label=f"Critical: FoS={analysis['fos_char_circular']:.4f}")
    ax.plot(crit["cx"], crit["cy"], "k+", markersize=8, markeredgewidth=1.5, zorder=6)

    # Diagnostic badge showing accepted vs rejected circles
    diag, boundary = analysis["search_diagnostics"], analysis["boundary_warning"]
    diag_lines = [
        f"Tested : {diag['tested']}",
        f"Valid  : {diag['valid']} ({100.0 * diag['valid'] / max(diag['tested'], 1):.1f}%)",
        f"Centre : ({crit['cx']:.2f}, {crit['cy']:.2f}) m",
        f"Radius : {crit['r']:.2f} m",
    ]
    if boundary:
        diag_lines.append("WARN: Near search boundary")
    ax.text(
        0.02, 0.03, "\n".join(diag_lines),
        transform=ax.transAxes,
        fontsize=7.5, family="monospace", va="bottom", ha="left",
        bbox=dict(
            boxstyle="round,pad=0.35",
            facecolor="#fffbeb" if boundary else "white",
            edgecolor="#d97706" if boundary else "#94a3b8",
            alpha=0.90,
        ),
        zorder=7,
    )

    try:
        cs1 = ax.contour(cx_mesh, cy_mesh, masked, levels=[1.0], colors="red", linewidths=1.5, linestyles="--", zorder=4)
        ax.clabel(cs1, fmt="FoS=1.0", fontsize=8)
    except ValueError:
        pass

    ax.set_xlabel("Circle centre x (m)", fontsize=9)
    ax.set_ylabel("Circle centre y (m)", fontsize=9)
    ax.set_title(title, fontsize=11, fontweight="bold")
    ax.legend(loc="upper right", fontsize=8)
    ax.tick_params(labelsize=8)
    ax.set_aspect("equal", adjustable="box")
    fig.tight_layout()
    return fig

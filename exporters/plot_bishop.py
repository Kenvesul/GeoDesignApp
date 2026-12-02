"""FoS heatmap plot helpers for the slope search surface."""

from __future__ import annotations

import math

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from core.search import SearchResult
from models.geometry import SlopeGeometry


def _coerce_result(soil_or_result, result: SearchResult | None) -> SearchResult:
    """
    Backward-compatible argument handling.

    Old signature:
        plot_fos_heatmap(slope, soil, result, ...)
    New signature:
        plot_fos_heatmap(slope, result, ...)
    """
    if result is not None:
        return result
    if isinstance(soil_or_result, SearchResult):
        return soil_or_result
    raise TypeError("plot_fos_heatmap() requires a SearchResult.")


def _materialize_grid(result: SearchResult) -> np.ndarray:
    grid = np.asarray(result.fos_grid, dtype=float)
    if grid.size == 0:
        raise ValueError("SearchResult does not contain a FoS grid.")
    return grid


def plot_fos_heatmap(
    slope: SlopeGeometry,
    soil_or_result,
    result: SearchResult | None = None,
    ru: float = 0.0,
    n_cx: int | None = None,
    n_cy: int | None = None,
    title: str = "FoS Heatmap - Bishop Simplified",
    figsize: tuple = (10, 7),
    fos_clip: float = 3.0,
) -> plt.Figure:
    """Render a FoS heatmap from an existing SearchResult surface."""
    search_result = _coerce_result(soil_or_result, result)
    fos_grid = _materialize_grid(search_result)
    cx_values = np.asarray(search_result.cx_values, dtype=float)
    cy_values = np.asarray(search_result.cy_values, dtype=float)

    masked = np.ma.masked_invalid(np.clip(fos_grid, None, fos_clip))
    if masked.count() == 0:
        raise ValueError("SearchResult FoS grid contains no finite values.")

    cx_mesh, cy_mesh = np.meshgrid(cx_values, cy_values)
    fig, ax = plt.subplots(figsize=figsize)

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

    crit = search_result.critical_circle
    label = f"Critical: FoS={search_result.best_fos_result.fos:.4f}"
    ax.plot(crit.cx, crit.cy, "r*", markersize=14, zorder=5, label=label)
    ax.plot(crit.cx, crit.cy, "k+", markersize=8, markeredgewidth=1.5, zorder=6)

    # Diagnostic badge showing accepted vs rejected circles
    diag = search_result.search_diagnostics or {}
    tested = diag.get("tested", search_result.n_circles_tested)
    valid = diag.get("valid", search_result.n_valid)
    diag_lines = [
        f"Tested : {tested}",
        f"Valid  : {valid} ({100.0 * valid / max(tested, 1):.1f}%)",
        f"Centre : ({crit.cx:.2f}, {crit.cy:.2f}) m",
        f"Radius : {crit.r:.2f} m",
    ]
    if search_result.boundary_warning:
        diag_lines.append("WARN: Near search boundary")
    ax.text(
        0.02, 0.03, "\n".join(diag_lines),
        transform=ax.transAxes,
        fontsize=7.5, family="monospace", va="bottom", ha="left",
        bbox=dict(
            boxstyle="round,pad=0.35",
            facecolor="#fffbeb" if search_result.boundary_warning else "white",
            edgecolor="#d97706" if search_result.boundary_warning else "#94a3b8",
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


def save_fos_heatmap(
    slope: SlopeGeometry,
    soil_or_result,
    result: SearchResult | None = None,
    filepath: str = "",
    title: str = "FoS Heatmap - Bishop Simplified",
    dpi: int = 150,
    **kwargs,
) -> None:
    """Render a FoS heatmap and save it to disk."""
    fig = plot_fos_heatmap(slope, soil_or_result, result=result, title=title, **kwargs)
    fig.savefig(filepath, dpi=dpi, bbox_inches="tight")
    plt.close(fig)

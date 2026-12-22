# GeoDesignApp — Roadmap
**Last updated:** 2026-11-28 | **Status:** v3.0 Complete ✅

---

## Completed Milestones (v1.0 → v3.0)

| Phase | Scope | Status |
|---|---|---|
| **Phase 1 — Calibration Baseline** | Craig Ex. 9.1, Craig Ex. 12.1, ACADS, Greco layered, Arai-Tagyo phreatic, Cutting-in-Clay surcharge, pySlope parity gate | ✅ Done |
| **Phase 2 — Physical Admissibility** | 5-filter circle screening, adaptive shallow-profile filters, mirrored-slope driving sign fix, multi-layer slice weight integration, phreatic & crest surcharge slicing | ✅ Done |
| **Phase 3 — Search Zone & Boundaries** | Explicit `search_zone` data contract, `boundary_warning` for BOTH center (`cx`/`cy`) AND radius (`r_min`/`r_max`) proximity | ✅ Done |
| **Phase 4 — Result Transparency** | Full `search_diagnostics` counters, Ordinary & Spencer cross-checks on critical circle, FoS contour heatmap with rejected-zone shading & diagnostic badge, slice audit table | ✅ Done |
| **Phase 5 — Exporters & Deliverables** | Enhanced `plot_slope.py` (strata, phreatic, surcharge, seismic), `plot_foundation.py` equal aspect ratio (`P-02`), new `plot_pile.py` & `plot_sheet_pile.py`, new Pile PDF/DOCX reports, full 5-module unified Project PDF | ✅ Done |
| **Phase 6 — Top-End Desktop Suite** | Modern light/dark QSS theme, interactive `NavigationToolbar2QT` canvases, functional `PilePage`, upgraded `SlopePage` / `FoundationPage` / `WallPage` / `SheetPilePage`, Project Command Center Dashboard, `.geoproj` Save/Load, synced project title block, `api.py` deduplication | ✅ Done |

---

## Future Research & v4.0 Backlog (Optional Extensions)

- Reinforced slopes, sloping soil layers and seepage for slope stability.
- Water pressure behind retaining walls.
- Movement of cantilever sheet piles.
- 2D Finite Element Strength Reduction (SSR) solver mode.
- Interactive CAD canvas click-and-drag polyline editing directly on the slope cross-section.
- Windows x64: [unsigned MSIX build](docs/RELEASE.md) implemented. Review notices, sign using the approved publisher identity, then verify install, upgrade and uninstall on a clean system.

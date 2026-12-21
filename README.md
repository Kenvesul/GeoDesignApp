# GeoDesignApp v3.0

> [!WARNING]
> **AI-BUILT TEST VERSION. Not checked by a geotechnical engineer. Do not use for design.**
>
> This branch is the older version. It contains calculation errors that are
> [corrected](https://github.com/Kenvesul/GeoDesignApp/blob/codex/engineering-verification/docs/ENGINEERING_CORRECTIONS.md) on the
> [`codex/engineering-verification`](https://github.com/Kenvesul/GeoDesignApp/tree/codex/engineering-verification) branch. Use that branch for testing and
> feedback.

**Standalone PySide6 desktop geotechnical engineering suite — Eurocode 7 (EN 1997-1:2004) & TBDY 2018**

[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/)
[![EC7](https://img.shields.io/badge/standard-EC7%20EN%201997--1-blue)](https://eurocodes.jrc.ec.europa.eu/)
[![TBDY2018](https://img.shields.io/badge/seismic-TBDY%202018-teal)]()
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

GeoDesignApp is a complete, standalone geotechnical design workstation featuring five Eurocode 7 analysis modules, interactive zoomed/panned Matplotlib figures, `.geoproj` project save/load, and stamped A4 PDF / editable DOCX / high-DPI PNG deliverables (including a unified multi-section Project Calculation Package).

---

## Analysis Modules

| Module | Methods & Capabilities | Standard | Calibration / Verification |
|---|---|---|---|
| **Slope Stability** | Bishop Simplified, Ordinary (Fellenius) & Spencer (1967) cross-checks, infinite-slope check, multi-layer stratigraphy, phreatic surface or `r_u`, crest surcharge, TBDY 2018 pseudo-static seismic (`kh`/`kv`), FoS contour heatmap, full slice audit & search diagnostics | EC7 §11 (DA1/DA2/DA3) & TBDY 2018 | ✅ Craig Ex. 9.1, ACADS, Greco, Arai-Tagyo, Cutting-in-Clay, pySlope parity |
| **Spread Foundations** | EC7 Annex D bearing capacity (strip/pad/rectangular, `e_B`/`e_L`, inclined `Hk`), Steinbrenner immediate settlement, Boussinesq + Terzaghi primary consolidation & `t_95` | EC7 §6, Annex D | ✅ Dense sand & Das Table 10.1 benchmarked |
| **Retaining Walls** | Cantilever, L-wall & counterfort walls, Rankine/Coulomb (`δ`, `β`), distinct foundation soil, shear key, GEO sliding & bearing, **EQU overturning**, base pressure middle-third check, stem `M_max`/`V_max` | EC7 §9, Tables A.2–A.4 | ✅ Craig Ch. 11 |
| **Axial Pile Capacity** | Driven, bored & CFA piles (concrete/steel), multi-layer soil profile with Tomlinson α-method (clay) & Meyerhof β-method (sand), Skempton/Meyerhof base resistance, EC7 Table A.6 R4 factors | EC7 §7, Tables A.6/A.7 | ✅ Tomlinson / Meyerhof / Skempton verified |
| **Embedded Sheet Piles** | Blum free-earth support solver (propped top/mid/custom `z_prop` & cantilever), surcharge, water table `z_w`, embedment `d_design`, prop force `T`, `M_max` & depth `z_Mmax`, two-panel section + pressure diagram | EC7 §9.7 | ✅ Craig Ex. 12.1 (<0.002%) |

---

## Key Desktop Features

- **Project Command Center (`Dashboard`)**: Shared project title block (Project, Job Ref, Client/Site, Engineer, Checker) synced automatically to all 5 modules, live PASS/FAIL cards with one-click tab navigation, **Load Sample Project**, **Run All Modules**, and **Export Unified Project PDF**.
- **Project Persistence (`.geoproj`)**: Save and open complete multi-module project files (`File → Save Project / Open Project`, `Ctrl+S` / `Ctrl+O`).
- **Interactive Engineering Plots**: Embedded `NavigationToolbar2QT` (zoom, pan, home, save) across every visual canvas, plus multi-view tabs (e.g., Cross-Section, FoS Contour Heatmap with rejected-region shading, Slice Audit Table, and Search Diagnostics).
- **Light & Dark Engineering Themes**: Cohesive QSS styling for both light and dark modes (`View → Dark Mode`, `Ctrl+D`), persisted automatically to `~/.designapp/prefs.json`.
- **Non-Blocking Threaded Engine**: All calculations and figure renders execute via `QThreadPool` with live status bar progress feedback.

---

## Quick Start

```bash
cd GeoDesignApp
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
python -m desktop.app
```

---

## Architecture

```text
models/ (stdlib only)
  └─→ core/ (stdlib + numpy)
        └─→ api.py (plain dicts/primitives only — single public bridge)
              ├─→ exporters/ (matplotlib, reportlab, python-docx, pypdf)
              └─→ desktop/   (PySide6 UI — imports ONLY api.py + Qt)
```

---

## Running Tests

```bash
# Full automated suite (all unit, calibration, exporter, and offscreen Qt UI tests)
set QT_QPA_PLATFORM=offscreen
python -m pytest -q

# Fast core + desktop + v3 integration check (excluding slow pySlope 5000-iter sweep)
python -m pytest --ignore=tests/test_pyslope_parity.py -q

# Verification manual benchmarks (GeoStudio / RS2)
python -m pytest tests/test_slope_verification_manuals.py -v

# pySlope parity gate
python -m pytest tests/test_pyslope_parity.py -v
```

---

## License

MIT — see [LICENSE](LICENSE). Read the [disclaimer](DISCLAIMER.md) for engineering calculations.

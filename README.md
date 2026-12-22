# GeoDesignApp v3.0

> [!WARNING]
> **AI-BUILT TEST VERSION. Not checked by a geotechnical engineer. Do not use for design.**
>
> AI tools wrote and checked most of the changes on this branch
> (`codex/engineering-verification`). It is for testing and feedback only. `main` will be developed from the results.
> Check every result by hand or with other software, and recalculate old projects from their inputs.

On 21 December 2026 the strict audit returned 0 HOLD and 19 REVIEW flags: 13 are explained in the
[correction report](docs/ENGINEERING_CORRECTIONS.md) and 6 are values less cautious than a
[published example](docs/VALIDATION.md). See also the [original audit](docs/ENGINEERING_VERIFICATION.md).

## Test this version and send feedback

```powershell
git clone --branch codex/engineering-verification https://github.com/Kenvesul/GeoDesignApp.git
```

Then follow [Quick Start](#quick-start). Report problems as a [GitHub issue](https://github.com/Kenvesul/GeoDesignApp/issues)
and include:

- the module, and every input value with its unit;
- the result in the app, and the result you expected;
- the source of the expected value (hand calculation, other software, book and page);
- the commit, shown by `git rev-parse --short HEAD`.

Issues are public. Leave out client names, site locations and confidential project files.
Known open points are in [OPEN_POINTS.md](docs/OPEN_POINTS.md).

**Standalone PySide6 desktop geotechnical engineering suite — Eurocode 7 (EN 1997-1:2004) & TBDY 2018**

[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/)
[![EC7](https://img.shields.io/badge/standard-EC7%20EN%201997--1-blue)](https://eurocodes.jrc.ec.europa.eu/)
[![TBDY2018](https://img.shields.io/badge/seismic-TBDY%202018-teal)](docs/CALCULATION_BASIS.md)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

GeoDesignApp is a teaching and calculation-exploration application with five geotechnical modules, interactive plots, project save/load, and PDF, DOCX and PNG exports. It is not validated for project design or compliance. Start with [Check a calculation](docs/STUDENT_VERIFICATION.md); see [how it compares with published examples](docs/VALIDATION.md) and the [open questions for a reviewing engineer](docs/REVIEW_CHECKLIST.md).

---

## Analysis Modules

| Module | Methods & Capabilities | Standard | Example coverage (not overall validation) |
|---|---|---|---|
| **Slope Stability** | Bishop Simplified, Ordinary (Fellenius) & Spencer (1967) cross-checks, infinite-slope check, non-circular surfaces (Spencer), tension crack with water, multi-layer stratigraphy, phreatic surface or `r_u`, crest surcharge, TBDY 2018 pseudo-static seismic (`kh`, `kv` up and down), FoS contour heatmap, full slice audit & search diagnostics | EC7 §11 (DA1/DA2/DA3) & TBDY 2018 | Dry planar hand check; other slope analogues and comparison tests |
| **Spread Foundations** | EC7 Annex D bearing capacity (strip/pad/rectangular, `e_B`/`e_L`, inclined `Hk` with its overturning moment), sliding, Steinbrenner immediate settlement, Boussinesq + Terzaghi primary consolidation & `t_95` | EC7 §6, Annex D | Dry centered strip hand check; settlement regression tests |
| **Retaining Walls** | Cantilever, L-wall & counterfort walls, Rankine/Coulomb (`δ`, `β`), layered backfill (Rankine, level ground), distinct foundation soil, GEO sliding & bearing (shear key noted, not credited), **EQU overturning**, base pressure middle-third check, stem `M_max`/`V_max` | EC7 §9, Tables A.2–A.4 | JRC A.4 thrust; sliding hand checks |
| **Axial Pile Capacity** | Driven, bored & CFA piles (concrete/steel), multi-layer soil profile with Tomlinson α-method (clay) & Meyerhof β-method (sand), groundwater depth, Skempton/Meyerhof base resistance, EC7 R1 & R4 factors | EC7 §7, Tables A.6/A.7 | One-layer clay shaft/base arithmetic check |
| **Embedded Sheet Piles** | Free-earth support solver (propped top/mid/custom `z_prop`) and cantilever walls (simplified fixed-earth), surcharge, water on both sides with seepage and heave check, unplanned excavation allowance; movement not calculated, embedment `d_design`, prop force `T`, `M_max` & depth `z_Mmax`, two-panel section + pressure diagram | EC7 §9.7 | Dry top-prop force and moment equilibrium check |

---

## Key Desktop Features

- **Calculation basis**: Use Analysis > National Annex for first-generation DA1. EN remains the default. Türkiye accepts sourced project factors only; no official Turkish factor set is asserted. Reports include formulas, factors, assumptions, warnings and version. [Scope and review notes](docs/CALCULATION_BASIS.md).
- **Separate earthquake screen**: The slope page keeps the supplied kh/kv and numerical target distinct from TBDY 2018 compliance, which is not assessed.

- **Project Command Center (`Dashboard`)**: Shared project title block (Project, Job Ref, Client/Site, Engineer, Checker) synced automatically to all 5 modules, live result-status cards with one-click tab navigation, **Load Sample Project**, **Run All Modules**, and **Export Unified Project PDF**.
- **Project Persistence (`.geoproj`)**: Validate all five modules before opening files. Save writes and flushes a temporary file before replacing the project (`Ctrl+S` / `Ctrl+O`). [Limits, backups and release checks](docs/RELEASE.md).
- **Interactive Engineering Plots**: Embedded `NavigationToolbar2QT` (zoom, pan, home, save) across every visual canvas, plus multi-view tabs (e.g., Cross-Section, FoS Contour Heatmap with rejected-region shading, Slice Audit Table, and Search Diagnostics).
- **Light & Dark Engineering Themes**: Cohesive QSS styling for both light and dark modes (`View → Dark Mode`, `Ctrl+D`), persisted automatically to `~/.designapp/prefs.json`.
- **Input Guard Rails**: Every field has an accepted and a usual range (tooltips, red and amber borders). Cases outside a method's limits show **NOT ASSESSED** instead of PASS. See `docs/INPUT_LIMITS.md`.
- **Non-Blocking Threaded Engine**: All calculations and figure renders execute via `QThreadPool` with live status bar progress feedback.

---

## Quick Start

From the repository root in PowerShell (tested with Python 3.12 and 3.14 x64):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes --only-binary=:all: -r requirements.txt
python -m desktop.app
```

On Linux, activate with `source .venv/bin/activate`. To check the desktop and
exports without opening a visible window, run `python -m desktop.app --smoke-test`.
For the unsigned Windows MSIX build and manual signing requirements, see
[Release checks](docs/RELEASE.md). No certificate is included.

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

```powershell
# Tests also need the development lock, including PySlope for comparisons.
python -m pip install --require-hashes --only-binary=:all: -r requirements.txt -r requirements-dev.txt
python -m pip check
$env:QT_QPA_PLATFORM = "offscreen"
$env:MPLBACKEND = "Agg"
python -m pytest -q

# Fast core + desktop + v3 integration check (excluding slow pySlope 5000-iter sweep)
python -m pytest --ignore=tests/test_pyslope_parity.py -q

# GeoStudio / RS2 analogues (not exact reproductions)
python -m pytest tests/test_slope_verification_manuals.py -v

# Comparison with published examples (--write also updates docs/VALIDATION.md)
python -m verification.benchmarks

# pySlope parity gate
python -m pytest tests/test_pyslope_parity.py -v
```

---

## License

MIT, see [LICENSE](LICENSE). Read the [disclaimer](DISCLAIMER.md) for engineering calculations. The app uses Qt under
the LGPL 3.0 and other libraries, listed in [third-party notices](docs/THIRD_PARTY_NOTICES.md). Contributors and AI
agents: read [AGENTS.md](AGENTS.md) first.

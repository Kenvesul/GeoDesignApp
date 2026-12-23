# GeoDesignApp — Changelog

All notable changes are recorded here in reverse chronological order.

---

## Unreleased

### Clean-up: less code, same results
- The five analysis pages share one base, and the PDF and Word reports share one text. Code that nothing used is gone.
- Same inputs give the same results as before the clean-up.
- Removed from the Python code: seepage flow (Dupuit), line and strip loads, steel and concrete grades, the second
  settlement formula and other parts the app never called.
- `api.py` has one function for each kind of export: `export_pdf`, `export_docx`, `export_plot_png`,
  `export_heatmap_png` and `export_project_pdf`. The separate ones for each analysis are gone.

### Fixed during the clean-up (calculated results do not change)
- Drawings and reports name the combination that governs. Some named the other one.
- The slope drawing shows the slices that were used. The stress lines under a footing are at the calculated depth.
- A preset no longer keeps values of the preset before it. A changed soil value no longer keeps the library name.
- The help texts of the input fields are visible again, together with the limits.
- Sheet pile: if hydraulic heave sets the depth, a note says that the forces belong to the shorter depth.
- A project report is not saved if one part cannot be written. The app used to say it was saved.
- A drawing that fails no longer hides the numbers. A damaged settings file no longer stops the app.
- The headings of the pile layer table fit. Drawings write "Bishop's Simplified" and "CFA" correctly.

### Corrected footings on clay and pile shafts (results change; recalculate footings on clay, bored and CFA piles in clay, and long piles in sand)
- Clay settlement is summed over thin slices. One pressure at mid-depth gave far too little settlement in thick clay.
- Bored and CFA piles in clay use the lower adhesion of bored piles, at most 0.55 cu. An entered α above 1 is refused.
- Shaft friction in sand has an upper limit. It used to grow with depth without end.
- A footing that tips over or slides far shows FAIL instead of an input error.
- The time to 95% consolidation is given for clay that drains on two sides and on one side.
- Pile notes match the pile type, give the pile weight and list what is not included.

### Corrected retaining walls (results change; recalculate walls with a negative backfill slope or a tapered stem)
- If the ground falls away behind the wall, the earth pressure acts parallel to it and lifts the wall. Some walls that
  slide had the status PASS.
- Falling ground steeper than the design friction angle is refused, like rising ground.
- A tapered stem is calculated as drawn: vertical front, sloping back, with the soil on it.
- A wall that slides so far that no bearing resistance is left shows FAIL instead of an input error.
- The wall picture shows the slope of the ground behind the wall. It was always drawn level.

### Corrected slope verdicts (factors of safety do not change; run saved slopes again)
- A slope that fails an EC7 DA1 combination no longer has the status PASS.
- The stamp in PDF and Word reports covers every check that was run and lists those that are not met. A slope that
  failed its earthquake check could be stamped PASS.
- An earthquake check with kv below half of kh becomes NOT ASSESSED instead of PASS. New slopes start with half of kh.
- The slope page and the project overview show FAIL when a check is not met.
- The student exercise at 26.4° gives the values the app shows.

### Fixed (no calculated result changes)
- The app asks before unsaved changes are lost: when it closes, and before a new, opened or sample project.
- The client or site is printed in every PDF and Word report. It was entered but never used.
- Slope, pile and sheet pile pictures keep their proportions in the PDF.
- PASS and FAIL are green and red in all PDF tables. They were always black.
- Word export no longer stops at control characters, for example from pasted text.
- A slope layer with blank cohesion counts as c = 0 instead of giving a Python message.
- Results on the screen can no longer be typed over.
- The Windows package contains every licence text of its Python packages. One of numpy's was missing.

### Corrected after the December audit (results change; recalculate existing projects)
- **Footing:** the shorter effective side is used when the load is off centre along L. New input for the height of Hk;
  its moment is added. Without the height a PASS becomes NOT ASSESSED.
- **Retaining wall:** counterforts replace soil instead of adding to it. Friction above a heel is limited to the ground
  slope. Soil in front counts only if its depth is entered. EQU overturning divides tan φ' by 1.25.
- **Sheet pile with water:** solved for still water and seepage, and checked for hydraulic heave. New input for the
  excavation width. Without it, or in a narrow excavation, a PASS becomes NOT ASSESSED.
- **Slope, earthquake:** kv is run upward and downward and the lower factor counts.
- **Slope, non-circular:** results in deep clay no longer change with the number of slices.
- National Annex: three new factors (EQU tan φ', HYD adverse and favourable). Older projects get the EN values and a message.
- Comparison with published examples: 113 values, 82 within 2% of the source (before: 78 of 111).

### Licences
- Notices for every part of the Windows package, with the LGPL and GPL texts and links to the Qt source code. The About
  window names Qt and its licence.
- The package leaves out files the app does not use and that add licence conditions. The build stops at a Qt module
  whose licence was not checked.
- The engineering disclaimer moved from LICENSE to [DISCLAIMER.md](DISCLAIMER.md). The licence itself is unchanged.
- [AGENTS.md](AGENTS.md): licensing rules for AI agents and contributors.

### Test version
- AI warning in the README, in the app window and at the top of every PDF and Word report page.
- [Open points](docs/OPEN_POINTS.md) and instructions for testers. The sample project now runs the non-circular check.

### Phase 6: new calculations
- **Retaining wall, layered backfill.** Any number of level layers, Rankine pressure per layer, level ground only.
- **Cantilever sheet piles.** Simplified fixed-earth method, reported with depth, toe reaction and moment. Movement is
  not calculated; walls higher than 6 m are NOT ASSESSED.
- **Slope, tension crack.** Depth and water depth. A blank water depth means a full crack. Every surface is also
  checked without the crack, and the lower factor counts.
- **Slope, non-circular surfaces.** Search with Spencer's method for the static, C1, C2 and earthquake checks.
  The lowest factor governs.
- **Changed status:** a slope whose layers differ in strength no longer passes on circles alone. It is NOT ASSESSED
  until the non-circular check is switched on. In a trial slope with a weak seam the circle gave 1.37 and the
  non-circular surface 1.06.
- Slope analysis with circles takes 24 to 33% less time, because one search that ran twice now runs once. Results are
  identical. The non-circular check adds about 0.5 to 0.75 s per load case, twice that with a tension crack.
- Wall thrust height is now integrated exactly instead of in 100 strips. Existing wall results move by at most 0.04%.
- Comparison extended from 83 to 111 published values (30 to 42 examples).

### Phase 5: file protection and Windows review build
- Validate v1 projects before applying any form data. Save with a synchronized temporary file and replace, preserving the previous project on failed writes.
- Treat typed text in PDF paragraphs as literal text. Test the desktop entry point, sample project, all five plots and report outputs.
- Separate the runtime, test and build dependencies with pinned versions and hashes. Removed Flask and unused browser tooling.
- Added an unsigned x64 MSIX build with an extracted-program check and a separate [manual signing procedure](docs/RELEASE.md). Certificate-backed signing and installed-app tests remain pending.

### Phase 4: calculation records
- All five modules report their version, checks, formulas, applied factors and assumptions in PDF and DOCX. The combined PDF preserves each section's basis.
- Added project-wide engineer-supplied DA1 factors, including a Türkiye project option. No official national factor set is claimed. Existing EN defaults are unchanged.
- Reviewed the [TBDY 2018 slope provisions](docs/CALCULATION_BASIS.md). Earthquake screening remains separate from national compliance. No automatic coefficient derivation.

### Corrected (results change; recalculate existing projects)
- Retaining wall thrust height, surcharge on the heel, cohesion in sliding and bearing load cases.
- Footing sliding check, undrained inclination factor and strip settlement.
- Undrained strength factor of 1.40 for footings, walls and slopes.
- Pile sand base limit, groundwater, C1 base factors and steel pile friction.
- Sheet pile front water, action factors and unplanned excavation allowance.
- Slope surcharge is multiplied by 1.3 in Combination 2 unless it is marked permanent.
- Pile resistance can take a model factor. Without one, a PASS becomes NOT ASSESSED.
- The wall page and reports show factored stem moment and shear.

Details and sources: `docs/ENGINEERING_CORRECTIONS.md`.

### Added (guard rails)
- Accepted and usual ranges for every input (`core/guards.py`, `docs/INPUT_LIMITS.md`). Impossible values and unit
  mistakes are refused by name; unusual values run with a warning. Limits show as tooltips and coloured borders.
- Third status **NOT ASSESSED** when a method does not support a PASS. A FAIL is never softened.
- Slope searches are capped at 5 million circle-slices.
- Blank and comma-decimal entries are named instead of being replaced or misread.

### Added (validation)
- Comparison with 83 values from 30 published examples (`docs/VALIDATION.md`, `python -m verification.benchmarks`).
- GitHub checks for every change: all tests on Windows and Linux, the comparison and the strict audit.
- Checklist for a review by a geotechnical engineer (`docs/REVIEW_CHECKLIST.md`).

### Changed for `api.py` callers
- New optional inputs `backfill_layers` (wall), `prop_type="cantilever"` (sheet pile), `crack_depth`, `crack_water` and
  `noncircular` (slope). New slope results `crack`, `methods.noncircular_spencer`, `methods.seismic_noncircular_tbdy2018`,
  and `fos_circular` and `noncircular` in `comb1` and `comb2`. There, `fos_d` is the lower of the two factors.
- New optional inputs `model_factor` (pile) and `surcharge_type` (slope: `variable` or `permanent`).
- New results `model_factor` (pile) and `stem.design` (wall). `stem.M_max` and `stem.V_max` stay unfactored.
- Results have `status` and `not_assessed`. `passes` is `None` when the status is NOT ASSESSED; so is `sls_passes`
  for a clay footing without consolidation data.

---

## v3.0 — 2026-11-28

### Added
- **Full Pile Capacity Module (`desktop/pages/pile_page.py`, `exporters/plot_pile.py`, `report_pdf.py`, `report_docx.py`, `api.py`):**
  - Replaced placeholder `PilePage` with a complete interactive EC7 §7 module (driven/bored/CFA, concrete/steel, dynamic multi-layer clay/sand strata table with auto-length sync, presets, layer breakdown tab, DA1 table, PDF/DOCX/PNG export).
  - Added two-panel `exporters/plot_pile.py` figure (soil stratigraphy + pile shaft schematic + unit shaft friction & base capacity summary).
  - Added `generate_pile_report()` (PDF), `generate_pile_report_docx()` (DOCX), `api.export_pile_*()`, and full `"pile"` section integration into unified `generate_project_report()`.
- **Dedicated Sheet Pile Plot Exporter (`exporters/plot_sheet_pile.py`, `api.export_sheet_pile_plot_png()`):**
  - Two-panel wall cross-section (retained ground, dredge line, prop arrow, embedment `d_design`, `M_max` marker) + active/passive/net earth pressure diagram.
  - Embedded automatically into Sheet Pile PDF & DOCX reports and removed inline matplotlib plotting from `SheetPilePage` to enforce strict layer isolation.
- **Top-End PySide6 Shell & Project Management (`desktop/main_window.py`, `desktop/pages/project_dashboard.py`, `desktop/theme.py`, `desktop/widgets/plot_canvas.py`):**
  - Modern cohesive Light & Dark QSS engineering stylesheets with theme-aware dashboard cards.
  - `.geoproj` JSON Project Save / Open / New, shared synced Project Title Block, Load Sample EC7 Project, Run All Modules, and one-click Unified Project PDF export from the Dashboard.
  - Keyboard shortcuts (`Ctrl+R`, `Ctrl+S`, `Ctrl+O`, `Ctrl+N`, `Ctrl+D`, `Ctrl+E`), live status bar progress indicator, and interactive `NavigationToolbar2QT` zoom/pan on every plot canvas.
- **Full Geotechnical UI Coverage Across All Existing Tabs:**
  - `SlopePage`: Homogeneous vs multi-layer stratigraphy table, uniform `r_u` vs phreatic surface polyline, crest surcharge, TBDY 2018 pseudo-static seismic panel (`SDS`, `FS`, Ground Class `ZA–ZE`, `kh`, `kv`), benchmark presets, tabbed outputs (Cross-Section, FoS Contour Heatmap, Slice Audit Table, Search Diagnostics) + Ordinary & Spencer cross-checks.
  - `FoundationPage`: Finite rectangular pad `L`, eccentricities `e_B`/`e_L`, inclined load `Hk`, checkable Terzaghi + Boussinesq clay consolidation panel & `t_95`.
  - `WallPage`: Wall types (`cantilever`, `L-wall`, `counterfort`), distinct foundation soil toggle, Coulomb `δ`/`β`, shear key, EQU overturning display, base pressure middle-third check, and stem `M_max`/`V_max`.
  - `SheetPilePage`: Custom `z_prop` override, presets, total length `L` and `M_max`/`z_Mmax` summary.
- **Core Math & Plot Enhancements:**
  - `core/search.py`: `_boundary_warning()` now detects both circle center (`cx`/`cy`) AND radius (`r_min`/`r_max`) boundary hits.
  - `api.run_slope_analysis()`: Evaluates Ordinary (Fellenius) and Spencer (1967) FoS on the critical circle alongside Bishop Simplified.
  - `exporters/plot_slope.py`: Renders horizontal stratigraphy bands, phreatic line with water marker, crest surcharge arrows, and optional TBDY 2018 seismic critical arc.
  - `exporters/plot_bishop.py`: Shades rejected/invalid search-grid regions and annotates tested/valid counts & boundary warning.
  - `exporters/plot_foundation.py`: Fixed aspect ratio distortion (`ax.set_aspect("equal", adjustable="box")`, P-02).

### Fixed
- Eliminated 6 shadowed duplicate function definitions in `api.py` and dead `_verify_slope_da1_legacy` in `core/factors_of_safety.py`.
- Fixed `tests/test_limit_equilibrium.py::test_bishop_slice_data_payload_matches_force_sums` to match enriched slice audit keys.
- Guarded legacy Flask test `tests/test_app.py` with `pytest.importorskip("ui.app")` so desktop-only pytest runs cleanly without collection errors.
- Added comprehensive `tests/test_desktop_ui.py` (11 Qt UI tests) and `tests/test_v3_enhancements.py` (7 integration tests).

---

## 2026-03-31

### Fixed — Slope stability engine (critical bug fixes)
- Mirrored slopes driving-sum magnitude convention across Ordinary, Bishop, and Spencer.
- Auto search bounds, 5 geometric quality filters, infinite-slope planar check, and large-R arc rendering.
- GeoStudio / RS2 verification benchmarks (`tests/test_slope_verification_manuals.py`) and pySlope parity gate (`tests/test_pyslope_parity.py`).

# GeoDesignApp File Structure

Selected source, verification and release files (v3.0). Generated build/ and dist/ directories are not tracked.

```text
GeoDesignApp/
├── .ai/
│   └── CONTEXT.md
├── core/
│   ├── __init__.py
│   ├── bearing_capacity.py
│   ├── calculation_record.py
│   ├── design_basis.py
│   ├── factors_of_safety.py
│   ├── foundation_check.py
│   ├── guards.py
│   ├── limit_equilibrium.py
│   ├── materials.py
│   ├── mechanics.py
│   ├── noncircular.py
│   ├── pile_capacity.py
│   ├── rankine_coulomb.py
│   ├── search.py
│   ├── seepage.py
│   ├── settlement.py
│   ├── sheet_pile_analysis.py
│   ├── slicer.py
│   └── wall_analysis.py
├── data/
│   ├── standards/
│   │   └── ec7.json
│   ├── ec7.json
│   └── soil_library.json
├── desktop/
│   ├── pages/
│   │   ├── __init__.py
│   │   ├── foundation_page.py
│   │   ├── pile_page.py
│   │   ├── placeholder_page.py
│   │   ├── project_dashboard.py
│   │   ├── sheet_pile_page.py
│   │   ├── slope_page.py
│   │   └── wall_page.py
│   ├── widgets/
│   │   ├── __init__.py
│   │   ├── export_bar.py
│   │   ├── input_panel.py
│   │   ├── layer_table.py
│   │   ├── plot_canvas.py
│   │   ├── result_badge.py
│   │   └── soil_picker.py
│   ├── __init__.py
│   ├── annex_dialog.py
│   ├── app.py
│   ├── main_window.py
│   ├── project_file.py
│   ├── smoke.py
│   ├── theme.py
│   └── workers.py
├── docs/
│   ├── CALCULATION_BASIS.md
│   ├── COPY_CHECKLIST.md
│   ├── OPEN_POINTS.md
│   ├── README.md
│   ├── RELEASE.md
│   ├── THIRD_PARTY_NOTICES.md
│   └── licenses/
├── documents/
│   ├── G04-001 - Slope Stability - US.pdf
│   ├── Geostudio-Slope Stability Verification Manual-Oct2022.pdf
│   └── RS2_SlopeStabilityVerification_Part1.pdf
├── exporters/
│   ├── __init__.py
│   ├── plot_bishop.py
│   ├── plot_foundation.py
│   ├── plot_pile.py              ← NEW v3.0
│   ├── plot_sheet_pile.py        ← NEW v3.0
│   ├── plot_slope.py
│   ├── plot_wall.py
│   ├── report_docx.py
│   ├── report_pdf.py
│   ├── sheet_pile_rows.py
│   ├── verdict.py
│   └── wall_rows.py
├── models/
│   ├── __init__.py
│   ├── foundation.py
│   ├── geometry.py
│   ├── pile.py
│   ├── sheet_pile.py
│   ├── soil.py
│   ├── stratigraphy.py
│   ├── surcharge.py
│   └── wall_geometry.py
├── tests/
│   ├── test_api.py
│   ├── test_app.py
│   ├── test_bearing_capacity.py
│   ├── test_cantilever_sheet_pile.py
│   ├── test_data_layer.py
│   ├── test_desktop_ui.py
│   ├── test_exporters.py
│   ├── test_factors_of_safety.py
│   ├── test_foundation_check.py
│   ├── test_layered_backfill.py
│   ├── test_limit_equilibrium.py
│   ├── test_pile.py
│   ├── test_project_files.py
│   ├── test_pyslope_parity.py
│   ├── test_rankine_coulomb.py
│   ├── test_release.py
│   ├── test_report_docx.py
│   ├── test_report_text.py
│   ├── test_search.py
│   ├── test_seepage.py
│   ├── test_settlement.py
│   ├── test_sheet_pile.py
│   ├── test_slicer.py
│   ├── test_slope_cracks_and_surfaces.py
│   ├── test_slope_verification_manuals.py
│   ├── test_stratigraphy.py
│   ├── test_v3_enhancements.py   ← NEW v3.0
│   └── test_wall_analysis.py
├── tools/
│   ├── build_windows.py
│   ├── hooks/hook-docx.py
│   └── sign_windows.ps1
├── verification/
│   ├── audit.py
│   └── benchmarks.py
├── .gitignore
├── __init__.py
├── AGENTS.md
├── api.py
├── CHANGELOG.md
├── CLAUDE.md
├── DISCLAIMER.md
├── FILE_STRUCTURE.md
├── LICENSE
├── README.md
├── requirements-build.in / requirements-build.txt
├── requirements-dev.in / requirements-dev.txt
├── requirements.in / requirements.txt
└── ROADMAP.md
```

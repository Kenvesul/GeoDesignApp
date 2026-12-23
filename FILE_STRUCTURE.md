# GeoDesignApp File Structure

Source, verification and release files. Generated `build/` and `dist/` folders are not tracked.

```text
GeoDesignApp/
├── api.py                      single bridge between the app and the calculations
├── models/                     input data, no calculations
│   ├── soil.py, stratigraphy.py, surcharge.py
│   └── foundation.py, geometry.py (slope), pile.py, sheet_pile.py, wall_geometry.py
├── core/                       calculations
│   ├── guards.py               input limits, usual ranges and method limits
│   ├── design_basis.py         partial factors and National Annex
│   ├── calculation_record.py   method and basis notes in every result
│   ├── bearing_capacity.py, boussinesq.py, settlement.py, foundation_check.py
│   ├── rankine_coulomb.py, wall_analysis.py, sheet_pile_analysis.py
│   ├── pile_capacity.py
│   └── slicer.py, limit_equilibrium.py, search.py, noncircular.py, seepage.py, factors_of_safety.py
├── exporters/                  drawings and reports
│   ├── figure.py               shared look of all drawings
│   ├── plot_foundation.py, plot_pile.py, plot_sheet_pile.py, plot_slope.py, plot_bishop.py (map), plot_wall.py
│   ├── report_content.py       text and tables of the reports, for both formats
│   ├── report_pdf.py, report_docx.py, text.py (special characters)
│   └── verdict.py              PASS, FAIL and NOT ASSESSED
├── desktop/                    PySide6 app
│   ├── app.py, main_window.py, theme.py, workers.py, project_file.py, annex_dialog.py
│   ├── smoke.py                self-check of the installed app
│   ├── pages/
│   │   ├── analysis_page.py    everything the five analysis pages share
│   │   ├── foundation_page.py, pile_page.py, sheet_pile_page.py, slope_page.py, wall_page.py
│   │   └── project_dashboard.py
│   └── widgets/                export_bar.py, layer_table.py, plot_canvas.py, result_badge.py, soil_picker.py
├── data/                       ec7.json, soil_library.json
├── tests/                      one file per module or topic
├── verification/               comparison with published examples and separate calculations
│   ├── benchmarks.py, audit.py, wall_wedges.py
│   ├── ec7.py, flow.py, reference.py, slopes.py, structures.py
│   └── *.json                  recorded results before and after the corrections (corrected/)
├── docs/                       calculation basis, input limits, validation, open points, release, licences
├── tools/                      Windows package: build_windows.py, sign_windows.ps1, hooks/
└── requirements*.in, *.txt     packages for the app, the tests and the Windows package
```

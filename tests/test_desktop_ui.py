
import json

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("matplotlib")

from PySide6.QtWidgets import QApplication

import api
from desktop.main_window import MainWindow
from desktop.pages.foundation_page import FoundationPage
from desktop.pages.pile_page import PilePage
from desktop.pages.sheet_pile_page import SheetPilePage
from desktop.pages.slope_page import SlopePage
from desktop.pages.wall_page import WallPage


def _qapp():
    return QApplication.instance() or QApplication([])


def test_main_window_has_expected_tabs():
    app = _qapp()
    window = MainWindow(app)
    labels = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert labels == ["Dashboard", "Slope", "Foundation", "Wall", "Pile", "Sheet Pile"]


def test_main_window_shows_the_ai_label():
    _qapp()
    window = MainWindow(QApplication.instance())
    assert window.ai_label.text() == api.AI_LABEL and not window.ai_label.isHidden()
    window.load_sample_project()
    result = window.slope_page._run_request(window.slope_page._build_payload())
    assert result["status"] == "PASS" and result["noncircular_requested"]


def test_about_window_names_qt_and_its_licence(monkeypatch):
    _qapp()
    shown = []
    monkeypatch.setattr("desktop.main_window.QMessageBox.about", lambda *args: shown.append(args[-1]))
    MainWindow(QApplication.instance())._show_about()
    assert "Lesser General Public License" in shown[0] and "The Qt Company" in shown[0] and api.AI_LABEL in shown[0]


def test_dark_mode_is_saved_in_the_temporary_settings_file(settings_file):
    app = _qapp()
    window = MainWindow(app)
    assert window.theme_action.isCheckable()
    initial = window.theme_action.isChecked()
    window.theme_action.setChecked(not initial)
    assert app.styleSheet() != ""
    assert json.loads(settings_file.read_text(encoding="utf-8")) == {"dark_mode": not initial}
    window.theme_action.setChecked(initial)


def test_dashboard_updates_analysis_card():
    app = _qapp()
    window = MainWindow(app)
    window.dashboard_page.update_analysis(
        "Wall",
        {"status": "PASS", "summary": "Ka=0.333, C2 slide=1.81", "passes": True},
    )
    assert window.dashboard_page.cards["Wall"]["status"].text() == "PASS"
    assert "Ka=0.333" in window.dashboard_page.cards["Wall"]["summary"].text()
    assert window.dashboard_page.export_project_button.isEnabled()


def test_slope_page_build_payload_includes_search_zone():
    _qapp()
    page = SlopePage()
    page.fields["xc_min"].setText("0.0")
    page.fields["xc_max"].setText("9.0")
    page.fields["yc_min"].setText("4.5")
    page.fields["yc_max"].setText("9.0")
    page.fields["r_min"].setText("2.0")
    page.fields["r_max"].setText("10.0")
    page.fields["n_cx"].setText("16")
    page.fields["n_cy"].setText("14")
    page.fields["n_r"].setText("7")
    page.fields["num_slices"].setText("24")

    payload = page._build_payload()

    assert payload["xc_min"] == 0.0
    assert payload["xc_max"] == 9.0
    assert payload["yc_min"] == 4.5
    assert payload["yc_max"] == 9.0
    assert payload["r_min"] == 2.0
    assert payload["r_max"] == 10.0
    assert payload["n_cx"] == 16
    assert payload["n_cy"] == 14
    assert payload["n_r"] == 7
    assert payload["num_slices"] == 24


def test_slope_page_surfaces_boundary_warning():
    _qapp()
    page = SlopePage()
    page._on_result({
        "ok": True,
        "passes": True,
        "fos_char": 1.72,
        "fos_char_circular": 1.72,
        "fos_ordinary": 1.65,
        "fos_spencer": 1.72,
        "method": "Bishop's Simplified",
        "governing_combination": "DA1-C2",
        "boundary_warning": "Critical circle center is near the search boundary - expand the zone to confirm the global minimum.",
        "comb1": {"label": "DA1-C1", "fos_d": 1.9, "target": 1.0, "passes": True},
        "comb2": {"label": "DA1-C2", "fos_d": 1.7, "target": 1.0, "passes": True},
        "plot_png": None,
        "heatmap_png": None,
    })

    assert "near the search boundary" in page.warning_label.text()
    assert "1.65" in page.values["crosscheck"].text()


def test_slope_page_layered_phreatic_and_tbdy2018_payload():
    _qapp()
    page = SlopePage()
    page.choices["soil_model"].setCurrentIndex(1)  # layered
    page.choices["water_mode"].setCurrentIndex(1)  # phreatic
    page.fields["surcharge_kpa"].setText("25.0")
    page.flags["tbdy2018_enabled"].setChecked(True)
    page.fields["kh"].setText("0.12")

    payload = page._build_payload()
    assert "stratigraphy" in payload and len(payload["stratigraphy"]) >= 2
    assert "phreatic_surface_points" in payload
    assert payload["surcharge_kpa"] == 25.0
    assert payload["tbdy2018_enabled"] is True
    assert payload["kh"] == 0.12


def test_slope_page_crack_and_noncircular_check():
    page = SlopePage()
    assert page._build_payload()["noncircular"] is False and "crack_depth" not in page._build_payload()
    page.fields["crack_depth"].setText("1.2")
    page.fields["crack_water"].setText("0.5")
    page.fields["c_k"].setText("5")
    page.flags["noncircular"].setChecked(True)
    payload = page._build_payload()
    assert (payload["crack_depth"], payload["crack_water"], payload["noncircular"]) == (1.2, .5, True)

    copy = SlopePage()
    copy.load_state(page.export_state())
    assert copy._build_payload() == payload
    result = page._run_request(payload)
    page._on_result(dict(result))
    assert f"non-circ={result['methods']['noncircular_spencer']['fos']}" in page.values["fos"].text()
    assert page.values["method"].text() == "Spencer, non-circular"
    page.flags["noncircular"].setChecked(False)
    assert page.last_result is None                   # a changed input clears the old result

    old = {key: value for key, value in page.export_state().items() if key not in ("crack_depth", "noncircular")}
    copy.load_state(old)
    assert not copy.flags["noncircular"].isChecked() and copy.fields["crack_depth"].text() == ""


def test_pile_page_is_functional_end_to_end():
    _qapp()
    page = PilePage()
    payload = page._build_payload()
    assert payload["pile_type"] == "driven"
    assert len(payload["layers"]) == 2
    assert payload["length"] == 15.0

    result = page._run_request(payload)
    assert result["ok"] is True
    assert result.get("plot_png", b"")[:8] == b"\x89PNG\r\n\x1a\n"

    page._on_result(result)
    assert page.last_result is not None
    assert page.layer_results_table.rowCount() == 2
    assert page.export_bar.pdf_button.isEnabled()


def test_foundation_page_consolidation_and_run():
    _qapp()
    page = FoundationPage()
    page.fields["L"].setText("3.0")
    page.flags["consol_enabled"].setChecked(True)
    payload = page._build_payload()
    assert payload["L"] == 3.0
    assert payload["Cc"] == 0.25

    result = page._run_request(payload)
    assert result["ok"] is True
    page._on_result(result)
    assert result["s_consolidation_mm"] is not None
    assert "mm" in page.values["settlement"].text()


def test_wall_page_counterfort_and_equ_display():
    _qapp()
    page = WallPage()
    payload = page._build_payload()
    result = page._run_request(payload)
    assert result["ok"] is True
    page._on_result(result)
    assert "FoS=" in page.values["equ"].text()
    assert "M_Ed=" in page.values["stem"].text() and "Unfactored: M=" in page.values["stem"].toolTip()


def test_sheet_pile_page_craig_ex_12_1_calibration():
    _qapp()
    page = SheetPilePage()
    page.fields["overdig"].setText("0")   # the textbook example has no over-dig
    payload = page._build_payload()
    result = page._run_request(payload)
    assert result["ok"] is True
    assert abs(result["d_design"] - 2.1363) < 0.002
    assert abs(result["T_design"] - 54.780) < 0.02
    assert result.get("plot_png", b"")[:8] == b"\x89PNG\r\n\x1a\n"
    page._on_result(result)
    assert "2.1363" in page.values["depth"].text()


def test_main_window_project_state_roundtrip_and_sample_loader():
    app = _qapp()
    window = MainWindow(app)
    window.load_sample_project()
    state = window.export_project_state()

    assert state["schema"] == "geodesignapp-project-v1"
    assert state["metadata"]["job_ref"] == "EC7-DEMO-01"
    assert set(state["modules"].keys()) == {"Slope", "Foundation", "Wall", "Pile", "Sheet Pile"}
    assert window.slope_page._meta()["job_ref"] == "EC7-DEMO-01"

    # Modify and reload from exported snapshot
    window.new_project()
    assert window.dashboard_page.job_ref_edit.text() == ""
    window.load_project_state(state)
    assert window.dashboard_page.job_ref_edit.text() == "EC7-DEMO-01"
    assert window.pile_page.fields["diameter"].text() == "0.6"

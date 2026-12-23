"""Independent hand check and regression checks for the student slope workflow."""

import math
from copy import deepcopy

import pytest

import api

DRY = {
    "gamma": 19, "phi_k": 35, "c_k": 0,
    "slope_points": [[0, 3], [6, 3], [12, 0], [18, 0]],
    "ru": 0, "n_cx": 14, "n_cy": 14, "n_r": 8, "num_slices": 24,
}


@pytest.fixture(scope="module")
def dense_sand():
    result = api.run_slope_analysis(DRY)
    assert result["ok"], result
    return result


@pytest.fixture(scope="module")
def below_unity():
    result = api.run_slope_analysis({**DRY, "phi_k": 26.4})
    assert result["ok"], result
    return result


def test_dry_sand_matches_hand_calculation(dense_sand):
    # Geometry sets rise/run = 3/6; expected is independent of grid and slices.
    expected = math.tan(math.radians(35)) / (3 / 6)
    assert expected == pytest.approx(1.4004150764, abs=1e-9)
    assert dense_sand["planar_check"]["beta_deg"] == pytest.approx(26.565051, abs=1e-6)
    assert dense_sand["planar_check"]["fos"] == pytest.approx(expected, abs=1e-9)
    assert dense_sand["fos_char"] == pytest.approx(expected, abs=0.00005)
    assert dense_sand["governing_mechanism"] == "infinite_slope"


def test_below_unity_case_fails_all_margins(below_unity):
    assert below_unity["fos_char"] == pytest.approx(0.9928, abs=0.00005)
    assert below_unity["static_bishop_passes"] is False
    assert below_unity["ec7_da_passes"] is False
    assert below_unity["passes"] is False
    assert any("BELOW 1.0" in line for line in api.slope_check_lines(below_unity))


@pytest.mark.parametrize("extra,word", [
    ({"phreatic_surface_points": [[0, 1], [18, 0]]}, "dry"),
    ({"surcharge_kpa": 10}, "surcharge"),
    ({"ru": 0.1}, "dry"),
    ({"c_k": 0.2}, "cohesionless"),
])
def test_dry_planar_scope(extra, word):
    result = api.run_slope_analysis({**DRY, **extra, "n_cx": 8, "n_cy": 8, "n_r": 5})
    assert result["ok"], result
    assert result["fos_char_infinite_slope"] is None
    assert result["governing_mechanism"] == "circular"
    assert word in result["planar_check"]["reason"]


def test_reports_match_recorded_numerical_checks(tmp_path, below_unity):
    from pypdf import PdfReader
    from docx import Document

    pdf = tmp_path / "slope.pdf"
    docx = tmp_path / "slope.docx"
    api.export_pdf(below_unity, str(pdf))
    api.export_docx(below_unity, str(docx))
    doc = Document(docx)
    outputs = [
        "\n".join(page.extract_text() or "" for page in PdfReader(pdf).pages),
        "\n".join([p.text for p in doc.paragraphs] +
                  [c.text for table in doc.tables for row in table.rows for c in row.cells]),
    ]
    for output in outputs:
        assert "DA1 circular numerical check only" in output
        assert "BELOW 1.0" in output
        assert "0.9928" in output
        for combination in ("comb1", "comb2"):
            assert f"{below_unity[combination]['fos_d']:.4f}" in output


def test_desktop_exposes_conflict_and_clears_failed_result(qapp, monkeypatch, below_unity):
    from PySide6.QtWidgets import QMessageBox
    from desktop.pages.slope_page import SlopePage

    states = []
    page = SlopePage(lambda _, state: states.append(state))
    page._on_result(deepcopy(below_unity))
    assert page.result_badge.text() == "FAIL ✗"
    assert states[-1]["status"] == "FAIL" and states[-1]["passes"] is False
    assert "0.9928" in page.check_text.toPlainText()
    assert "BELOW 1.0" in page.check_text.toPlainText()
    assert page.export_bar.pdf_button.isEnabled()

    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    page.fields["gamma"].setText("not a number")
    page.run_analysis()
    assert page.last_result is None
    assert not page.export_bar.pdf_button.isEnabled()
    assert not page.export_bar.docx_button.isEnabled()
    assert page.values["fos"].text() == "-"


@pytest.mark.parametrize("status", ["Calculated", "Review checks", "FAIL"])
def test_slope_completion_replaces_running_status(qapp, qtbot, status):
    from desktop.main_window import MainWindow

    window = MainWindow(qapp)
    qtbot.addWidget(window)
    window._on_module_status("Slope", {"status": "Running"})
    assert "Running" in window.statusBar().currentMessage()
    window._on_module_status("Slope", {"status": status, "passes": None})
    assert window.statusBar().currentMessage().startswith(f"Slope: {status}")
    assert window.dashboard_page.cards["Slope"]["completed"]


def test_student_can_run_dense_sand_from_desktop(qtbot):
    from PySide6.QtCore import Qt
    from desktop.pages.slope_page import SlopePage

    page = SlopePage()
    qtbot.addWidget(page)
    page.show()
    index = page.preset_combo.findText("Dry Dense Sand (1V:2H) — Hand Check")
    assert index > 0
    page.preset_combo.setCurrentIndex(index)
    qtbot.mouseClick(page.run_button, Qt.LeftButton)
    qtbot.waitUntil(lambda: page.last_result is not None, timeout=45000)
    page.output_tabs.setCurrentWidget(page.check_text)
    assert "1.4004" in page.check_text.toPlainText()
    assert page.export_bar.pdf_button.isEnabled()


def test_frozen_layered_seismic_reports_and_plots(tmp_path, monkeypatch):
    import json
    from docx import Document
    from pypdf import PdfReader
    from verification.slopes import case_inputs

    params = dict(dict(case_inputs())["layered"], tbdy2018_enabled=True, SDS=.85,
                  FS=1.2, ground_class="ZD", kh=.1, model_floor=-12.)
    out = json.loads(json.dumps(api.run_slope_analysis(params), allow_nan=False))
    assert out["ok"], out["errors"]
    def no_search(*args, **kwargs):
        raise AssertionError("Export must not perform a new analysis")
    monkeypatch.setattr(api, "grid_search", no_search)
    monkeypatch.setattr(api, "verify_slope_da1", no_search)
    monkeypatch.setattr(api, "create_slices", no_search)
    assert api.export_plot_png(out).startswith(b"\x89PNG")
    files = [tmp_path / "audit.pdf", tmp_path / "audit.docx"]
    api.export_pdf(out, str(files[0]))
    api.export_docx(out, str(files[1]))
    doc = Document(files[1])
    assert doc.inline_shapes
    for contents in (" ".join(p.extract_text() for p in PdfReader(files[0]).pages),
                     " ".join(p.text for p in doc.paragraphs)):
        text = " ".join(contents.split())
        for part in ("SDS=0.85", "FS=1.2", "kh=0.1", "ground_class=ZD", "kv=0.0",
                     "Layer Middle", "x=4.0 to 6.0", "Phreatic points", "-12.0000",
                     "kh was supplied", f"{out['standards']['TBDY2018']['fos']:.4f}"):
            assert part in text
    del out["engine_revision"]
    with pytest.raises(ValueError, match="superseded"):
        api.export_pdf(out, str(files[0]))


def test_project_reload_requires_rerun_and_drops_late_results(qapp, qtbot):
    import json
    from desktop.main_window import MainWindow
    from verification.slopes import case_inputs

    window = MainWindow(qapp)
    qtbot.addWidget(window)
    page = window.slope_page
    cases = dict(case_inputs())
    for name, label in [("greco", "Greco"), ("arai", "Arai")]:
        page.preset_combo.setCurrentIndex(next(i for i in range(page.preset_combo.count())
                                               if label in page.preset_combo.itemText(i)))
        payload = page._build_payload()
        for key, value in cases[name].items():
            assert json.loads(json.dumps(payload[key])) == json.loads(json.dumps(value))
    page.fields["model_floor"].setText("-20")
    page.flags["tbdy2018_enabled"].setChecked(True)
    state = json.loads(json.dumps(window.export_project_state()))
    payload = page._build_payload()
    page.run_analysis()
    qtbot.waitUntil(lambda: page.last_result is not None, timeout=45000)
    previous = page.last_result
    assert previous["standards"]["TBDY2018"]["enabled"]
    page.fields["kh"].setText(".2")
    assert page.last_result is None and not page.export_bar.pdf_button.isEnabled()
    revision = page._revision
    page._running = True
    window.load_project_state(state)
    page._receive_result(revision, previous)
    assert not page.last_result and not page.export_bar.pdf_button.isEnabled()
    assert page._build_payload() == payload
    page.run_analysis()
    qtbot.waitUntil(lambda: page.last_result is not None, timeout=45000)
    assert page.last_result == previous
    window.new_project()
    assert page.last_result is None

"""Bugs found while the code was cleaned up on 23 December 2026. Each test failed before its fix."""
from itertools import permutations
import subprocess
import sys
import tempfile

import numpy as np
import pytest

import api
from core.boussinesq import stress_below_centre
from exporters import plot_foundation, plot_pile, plot_sheet_pile, plot_slope, plot_wall

FOOTING = dict(gamma=18, phi_k=30, B=2.0, Df=1.0, Gk=300, Qk=50)
WALL = dict(gamma=19, phi_k=26, H_wall=2.0, B_base=1.3, B_toe=0.2, t_stem_base=0.3, t_stem_top=0.3, t_base=0.4,
            surcharge_kpa=10, cover_front=0.5)
PILE = dict(diameter=0.6, length=10, Gk=500, layers=[dict(thickness=10, gamma=19, phi_k=33, soil_type="sand")])
SHEET = dict(h_retained=5, phi_k=35, gamma=19)
SLOPE = dict(slope_points=[[0, 10], [10, 10], [30, 0], [40, 0]], gamma=19, phi_k=28, c_k=5, n_cx=5, n_cy=5, n_r=3)


def words(figure) -> str:
    return "\n".join(text.get_text() for axes in figure.axes for text in axes.texts)


# ── Files ────────────────────────────────────────────────────────────────────

def test_data_files_do_not_depend_on_the_windows_language():
    """They were read with the code page of the computer, so symbols came out wrong or stopped the app."""
    code = ("import warnings, api; warnings.simplefilter('error', EncodingWarning); "
            "assert api.get_soil_library() and '\\u2014' in str(api.get_ec7_factors())")
    done = subprocess.run([sys.executable, "-X", "warn_default_encoding", "-X", "utf8=0", "-c", code],
                          capture_output=True, text=True, cwd=api._HERE)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("content", ["[]", "5", "null", '"dark"', "{broken"])
def test_damaged_settings_file_does_not_stop_the_app(tmp_path, monkeypatch, content):
    pytest.importorskip("PySide6")
    from desktop import main_window
    path = tmp_path / "prefs.json"
    path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(main_window, "_prefs_path", lambda: path)
    assert main_window._load_prefs() == {}


# ── Pages ────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def page_types(qapp):
    from desktop.pages.foundation_page import FoundationPage
    from desktop.pages.pile_page import PilePage
    from desktop.pages.sheet_pile_page import SheetPilePage
    from desktop.pages.slope_page import SlopePage
    from desktop.pages.wall_page import WallPage
    return dict(foundation=FoundationPage, pile=PilePage, sheet_pile=SheetPilePage, slope=SlopePage, wall=WallPage)


@pytest.mark.parametrize("kind", ["foundation", "pile", "sheet_pile", "slope", "wall"])
def test_preset_does_not_keep_values_of_the_preset_before(page_types, kind):
    page = page_types[kind]()
    fresh = {}
    for index in range(1, page.preset_combo.count()):
        new = page_types[kind]()
        new.preset_combo.setCurrentIndex(index)
        fresh[index] = new.export_state()
    for before, after in permutations(fresh, 2):
        page.preset_combo.setCurrentIndex(before)
        page.preset_combo.setCurrentIndex(after)
        assert page.export_state() == fresh[after], (page.preset_combo.itemText(before), page.preset_combo.itemText(after))


@pytest.mark.parametrize("kind, key", [("foundation", "soil_name"), ("wall", "soil_name"), ("slope", "soil_name"),
                                       ("sheet_pile", "label")])
def test_soil_name_belongs_to_the_values(page_types, kind, key):
    """The name of a library soil stayed in the report after its values were changed, and was lost on saving."""
    page = page_types[kind]()
    own_name = page._build_payload()[key]
    page.soil_picker.setCurrentIndex(3)
    chosen = page.soil_picker.currentText()
    assert page._build_payload()[key] == chosen != own_name

    copy = page_types[kind]()
    copy.load_state(page.export_state())
    assert copy._build_payload() == page._build_payload()

    page.preset_combo.setCurrentIndex(1)
    assert page._build_payload()[key] != chosen
    page.preset_combo.setCurrentIndex(0)
    page.soil_picker.setCurrentIndex(3)
    page.fields["phi_k"].setText("23.5")
    page.fields["phi_k"].textEdited.emit("23.5")       # what typing does
    assert page._build_payload()[key] == own_name


def test_unreadable_layer_thickness_is_not_counted_as_zero(page_types, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: shown.append(args[-1]))
    page = page_types["pile"]()
    length = page.fields["length"].text()
    page.layers.table.item(0, 2).setText("6,5")
    page.sync_button.click()
    assert page.fields["length"].text() == length
    assert len(shown) == 1 and "Layer 1" in shown[0]


# ── Messages ─────────────────────────────────────────────────────────────────

def test_sheet_pile_message_is_not_called_unexpected():
    result = api.run_sheet_pile_analysis(dict(h_retained=14.9, phi_k=16, gamma=15, z_w=0, support="free", q=100))
    assert not result["ok"] and "Unexpected" not in result["error"] + str(result["errors"])


def test_heave_depth_says_which_depth_the_forces_belong_to():
    """With heave the wall is longer than the depth that prop force and moment were calculated for (ISS-07)."""
    result = api.run_sheet_pile_analysis(dict(h_retained=6, phi_k=44, gamma=13.5, z_prop=-2.4, z_w=0, overdig=0,
                                              excavation_width=60))
    assert result["governing_combination"] == "HYD heave"
    depth = max(result[c]["d_min"] for c in ("comb1", "comb2"))
    assert any("heave" in w and f"{depth:.2f} m" in w and "moment" in w for w in result["warnings"])
    dry = api.run_sheet_pile_analysis(dict(SHEET))
    assert not any("heave" in w for w in dry["warnings"])


# ── Drawings ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("length, unit", [(3.0, "kN"), (None, "kN/m")])
def test_footing_drawing_has_the_right_unit_and_pressure(length, unit):
    result = api.run_foundation_analysis(dict(FOOTING, L=length))
    text = words(plot_foundation.plot_foundation_bearing(result))
    worst = max((result["comb1"], result["comb2"]), key=lambda c: c["utilisation"])
    assert f"V_d = {worst['Vd']:.1f} {unit}\n" in text + "\n"
    assert f"= {worst['q_ult']:.1f} kPa" in text


@pytest.mark.parametrize("length", [None, 2.0, 5.0])
def test_stress_lines_under_a_footing_are_at_the_calculated_depth(length):
    """They were ellipses of a fixed size. Under a strip the 10 % line was drawn where 31 % is left."""
    B, Df = 2.0, 1.0
    figure = plot_foundation.plot_foundation_bearing(api.run_foundation_analysis(dict(FOOTING, L=length)))
    lines = next(c for c in figure.axes[0].collections if hasattr(c, "levels"))
    checked = 0
    for level, segments in zip(lines.levels, lines.allsegs):
        for points in segments:
            depths = [-y - Df for x, y in points if abs(x) < 0.05 * B]
            if depths and max(depths) < 2 * B - 0.05:      # not cut off by the edge of the drawing
                assert stress_below_centre(1.0, B, length or 1e4, max(depths)) == pytest.approx(level, abs=0.01)
                checked += 1
    assert checked >= 1


def test_wall_drawing_names_the_worse_combination():
    result = api.run_wall_analysis(WALL)
    assert float(result["comb1"]["bearing"]["utilisation"]) > float(result["comb2"]["bearing"]["utilisation"])
    text = words(plot_wall.plot_retaining_wall(result))
    assert "Governing: DA1-C1" in text and f"{result['comb1']['sliding']['fos_d']:.3f}" in text


@pytest.mark.parametrize("slices", [10, 30])
def test_slope_drawing_shows_the_slices_that_were_used(slices):
    result = api.run_slope_analysis(dict(SLOPE, num_slices=slices))
    figure = plot_slope.plot_slope_stability(result)
    borders = [line for line in figure.axes[0].lines
               if line.get_color() == plot_slope._C_SLICE and len(line.get_xdata()) == 2]
    assert len(borders) == len(result["slice_data"]) - 1
    edges = sorted(line.get_xdata()[0] for line in borders)
    assert np.allclose(edges, [row["x"] + row["width"] / 2 for row in result["slice_data"]][:-1], atol=1e-5)


# ── Reports ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("module, name, run, params", [
    (plot_pile, "plot_pile_capacity", "pile", PILE), (plot_sheet_pile, "plot_sheet_pile", "sheet_pile", SHEET)])
def test_report_says_when_a_drawing_is_missing(tmp_path, monkeypatch, module, name, run, params):
    from docx import Document
    from pypdf import PdfReader

    def fails(*args, **kwargs):
        raise RuntimeError("no drawing today")
    result = getattr(api, f"run_{run}_analysis")(params)
    monkeypatch.setattr(module, name, fails)
    api.export_pdf(result, str(tmp_path / "a.pdf"))
    api.export_docx(result, str(tmp_path / "a.docx"))
    pdf = "\n".join(page.extract_text() for page in PdfReader(tmp_path / "a.pdf").pages)
    word = "\n".join(p.text for p in Document(tmp_path / "a.docx").paragraphs)
    for text in (pdf, word):
        assert "Drawing not available: no drawing today" in text


@pytest.fixture(scope="module")
def results():
    found = [api.run_slope_analysis(SLOPE), api.run_foundation_analysis(FOOTING), api.run_wall_analysis(WALL),
             api.run_pile_analysis(PILE), api.run_sheet_pile_analysis(SHEET)]
    assert all(result["ok"] for result in found)
    return found


def test_project_report_numbers_its_pages(tmp_path, results):
    from pypdf import PdfReader
    api.export_project_pdf(results, str(tmp_path / "all.pdf"), project="Trial")
    pages = PdfReader(tmp_path / "all.pdf").pages
    assert len(pages) > len(results)
    for number, page in enumerate(pages, 1):
        assert f"Page {number}" in page.extract_text().splitlines()


def test_project_report_is_not_written_with_a_broken_section(tmp_path, monkeypatch, results):
    """The app said the report was saved, although one part held only an error text. It also left files behind."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    broken = dict(results[2], comb1={})
    with pytest.raises(ValueError, match="Retaining Wall"):
        api.export_project_pdf([results[1], broken], str(tmp_path / "all.pdf"))
    assert not (tmp_path / "all.pdf").exists() and not list((tmp_path / "temp").iterdir())


@pytest.mark.parametrize("kind, key, words_shown", [
    ("foundation", "Hk_height", "added\nto the eccentricity"), ("wall", "delta_wall", "without a heel"),
    ("wall", "cover_front", "always be there"), ("slope", "kv", "Half of kh"),
    ("sheet_pile", "excavation_width", "Distance between the walls")])
def test_help_text_is_shown_with_the_limits(page_types, kind, key, words_shown):
    """The text with the limits replaced it as soon as the page opened."""
    tip = page_types[kind]().fields[key].toolTip()
    assert words_shown in tip and "Accepted" in tip


def test_page_shows_the_numbers_when_only_the_drawing_fails(page_types, monkeypatch):
    def broken(*_args, **_options):
        raise RuntimeError("no drawing today")
    monkeypatch.setattr(api, "export_plot_png", broken)
    page = page_types["pile"]()
    page._on_result(page._run_request(page._build_payload()))
    assert page.last_result["ok"] and page.last_plot_png is None and page.values["r_c"].text() != "-"


def test_names_in_drawings_keep_their_capitals():
    """The drawings said "Bishop'S Simplified" and "Cfa"."""
    slope = words(plot_slope.plot_slope_stability(api.run_slope_analysis(SLOPE)))
    pile = words(plot_pile.plot_pile_capacity(api.run_pile_analysis(dict(PILE, pile_type="CFA"))))
    assert "Bishop's Simplified" in slope and "CFA\nD=0.60m" in pile and "Cfa" not in pile


def test_layer_called_inf_keeps_its_name(page_types):
    page = page_types["slope"]()
    layers = [dict(soil_name="inf", gamma=19.0, phi_k=30.0, c_k=2.0, depth_bottom=3.0),
              dict(soil_name="Clay", gamma=19.0, phi_k=20.0, c_k=9.0, depth_bottom="inf")]
    page.layers.load(layers)
    assert page.layers.read() == [layers[0], dict(layers[1], depth_bottom=None)]

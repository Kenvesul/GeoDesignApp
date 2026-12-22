"""
Guard rails: typical typing and unit mistakes, unusual values and method limits.

MISTAKES is the acceptance list. Each entry is one mistake an engineer could
make in an otherwise valid input; every one must be refused with a message that
names the field.
"""
import math
from pathlib import Path

import pytest

import api
from core import guards

FOOTING = dict(gamma=18, phi_k=30, c_k=0, B=2, L=3, Df=1, Gk=300, Qk=100, Hk=0,
               Es_kpa=15000, nu=.3, s_lim=.025)
CONSOLIDATION = dict(Cc=.25, Cs=.05, e0=.85, sigma_v0=60, H_layer=4)
WALL = dict(gamma=18, phi_k=30, c_k=0, H_wall=4, B_base=4.5, B_toe=1, t_stem_base=.4,
            t_stem_top=.3, t_base=.5, surcharge_kpa=0)
CLAY = dict(thickness=6, gamma=18, soil_type="clay", phi_k=0, c_k=50)
SAND = dict(thickness=9, gamma=20, soil_type="sand", phi_k=35, c_k=0)
PILE = dict(pile_type="driven", material="concrete", diameter=.6, length=15, Gk=800, Qk=300,
            layers=[CLAY, SAND], z_w=2, model_factor=1.0)
SHEET = dict(h_retained=6, phi_k=32, gamma=19, q=10, z_w=2, excavation_width=60)
SLOPE = dict(slope_points=[[0, 0], [10, 0], [30, 10], [45, 10]], gamma=19, phi_k=25, c_k=8, ru=0)
QUAKE = dict(tbdy2018_enabled=True, SDS=.9, FS=1.2, ground_class="ZC", kh=.15, kv=0)

RUN = {
    "foundation": (api.run_foundation_analysis, api.validate_foundation_params, FOOTING),
    "wall": (api.run_wall_analysis, api.validate_wall_params, WALL),
    "pile": (api.run_pile_analysis, api.validate_pile_params, PILE),
    "sheet_pile": (api.run_sheet_pile_analysis, api.validate_sheet_pile_params, SHEET),
    "slope": (api.run_slope_analysis, api.validate_slope_params, SLOPE),
}


def layers(**change):
    return dict(layers=[CLAY, {**SAND, **change}])


MISTAKES = [
    # unit weight in t/m3, kg/m3, N/m3; extra digit; submerged weight
    *[(kind, dict(gamma=value), "Unit weight")
      for kind in ("foundation", "wall", "sheet_pile", "slope") for value in (1.8, 180, 1800, 18000, 8)],
    # friction angle in radians, as a tangent, or impossible
    *[(kind, dict(phi_k=value), "Friction angle")
      for kind in ("foundation", "wall", "sheet_pile", "slope") for value in (.52, .577, 75, -30)],
    # strength in Pa or MPa
    ("foundation", dict(c_k=20000), "Cohesion"), ("slope", dict(c_k=8000), "Cohesion"),
    ("foundation", dict(phi_k=0, c_k=.06), "Cohesion"), ("slope", dict(phi_k=0, c_k=0), "cu"),
    ("foundation", dict(c_k=250), "c'k"), ("wall", dict(c_k=-5), "Cohesion"),
    # lengths in mm or cm
    ("foundation", dict(B=2000, L=3000), "Width B"), ("foundation", dict(B=200, L=300), "Width B"),
    ("foundation", dict(Df=100), "Embedment"), ("foundation", dict(e_B=150), "Eccentricity"),
    ("wall", dict(H_wall=4000), "Wall height"), ("wall", dict(B_base=300), "Base width"),
    ("wall", dict(t_base=50), "Base slab"), ("wall", dict(t_stem_base=400), "Stem base"),
    ("pile", dict(diameter=600), "Diameter"), ("pile", dict(diameter=60), "Diameter"),
    ("sheet_pile", dict(h_retained=600), "Retained height"), ("sheet_pile", dict(overdig=50), "Over-dig"),
    ("slope", dict(slope_points=[[0, 0], [10000, 0], [30000, 10000], [45000, 10000]]), "metres"),
    # swapped or inconsistent geometry
    ("foundation", dict(B=3, L=2), "shorter side"), ("foundation", dict(e_B=1.2), "outside the footing"),
    ("wall", dict(B_toe=4.4), "base width"), ("pile", dict(length=20), "add up to"),
    ("sheet_pile", dict(z_prop=-8), "above the top"), ("sheet_pile", dict(z_prop=2), "Prop level"),
    # settlement inputs: limit in mm, stiffness in MPa or Pa, percentages
    ("foundation", dict(s_lim=25), "Settlement limit"), ("foundation", dict(s_lim=0), "Settlement limit"),
    ("foundation", dict(Es_kpa=15), "Elastic modulus"), ("foundation", dict(Es_kpa=1.5e7), "Elastic modulus"),
    ("foundation", dict(nu=30), "Poisson"), ("foundation", dict(CONSOLIDATION, e0=85), "void ratio"),
    ("foundation", dict(CONSOLIDATION, cv=5e-8), "Consolidation cv"),
    ("foundation", dict(CONSOLIDATION, Cc=.05, Cs=.25), "swapped"),
    ("foundation", dict(CONSOLIDATION, sigma_pc=40), "Preconsolidation"),
    ("foundation", dict(Cc=.25, H_layer=4), "also needs"),
    # loads in N or MN, wrong sign, missing
    ("foundation", dict(Gk=3e6), "Permanent load"), ("foundation", dict(Gk=.3), "Permanent load"),
    ("foundation", dict(Gk=-300), "Permanent load"), ("foundation", dict(Gk=0, Qk=0), "vertical load"),
    ("pile", dict(Gk=8e5), "Permanent load"), ("pile", dict(Qk=-300), "Variable load"),
    ("wall", dict(surcharge_kpa=10000), "Surcharge"), ("sheet_pile", dict(q=-10), "Surcharge"),
    # groundwater
    ("pile", dict(z_w=-1), "Groundwater"), ("pile", dict(z_w=200), "Groundwater"),
    # layers
    ("pile", layers(gamma=200), "Layer 2"), ("pile", layers(phi_k=.6), "Layer 2"),
    ("pile", layers(phi_k=0), "Layer 2"), ("pile", layers(soil_type="silt"), "Layer 2"),
    ("pile", layers(gamma=""), "Layer 2"), ("pile", dict(layers=[]), "at least one"),
    ("slope", dict(stratigraphy=[dict(gamma=190, phi_k=25, c_k=8)]), "Layer 1"),
    ("slope", dict(stratigraphy=[dict(gamma=19, phi_k=25, depth_bottom="2,5"), dict(gamma=19, phi_k=25)]), "Layer 1"),
    # wall angles
    ("wall", dict(delta_wall=30), "Wall friction"), ("wall", dict(beta_backfill=28), "Backfill slope"),
    ("wall", dict(wall_type="counterfort"), "counterfort"), ("wall", dict(shear_key_depth=.5), "shear key"),
    # earthquake values in percent, or none
    ("slope", dict(QUAKE, kh=15), "kh"), ("slope", dict(QUAKE, kv=5), "kv"),
    ("slope", dict(QUAKE, SDS=90), "SDS"),
    # slope water, load and search
    ("slope", dict(ru=30), "ru"), ("slope", dict(surcharge_kpa=20000), "Surcharge"),
    ("slope", dict(surcharge_kpa=20, surcharge_x_start=100, surcharge_x_end=120), "outside the slope"),
    ("slope", dict(n_cx=100000, n_cy=100000), "Grid"), ("slope", dict(n_cx=100, n_cy=100, n_r=100), "too large"),
    ("slope", dict(num_slices=20.5), "whole numbers"),
    # text, decimal commas, blanks and non-numbers
    *[(kind, dict(gamma=value), "Unit weight") for kind in ("foundation", "wall", "sheet_pile", "slope")
      for value in ("18,5", "abc", "", None, math.nan, math.inf, True, [18])],
]


@pytest.mark.parametrize("kind,change,named", MISTAKES)
def test_typical_mistake_is_refused_and_named(kind, change, named):
    run, validate, base = RUN[kind]
    out = run({**base, **change})
    assert out["ok"] is False and "passes" not in out
    assert named in out["error"]
    assert validate({**base, **change}) == out["errors"]


@pytest.mark.parametrize("kind", RUN)
def test_valid_inputs_are_accepted_as_numbers_or_text(kind):
    run, validate, base = RUN[kind]
    assert validate(base) == []
    text = {k: str(v) if isinstance(v, (int, float)) else v for k, v in base.items()}
    assert run(text) == run(base)
    assert run(base)["status"] in (guards.PASS, guards.FAIL)


@pytest.mark.parametrize("kind", RUN)
@pytest.mark.parametrize("bad", [None, {}, [], "text", {"layers": 5, "stratigraphy": 5, "slope_points": 5}])
def test_malformed_requests_return_errors_and_never_raise(kind, bad):
    out = RUN[kind][0](bad)
    assert out["ok"] is False and out["errors"] and out["analysis_type"] == kind


@pytest.mark.parametrize("kind,change,text", [
    ("foundation", dict(gamma=12), "Unit weight"), ("foundation", dict(s_lim=.1), "Settlement limit"),
    ("foundation", dict(Gk=10, Qk=0), "under the footing"), ("foundation", dict(e_B=.7), "one third"),
    ("foundation", dict(Es_kpa=None), "assumed"), ("foundation", {}, "Groundwater"),
    ("wall", {}, "Water pressure"), ("wall", dict(delta_wall=24), "wall friction"),
    ("wall", dict(t_base=None), "assumed"), ("wall", dict(B_base=9), "1.5 times"),
    ("pile", layers(c_k=10), "ignored for sand"), ("pile", dict(z_w=30), "below the pile toe"),
    ("sheet_pile", dict(c_k=10), "Cohesion is ignored"), ("sheet_pile", dict(h_retained=14), "Retained height"),
    ("slope", dict(phreatic_surface_points=[[10, 0], [30, 5]]), "whole slope"),
    ("slope", dict(slope_points=[[0, 0], [10, 0], [14, 10], [45, 10]], c_k=30), "Wedge and toppling"),
])
def test_doubtful_input_runs_with_a_warning(kind, change, text):
    out = RUN[kind][0]({**RUN[kind][2], **change})
    assert out["ok"], out.get("errors")
    assert any(text in w for w in out["warnings"]), out["warnings"]


def test_unused_layer_strength_may_be_blank():
    blank = [{**CLAY, "phi_k": None}, {**SAND, "c_k": ""}]
    assert api.run_pile_analysis({**PILE, "layers": blank}) == api.run_pile_analysis(PILE)
    for layer, key in ((CLAY, "c_k"), (SAND, "phi_k")):
        out = api.run_pile_analysis({**PILE, "length": layer["thickness"], "layers": [{**layer, key: None}]})
        assert out["ok"] is False and "Layer 1" in out["error"]


def test_limits_table_is_consistent():
    for kind, table in guards.LIMITS.items():
        for key, limit in table.items():
            assert limit.lo <= limit.usual_lo <= limit.usual_hi <= limit.hi, (kind, key)
            assert not (limit.zero and limit.lo <= 0), (kind, key)


def test_documented_limits_match_the_code():
    text = (Path(__file__).parents[1] / "docs" / "INPUT_LIMITS.md").read_text(encoding="utf-8")
    for kind, table in guards.LIMITS.items():
        for limit in table.values():
            assert guards.table_row(limit) in text, f"docs/INPUT_LIMITS.md is out of date: {kind} {limit.label}"


def test_soil_library_values_are_never_flagged():
    for soil in api.get_soil_library():
        for kind in ("foundation", "wall", "slope"):
            for key in ("gamma", "phi_k", "c_k"):
                assert guards.check_number(guards.LIMITS[kind][key], soil[key]) == (None, None), (soil, kind)


# ── Method limits: a PASS becomes NOT ASSESSED, a FAIL stays a FAIL ───────────

def test_wall_may_not_pass_on_backfill_cohesion_alone():
    slim = {**WALL, "B_base": 2.6, "B_toe": .6}
    assert api.run_wall_analysis(slim)["status"] == guards.FAIL
    out = api.run_wall_analysis({**slim, "c_k": 20, "c_k_found": 0})
    assert out["status"] == guards.NOT_ASSESSED and out["passes"] is None
    assert "cohesion in the backfill" in out["not_assessed"][0]
    # A wall that is stable without cohesion keeps its PASS and gets a note.
    wide = api.run_wall_analysis({**WALL, "phi_k": 38, "c_k": 5, "c_k_found": 0})
    assert api.run_wall_analysis({**WALL, "phi_k": 38})["status"] == guards.PASS
    assert wide["status"] == guards.PASS and any("without it" in w for w in wide["warnings"])


CLAY_PAD = {**FOOTING, "phi_k": 0, "c_k": 80, "Gk": 200, "Qk": 50}


@pytest.mark.parametrize("kind,change,text", [
    ("foundation", CLAY_PAD, "consolidation"),
    ("wall", dict(phi_k=0, c_k=80, B_base=5), "Undrained"),
    ("pile", dict(diameter=2, length=8, layers=[{**CLAY, "thickness": 8}], Gk=100, Qk=0), "5 diameters"),
    ("sheet_pile", dict(h_retained=3, phi_k=15, z_w=None, q=0), "probably clay"),
    ("slope", dict(c_k=60, phreatic_surface_points=[[0, 2], [14, 2], [45, 6]]), "above ground level"),
    ("slope", dict(QUAKE, kh=0, c_k=60), "kh = 0"),
])
def test_pass_outside_the_method_is_not_assessed(kind, change, text):
    run, _, base = RUN[kind]
    out = run({**base, **change})
    assert out["ok"], out.get("errors")
    assert out["status"] == guards.NOT_ASSESSED and out["passes"] is None
    assert text in " ".join(out["not_assessed"])
    assert out["warnings"][0].startswith("Not assessed: ")


def test_clay_footing_is_assessed_once_consolidation_is_given():
    out = api.run_foundation_analysis({**CLAY_PAD, **CONSOLIDATION, "sigma_pc": 400, "Gk": 100, "Qk": 0})
    assert out["status"] == guards.PASS and out["not_assessed"] == [] and out["sls_passes"] is True
    short_term_only = api.run_foundation_analysis(CLAY_PAD)
    assert short_term_only["sls_passes"] is None and short_term_only["uls_passes"] is True


def test_failure_is_never_softened():
    out = api.run_foundation_analysis({**CLAY_PAD, "c_k": 12, "Gk": 900})
    assert out["status"] == guards.FAIL and out["passes"] is False and out["not_assessed"] == []


def test_slope_minimum_at_the_search_edge_is_not_assessed():
    zone = dict(xc_min=14, xc_max=16, yc_min=20, yc_max=22, r_min=20, r_max=24)
    out = api.run_slope_analysis({**SLOPE, "c_k": 40, **zone})
    assert out["ok"] and out["boundary_warning"]
    assert out["status"] == guards.NOT_ASSESSED and "edge of the search" in out["not_assessed"][0]


def test_reports_and_plots_show_the_third_status(tmp_path):
    pytest.importorskip("reportlab"); pytest.importorskip("docx"); pypdf = pytest.importorskip("pypdf")
    from docx import Document
    from exporters import verdict
    cases = [("foundation", CLAY_PAD, api.export_foundation_pdf, api.export_foundation_docx),
             ("wall", dict(B_base=2.6, B_toe=.6, c_k=20, c_k_found=0), api.export_wall_pdf, api.export_wall_docx),
             ("pile", dict(diameter=2, length=8, layers=[{**CLAY, "thickness": 8}], Gk=100, Qk=0),
              api.export_pile_pdf, api.export_pile_docx),
             ("sheet_pile", dict(h_retained=3, phi_k=15, z_w=None, q=0),
              api.export_sheet_pile_pdf, api.export_sheet_pile_docx),
             ("slope", dict(c_k=60, phreatic_surface_points=[[0, 2], [14, 2], [45, 6]]),
              api.export_pdf, api.export_docx)]
    results = []
    for kind, change, to_pdf, to_docx in cases:
        run, _, base = RUN[kind]
        out = run({**base, **change})
        assert out["status"] == guards.NOT_ASSESSED and verdict.mark(out) == "NOT ASSESSED"
        results.append(out)
        pdf, docx = tmp_path / f"{kind}.pdf", tmp_path / f"{kind}.docx"
        to_pdf(out, str(pdf)); to_docx(out, str(docx))
        text = " ".join(page.extract_text() for page in pypdf.PdfReader(pdf).pages)
        words = "\n".join(p.text for p in Document(str(docx)).paragraphs)
        for body in (text, words):
            assert "NOT ASSESSED" in body and "SATISFACTORY" not in body, kind
    project = tmp_path / "project.pdf"
    api.export_project_pdf(results, str(project))
    assert pypdf.PdfReader(project).pages[0].extract_text().count("NOT ASSESSED") == len(results)


# ── Desktop screens ───────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def window():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from desktop.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    return MainWindow(app)


def test_every_preset_and_the_sample_project_are_accepted(window):
    from desktop.pages import foundation_page, pile_page, sheet_pile_page, slope_page, wall_page
    pages = [(foundation_page.FOUNDATION_PRESETS, window.foundation_page, api.validate_foundation_params),
             (wall_page.WALL_PRESETS, window.wall_page, api.validate_wall_params),
             (pile_page.PILE_PRESETS, window.pile_page, api.validate_pile_params),
             (sheet_pile_page.SHEET_PILE_PRESETS, window.sheet_pile_page, api.validate_sheet_pile_params),
             (slope_page.SLOPE_PRESETS, window.slope_page, api.validate_slope_params)]
    for presets, page, validate in pages:
        for name, data in presets.items():
            page.load_state(data)
            assert validate(page._build_payload()) == [], name
    window.load_sample_project()
    for _, page, validate in pages:
        assert validate(page._build_payload()) == []


def test_fields_show_limits_and_mark_doubtful_entries(window):
    page = window.foundation_page
    assert "Accepted: 10 to 25 kN/m³" in page.gamma_field.toolTip()
    for text, state in (("180", "error"), ("12", "unusual"), ("18,5", "error"), ("18.5", "")):
        page.gamma_field.setText(text)
        assert (page.gamma_field.property("inputState") or "") == state, text


def test_blank_and_comma_entries_are_named_not_guessed(window):
    page = window.foundation_page
    page.b_field.setText("2,5"); page.gk_field.setText("abc")
    with pytest.raises(ValueError, match=r"(?s)Width B.*point.*Permanent load"):
        page._build_payload()
    page.b_field.setText("2.5"); page.gk_field.setText("200"); page.es_field.setText("")
    assert "Es_kpa" not in page._build_payload()          # api.py warns about its assumed value
    pile = window.pile_page
    pile.layers_table.item(0, 3).setText("")
    assert any("Layer 1: unit weight" in e for e in api.validate_pile_params(pile._build_payload()))
    window.export_project_state()                          # unfinished tables can still be saved


@pytest.mark.parametrize("text", ["10,5 ; 20,3", "10,5,3", "10", "a, b"])
def test_slope_points_with_decimal_commas_are_refused(window, text):
    page = window.slope_page
    page.points_field.setPlainText(f"0, 0\n{text}\n30, 10")
    with pytest.raises(ValueError, match="line 2"):
        page._build_payload()


def test_not_assessed_is_amber_and_counted_separately(window):
    page = window.foundation_page
    page._on_result(api.run_foundation_analysis(CLAY_PAD))
    assert page.result_badge.text() == "NOT ASSESSED" and "#fef3c7" in page.result_badge.styleSheet()
    assert "consolidation" in page.warning_label.text()
    dashboard = window.dashboard_page
    assert dashboard.cards["Foundation"]["completed"] and dashboard.cards["Foundation"]["passes"] is None
    assert "NOT ASSESSED: 1" in dashboard.summary_banner.text()
    assert dashboard.export_project_button.isEnabled()


def test_blank_cohesion_in_a_slope_layer_is_zero():
    """It gave a Python message instead of a result."""
    def run(c, phi=25):
        return api.run_slope_analysis({**SLOPE, "stratigraphy": [dict(gamma=19, phi_k=phi, c_k=c, depth_bottom=4),
                                                                 dict(gamma=19, phi_k=30, c_k=5, depth_bottom="")]})
    blank, zero = run(""), run(0)
    assert blank["ok"] and blank["fos_char"] == zero["fos_char"]
    refused = run(5, phi="")
    assert not refused["ok"] and "Layer 1" in refused["error"] and "friction" in refused["error"]

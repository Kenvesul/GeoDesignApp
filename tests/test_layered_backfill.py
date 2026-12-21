"""Level backfill layers behind a retaining wall."""
from copy import deepcopy
from math import isclose

import pytest

import api
from core import guards
from verification import ec7

WALL = dict(H_wall=5, B_base=3.9, B_toe=.9, t_stem_base=.5, t_stem_top=.5, t_base=.6, surcharge_kpa=10,
            gamma_found=20, phi_k_found=36, c_k_found=0)
SOILS = [(2, 17, 28, 0), (4, 19, 35, 0), (99, 20, 26, 5)]


def layers(rows):
    return [dict(soil_name=f"L{i}", gamma=g, phi_k=phi, c_k=c, depth_bottom=None if z == 99 else z)
            for i, (z, g, phi, c) in enumerate(rows, 1)]


def run(rows=SOILS, **changes):
    return api.run_wall_analysis({**WALL, "backfill_layers": layers(rows), **changes})


@pytest.mark.parametrize("extra", [{}, dict(delta_wall=12), dict(surcharge_kpa=0), dict(c=4)])
def test_equal_layers_give_the_single_soil_result(extra):
    extra = dict(extra)
    c = extra.pop("c", 0)
    one = api.run_wall_analysis({**WALL, "gamma": 19, "phi_k": 32, "c_k": c, **extra})
    split = run([(1.5, 19, 32, c), (3, 19, 32, c), (99, 19, 32, c)], **extra)
    for key in ("comb1", "comb2"):
        for part in ("Pa", "sliding", "overturn", "base_press", "bearing", "passes"):
            assert split[key][part] == one[key][part]
    assert split["equ_overturn"] == one["equ_overturn"] and split["status"] == one["status"]
    for key in ("M_max", "V_max", "design", "diagram"):
        assert split["stem"][key] == one["stem"][key]


@pytest.mark.parametrize("rows, q", [(SOILS, 10), (SOILS, 0), ([(3, 20, 38, 0), (99, 18, 24, 0)], 25),
                                     ([(1, 18, 20, 15), (99, 19, 33, 0)], 5)])
def test_layered_wall_matches_the_independent_strips(rows, q):
    out = run(rows, surcharge_kpa=q)
    assert out["ok"], out
    for key in ("comb1", "comb2"):
        args, options = (5, 3.9, .9, .5, .6, None, None, 0, q, key), dict(phi_found=36, gamma_found=20, layers=rows)
        ref, mine = ec7.wall(*args, **options), out[key]
        assert mine["sliding"]["H_drive"] == pytest.approx(ref["H"], rel=1e-3)
        assert mine["sliding"]["R_slide"] == pytest.approx(ref["R_sliding"], rel=1e-3)
        assert mine["overturn"]["MO"] == pytest.approx(ref["M_overturning"], rel=1e-3)
        assert mine["overturn"]["MR"] == pytest.approx(ref["M_restoring"], rel=1e-3)
        assert mine["bearing"]["utilisation"] == pytest.approx(ec7.worst_wall(*args, **options)["bearing_use"], rel=2e-3)
        assert out["stem"]["design"][key]["M_Ed"] == pytest.approx(ref["stem_M"], rel=1e-3)
        assert out["stem"]["design"][key]["V_Ed"] == pytest.approx(ref["stem_V"], rel=1e-3)


def test_pressure_jumps_at_a_boundary_and_never_pulls():
    out = run([(2, 17, 28, 0), (99, 20, 26, 40)])
    assert out["pressure"][0][0] == 0 and all(p >= 0 for piece in out["pressure"] for p in piece)
    assert not any(piece[0] < 3 < piece[1] for piece in out["pressure"]), "cohesion holds the soil at 3 m"
    stronger = run([(2, 17, 28, 0), (99, 19, 38, 0)])["pressure"]
    assert stronger[1][2] < stronger[0][3]


def test_layers_need_their_own_foundation_soil_and_level_ground():
    for key in ("gamma_found", "phi_k_found"):
        out = run(**{key: ""})
        assert out["ok"] is False and key in out["error"]
    assert "level ground" in run(beta_backfill=5)["error"]


@pytest.mark.parametrize("rows, words", [
    ([(2, 17, 28, 0), (3, 19, 35, 0)], "leave the bottom depth of the last layer blank"),
    ([(99, 17, 28, 0), (99, 19, 35, 0)], "Only the last layer has none"),
    ([(3, 17, 28, 0), (2, 19, 35, 0), (99, 19, 30, 0)], "is not below the layer above"),
    ([(2, 1.7, 28, 0), (99, 19, 35, 0)], "Layer 1: unit weight"),
    ([(2, 17, 28, 0), (99, 19, 0, 0)], "Layer 2: φ = 0"),
])
def test_bad_layers_are_refused(rows, words):
    out = run(rows)
    assert out["ok"] is False and words in out["error"]


def test_layer_limits_apply_to_the_weakest_layer():
    out = run([(2, 18, 20, 0), (99, 19, 40, 0)], delta_wall=20)
    assert out["ok"] is False and "Wall friction" in out["error"]
    clay = run([(2, 18, 34, 0), (99, 19, 0, 60)])
    assert clay["status"] != guards.PASS
    deep = run([(2, 18, 30, 0), (8, 19, 34, 0), (99, 20, 40, 0)])
    assert any("Layer 3 starts below the underside" in w for w in deep["warnings"])
    assert len(deep["backfill_layers"]) == 2


def test_wall_cannot_pass_only_through_cohesion_in_a_layer():
    weak = [(2.5, 18, 26, 0), (99, 19, 26, 20)]
    size = dict(B_base=3.8)
    assert run([(z, g, phi, 0) for z, g, phi, _ in weak], **size)["status"] == guards.FAIL
    out = run(weak, **size)
    assert out["status"] == guards.NOT_ASSESSED and "only because of cohesion" in out["not_assessed"][0]


def test_every_layer_is_in_the_record_and_the_reports(tmp_path):
    from docx import Document
    from pypdf import PdfReader

    out = run()
    lines = " ".join(out["calculation_basis"]["lines"])
    api.export_wall_pdf(out, str(tmp_path / "w.pdf"))
    api.export_wall_docx(out, str(tmp_path / "w.docx"))
    assert api.export_wall_plot_png(out).startswith(b"\x89PNG")
    printed = " ".join(" ".join(p.extract_text() for p in PdfReader(tmp_path / "w.pdf").pages).split())
    word = Document(tmp_path / "w.docx")
    written = " ".join([p.text for p in word.paragraphs] + [c.text for t in word.tables for r in t.rows for c in r.cells])
    for layer in out["backfill_layers"]:
        assert layer["name"] in lines and f"Ka C1/C2={layer['ka_c1']}/{layer['ka_c2']}" in lines
        for text in (printed, written):
            assert f"{layer['name']}: γ / φ'k / c'k" in text and f"{layer['ka_c2']:.4f}" in text
    assert isclose(out["backfill_layers"][-1]["bottom"], 5.6)


# ── Screen and project file ───────────────────────────────────────────────────

@pytest.fixture(scope="module")
def window(qapp):
    from desktop.main_window import MainWindow
    app = MainWindow(qapp)
    yield app
    app.close()


def test_wall_page_sends_layers_and_projects_keep_them(window):
    from desktop import project_file

    page = window.wall_page
    page.preset_combo.setCurrentText("Layered Backfill — 5 m, Fill over Sand")
    payload = page._build_payload()
    assert "gamma" not in payload and [a["soil_name"] for a in payload["backfill_layers"]] == ["Fill", "Sand"]
    assert payload["gamma_found"] == 20
    page._on_result(page._run_request(payload))
    assert page.result_badge.text().startswith(guards.PASS) and "by layer" in page.ka_label.text()

    state = window.export_project_state()
    template = window._project_template
    checked = project_file.validate(deepcopy(state), template)
    assert checked["modules"]["Wall"]["soil_model"] == "layered"
    page.load_state({"soil_model": "homogeneous"})
    assert "backfill_layers" not in page._build_payload()
    page.load_state(checked["modules"]["Wall"])
    assert page._build_payload() == payload

    old = deepcopy(state)
    for key in ("soil_model", "layers"):
        del old["modules"]["Wall"][key]
    assert project_file.validate(old, template)["modules"]["Wall"]["soil_model"] == "homogeneous"
    bad = deepcopy(state)
    bad["modules"]["Wall"]["layers"][0]["gamma"] = 1700
    with pytest.raises(ValueError, match="unit weight"):
        project_file.validate(bad, template)

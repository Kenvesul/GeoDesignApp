"""Cantilever sheet piles: balance, depth rule, limits, page and reports."""
import math

import pytest

import api
from core import guards
from core.sheet_pile_analysis import _net_pressure, _solve_cantilever
from verification import ec7
from verification.reference import rankine_cantilever, wet_cantilever

WALL = dict(h_retained=3, gamma=19, phi_k=36, q=10, prop_type="cantilever")


def run(**changes):
    out = api.run_sheet_pile_analysis({**WALL, **changes})
    assert out["ok"], out["errors"]
    return out


def test_dry_wall_without_surcharge_matches_the_closed_form():
    """Ka (h + d)^3 = Kp d^3 about O, and zero shear where Ka (h + d)^2 = Kp d^2."""
    out = run(q=0, overdig=0)
    for key, factor, g in (("comb1", 1, 1.35), ("comb2", 1.25, 1)):
        ka = ec7.rankine(ec7.design_phi(36, factor))
        d0, zero = 3/(ka**(-2/3) - 1), 3/(1/ka - 1)
        c = out[key]
        assert c["d0"] == pytest.approx(d0, abs=1e-4)
        assert c["d_min"] == pytest.approx(1.2*d0, abs=1e-4)
        assert c["z_Mmax"] == pytest.approx(3 + zero, abs=1e-4)
        assert c["M_max"] == pytest.approx(g*19/6*(ka*(3 + zero)**3 - zero**3/ka), abs=1e-3)
        assert c["R_toe"] == pytest.approx(g*19/2*(d0**2/ka - ka*(3 + d0)**2), abs=1e-3)
        assert c["T_k"] == 0


@pytest.mark.parametrize("phi", (22, 30, 38, 44))
@pytest.mark.parametrize("q,water", ((0, None), (60, None), (10, 0), (10, 1.5)))
def test_depth_covers_the_solution_with_both_equilibrium_conditions(phi, q, water):
    out = run(phi_k=phi, q=q, z_w=water)
    for key, factor, g, gq in (("comb1", 1, 1.35, 1.5), ("comb2", 1.25, 1, 1.3)):
        args, c = (3, 19, ec7.design_phi(phi, factor), q, water, g, gq, .3), out[key]
        ref = rankine_cantilever(*args)
        largest = ref["M_max"]
        if water is not None:
            ref, largest = wet_cantilever(*args)
        assert (c["d_min"], c["M_max"]) == pytest.approx((ref["d_min"], largest), rel=1e-4)
        assert ref["full_depth"] < c["d0"] + c["d_extra"] < 1.14*ref["full_depth"]


def test_added_length_grows_when_twenty_percent_cannot_supply_the_force():
    load = _net_pressure(.3, 3.3, 20, 0, None, 4, 9.81, 1, 1)
    weak = _net_pressure(.6, .3, 20, 0, None, 4, 9.81, 1, 1)
    pivot, extra, reaction, *_ = _solve_cantilever(load, weak, 4)
    assert extra > .2*(pivot - 4)
    assert weak.force_above(pivot + extra) - weak.force_above(pivot) == pytest.approx(reaction, rel=1e-6)


def test_overdig_uses_the_whole_height_and_prop_is_absent():
    out = run()
    assert out["wall"]["overdig"] == pytest.approx(.3) and out["wall"]["z_prop"] is None
    assert run(h_retained=5.5)["wall"]["overdig"] == .5
    assert out["T_design"] == 0 and out["prop_combination"] is None
    assert out["governing"] == "DA1-C2" and out["d_design"] == out["comb2"]["d_min"]
    assert api.run_sheet_pile_analysis({**WALL, "prop_type": "propped_top"})["d_design"] < out["d_design"]


def test_status_and_warnings():
    assert run()["status"] == guards.PASS
    assert any("movement" in w for w in run()["warnings"])
    tall = run(h_retained=6.5)
    assert tall["status"] == guards.NOT_ASSESSED and "governed by movement" in tall["not_assessed"][0]
    deep = api.run_sheet_pile_analysis({**WALL, "h_retained": 6, "phi_k": 5})
    assert not deep["ok"] and "50 m" in deep["error"]


def test_page_and_reports(qtbot, tmp_path):
    from docx import Document
    from pypdf import PdfReader
    from desktop.pages.sheet_pile_page import SHEET_PILE_PRESETS, SheetPilePage

    page = SheetPilePage()
    qtbot.addWidget(page)
    page.load_state({**SHEET_PILE_PRESETS["Propped 1.2 m Below Crest (Custom Prop Depth)"]})
    assert page.fields["z_prop"].isEnabled()
    page.choices["prop_type"].setCurrentIndex(page.choices["prop_type"].findData("cantilever"))
    assert not page.fields["z_prop"].isEnabled() and page.fields["z_prop"].text() == "-4.8"
    payload = page._build_payload()
    assert payload["z_prop"] is None and api.validate_sheet_pile_params(payload) == []

    page.load_state(next(v for k, v in SHEET_PILE_PRESETS.items() if k.startswith("Cantilever")))
    result = page._run_request(page._build_payload())
    page._on_result(result)
    assert page.values["prop"].text() == "none, cantilever" and "below top" in page.values["moment"].text()
    assert page.results_table.item(0, 4).text() == "no prop"
    assert page.result_badge.text().startswith(guards.PASS)

    api.export_pdf(result, str(tmp_path / "r.pdf"))
    api.export_docx(result, str(tmp_path / "r.docx"))
    printed = " ".join(" ".join(p.extract_text() for p in PdfReader(tmp_path / "r.pdf").pages).split())
    word = Document(tmp_path / "r.docx")
    written = " ".join([p.text for p in word.paragraphs] + [c.text for t in word.tables for r in t.rows for c in r.cells])
    for text in ("cantilever, no prop", str(result["comb2"]["d0"]), "top of wall", "simplified fixed-earth"):
        assert text in printed and text in written, text
    assert "Prop force" not in printed and not math.isnan(result["d_design"])

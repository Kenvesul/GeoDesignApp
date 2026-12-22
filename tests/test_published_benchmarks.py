"""Published worked examples, and the gaps in the app that comparing with them brought out."""
import re

import pytest

import api
from core import guards
from verification import benchmarks, ec7

PILE = dict(pile_type="driven", diameter=.45, length=12.2, Gk=600, Qk=300,
            layers=[dict(soil_type="clay", thickness=12.2, gamma=20, phi_k=0, c_k=270, alpha=.4)])
SLOPE = dict(slope_points=[[0, 10], [12, 10], [28, 0], [40, 0]], gamma=20, phi_k=28, c_k=10,
             surcharge_kpa=35, surcharge_x_start=4, surcharge_x_end=12)
WALL = dict(gamma=19, phi_k=32, H_wall=5, B_base=4.5, B_toe=1, t_stem_base=.4, t_base=.5, surcharge_kpa=10)


@pytest.fixture(scope="module")
def data():
    return list(benchmarks.rows())


def test_every_published_value_is_reproduced_or_explained(data):
    assert len(data) == 113 and len({r.case for r in data}) == 42
    assert [f"{r.case}, {r.quantity}: {p}" for r in data for p in r.problems] == []


def test_less_cautious_values_are_known(data):
    """A new entry here needs an engineering decision, not only a longer list."""
    assert {(r.case, r.run, r.quantity) for r in data if r.side == "less safe"} == {
        ("Orr Example 1, immediate settlement", "screen", "settlement, mm"),
        ("JRC A.4, T-shaped wall", "engine", "C1 bearing utilisation"),
        ("JRC A.4, T-shaped wall", "screen", "C1 bearing utilisation"),
        ("Pockoski and Duncan 2000, slope 1", "screen", "Ordinary factor"),
        ("Pockoski and Duncan 2000, slope 2, dry crack", "screen", "Ordinary factor"),
        ("Greco 1996, layered slope", "screen", "Bishop factor"),
    }


def test_validation_page_matches_the_code(data):
    def split(text):
        """Text with every number replaced, and the numbers. The last digit may differ between platforms."""
        number = r"(?<![\w.#=-])[+-]?\d+(?:\.\d+)?(?!\w)"
        return re.sub(number, "N", text), [float(n) for n in re.findall(number, text)]

    page = benchmarks.DOCUMENT.read_text(encoding="utf-8")
    (text, numbers), (expected, values) = split(page), split(benchmarks.document(data))
    hint = "Run: python -m verification.benchmarks --write"
    assert text == expected, hint
    assert numbers == pytest.approx(values, rel=.002, abs=.11), hint


def test_disagreement_is_reported():
    row = benchmarks.Row("M", "case", "link", "screen", "x", published=10, reading=10, app=10, independent=10,
                         cautious="high")
    assert row.problems == [] and row.side == "same"
    assert "source's assumptions give" in row._replace(reading=11).problems[0]
    assert "independent check" in row._replace(independent=11).problems[0]
    assert "no stated reason" in row._replace(app=12, independent=12).problems[0]
    assert row._replace(app=12).side == "safer" and row._replace(app=8).side == "less safe"


# ── Pile model factor (EN 1997-1, 7.6.2.3(8)) ─────────────────────────────────

def test_model_factor_divides_base_and_shaft_resistance():
    plain, factored = (api.run_pile_analysis(dict(PILE, model_factor=m)) for m in (1, 1.75))
    for key in ("comb1", "comb2"):
        for part in ("R_b_d", "R_s_d", "R_c_d"):
            assert factored[key][part] == pytest.approx(plain[key][part]/1.75, abs=.01)
        assert factored[key]["F_c_d"] == plain[key]["F_c_d"]
    assert factored["R_c_k"] == plain["R_c_k"] and factored["model_factor"] == 1.75


def test_pile_cannot_pass_without_a_stated_model_factor():
    for blank in ({}, {"model_factor": None}, {"model_factor": ""}):
        out = api.run_pile_analysis({**PILE, **blank})
        assert out["status"] == guards.NOT_ASSESSED and out["passes"] is None and out["model_factor"] is None
        assert "National Annex" in out["not_assessed"][0]
    assert api.run_pile_analysis(dict(PILE, model_factor=1))["status"] == guards.PASS
    assert api.run_pile_analysis(dict(PILE, Gk=6000))["status"] == guards.FAIL


@pytest.mark.parametrize("value", [.9, 0, -1.5, 4, "abc"])
def test_impossible_model_factor_is_refused(value):
    out = api.run_pile_analysis(dict(PILE, model_factor=value))
    assert out["ok"] is False and "Model factor" in out["error"]


# ── Surcharge on slopes in Combination 2 (γQ = 1.3) ───────────────────────────

def test_variable_surcharge_is_factored_only_in_combination_2():
    variable, permanent = (api.run_slope_analysis(dict(SLOPE, surcharge_type=t)) for t in ("variable", "permanent"))
    heavier = api.run_slope_analysis(dict(SLOPE, surcharge_type="permanent", surcharge_kpa=35*1.3))
    assert api.run_slope_analysis(SLOPE)["comb2"] == variable["comb2"] == heavier["comb2"]
    assert variable["comb2"]["fos_d"] < permanent["comb2"]["fos_d"]
    for key in ("fos_char", "fos_spencer", "comb1"):
        assert variable[key] == permanent[key]
    assert any("variable: multiplied by 1.3" in w for w in variable["warnings"])


def test_result_from_an_older_version_is_not_described_as_factored():
    out = api.run_slope_analysis(dict(SLOPE, surcharge_type=None))
    line, = (s for s in api.slope_check_lines(out) if s.startswith("Surcharge"))
    assert "variable (factor 1.3" in line
    del out["surcharge"]["surcharge_type"]
    line, = (s for s in api.slope_check_lines(out) if s.startswith("Surcharge"))
    assert "not factored" in line and "older result" in line


def test_surcharge_type_is_checked_and_helpful_loads_are_flagged():
    assert "surcharge_type" in api.run_slope_analysis(dict(SLOPE, surcharge_type="live"))["error"]
    toe = api.run_slope_analysis(dict(SLOPE, surcharge_x_start=30, surcharge_x_end=38))
    assert any("lower part of the slope" in w for w in toe["warnings"])
    assert not any("lower part of the slope" in w for w in api.run_slope_analysis(SLOPE)["warnings"])


# ── Factored stem moment and shear ────────────────────────────────────────────

@pytest.mark.parametrize("extra", [{}, dict(beta_backfill=12, delta_wall=12), dict(surcharge_kpa=0)])
def test_stem_design_actions_match_the_independent_wall(extra):
    out = api.run_wall_analysis({**WALL, **extra})
    p = {**WALL, "beta_backfill": 0, **extra}
    for key, design in out["stem"]["design"].items():
        ref = ec7.wall(5, 4.5, 1, .4, .5, 19, 32, p["beta_backfill"], p["surcharge_kpa"], key,
                       phi_found=32, gamma_found=19)
        assert design["M_Ed"] == pytest.approx(ref["stem_M"], abs=.02)
        assert design["V_Ed"] == pytest.approx(ref["stem_V"], abs=.02)


def test_new_values_reach_the_reports(tmp_path):
    from docx import Document
    from pypdf import PdfReader

    pile = api.run_pile_analysis(dict(PILE, model_factor=1.75))
    wall = api.run_wall_analysis(WALL)
    slope = api.run_slope_analysis(dict(SLOPE, surcharge_type="permanent"))
    moment = f"{wall['stem']['design']['comb2']['M_Ed']}"
    for result, pdf, docx, wanted in (
            (pile, api.export_pile_pdf, api.export_pile_docx, ("Model factor on resistance", "1.75")),
            (wall, api.export_wall_pdf, api.export_wall_docx, ("factored design actions", moment)),
            (slope, api.export_pdf, api.export_docx, ("permanent (factor 1.0 in Combination 2)",))):
        pdf(result, str(tmp_path / "r.pdf"))
        docx(result, str(tmp_path / "r.docx"))
        printed = " ".join(" ".join(p.extract_text() for p in PdfReader(tmp_path / "r.pdf").pages).split())
        word = Document(tmp_path / "r.docx")
        written = " ".join([p.text for p in word.paragraphs]
                           + [c.text for t in word.tables for r in t.rows for c in r.cells])
        for text in wanted:
            assert text in printed and text in written, text

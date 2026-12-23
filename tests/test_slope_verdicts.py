"""A slope result is PASS only if every check run is met, on the screen and in every report.

See docs/ENGINEERING_CORRECTIONS.md, "Slope verdicts". Every correction has a test that failed before it.
"""
from pathlib import Path

import pytest

import api
from core import guards

GRID = dict(n_cx=14, n_cy=14, n_r=8, num_slices=24)
CLAY = dict(gamma=18, phi_k=0, c_k=30, slope_points=[[0, 0], [10, 0], [20, 8], [30, 8]], model_floor=0, **GRID)
LOADED = dict(gamma=19, phi_k=26, c_k=12.5, slope_points=[[0, 0], [10, 0], [20, 6], [30, 6]], surcharge_kpa=100,
              surcharge_type="variable", **GRID)
SHAKEN = dict(gamma=19, phi_k=33, c_k=5, slope_points=[[0, 0], [10, 0], [20, 5], [30, 5]], tbdy2018_enabled=True,
              SDS=1.5, FS=1.2, ground_class="ZD", kh=.4, kv=.2, **GRID)
QUAKE = dict(gamma=19, phi_k=14, c_k=24, slope_points=[[0, 0], [10, 0], [20, 8], [32, 8]], tbdy2018_enabled=True,
             SDS=1.1, FS=1.2, ground_class="ZD", kh=.22, **GRID)
DRY = dict(gamma=19, phi_k=35, c_k=0, slope_points=[[0, 0], [6, 0], [12, 3], [18, 3]], **GRID)
GREEN, RED = "SATISFACTORY — PASS", "UNSATISFACTORY — FAIL"


def run(params, **changes):
    out = api.run_slope_analysis({**params, **changes})
    assert out["ok"], out["errors"]
    return out


@pytest.fixture(scope="module")
def shaken():
    return run(SHAKEN)


def report_texts(result, folder):
    from docx import Document
    from pypdf import PdfReader

    files = [folder / name for name in ("slope.pdf", "slope.docx", "project.pdf")]
    api.export_pdf(result, str(files[0]))
    api.export_docx(result, str(files[1]))
    api.export_project_pdf([result], str(files[2]))
    doc = Document(str(files[1]))
    texts = {name.name: " ".join(" ".join(p.extract_text() or "" for p in PdfReader(str(name)).pages).split())
             for name in (files[0], files[2])}
    texts["slope.docx"] = " ".join(p.text for p in doc.paragraphs)
    return texts


# ── The status counts the Eurocode 7 combinations ────────────────────────────

@pytest.mark.parametrize("params, c2", [(CLAY, .9778), (LOADED, .9685)])
def test_failed_combination_fails_the_slope(params, c2):
    out = run(params)
    assert out["fos_char"] >= 1.30 and out["static_bishop_passes"]      # only Combination 2 is not met
    assert out["comb2"]["fos_d"] == pytest.approx(c2, abs=.0005)
    assert out["passes"] is False and out["status"] == guards.FAIL
    assert out["governing"]["method"] == "ec7_da1" and out["governing"]["passes"] is False
    assert any("Numerical status: FAIL" in line for line in out["calculation_basis"]["lines"])
    assert api.slope_checks_not_met(out) == [f"DA1-C2: FoS {out['comb2']['fos_d']:.4f}, needs 1.00"]


def test_undrained_clay_factor_by_hand():
    # With phi = 0 the factor is proportional to cu, so C2 is the characteristic factor over 1.40
    out = run(CLAY)
    assert out["comb2"]["fos_d"] == pytest.approx(out["fos_char"]/1.4, abs=.0002)


# ── Reports show the result of all checks ────────────────────────────────────

def test_earthquake_failure_is_never_stamped_pass(shaken, tmp_path):
    assert shaken["status"] == guards.FAIL and shaken["ec7_da_passes"]    # static and DA1 checks are met
    fos = shaken["methods"]["seismic_bishop_tbdy2018"]["fos"]
    assert fos < 1
    for name, text in report_texts(shaken, tmp_path).items():
        assert GREEN not in text, name
        assert RED in text, name
        assert f"Not met: Pseudo-static Bishop circular: FoS {fos:.4f}, needs 1.10" in text, name


def test_reports_still_stamp_a_slope_that_meets_every_check(tmp_path):
    out = run(DRY)
    assert out["status"] == guards.PASS and api.slope_checks_not_met(out) == []
    for name, text in report_texts(out, tmp_path).items():
        assert GREEN in text and RED not in text and "Not met:" not in text, name


def test_project_cover_names_a_failed_slope(shaken, tmp_path):
    from pypdf import PdfReader

    api.export_project_pdf([shaken], str(tmp_path / "p.pdf"))
    cover = PdfReader(str(tmp_path / "p.pdf")).pages[0].extract_text()
    assert guards.FAIL in cover and "See separate checks" not in cover


def test_results_of_the_earlier_rule_cannot_be_exported(shaken, tmp_path):
    with pytest.raises(ValueError, match="superseded"):
        api.export_pdf({**shaken, "engine_revision": "signed-bishop-2"}, str(tmp_path / "old.pdf"))


# ── Earthquake: half of kh acts vertically (TBDY 2018, 16.13.9) ──────────────

@pytest.mark.parametrize("kv", [0, None, "", .01])
def test_missing_vertical_part_withholds_a_pass(kv):
    out = run(QUAKE, kv=kv)
    assert out["methods"]["seismic_bishop_tbdy2018"]["passes"]            # the number alone would pass
    assert out["status"] == guards.NOT_ASSESSED and out["passes"] is None
    assert any("Enter kv = 0.11" in reason for reason in out["not_assessed"])


def test_half_of_kh_is_checked_and_can_fail_or_pass():
    assert run(QUAKE, kv=.11)["status"] == guards.FAIL
    assert run(QUAKE, kv=.11, c_k=30)["status"] == guards.PASS
    assert run(QUAKE, kh=.1234, kv=.0617, c_k=30)["status"] == guards.PASS   # rounded entry
    assert run(QUAKE, kv=0, tbdy2018_enabled=False, kh=0)["status"] == guards.PASS


def test_screen_starts_with_half_of_kh(qapp):
    from desktop.pages.slope_page import SLOPE_PRESETS, SlopePage

    page = SlopePage()
    assert float(page.fields["kv"].text()) == pytest.approx(float(page.fields["kh"].text())/2)
    for name, preset in SLOPE_PRESETS.items():
        if preset["tbdy2018_enabled"]:
            assert preset["kv"] == pytest.approx(preset["kh"]/2), name


# ── Screen ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("params, badge, state", [
    (CLAY, "FAIL ✗", ("FAIL", False)),
    (dict(QUAKE, kv=0), "NOT ASSESSED", ("NOT ASSESSED", None)),
    (DRY, "Calculated", ("Calculated", None)),
    (dict(LOADED, surcharge_kpa=10), "Review checks", ("Review checks", None)),
])
def test_badge_separates_failed_and_met_checks(qapp, params, badge, state):
    from desktop.pages.slope_page import SlopePage

    states = []
    page = SlopePage(lambda _, s: states.append(s))
    out = run(params)
    page._on_result(out)
    assert page.result_badge.text() == badge
    assert (states[-1]["status"], states[-1]["passes"]) == state
    assert ("Not met: DA1-C2" in page.warning_label.text()) == (params is CLAY)


# ── Student handout ──────────────────────────────────────────────────────────

def test_handout_matches_the_app():
    text = (Path(__file__).parent.parent / "docs" / "STUDENT_VERIFICATION.md").read_text(encoding="utf-8")
    out = run(DRY, phi_k=26.4)
    for value in (out["fos_char"], out["fos_char_circular"], out["comb2"]["fos_d"]):
        assert f"{value:.4f}" in text
    assert "still meets its app threshold" not in text and not out["static_bishop_passes"]

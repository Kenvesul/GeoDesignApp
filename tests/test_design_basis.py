"""Synthetic TR project overrides exercise wiring, NOT official national values."""
import json
import math
from concurrent.futures import ThreadPoolExecutor

from docx import Document
from pypdf import PdfReader
import pytest

import api


FOOTING = dict(B=2, L=3, Df=1, gamma=18, phi_k=30, c_k=5, Gk=300, Qk=100, Hk=10)
WALL = dict(H_wall=4, B_base=4.5, B_toe=1, gamma=18, phi_k=30, c_k=0, surcharge_kpa=10)
SHEET = dict(h_retained=6, phi_k=32, gamma=19, q=10, z_w=2)
PILE = dict(pile_type="driven", diameter=.6, length=15, Gk=800, Qk=300, model_factor=1.25,
            layers=[dict(thickness=15, gamma=20, soil_type="sand", phi_k=35, c_k=0)])
SLOPE = dict(slope_points=[[0, 0], [10, 0], [30, 10], [45, 10]], gamma=19, phi_k=25,
             c_k=8, surcharge_kpa=10, tbdy2018_enabled=True, SDS=.9, FS=1.2, ground_class="ZC", kh=.15)
CASES = {
    "foundation": (FOOTING, "6.5.2", "Vd/Rd"),
    "pile": (PILE, "7.6.2.3", "Fcd/Rcd"),
    "sheet_pile": (SHEET, "9.3.2.2", "pnet"),
    "wall": (WALL, "2.4.7.2", "MR/MO"),
    "slope": (SLOPE, "11.5", "sum R / sum D"),
}


def profile(**factors):
    basis = api.get_design_basis()
    basis.update(jurisdiction="TR", name="Test <site> & review", edition="test-01",
                 source="Synthetic Table X")
    basis["factors"].update(a1_g=1.42, a1_q=1.65, a2_q=1.53, m2_phi=1.4,
                            m2_c=1.6, m2_cu=1.45, equ_g_fav=.88, equ_g_unfav=1.15, equ_q=1.55)
    basis["factors"].update(factors)
    return basis


def run(kind, annex=None, **changes):
    params = {**CASES[kind][0], **changes, "national_annex": annex}
    result = getattr(api, f"run_{kind}_analysis")(params)
    assert result["ok"], result.get("error")
    return result


@pytest.mark.parametrize("bad", [
    "", [], {}, {"jurisdiction": "TR"}, dict(profile(), source=" "), dict(profile(), edition=""),
    dict(profile(), jurisdiction="UK"), dict(profile(), standard="EN 1997-1:2024"),
    dict(profile(), factors={"a1_g": 1.2}), profile(unknown_factor=1.35),
    profile(a1_q=True), profile(a1_g="1.4"), profile(m2_cu=float("nan")),
    profile(m2_phi=float("inf")), profile(equ_g_fav=1.1), profile(a2_q=130), profile(m2_c=.99),
])
def test_invalid_profile_cannot_silently_use_en(bad):
    params = dict(FOOTING, national_annex=bad)
    errors = api.validate_foundation_params(params)
    assert errors
    failed = api.run_foundation_analysis(params)
    assert not failed["ok"] and failed["errors"] == errors


def test_combination_actions_and_strength_are_isolated_between_projects():
    custom = profile()
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda p: run("foundation", p), [custom, None] * 4))
    for i, r in enumerate(results):
        assert r["comb1"]["Vd"] == (555 if i % 2 else 591)
        assert r["comb2"]["Vd"] == (430 if i % 2 else 453)
        assert r["comb2"]["c_d"] == (4 if i % 2 else 3.125)
    custom["factors"]["m2_phi"] = 2
    assert results[0]["calculation_basis"]["factors"]["m2_phi"] == 1.4
    assert results[0]["comb2"]["phi_d"] == pytest.approx(math.degrees(math.atan(math.tan(math.pi/6)/1.4)))
    assert api.get_design_basis()["factors"]["m2_phi"] == 1.25
    undrained = run("foundation", profile(m2_c=1), phi_k=0, c_k=58)
    assert undrained["comb2"]["c_d"] == 40


def test_wall_guard_uses_selected_phi_and_equ_and_stem_use_project_actions():
    assert not api.validate_wall_params(dict(WALL, beta_backfill=23))
    assert api.validate_wall_params(dict(WALL, beta_backfill=23, national_annex=profile()))
    r = run("wall", profile())
    eq = r["equ_overturn"]
    assert eq["MR_equ"] == pytest.approx(.88 * eq["MR_perm_char"], abs=.02)
    assert eq["MO_equ"] == pytest.approx(1.15 * eq["MO_perm_char"] + 1.55 * eq["MO_var_char"], abs=.02)
    assert r["stem"]["design"]["comb1"]["M_Ed"] == pytest.approx((1.42*18*4**3/6 + 1.65*10*4**2/2)/3, abs=.01)
    assert r["comb2"]["ka"] > run("wall")["comb2"]["ka"]


@pytest.mark.parametrize("kind", ["driven", "bored", "CFA"])
def test_pile_base_shaft_and_model_factors(kind):
    factors = {f"{group}_{component}_{kind.lower()}": value
               for group, component, value in (("r1", "base", 1.12), ("r1", "shaft", 1.21),
                                               ("r4", "base", 1.37), ("r4", "shaft", 1.54))}
    r = run("pile", profile(**factors), pile_type=kind)
    for key, gb, gs, force in (("comb1", 1.12, 1.21, 1631), ("comb2", 1.37, 1.54, 1259)):
        c = r[key]
        assert c["F_c_d"] == force and c["gamma_phi"] == 1
        assert c["R_c_d"] == pytest.approx((r["R_b_k"]/gb + r["R_s_k"]/gs)/1.25, abs=.02)


def test_sheet_pile_rankine_with_selected_strength():
    r = run("sheet_pile", profile())
    phi = math.atan(math.tan(math.radians(32))/1.4)
    assert r["comb2"]["Ka_d"] == pytest.approx((1-math.sin(phi))/(1+math.sin(phi)), abs=1e-6)
    assert r["comb1"]["gamma_G"] == 1.42
    assert r["comb2"]["gamma_Q"] == 1.53
    assert r["d_design"] > run("sheet_pile")["d_design"]


def test_earthquake_is_independent_of_annex_and_not_an_approval():
    r = run("slope", profile())
    default = run("slope")
    assert r["comb2"]["fos_d"] < default["comb2"]["fos_d"]
    assert r["comb1"] == default["comb1"]
    assert r["methods"] == default["methods"]
    assert r["static_min_fos_required"] == 1.30
    tr = r["standards"]["TBDY2018"]
    assert tr["kh"] == .15 and tr["kv"] == 0 and tr["min_fos_required"] == 1.10
    assert tr["compliance_status"] == "NOT ASSESSED" and not tr["vertical_pair_checked"]
    assert "20180318M1-2-1.pdf" in tr["source"]
    assert any("0.5 kh" in s for s in tr["scope_limitations"])
    assert any("surcharge inertia" in s for s in tr["scope_limitations"])
    lines = " ".join(api.slope_check_lines(r))
    assert "factor 1.53 in Combination 2" in lines and "compliance: NOT ASSESSED" in lines
    half = run("slope", profile(), kv=.075, surcharge_type="permanent", SDS=1.1)
    assert half["surcharge_factor_c2"] == 1.0
    assert half["standards"]["TBDY2018"]["kh"] == .15
    assert half["standards"]["TBDY2018"]["vertical_pair_checked"]
    assert not any("0.5 kh" in s for s in half["warnings"])
    assert not run("slope", profile(), tbdy2018_enabled=False, kh=0)["standards"]["TBDY2018"]["enabled"]


def test_settlement_and_pressure_model_are_traceable():
    clay = dict(Cc=.2, Cs=.02, e0=.8, sigma_v0=60, H=2, cv=2)
    r = run("foundation", clay_layers=[clay, dict(clay, H=3, sigma_v0=80, cv=1)])
    layers = r["consolidation_inputs"]
    assert r["s_consolidation_mm"] == pytest.approx(sum(c["s_c_mm"] for c in layers), abs=.005)
    lines = " ".join(r["calculation_basis"]["lines"])
    assert "Layer 2: H=3 m" in lines and "cv=1 m2/year" in lines and "target U=0.95" in lines
    assert "Coulomb active pressure" in " ".join(run("wall", delta_wall=5, beta_backfill=5)["calculation_basis"]["lines"])
    assert "Rankine active pressure" in " ".join(run("wall")["calculation_basis"]["lines"])


def test_layered_strength_and_surcharge_do_not_relabel_a_prior_result():
    layers = [dict(soil_name="Clay", phi_k=0, c_k=58, gamma=19, depth_bottom=3),
              dict(soil_name="Sand", phi_k=30, c_k=0, gamma=20, depth_bottom=None)]
    r = run("slope", profile(m2_c=1), stratigraphy=layers)
    assert r["comb2"]["gamma_c"] == 1.45
    assert r["comb2"]["c_d"] == 40
    assert r["comb2"]["fos_d"] < run("slope", profile(m2_phi=1, m2_cu=1), stratigraphy=layers)["comb2"]["fos_d"]
    assert "factor 1.53" in " ".join(api.slope_check_lines(r))


def read_pdf(path):
    return " ".join(" ".join(page.extract_text() for page in PdfReader(path).pages).split())


@pytest.mark.parametrize("kind", CASES)
def test_both_report_formats_use_recorded_basis(tmp_path, kind):
    p = profile()
    r = json.loads(json.dumps(run(kind, p), allow_nan=False))
    p["source"] = "Changed after calculation"
    assert r["calculation_basis"]["jurisdiction"] == "TR"
    assert r["calculation_basis"]["national_compliance"] == "NOT ASSESSED"
    for ext in ("pdf", "docx"):
        path = tmp_path / f"{kind}.{ext}"
        prefix = "" if kind == "slope" else kind + "_"
        getattr(api, f"export_{prefix}{ext}")(r, str(path))
        text = read_pdf(path) if ext == "pdf" else " ".join(p.text for p in Document(path).paragraphs)
        for token in ("Calculation basis and checks", "GeoDesignApp 3.0", "TR", "Test <site> & review",
                      "test-01", "Synthetic Table X", "National compliance NOT ASSESSED",
                      "Engineer-supplied National Annex", *CASES[kind][1:]):
            assert token in text
        if kind == "slope":
            assert "TBDY 2018 compliance: NOT ASSESSED" in text
            assert "factor 1.53" in text and "16.13.9" in text
        else:
            assert "1.42/1.65" in text
        assert "Changed after calculation" not in text


def test_combined_report_preserves_each_result_basis(tmp_path):
    path = tmp_path / "project.pdf"
    results = [run(k, profile()) for k in CASES]
    api.export_project_pdf(results, str(path))
    text = read_pdf(path)
    for heading in ("Foundation Bearing Capacity", "Retaining Wall", "Sheet Pile", "Slope Stability",
                    "Axial Pile Capacity"):
        assert f"GeoDesignApp: {heading}" in text
    assert "T\u00fcrkiye (TR)" in text
    assert text.count("Synthetic Table X") == len(CASES)
    assert "Render Error" not in text


def test_annex_dialog_project_roundtrip_and_invalidation():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from desktop.annex_dialog import AnnexDialog
    from desktop.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow(app)
    window.load_sample_project()
    dialog = AnnexDialog(parent=window)
    dialog.selection.setCurrentIndex(dialog.selection.findData("TR"))
    assert not dialog.values["a1_q"].text()
    custom = profile()
    for key, field in dialog.fields.items():
        field.setText(custom[key])
    for key, field in dialog.values.items():
        field.setText(str(custom["factors"][key]).replace(".", ","))
    dialog.confirm.setChecked(True)
    dialog.accept()
    assert dialog.profile == custom
    window._set_annex(dialog.profile)
    project = json.loads(json.dumps(window.export_project_state()))
    assert project["national_annex"] == custom
    for page in window._pages.values():
        assert page._build_payload()["national_annex"] == custom
    window.foundation_page.last_result = run("foundation", custom)
    old = dict(project)
    del old["national_annex"]
    window.load_project_state(old)
    assert window.foundation_page.last_result is None
    assert "national_annex" not in window.foundation_page._build_payload()
    window.load_project_state(project)
    assert window.slope_page._build_payload()["national_annex"] == custom
    with pytest.raises(ValueError):
        window.load_project_state(dict(project, national_annex={}))
    assert window.export_project_state()["national_annex"] == custom
    window.new_project()
    assert window.export_project_state()["national_annex"] is None
    window.close()

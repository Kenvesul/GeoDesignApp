"""Seven findings that made results look safer than they are. Every correction has a test that failed before it.

See docs/ENGINEERING_CORRECTIONS.md, "Corrections after the December audit".
"""
import math
from copy import deepcopy

import pytest

import api
from core import guards
from core.noncircular import search_noncircular
from models.geometry import SlopeGeometry
from models.soil import Soil
from verification import ec7, flow, reference

PAD = dict(B=2, L=2, Df=1, gamma=18, phi_k=35, Gk=500)
WALL = dict(gamma=19, phi_k=34, H_wall=6, B_base=4, B_toe=.9, t_stem_base=.4, t_stem_top=.4, t_base=.5, surcharge_kpa=10)
RIBS = dict(wall_type="counterfort", counterfort_spacing=3, counterfort_thickness=.4)
WET = dict(h_retained=6, gamma=16.5, phi_k=38, z_w=0, z_prop=-2.5, excavation_width=80)
QUAKE = dict(tbdy2018_enabled=True, SDS=.8, FS=1.2, ground_class="ZC", kh=.15, kv=.075)
BANK = [(0, 10), (20, 10), (40, 0), (60, 0)]


def ok(run, params, **changes):
    out = run({**params, **changes})
    assert out["ok"], out["errors"]
    return out


def footing(**changes):
    return ok(api.run_foundation_analysis, PAD, **changes)


def wall(**changes):
    return ok(api.run_wall_analysis, WALL, **changes)


def sheet(**changes):
    return ok(api.run_sheet_pile_analysis, WET, **changes)


# ── 1. Footing loaded off centre along L ──────────────────────────────────────

@pytest.mark.parametrize("soil", (dict(phi_k=35), dict(phi_k=30, c_k=10), dict(phi_k=0, c_k=50)))
def test_square_footing_does_not_know_which_side_is_called_b(soil):
    along_b, along_l = footing(**soil, e_B=.8), footing(**soil, e_L=.8)
    for key in ("comb1", "comb2"):
        for part in ("Rd", "utilisation"):
            assert along_l[key][part] == along_b[key][part]
        assert (along_l[key]["B_eff"], along_l[key]["L_eff"]) == (along_b[key]["L_eff"], along_b[key]["B_eff"])


def test_resistance_uses_the_shorter_effective_side():
    out = footing(L=3, e_L=.9)
    assert (out["comb2"]["B_eff"], out["comb2"]["L_eff"]) == (2.0, 1.2)
    phi = ec7.design_phi(35, 1.25)
    assert out["comb2"]["Rd"] == pytest.approx(2.4*ec7.bearing(1.2, 2, 18, 18, phi), rel=1e-4)


# ── 2. Footing with a horizontal load ─────────────────────────────────────────

def test_overturning_moment_of_the_horizontal_load():
    blank, base, high = (footing(L=3, Hk=60, Hk_height=z) for z in ("", 0, 1.5))
    assert blank["status"] == guards.NOT_ASSESSED and "height" in blank["not_assessed"][0]
    assert base["status"] == high["status"] == guards.PASS
    assert high["comb2"]["e_B"] == pytest.approx(1.3*60*1.5/500, abs=1e-3)
    assert high["comb2"]["utilisation"] > base["comb2"]["utilisation"] == blank["comb2"]["utilisation"]
    tipped = footing(L=3, Hk=60, Hk_height=8)
    assert tipped["status"] == guards.FAIL and any("outside the footing" in w for w in tipped["warnings"])
    assert footing(Hk=0)["status"] == guards.PASS


# ── 3 and 4. Counterforts and wall friction ───────────────────────────────────

def test_ribs_replace_soil_and_do_not_add_to_it():
    plain, ribbed = wall(), wall(**RIBS)
    heel, share = 4 - .9 - .4, .4/3
    extra = (24 - 19)*share*heel*6/2*(1.3 + heel/3)
    for key in ("comb1", "comb2"):
        assert ribbed[key]["overturn"]["MR"] - plain[key]["overturn"]["MR"] == pytest.approx(extra, abs=.01)
    assert not api.run_wall_analysis({**WALL, **RIBS, "counterfort_thickness": 1.6, "counterfort_spacing": 1.5})["ok"]


def test_friction_on_a_wall_with_a_heel_follows_the_ground_slope():
    level, rough = wall(), wall(delta_wall=20)
    assert rough["comb2"] == level["comb2"] and rough["plane_friction"] == 0
    assert any("δ" in w for w in rough["warnings"])
    slope = wall(beta_backfill=10, delta_wall=20)
    assert slope["plane_friction"] == 10 and slope["comb2"] == wall(beta_backfill=10, delta_wall=10)["comb2"]
    no_heel = dict(H_wall=3, B_base=2.5, B_toe=2, t_stem_base=.5)
    assert wall(**no_heel, delta_wall=20)["comb2"]["Pa"] < wall(**no_heel)["comb2"]["Pa"]


def test_soil_in_front_counts_only_if_entered():
    blank, covered = wall(), wall(cover_front=.8)
    assert blank["wall"]["cover_front"] == 0
    assert covered["comb2"]["bearing"]["utilisation"] < blank["comb2"]["bearing"]["utilisation"]
    assert any("cover" in w.lower() for w in blank["warnings"] + covered["warnings"])


def test_equ_overturning_uses_reduced_strength():
    out, ref = wall()["equ_overturn"], ec7.wall_equ(6, 4, .9, .4, .5, 19, 34, 0, 10)
    assert (out["MO_equ"], out["MR_equ"]) == pytest.approx((ref["M_overturning"], ref["M_restoring"]), abs=.01)
    characteristic = 1.1*19*ec7.rankine(34)*6.5**3/6 + 1.5*10*ec7.rankine(34)*6.5**2/2
    assert out["MO_equ"] > 1.2*characteristic


# ── 5. Water around a sheet pile ──────────────────────────────────────────────

def test_heave_and_seepage_set_the_depth():
    out = sheet()
    head, d = 6 + .25, out["d_design"] - .25
    assert out["heave"]["utilisation"] == pytest.approx(1.35*9.81*head/2/(.9*(16.5 - 9.81)*d), abs=1e-4)
    assert out["d_design"] > 6.93 * 1.2                    # the depth reported before, from still water alone
    assert out["comb2"]["water_case"] == "seepage" and out["status"] == guards.PASS
    for key, factor, g, gq in (("comb1", 1, 1.35, 1.5), ("comb2", 1.25, 1, 1.3)):
        ref = reference.wet_sheet(6, 16.5, ec7.design_phi(38, factor), 3.5, water=0, g_g=g, g_q=gq, overdig=.25)
        assert (out[key]["d_min"], out[key]["T_k"], out[key]["M_max"]) == pytest.approx(
            (ref["d_min"], ref["T_k"], ref["M_max"]), rel=1e-5)
    light = sheet(gamma=14, phi_k=44, z_prop=-2.4, overdig=0)
    assert light["governing_combination"] == "HYD heave" and light["heave"]["utilisation"] == 1
    assert light["d_design"] == pytest.approx(reference.heave_depth(14, 6), abs=1e-4)
    assert light["d_design"] > light["comb2"]["d_min"]


def test_wet_excavation_needs_a_width():
    assert sheet(excavation_width="")["status"] == guards.NOT_ASSESSED
    narrow = sheet(excavation_width=20)
    assert narrow["status"] == guards.NOT_ASSESSED and "narrower" in narrow["not_assessed"][0]
    dry = sheet(z_w="", excavation_width="")
    assert dry["status"] == guards.PASS and dry["heave"] is None and dry["comb1"]["water_case"] is None


def test_half_the_head_is_a_cautious_value_in_a_wide_excavation():
    exact = [math.asin(z)/math.pi for z in (.25, .5, .75)]    # one wall in deep uniform soil
    heads, _ = flow.front_heads(0, 16, 3)
    assert [heads[i] for i in (5, 10, 15)] == pytest.approx(exact, abs=.03)
    assert flow.front_heads(1, 4, 3)[1] < .5 < flow.front_heads(1, 1, 3)[1]


# ── 6. Both vertical earthquake directions ────────────────────────────────────

@pytest.mark.parametrize("phi, c, governs", ((10, 30, "downward"), (30, 5, "upward")))
def test_lower_vertical_direction_governs(phi, c, governs):
    out = ok(api.run_slope_analysis, dict(QUAKE, slope_points=BANK, gamma=19, phi_k=phi, c_k=c, num_slices=40))
    method, record = out["methods"]["seismic_bishop_tbdy2018"], out["standards"]["TBDY2018"]
    found = method["fos_by_direction"]
    assert method["vertical_direction"] == governs and method["fos"] == min(found.values()) == found[governs]
    assert record["vertical_pair_checked"] and record["fos"] == method["fos"]
    k, sign = method["critical_circle"], 1 if governs == "upward" else -1
    check = reference.trial(BANK, (k["cx"], k["cy"], k["r"]), (19, phi, c), 400, span=k["span"], kh=.15,
                            kv=sign*.075, centroid=True)
    assert method["fos"] == pytest.approx(check, rel=.002)
    assert f"Governing: {governs}" in " ".join(out["calculation_basis"]["lines"])


# ── 7. Non-circular surfaces in deep clay ─────────────────────────────────────

def test_deep_clay_does_not_depend_on_the_number_of_slices():
    ground, clay = SlopeGeometry([(0, 10), (30, 10), (50, 0), (90, 0)]), Soil("clay", 18, 0, 40)
    found = [search_noncircular(ground, clay, model_floor=-40, num_slices=n) for n in (40, 80, 120)]
    assert all(f is not None and f.stable for f in found)
    values = [f.fos for f in found]
    assert max(values)/min(values) < 1.005
    assert 40*4/(18*10) < min(values) < 40*5.53/(18*10)       # below the exact value for infinite depth, never above


def test_unstable_factor_withholds_a_pass(monkeypatch):
    from core import noncircular
    monkeypatch.setattr(noncircular, "STABLE", -1)
    out = ok(api.run_slope_analysis, dict(slope_points=BANK, gamma=19, phi_k=30, c_k=20, noncircular=True))
    assert out["status"] == guards.NOT_ASSESSED and any("slices is doubled" in " ".join(r.split()) for r in out["not_assessed"])


# ── Projects saved before these inputs existed ────────────────────────────────

def test_older_annex_gets_the_new_factors_and_a_message(qapp):
    from desktop import project_file
    from desktop.main_window import MainWindow

    window = MainWindow(qapp)
    state = window.export_project_state()
    profile = deepcopy(api.get_design_basis())
    profile.update(jurisdiction="TR", name="Project", edition="1", source="Test")
    profile["factors"].update(m2_phi=1.3)
    state["national_annex"] = profile
    for key in ("equ_phi", "hyd_g_dst", "hyd_g_stb"):
        del profile["factors"][key]
    del state["modules"]["Wall"]["cover_front"], state["modules"]["Foundation"]["Hk_height"]
    del state["modules"]["Sheet Pile"]["excavation_width"]
    assert project_file.missing_factors(state) == dict(equ_phi=1.25, hyd_g_dst=1.35, hyd_g_stb=.9)
    window.load_project_state(state)
    assert window.export_project_state()["national_annex"]["factors"]["m2_phi"] == 1.3
    assert window.export_project_state()["national_annex"]["factors"]["equ_phi"] == 1.25
    with pytest.raises(ValueError):
        api.get_design_basis(profile)              # the interface itself stays strict
    window.close()

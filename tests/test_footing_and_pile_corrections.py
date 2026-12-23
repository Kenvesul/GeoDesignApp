"""Clay settlement, footings without resistance, and shaft friction of piles. Every correction has a test that failed before it.

See docs/ENGINEERING_CORRECTIONS.md, "Footings on clay and pile shafts".
"""
from math import inf, pi, radians, tan

import pytest
from docx import Document
from pypdf import PdfReader

import api
from core import guards
from verification import ec7

PAD = dict(B=2, L=2, Df=1, gamma=18, phi_k=0, c_k=80, Gk=300, Qk=100, s_lim=.05, Es_kpa=30000)
CLAY = dict(Cc=.2, Cs=.03, e0=.9, cv=1)
SAND = dict(B=2, L=2, Df=1, gamma=18, phi_k=35, Gk=200, Qk=300)
PILE = dict(diameter=.6, Gk=100, model_factor=1.4)


def footing(params, **changes):
    out = api.run_foundation_analysis({**params, **changes})
    assert out["ok"], out["errors"]
    return out


def pile(*layers, **changes):
    layers = [dict(gamma=19, **layer) for layer in layers]
    out = api.run_pile_analysis(dict(PILE, length=sum(a["thickness"] for a in layers), layers=layers, **changes))
    assert out["ok"], out["errors"]
    return out


def clay(cu, thickness=12, **more):
    return dict(soil_type="clay", c_k=cu, thickness=thickness, **more)


def sand(phi, thickness=12, **more):
    return dict(soil_type="sand", phi_k=phi, thickness=thickness, **more)


# ── 1. Settlement of thick clay ───────────────────────────────────────────────

@pytest.mark.parametrize("past", (None, 1.3, 2.5))
@pytest.mark.parametrize("h", (1, 4, 15, 40))
@pytest.mark.parametrize("shape", (dict(), dict(L=3, e_B=.4), dict(L=None, Gk=150, Qk=50), dict(Df=0)))
def test_clay_settlement_is_summed_over_the_depth(shape, h, past):
    p = dict(PAD, H_layer=h, **{**CLAY, **shape})
    middle = p["gamma"]*p["Df"] + 9*h/2 + 1
    past = past and past*middle
    out = footing(p, sigma_v0=middle, sigma_pc=past)
    b = p["B"] - 2*p.get("e_B", 0)
    length = p["L"] or 50*b
    q = (p["Gk"] + p["Qk"])/(b*(p["L"] or 1))
    distance, ratio = (1000*ec7.clay_settlement(q, b, length, h, .2, .03, .9, p["gamma"]*p["Df"], middle, past, way)
                       for way in (False, True))
    larger, other = max(distance, ratio), min(distance, ratio)
    assert out["s_consolidation_mm"] == pytest.approx(larger, rel=.005)
    note = [w for w in out["warnings"] if "two usual assumptions" in w]
    if abs(larger/other - 1.1) > .02:
        assert bool(note) == (larger > 1.1*other)
    assert not note or f"{larger:.0f} mm" in note[0]


def test_deeper_clay_does_not_settle_less():
    settled = [footing(PAD, H_layer=h, sigma_v0=18 + 9*h/2, **CLAY)["s_consolidation_mm"] for h in (1, 2, 4, 8, 15, 30, 60)]
    assert settled == sorted(settled)


def test_one_layer_settles_like_the_same_layer_in_parts():
    whole = footing(PAD, H_layer=12, sigma_v0=72, sigma_pc=108, **CLAY)
    parts = [dict(CLAY, H=h, sigma_v0=18 + 9*z, sigma_pc=1.5*(18 + 9*z)) for h, z in ((1, .5), (3, 2.5), (8, 8))]
    assert footing(PAD, clay_layers=parts)["s_consolidation_mm"] == pytest.approx(whole["s_consolidation_mm"], rel=.002)


def test_start_stress_does_not_fall_with_depth():
    """18 x 1 m of soil weighs more than the 10 kPa entered at mid-depth: water is above the base."""
    out = footing(PAD, H_layer=4, sigma_v0=10, **CLAY)
    assert out["s_consolidation_mm"] == pytest.approx(1000*ec7.clay_settlement(100, 2, 2, 4, .2, .03, .9, 10, 10), rel=.005)


@pytest.mark.parametrize("change, text", (
    (dict(sigma_pc=20), "Preconsolidation"), (dict(cv=float("nan")), "finite"), (dict(cv=-10), "cv"),
    (dict(Cc=float("nan")), "finite"), (dict(Cs=.5), "swapped"), (dict(H=None), "required")))
def test_clay_layers_get_the_checks_of_the_single_layer(change, text):
    layer = dict(CLAY, H=4, sigma_v0=36)
    out = api.run_foundation_analysis(dict(PAD, clay_layers=[layer, {**layer, **change}]))
    assert not out["ok"] and "Layer 2" in out["error"] and text in out["error"]


def test_time_is_given_for_both_ways_to_drain():
    from desktop.pages.foundation_page import drainage_text
    out = footing(PAD, H_layer=4, sigma_v0=36, **CLAY)
    assert out["t_95_years"] == 4.52
    assert drainage_text(out) == "4.52 yr if the clay drains at top and bottom, 18.1 yr if on one side only"


# ── 2. Footings that tip over or slide far ────────────────────────────────────

UNSTABLE = {
    "tips over": dict(SAND, Hk=100, Hk_height=2),
    "tips over under every load": dict(SAND, Hk=100, Hk_height=8),
    "strip tips over": dict(SAND, L=None, Hk=100, Hk_height=3),
    "slides": dict(SAND, Hk=180, Hk_height=0),
    "slides on clay": dict(PAD, H_layer=4, sigma_v0=36, Hk=250, Hk_height=0, **CLAY),
    "tips over on clay": dict(PAD, H_layer=4, sigma_v0=36, Hk=100, Hk_height=6, **CLAY),
}


@pytest.mark.parametrize("name", UNSTABLE)
def test_no_resistance_is_a_fail_and_not_an_error(name, tmp_path):
    out = footing(UNSTABLE[name])
    assert out["status"] == guards.FAIL and not out["uls_passes"] and out["comb2"]["utilisation"] == inf
    assert out["comb2"]["Rd"] == 0 and any(("tips over" if "tips" in name else "slides") in w for w in out["warnings"])
    api.export_foundation_pdf(out, str(tmp_path / "a.pdf"))
    api.export_foundation_docx(out, str(tmp_path / "a.docx"))
    assert api.export_foundation_plot_png(out)
    pdf = " ".join(page.extract_text() for page in PdfReader(tmp_path / "a.pdf").pages)
    word = Document(tmp_path / "a.docx")
    cells = " ".join(cell.text for table in word.tables for row in table.rows for cell in row.cells)
    for text in (pdf, cells + " ".join(p.text for p in word.paragraphs)):
        assert "FAIL" in text and "∞" in text and " inf" not in text and "None" not in text


def test_use_grows_without_a_gap_up_to_tipping():
    uses = [footing(SAND, Hk=100, Hk_height=z/10)["comb2"]["utilisation"] for z in range(0, 40, 2)]
    assert uses == sorted(uses) and uses[0] < 1 and uses[-1] == inf


# ── 3. Shaft friction of piles ────────────────────────────────────────────────

@pytest.mark.parametrize("cu, driven, bored", ((15, 1, .55), (40, .8333, .55), (60, .6111, .55), (70, .5, .5),
                                               (150, .5, .5), (225, .5, .475), (300, .5, .45)))
def test_bored_and_cfa_piles_do_not_use_the_adhesion_of_driven_piles(cu, driven, bored):
    for kind, alpha in (("driven", driven), ("bored", bored), ("CFA", bored)):
        assert pile(clay(cu), pile_type=kind)["layer_results"][0]["alpha"] == pytest.approx(alpha, abs=1e-4)
    assert pile(clay(cu, alpha=.6), pile_type="bored")["layer_results"][0]["alpha"] == .6


@pytest.mark.parametrize("water", (0, 7, 100))
@pytest.mark.parametrize("length", (8, 20, 45))
@pytest.mark.parametrize("kind, k", (("driven", 1), ("bored", .5), ("CFA", .7)))
def test_friction_in_sand_stops_growing(kind, k, length, water):
    for phi in (26, 30, 38):
        limit = min(110*tan(radians(phi)), 47.8 if phi < 28 else 110)
        shaft = ec7.pile_sand(.6, length, 19, water, phi, nq=0, k=k, delta=2*phi/3, shaft_limit=limit)[1]
        for layers in ([sand(phi, length)], [sand(phi, length/4), sand(phi, 3*length/4)]):
            out = pile(*layers, pile_type=kind, z_w=water)
            assert out["R_s_k"] == pytest.approx(shaft, rel=1e-4)
        deepest = k*tan(radians(2*phi/3))*(19*length - 9.81*max(0, length - water))
        assert any("stops growing" in w for w in out["warnings"]) == (deepest > limit)


@pytest.mark.parametrize("phi, published", ((27.9, 47.8), (30, 67), (36, 81.3), (41, 95.7), (44.9, 114.8)))
def test_limit_is_not_above_the_published_values(phi, published):
    """API RP 2A by density. phi is the upper end of each density class."""
    out = pile(sand(phi, 100), pile_type="driven")
    assert max(a["q_s_k"] for a in out["layer_results"]) <= published


# ── 4. What the pile page says ────────────────────────────────────────────────

@pytest.mark.parametrize("kind, base, halved", (("driven", sand(35), False), ("driven", clay(80), False),
                                                ("bored", sand(35), True), ("bored", clay(80), False),
                                                ("CFA", sand(35), True), ("CFA", clay(80), False)))
def test_note_on_the_halved_base_matches_the_calculation(kind, base, halved):
    out = pile(clay(50, 6), base, pile_type=kind)
    assert any("halved" in w for w in out["warnings"]) == halved
    plain = pile(clay(50, 6), base, pile_type="driven")
    assert out["q_b_k"] == pytest.approx(plain["q_b_k"]*(.5 if halved else 1), abs=.01)
    assert any("lower adhesion" in w for w in out["warnings"]) == (kind != "driven")


def test_pile_weight_is_named_as_left_out():
    light, heavy = (pile(clay(80), gamma_concrete=g) for g in (24, 78.5))
    assert light["comb1"] == heavy["comb1"]
    area = pi*.6**2/4
    for out, unit in ((light, 24), (heavy, 78.5)):
        note = next(w for w in out["warnings"] if w.startswith("Not included"))
        assert f"{unit*area*12:.0f} kN" in note and f"{(unit - 19)*area*12:.0f} kN" in note
        assert all(word in note for word in ("settlement", "group", "negative skin friction", "below the toe"))


def test_adhesion_above_one_is_refused_by_the_check():
    params = dict(PILE, pile_type="driven", length=12, layers=[dict(clay(50, alpha=1.2), gamma=19)])
    assert any("adhesion" in e for e in api.validate_pile_params(params))

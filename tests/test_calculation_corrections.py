"""
Published or independently derived answers for the calculation corrections in
docs/ENGINEERING_CORRECTIONS.md ("Calculation corrections, December 2026").

Published source: JRC, "Eurocode 7: Geotechnical Design. Worked examples" (2013).
Everything else is hand arithmetic or brute-force integration written here,
sharing no code with core/.
"""
import math

import pytest

import api
from core.factors_of_safety import _factored_stratigraphy, verify_slope_da1
from core.settlement import Is_steinbrenner
from models.geometry import SlopeGeometry
from models.soil import Soil
from models.stratigraphy import SoilLayer, Stratigraphy

GW = 9.81


def tan(deg):
    return math.tan(math.radians(deg))


def design(phi, factor):
    return math.degrees(math.atan(tan(phi) / factor))


def rankine(phi):
    return tan(45 - phi / 2) ** 2


COMBINATIONS = (("comb1", 1.35, 1.5, 1.0), ("comb2", 1.0, 1.3, 1.25))


# ── Retaining wall ────────────────────────────────────────────────────────────

JRC_A4 = dict(gamma=19, phi_k=32.5, c_k=0, H_wall=6, B_base=3.9, B_toe=.95, t_stem_base=.7,
              t_stem_top=.7, t_base=.8, surcharge_kpa=5, beta_backfill=20, delta_wall=20)
WALL = dict(gamma=18, phi_k=30, H_wall=5, B_base=3.2, B_toe=.8, t_stem_base=.4,
            t_stem_top=.3, t_base=.5)
BACK_SOIL = 18 * .1 * 5 / 2         # soil on the sloping back of the stem, .4 m wide at the base and .3 m at the top
WALL_WEIGHT = 24 * (.35 * 5 + 3.2 * .5) + 18 * 2.0 * 5 + BACK_SOIL


@pytest.mark.parametrize("key,published", [("comb1", 274.6), ("comb2", 274.7)])
def test_wall_thrust_matches_jrc_a4(key, published):
    out = api.run_wall_analysis(JRC_A4)
    assert out[key]["sliding"]["H_drive"] == pytest.approx(published, rel=.001)


@pytest.mark.parametrize("q", [0, 10, 20])
def test_wall_sliding_by_hand_without_surcharge_on_heel(q):
    out = api.run_wall_analysis(dict(WALL, surcharge_kpa=q))
    for key, g_g, g_q, g_phi in COMBINATIONS:
        phi_d = design(30, g_phi)
        ka, h = rankine(phi_d), 5.5
        drive = ka * (g_g * 18 * h**2 / 2 + g_q * q * h)
        resist = WALL_WEIGHT * tan(2 / 3 * phi_d)
        assert out[key]["sliding"]["fos_d"] == pytest.approx(resist / drive, abs=.002)


def test_wall_effective_cohesion_does_not_resist_sliding():
    slide = [api.run_wall_analysis(dict(WALL, phi_k_found=25, c_k_found=c))["comb2"]["sliding"]
             for c in (0, 15)]
    assert slide[0] == slide[1]


def test_wall_undrained_base_uses_140_and_contact_limit():
    wide = dict(WALL, B_base=4.5, phi_k_found=0)
    weight = 24 * (.35 * 5 + 4.5 * .5) + 18 * 3.3 * 5 + BACK_SOIL
    stiff = api.run_wall_analysis(dict(wide, c_k_found=120))["comb2"]
    assert stiff["sliding"]["R_slide"] == pytest.approx(.4 * weight, abs=.01)
    soft = api.run_wall_analysis(dict(wide, c_k_found=42))
    assert soft["ok"], soft["errors"]
    arm = rankine(design(30, 1.25)) * 18 * 5.5**2 / 2 * 5.5 / 3
    moment = 24 * (.3 * 5 * 1.05 + .05 * 5 * (.8 + .3 + .1 / 3)) + 24 * 4.5 * .5 * 2.25 + 18 * 3.3 * 5 * 2.85
    moment += BACK_SOIL * (.8 + .4 - .1 / 3)
    b_eff = 2 * (moment - arm) / weight
    assert soft["comb2"]["sliding"]["R_slide"] == pytest.approx(b_eff * 42 / 1.4, rel=.01)


# ── Spread foundation ─────────────────────────────────────────────────────────

PAD = dict(B=2, L=2, Df=1, gamma=18, phi_k=30, c_k=0, Gk=300, Qk=100)


def test_footing_sliding_uses_permanent_load_only():
    out = api.run_foundation_analysis(dict(PAD, Hk=130))
    for key, _, g_q, g_phi in COMBINATIONS:
        c = out[key]
        resist = 300 * tan(2 / 3 * design(30, g_phi))
        assert c["Hd"] == pytest.approx(130 * g_q, abs=.01)
        assert c["R_slide"] == pytest.approx(resist, abs=.01)
        assert not c["sliding_passes"] and not c["passes"]
    assert not out["uls_passes"] and not out["passes"]
    assert any("sliding FAILED" in w for w in out["warnings"])


def test_footing_without_horizontal_load_has_no_sliding_demand():
    c = api.run_foundation_analysis(PAD)["comb1"]
    assert (c["Hd"], c["sliding_utilisation"], c["sliding_passes"]) == (0, 0, True)


def test_footing_inclined_load_checks_the_lighter_vertical_load():
    # Annex D by hand at V = Gk, H = 1.3 Hk, square base on sand.
    out = api.run_foundation_analysis(dict(PAD, Hk=130))["comb2"]
    phi, V, H = design(30, 1.25), 300, 169
    nq = math.exp(math.pi * tan(phi)) * tan(45 + phi / 2) ** 2
    m = 1.5
    q_term = 18 * nq * (1 + math.sin(math.radians(phi))) * (1 - H / V) ** m
    g_term = .5 * 18 * 2 * 2 * (nq - 1) * tan(phi) * .7 * (1 - H / V) ** (m + 1)
    assert out["Vd"] == 300
    assert out["Rd"] == pytest.approx(4 * (q_term + g_term), rel=.001)


def test_undrained_footing_annex_d_with_140():
    p = dict(B=2, L=2, Df=1, gamma=18, phi_k=0, c_k=60, Gk=300, Qk=0)
    for hk in (0, 60):
        c = api.run_foundation_analysis(dict(p, Hk=hk))["comb2"]
        cu, area, hd = 60 / 1.4, 4, 1.3 * hk
        ic = .5 * (1 + math.sqrt(1 - hd / (area * cu)))
        assert c["Rd"] == pytest.approx(area * ((math.pi + 2) * cu * 1.2 * ic + 18), rel=.001)
        assert c["R_slide"] == pytest.approx(min(area * cu, .4 * 300), abs=.01)


def test_strip_settles_more_than_square_and_says_what_length():
    p = dict(B=2, Df=1, gamma=18, phi_k=32, c_k=0, Es_kpa=20000)
    strip = api.run_foundation_analysis(dict(p, Gk=300))
    square = api.run_foundation_analysis(dict(p, L=2, Gk=600))
    long = api.run_foundation_analysis(dict(p, L=20, Gk=6000))
    assert strip["s_immediate_mm"] > 2 * square["s_immediate_mm"]
    assert strip["s_immediate_mm"] == pytest.approx(long["s_immediate_mm"], abs=.02)
    assert any("length of 10 B" in w for w in strip["warnings"])


@pytest.mark.parametrize("aspect,depth", [(1, .25), (1, 2), (2, 1), (5, 4)])
def test_finite_layer_influence_factor_by_integrating_strain(aspect, depth):
    """Corner stresses (Newmark) integrated to a rigid base, compressing vertically only
    where nu = 0, so the settlement is the integral of vertical strain."""
    b, l = 1.0, float(aspect)          # quarter footing, corner at the centre
    h = 2.0 * depth * b                # depth is given in full widths B = 2b

    def corner(z):
        r = math.sqrt(b*b + l*l + z*z)
        return (math.atan2(l*b, z*r) + l*b*z/r*(1/(l*l + z*z) + 1/(b*b + z*z))) / (2*math.pi)

    n = 20000
    integral = sum(corner((i + .5) * h / n) for i in range(n)) * h / n
    # s = 4 q b I / E with nu = 0; vertical strain = sigma_z / E
    assert Is_steinbrenner(2*l, 2*b, nu=1e-9, H_layer=h) == pytest.approx(integral / b, rel=.002)


# ── Slope ─────────────────────────────────────────────────────────────────────

def test_undrained_slope_factor_is_140():
    ground = SlopeGeometry([(0, 10), (10, 10), (25, 0), (45, 0)])
    for soil, factor in ((Soil("clay", 19, 0, 45), 1.40), (Soil("c-phi", 19, 20, 8), 1.25)):
        res = verify_slope_da1(ground, soil, n_cx=6, n_cy=6, n_r=4)
        assert res.comb2.gamma_c == factor
        assert res.comb2.c_d == pytest.approx(soil.c_k / factor)
        assert res.comb1.fos_d / res.comb2.fos_d == pytest.approx(factor, rel=.002)


def test_layered_slope_factors_each_layer_by_its_own_strength_type():
    profile = Stratigraphy([SoilLayer(Soil("sand", 19, 32, 5), 3.),
                            SoilLayer(Soil("clay", 18, 0, 42), math.inf)])
    sand, clay = (layer.soil for layer in _factored_stratigraphy(profile, 1.25, 1.25).layers)
    assert (sand.c_k, clay.c_k) == (pytest.approx(4), pytest.approx(30))
    assert sand.phi_k == pytest.approx(design(32, 1.25))


# ── Pile ──────────────────────────────────────────────────────────────────────

def pile(**change):
    return api.run_pile_analysis({**dict(
        pile_type="driven", material="concrete", diameter=.5, length=15, Gk=500, Qk=100,
        layers=[dict(soil_type="sand", thickness=15, gamma=20, phi_k=35, c_k=0)]), **change})


@pytest.mark.parametrize("z_w", [None, 0, 6.3, 20])
def test_pile_in_sand_with_groundwater_by_integration(z_w):
    out, n = pile(z_w=z_w), 20000
    water = 1e9 if z_w is None else z_w

    def stress(z):
        return 20 * z - GW * max(0, z - water)

    limit = 110 * tan(35)      # friction stops growing with depth
    shaft = sum(min(limit, stress((i + .5) * 15 / n) * tan(70 / 3)) for i in range(n)) * 15 / n * math.pi * .5
    nq = math.exp(math.pi * tan(35)) * tan(62.5) ** 2
    q_base = min(stress(15) * nq, .5 * 100 * nq * tan(35))
    assert out["R_s_k"] == pytest.approx(shaft, abs=.02)
    assert out["q_b_k"] == pytest.approx(q_base, abs=.01)
    assert any("groundwater" in w for w in out["warnings"]) == (z_w is None)


def test_pile_water_table_inside_a_layer_does_not_depend_on_splitting_it():
    split = [dict(soil_type="sand", thickness=t, gamma=20, phi_k=35, c_k=0) for t in (4, 2.3, 3, 5.7)]
    assert pile(z_w=6.3, layers=split)["R_c_k"] == pytest.approx(pile(z_w=6.3)["R_c_k"], abs=.02)


@pytest.mark.parametrize("bad", [-1, "nan"])
def test_pile_rejects_impossible_water_depth(bad):
    assert not pile(z_w=bad)["ok"]


def test_pile_rejects_unit_weight_lighter_than_water_below_the_table():
    layer = dict(soil_type="sand", thickness=15, gamma=9, phi_k=35, c_k=0)
    out = pile(z_w=0, layers=[layer])
    assert not out["ok"] and "total unit weight" in out["errors"][0]


@pytest.mark.parametrize("kind,r1,r4", [("driven", 1, 1.3), ("bored", 1.25, 1.6), ("CFA", 1.1, 1.45)])
def test_pile_base_factors_match_jrc_table(kind, r1, r4):
    out = pile(pile_type=kind)
    assert (out["comb1"]["gamma_b"], out["comb2"]["gamma_b"]) == (r1, r4)
    assert out["comb1"]["R_b_d"] == pytest.approx(out["R_b_k"] / r1, abs=.01)
    assert (out["comb1"]["gamma_s"], out["comb2"]["gamma_s"]) == (1, 1.3)


def test_steel_pile_uses_the_friction_ratio_shown_on_screen():
    # Water at the surface keeps the friction below its limit.
    ratio = pile(material="steel", z_w=0)["R_s_k"] / pile(z_w=0)["R_s_k"]
    assert ratio == pytest.approx(tan(35 / 2) / tan(70 / 3), rel=1e-4)


# ── Sheet pile ────────────────────────────────────────────────────────────────

SHEETS = [
    (dict(h_retained=6, gamma=20, phi_k=38, z_prop=-6), 0, .5),
    (dict(h_retained=5.5, gamma=19, phi_k=34, z_prop=-2.75, q=15, z_w=2), 2.75, .275),
    (dict(h_retained=6, gamma=19.5, phi_k=35, z_prop=-4.8, q=10, z_w=3), 1.2, .48),
]


@pytest.mark.parametrize("params,prop,overdig", SHEETS)
def test_sheet_pile_balances_when_integrated_from_scratch(params, prop, overdig):
    """At the reported depth the moment about the prop vanishes. T and M are the largest of still water and seepage."""
    out, n = api.run_sheet_pile_analysis(params), 20000
    assert out["wall"]["overdig"] == pytest.approx(overdig)
    h, g, q, z_w = params["h_retained"], params["gamma"], params.get("q", 0), params.get("z_w")
    dig = h + overdig
    for key, g_g, g_q, g_phi in COMBINATIONS:
        ka = rankine(design(params["phi_k"], g_phi))
        flowing = out[key]["water_case"] == "seepage"
        assert flowing == (z_w is not None)
        d = out[key]["d_min"] - overdig
        lost = GW * (dig - z_w) / 2 if flowing else 0      # half the head on each side of the toe

        def net(z):
            back = 0 if z_w is None else max(0, z - z_w) * (GW - lost / (dig + d - z_w))
            front = 0 if z_w is None else max(0, z - dig) * (GW + lost / d)
            passive = (g * (z - dig) - front) / ka + front if z > dig else 0
            return g_g * (ka * (g * z - back) + back - passive) + g_q * ka * q

        toe = h + out[key]["d_min"]
        dz = toe / n
        points = [(i + .5) * dz for i in range(n)]
        loads = [net(z) * dz for z in points]
        force = sum(loads)
        assert force == pytest.approx(out[key]["T_k"], rel=.002) if z_w is None else force <= out[key]["T_k"] * 1.002
        scale = sum(abs(p) * z for p, z in zip(loads, points))
        assert abs(sum(p * (z - prop) for p, z in zip(loads, points))) < 1e-4 * scale
        shear = moment = peak = 0
        for z, load in zip(points, loads):
            shear += load - (force if z - dz / 2 <= prop < z + dz / 2 else 0)
            moment += shear * dz
            peak = max(peak, abs(moment))
        assert out[key]["M_max"] == pytest.approx(peak, rel=.005)


def test_sheet_pile_overdig_override_and_warnings():
    base = SHEETS[0][0]
    out = api.run_sheet_pile_analysis(dict(base, overdig=0))
    assert out["d_design"] == pytest.approx(2.1363, abs=.0005)
    assert any("below the usual EC7 value" in w for w in out["warnings"])
    assert api.run_sheet_pile_analysis(dict(base, overdig=""))["wall"]["overdig"] == .5
    for bad in (-.1, "nan", "abc"):
        assert not api.run_sheet_pile_analysis(dict(base, overdig=bad))["ok"]


def test_sheet_pile_water_assumption_is_stated():
    dry, wet = (api.run_sheet_pile_analysis(SHEETS[i][0])["warnings"] for i in (0, 1))
    assert any("both sides assumed dry" in w for w in dry)
    assert any("less permeable layer" in w and "not checked" in w for w in wet)

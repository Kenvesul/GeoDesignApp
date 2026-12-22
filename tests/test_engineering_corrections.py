"""Regression gates for the 42c05ed engineering audit counterexamples."""
import math

import pytest

import api
from core.limit_equilibrium import bishop_simplified
from core.slicer import create_slices
from models.geometry import SlopeGeometry, SlipCircle
from models.soil import Soil
from verification import reference, slopes


@pytest.mark.parametrize("kh,kv", [(0, 0), (.1, 0), (.1, .05)])
def test_fixed_bishop_orientation_and_inertia(kh, kv):
    soil = (19, 24, 1)
    points = slopes.profile()
    circle = (11.9, 8.325, math.hypot(.1, 8.325))
    expected = reference.trial(points, circle, soil, 480, kh=kh, kv=kv, centroid=True)
    assert expected < (1.10 if kh else 1.30)
    for pts, cx in [(points, 11.9), (slopes.reflect(points), 6.1)]:
        slices = create_slices(SlopeGeometry(pts), SlipCircle(cx, *circle[1:]),
                               Soil("audit", *soil), num_slices=480)
        result = bishop_simplified(slices, kh=kh, kv=kv)
        assert result.converged
        assert result.fos == pytest.approx(expected, rel=.002)
        assert result.sum_resist == pytest.approx(result.sum_driving*result.fos, rel=1e-6)
        assert sum(d["driving_force"] for d in result.slice_data) == pytest.approx(result.sum_driving)


@pytest.mark.parametrize("field,value", [("kh", float("nan")), ("SDS", float("inf")),
                                         ("kv", 1), ("FS", float("nan"))])
def test_invalid_inertial_inputs_fail_closed(field, value):
    params = slopes.request(slopes.profile(), (19, 35, 1), tbdy2018_enabled=True,
                            SDS=.85, FS=1.2, kh=.1, ground_class="ZD")
    params[field] = value
    assert not api.run_slope_analysis(params)["ok"]


def test_arc_closure_floor_and_separate_masses():
    ground = SlopeGeometry(slopes.profile())
    with pytest.raises(ValueError):
        create_slices(ground, SlipCircle(20.25, 13.909, 17.464), Soil("test", 19, 24, 1))
    circle = SlipCircle(12.202144317061144, 8.979646020299148, 8.981921006933563)
    ss = create_slices(ground, circle, Soil("test", 19, 24, 1))
    assert ss[-1].x+ss[-1].b/2 == pytest.approx(12)
    result = api.run_slope_analysis(slopes.request(slopes.profile(), (19, 35, 10), model_floor=0))
    assert result["ok"] and result["search_diagnostics"]["rejected_below_floor"]
    assert min(s["height"] for s in result["slices"]) >= 0


def test_static_and_seismic_counterexamples_are_not_passes():
    cases = dict(slopes.case_inputs())
    for name, method in [("grid_12_20", "static_bishop"),
                         ("earthquake_limit", "seismic_bishop_tbdy2018")]:
        result = api.run_slope_analysis(cases[name])
        assert result["ok"] and not result["passes"]
        assert not result["methods"][method]["passes"]
        assert result["governing"]["method"] == method


def test_external_benches_do_not_set_bounds_or_change_interior_failure():
    results = [slopes.snapshot(slopes.request(slopes.profile(t, c), (19, 35, 1)))
               for t, c in [(2, 6), (6, 6), (9, 6), (6, 2), (6, 9)]]
    assert len({r["search_zone"]["r_max"] for r in results}) == 1
    factors = [r["fos_char_circular"] for r in results]
    assert max(factors)/min(factors) <= 1.005
    assert all(max(map(abs, r["static_bishop"]["gaps"])) < 1e-4 for r in results)


def test_all_layered_loads_conserved_at_every_resolution():
    for row in slopes.layered_trials():
        assert row["load"] == pytest.approx(row["exact"], abs=1e-9)
        assert not row["base_errors"]
        assert max(row["max_weight_error"], row["max_u_error"]) < 1e-8


def test_thin_seam_and_centroid_are_not_midpoint_aliases():
    layers = slopes.layers()
    layers[1]["depth_bottom"] = 1.01
    layers[1]["gamma"] = 23
    strat = api._parse_stratigraphy({"stratigraphy": layers})
    ss = create_slices(SlopeGeometry(slopes.profile()), SlipCircle(*slopes.CIRCLE),
                       stratigraphy=strat, num_slices=5, surcharge_kpa=20,
                       surcharge_x_start=5.9, surcharge_x_end=6)
    assert any(s.soil.name == "Middle" for s in ss)
    assert sum(s.weight_surcharge*s.x for s in ss) == pytest.approx(2*5.95)
    for s in ss:
        z = s.h_bot
        moment = 0
        for seg in reversed(s.layer_segments):
            moment += (z + seg["height"]/2)*seg["weight"]
            z += seg["height"]
        assert s.inertia_arm == pytest.approx((7.5-moment/s.weight_soil)/slopes.CIRCLE[2])


@pytest.mark.parametrize("kh,kv", [(0, 0), (.1, .05)])
def test_spencer_closes_both_forces_and_moments_without_bishop(monkeypatch, kh, kv):
    import core.limit_equilibrium as le

    def forbidden(*args, **kwargs):
        pytest.fail("Spencer must not call Bishop")

    monkeypatch.setattr(le, "bishop_simplified", forbidden)
    ss = create_slices(SlopeGeometry(slopes.profile()), SlipCircle(*slopes.CIRCLE),
                       Soil("audit", 19, 35, 1), num_slices=60)
    result = le.spencer_method(ss, kh=kh, kv=kv, ru=.1)
    h = v = moment = 0
    for s, row in zip(ss, result.slice_data):
        n, t = row["normal"], row["shear"]
        sn, cs = math.sin(s.alpha), math.cos(s.alpha)
        assert t*result.fos == pytest.approx(s.b/cs + row["normal_effective"]*math.tan(math.radians(35)))
        h += n*sn - t*cs + kh*s.weight
        v += n*cs + t*sn - (1-kv)*s.weight
        moment += t - s.weight*((1-kv)*sn + kh*s.inertia_arm)
    assert max(abs(h), abs(v), abs(moment)) < sum(s.weight for s in ss)*1e-6
    with pytest.raises(ValueError, match="did not converge"):
        le.spencer_method(ss, max_iter=1, tol=1e-14, theta_tol=1e-14)


@pytest.mark.parametrize("q,water", [(0, None), (12, None), (12, 2), (12, 0)])
def test_sheet_envelope_includes_prop_and_both_sides_of_dredge(q, water):
    out = api.run_sheet_pile_analysis(dict(h_retained=6, gamma=20, phi_k=38,
                                          prop_type="propped_mid", q=q, z_w=water))
    assert out["ok"], out["errors"]
    for name, factor, g_g, g_q in (("comb1", 1, 1.35, 1.5), ("comb2", 1.25, 1, 1.3)):
        phi = math.degrees(math.atan(math.tan(math.radians(38)) / factor))
        solve = reference.sheet if water is None else reference.wet_sheet
        expected = solve(6, 20, phi, 3, q, water=water, g_g=g_g, g_q=g_q, overdig=.3)
        assert out[name]["M_max"] == pytest.approx(expected["M_max"], abs=.0001)
    peak = max((out["comb1"], out["comb2"]), key=lambda c: c["M_max"])
    assert (out["M_max_design"], out["z_Mmax_design"]) == (peak["M_max"], peak["z_Mmax"])


@pytest.mark.parametrize("phi", [5, 8])
def test_sheet_unbracketed_never_releases_design(phi):
    out = api.run_sheet_pile_analysis(dict(h_retained=30, gamma=20, phi_k=phi,
                                          prop_type="propped_top"))
    assert not out["ok"] and "embedment" in out["errors"][0]
    assert not {"passes", "T_design", "d_design", "M_max_design"}.intersection(out)


def test_foundation_quadrants_signed_eccentricity_and_input_guards():
    p = dict(B=2, L=2, Df=1, gamma=18, phi_k=30, Gk=400, Es_kpa=10000)
    run = api.run_foundation_analysis
    # Uniform elastic half-space: full centre influence 4 asinh(1)/pi.
    expected = 100*2*.91/10000 * .8 * 4*math.asinh(1)/math.pi * 1000
    assert run(p)["s_immediate_mm"] == pytest.approx(expected, abs=.005)
    assert run(dict(p, e_B=-.2))["comb1"] == run(dict(p, e_B=.2))["comb1"]
    for change in (dict(L=0), dict(z_w=0), dict(t_target_U=1)):
        assert not run({**p, **change})["ok"]


@pytest.mark.parametrize("layered", [False, True])
def test_requested_time_is_not_t95(layered):
    clay = dict(Cc=.25, e0=.8, sigma_v0=100, cv=1)
    soil = dict(clay_layers=[dict(H=4, **clay)]) if layered else dict(H_layer=4, **clay)
    out = api.run_foundation_analysis(dict(B=2, L=4, Df=1, gamma=18, phi_k=30,
                                           Gk=800, t_target_U=.5, **soil))
    assert (out["t_target_U"], out["t_target_years"], out["t_95_years"]) == (.5, .79, 4.52)


def test_wall_pressure_plane_and_loss_of_contact():
    p = dict(gamma=18, phi_k=30, H_wall=5, B_base=3, B_toe=.8, surcharge_kpa=10)
    narrow = api.run_wall_analysis(dict(p, B_base=2, B_toe=.3))
    assert not narrow["ok"] and "base contact" in narrow["errors"][0]
    assert "comb1" not in narrow
    assert not api.run_wall_analysis(dict(p, alpha_wall=80))["ok"]
    level = api.run_wall_analysis(p)
    inclined = api.run_wall_analysis(dict(p, beta_backfill=12))
    assert inclined["comb1"]["Pa"] > level["comb1"]["Pa"]
    out = api.run_wall_analysis(dict(p, beta_backfill=12, delta_wall=15))
    h = 5 + out["wall"]["t_base"] + out["wall"]["b_heel"] * math.tan(math.radians(12))
    comb = out["comb1"]
    expected = comb["ka_horizontal"] * (1.35*18*h*h/2 + 1.5*10*h)
    assert comb["sliding"]["H_drive"] == pytest.approx(expected, abs=.006)
    assert out["Ka"] == comb["ka"]


def test_pile_toe_screen_and_explicit_adhesion():
    clay = dict(soil_type="clay", thickness=10, gamma=18, phi_k=0, c_k=20)
    p = dict(pile_type="driven", material="concrete", diameter=.45, length=10.001,
             Gk=200, Qk=50)
    toe = dict(clay, thickness=.001, c_k=100)
    run = api.run_pile_analysis
    out = run(dict(p, layers=[clay, toe]))
    assert out["ok"] and out["comb1"]["passes"] and out["comb2"]["passes"]
    assert out["verdict"] == "REVIEW" and out["toe_review"] and not out["passes"]
    assert out["R_b_k"] == 143.14
    assert not run(dict(p, layers=[clay, dict(toe, c_k=20)]))["toe_review"]
    assert not run(dict(p, length=10, layers=[clay, toe]))["ok"]
    assert not run(dict(p, length=10, layers=[dict(clay, alpha=1.1)]))["ok"]
    override = run(dict(p, length=1, layers=[dict(clay, thickness=1, c_k=270, alpha=.4)]))
    assert override["R_s_k"] == pytest.approx(153, abs=.5)
    assert override["layer_results"][0]["alpha_supplied"]


def test_bishop_contact_screen_is_traceable_to_vertical_balance():
    out = api.run_slope_analysis(dict(slopes.case_inputs())["arai"])
    m = out["methods"]["static_bishop"]
    tensile = []
    for i, row in enumerate(m["slice_data"], 1):
        dip = math.radians(row["alpha"])
        vertical = row["weight_total"] - row["u"] * row["width"]
        if vertical - row["resisting_force"] / m["fos"] * math.sin(dip) < -1e-6:
            tensile.append(i)
    assert tensile == m["tensile_slices"] == [1]
    assert any("review effective contact" in line for line in api.slope_check_lines(out))


@pytest.mark.parametrize("changes", [
    dict(kh=.1), dict(model_floor=float("nan")), dict(surcharge_x_start=2),
    dict(phreatic_surface_points=[[0, 0], [18, float("nan")]]),
    dict(stratigraphy=[dict(gamma=20, phi_k=25, depth_bottom=float("nan")),
                       dict(gamma=20, phi_k=25)]),
])
def test_no_silent_invalid_or_unapplied_input(changes):
    params = dict(dict(slopes.case_inputs())["original"], **changes)
    out = api.run_slope_analysis(params)
    assert not out["ok"] and "passes" not in out


def test_refinement_preserves_floor_but_not_grid_size():
    from core.search import grid_search, refine_search
    ground = SlopeGeometry(slopes.profile())
    soil = Soil("audit", 19, 35, 5)
    first = grid_search(ground, soil, search_zone={"model_floor": -2})
    new = refine_search(first, ground, soil, n_cx=7, n_cy=8, n_r=4)
    assert new.search_zone["model_floor"] == -2
    assert (len(new.cx_values), len(new.cy_values), len(new.r_values)) == (7, 8, 4)


def test_tangent_mechanism_replays_and_survives_bench_extension():
    from core.search import grid_search

    p = dict(slopes.case_inputs())["james_bay"]
    ground = p["slope_points"]
    layers = api._parse_stratigraphy(p)
    extended = [(-60, 36), *ground, (225, 24)]
    results = []
    for points in (ground, extended):
        search = grid_search(SlopeGeometry(points), stratigraphy=layers, n_cx=16, n_cy=16,
                             n_r=8, num_slices=80, search_zone={"model_floor": 5.5})
        circle = search.critical_circle
        assert circle.cy - circle.r == pytest.approx(5.5, abs=1e-8)
        assert 0 < circle.span[0] < circle.span[1] < 165
        assert any("inclined faces" in text for text in search.warnings)
        assert min(r["width"] for r in search.best_fos_result.slice_data) > 1e-5
        expected = reference.trial(
            points, (circle.cx, circle.cy, circle.r), (20, 30, 0), 1920, span=circle.span,
            layers=[(24, 20, 30, 0), (20, 18.8, 0, 43), (12, 18.8, 0, 34.5),
                    (5.5, 20.3, 0, 31.2)])
        assert search.fos_min == pytest.approx(expected, rel=.002)
        results.append(search.fos_min)
    assert results[1] == pytest.approx(results[0], abs=1e-5)

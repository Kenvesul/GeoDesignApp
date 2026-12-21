"""Small first-principles reference checks through each non-slope API entry."""

import math

import pytest

import api


def test_foundation_dry_central_strip_gross_capacity():
    # Annex D strip idealisation, central vertical action, rough horizontal base.
    result = api.run_foundation_analysis(dict(B=1, Df=1, gamma=18, phi_k=30, c_k=0, Gk=100, Qk=0))
    assert result["ok"], result
    nq = 3 * math.exp(math.pi / math.sqrt(3))
    ngamma = 2 * (nq - 1) / math.sqrt(3)
    gross_kpa = 18 * nq + 9 * ngamma
    assert result["comb1"]["Rd"] == pytest.approx(gross_kpa, abs=0.0051)
    assert result["comb1"]["Vd"] == pytest.approx(135.0, abs=0.0051)


def test_wall_dry_rankine_active_thrust():
    # Vertical smooth plane down to the base underside, level dry backfill;
    # C1 strength is characteristic.
    result = api.run_wall_analysis(dict(gamma=18, phi_k=30, H_wall=5, B_base=3, B_toe=0.8, t_base=.4))
    assert result["ok"], result
    assert result["comb1"]["ka"] == pytest.approx(1 / 3, abs=0.000051)
    assert result["comb1"]["Pa"] == pytest.approx(0.5 * (1 / 3) * 18 * 5.4**2, abs=0.0051)


@pytest.mark.parametrize("phi_found,c_found", [(0, 30), (25, 0)])
def test_wall_keeps_zero_strength_inputs_for_foundation_soil(phi_found, c_found):
    result = api.run_wall_analysis(dict(
        gamma=18, phi_k=30, c_k=15, H_wall=5, B_base=3, B_toe=0.8,
        phi_k_found=phi_found, c_k_found=c_found,
    ))
    assert result["ok"], result
    assert result["soil"]["phi_k"] == 30 and result["soil"]["c_k"] == 15
    assert result["foundation_soil"]["phi_k"] == phi_found
    assert result["foundation_soil"]["c_k"] == c_found


def test_driven_pile_one_clay_layer_shaft_and_base():
    # Chosen alpha=1 under this app's soft-clay correlation and Nc=9.
    # Checks arithmetic and the bridge, not the empirical model at a real site.
    diameter, length, cu = 0.5, 10, 20
    result = api.run_pile_analysis(dict(
        pile_type="driven", material="concrete", diameter=diameter, length=length, Gk=100,
        layers=[dict(soil_type="clay", thickness=length, gamma=18, phi_k=0, c_k=cu)],
    ))
    assert result["ok"], result
    assert result["R_s_k"] == pytest.approx(cu * math.pi * diameter * length, abs=0.0051)
    assert result["R_b_k"] == pytest.approx(9 * cu * math.pi * diameter**2 / 4, abs=0.0051)


def test_sheet_pile_top_prop_dry_force_and_moment_equilibrium():
    height, gamma, phi = 6, 20, 38
    result = api.run_sheet_pile_analysis(dict(h_retained=height, gamma=gamma, phi_k=phi, z_prop=-height, q=0, overdig=0))
    assert result["ok"], result
    for key, gamma_phi, gamma_g in (("comb1", 1, 1.35), ("comb2", 1.25, 1)):
        comb = result[key]
        sin_phi_d = math.sin(math.atan(math.tan(math.radians(phi)) / gamma_phi))
        ka = (1 - sin_phi_d) / (1 + sin_phi_d)
        kp = 1 / ka
        d = comb["d_min"]
        assert comb["converged"]
        assert comb["Ka_d"] == pytest.approx(ka, abs=0.00000051)
        assert comb["Kp_d"] == pytest.approx(kp, abs=0.00000051)
        pa = 0.5 * ka * gamma * (height + d)**2
        pp = 0.5 * kp * gamma * d**2
        assert comb["T_k"] == pytest.approx(gamma_g * (pa - pp), abs=0.015)
        # Active triangle extends from retained surface; passive starts at dredge.
        assert pa * 2 * (height + d) / 3 == pytest.approx(pp * (height + 2*d/3), abs=0.12)


@pytest.mark.parametrize("extra,needle", [
    ({"prop_type": "cantilever", "z_prop": -3.0}, "A cantilever has no prop"),
    ({"support": "fixed"}, "Support must be a prop or a cantilever"),
    ({"z_w": 6.0}, "Water at or below excavation level"),
    ({"z_w": 6.5}, "Water at or below excavation level"),
])
def test_sheet_pile_out_of_scope_has_no_design_output(extra, needle):
    result = api.run_sheet_pile_analysis(dict(h_retained=6, gamma=20, phi_k=38, **extra))
    assert not result["ok"]
    assert any(needle in error for error in result["errors"])
    assert "d_design" not in result
    assert "passes" not in result

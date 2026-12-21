"""Tension cracks and non-circular slip surfaces, checked against separate code and exact solutions."""
import math

import pytest

import api
from core import guards
from core.limit_equilibrium import bishop_simplified, ordinary_method, spencer_method
from core.noncircular import search_noncircular
from core.search import grid_search
from core.slicer import closed_arcs, crack_station, create_slices
from models.geometry import SlipCircle, SlipPolyline, SlopeGeometry, TensionCrack
from models.soil import Soil
from verification.reference import arc_corners
from verification.slopes import reflect, surfaces

GROUND = [(0, 10), (20, 10), (40, 0), (60, 0)]
CLAYEY = dict(slope_points=GROUND, gamma=20, phi_k=10, c_k=32)
SEAM = [dict(soil_name="fill", gamma=19, phi_k=28, c_k=8, depth_bottom=9),
        dict(soil_name="seam", gamma=18, phi_k=12, c_k=1, depth_bottom=9.6),
        dict(soil_name="base", gamma=20, phi_k=32, c_k=5, depth_bottom=None)]
LAYERED = dict(slope_points=GROUND, stratigraphy=SEAM)


def run(params, **more):
    out = api.run_slope_analysis({**params, **more})
    assert out["ok"], out["errors"]
    return out


@pytest.fixture(scope="module")
def circles_only():
    return run(LAYERED)


@pytest.fixture(scope="module")
def full():
    return run(LAYERED, noncircular=True, crack_depth=1.5, tbdy2018_enabled=True, SDS=.8, FS=1.2,
               ground_class="ZC", kh=.1, kv=.05)


# ── Tension crack ─────────────────────────────────────────────────────────────

def test_separate_solver_gives_the_same_factors():
    rows = list(surfaces())
    assert len(rows) == 16
    for row in rows:
        assert row["app"] == pytest.approx(row["reference"], rel=.003), row


def test_crack_cuts_the_arc_at_its_depth_on_the_uphill_side():
    soil, circle, crack = Soil("s", 20, 10, 32), SlipCircle(30, 25, 25), TensionCrack(3)
    for points in (GROUND, reflect(GROUND)):
        slope = SlopeGeometry(points)
        slices = create_slices(slope, circle, soil, 40, crack=crack)
        ends = slices[0].x - slices[0].b/2, slices[-1].x + slices[-1].b/2
        x = ends[0] if points == GROUND else ends[1]
        assert x == pytest.approx(crack_station(slope, circle, closed_arcs(slope, circle)[0], crack))
        assert slope.get_y_at_x(x) - circle.get_y_at_x(x) == pytest.approx(3, abs=1e-6)


def test_water_in_the_crack_adds_its_thrust_and_moment():
    slope, soil, circle = SlopeGeometry(GROUND), Soil("s", 20, 10, 32), SlipCircle(30, 25, 25)
    dry, wet = (create_slices(slope, circle, soil, 40, crack=TensionCrack(3, w)) for w in (0, 3))
    level = circle.get_y_at_x(dry[0].x - dry[0].b/2)
    thrust, arm = 9.81*3**2/2, (circle.cy - (level + 1))/circle.r
    for method in (bishop_simplified, ordinary_method):
        assert method(wet).sum_driving - method(dry).sum_driving == pytest.approx(thrust*arm, rel=1e-6)
    assert bishop_simplified(wet).fos < bishop_simplified(dry).fos


def test_a_crack_never_raises_the_result():
    slope, soil = SlopeGeometry(GROUND), Soil("s", 20, 10, 32)
    plain = grid_search(slope, soil, n_cx=8, n_cy=8, n_r=5).fos_min
    for depth in (1, 3, 5, 8):
        for water in (0, depth):
            found = grid_search(slope, soil, n_cx=8, n_cy=8, n_r=5, crack=TensionCrack(depth, water))
            assert found.fos_min <= plain + 1e-12
            assert (found.crack is None) == (found.fos_min == plain)
    assert plain > grid_search(slope, soil, n_cx=8, n_cy=8, n_r=5, crack=TensionCrack(3, 3)).fos_min


def test_blank_water_depth_means_a_full_crack():
    full, blank = run(CLAYEY, crack_depth=3, crack_water=3), run(CLAYEY, crack_depth=3)
    assert blank["fos_char"] == full["fos_char"] < run(CLAYEY, crack_depth=3, crack_water=0)["fos_char"]
    assert blank["crack"]["water"] == 3 and any("taken as full" in w for w in blank["warnings"])
    assert not any("taken as full" in w for w in full["warnings"])


def test_crack_reduces_both_combinations_without_a_factor_on_the_water():
    plain, cracked = run(CLAYEY), run(CLAYEY, crack_depth=3)
    assert all(cracked[k]["fos_d"] < plain[k]["fos_d"] for k in ("comb1", "comb2"))
    soil = Soil("s", 20, math.degrees(math.atan(math.tan(math.radians(10))/1.25)), 32/1.25)
    own = grid_search(SlopeGeometry(GROUND), soil, search_zone=cracked["search_zone"], n_cx=12, n_cy=12, n_r=8,
                      crack=TensionCrack(3, 3))
    assert cracked["comb2"]["fos_d"] == pytest.approx(own.fos_min, abs=1e-4)


def test_theoretical_crack_depth_is_suggested():
    assert guards.crack_depth(20, 0, 30) == pytest.approx(3)
    assert guards.crack_depth(20, 30, 10) == pytest.approx(20*math.sqrt(3)/20)
    assert any("theoretical depth is about 3.8 m" in w for w in run(CLAYEY)["warnings"])


@pytest.mark.parametrize("change, text", [
    (dict(crack_depth=10), "not shallower than the slope is high"),
    (dict(crack_depth=2, crack_water=3), "deeper than the crack"),
    (dict(crack_water=2), "Enter the tension crack depth"),
    (dict(crack_depth=-1), "outside the accepted range"),
    (dict(crack_depth="abc"), "must be a number"),
])
def test_impossible_cracks_are_refused(change, text):
    out = api.run_slope_analysis({**CLAYEY, **change})
    assert not out["ok"] and "fos_char" not in out and any(text in e for e in out["errors"])


@pytest.mark.parametrize("change, text", [
    (dict(crack_depth=6), "deeper than half the slope height"),
    (dict(crack_depth=4.9), "deeper than the theoretical depth"),
    (dict(crack_depth=2, crack_water=0), "taken as dry"),
    (dict(crack_depth=2, c_k=0, phi_k=35), "theory gives no tension crack"),
])
def test_doubtful_cracks_run_with_a_warning(change, text):
    assert any(text in w for w in run(CLAYEY, **change)["warnings"])


# ── Surfaces of straight pieces ───────────────────────────────────────────────

@pytest.mark.parametrize("points", [GROUND, reflect(GROUND)])
@pytest.mark.parametrize("crack", [None, TensionCrack(3), TensionCrack(3, 3)])
def test_many_short_pieces_give_the_factor_of_the_circle(points, crack):
    slope, soil, circle = SlopeGeometry(points), Soil("s", 20, 10, 32), SlipCircle(30, 25, 25)
    arc = create_slices(slope, circle, soil, 200, crack=crack)
    span = arc[0].x - arc[0].b/2, arc[-1].x + arc[-1].b/2
    pieces = create_slices(slope, SlipPolyline(arc_corners((30, 25, 25), span, 200)), soil, 200, crack=crack)
    ours, theirs = spencer_method(pieces, kh=.1), spencer_method(arc, kh=.1)
    assert ours.fos == pytest.approx(theirs.fos, rel=2e-4)
    assert max(abs(ours.force_residual), abs(ours.moment_residual)) < 1e-6


def test_circular_methods_refuse_other_surfaces():
    slices = create_slices(SlopeGeometry(GROUND), SlipPolyline([(15, 10), (25, 2), (40, 0)]), Soil("s", 20, 30, 5), 30)
    for method in (bishop_simplified, ordinary_method):
        with pytest.raises(ValueError, match="circular"):
            method(slices)


def test_dry_sand_gives_the_exact_planar_factor():
    found = search_noncircular(SlopeGeometry(GROUND), Soil("sand", 19, 35, 0), model_floor=-5)
    assert found.fos == pytest.approx(math.tan(math.radians(35))/.5, rel=2e-3)


def test_mirrored_slope_gives_the_same_surface():
    options = dict(soil=Soil("s", 20, 10, 32), crack=TensionCrack(3, 3), kh=.1, model_floor=-5)
    a = search_noncircular(SlopeGeometry(GROUND), **options)
    b = search_noncircular(SlopeGeometry(reflect(GROUND)), **options)
    assert a.fos == pytest.approx(b.fos, rel=1e-6) and a.surface.points[0][0] == pytest.approx(60 - b.surface.points[-1][0], abs=1e-3)


def test_reported_surface_obeys_the_limits(full):
    for name in ("noncircular_spencer", "seismic_noncircular_tbdy2018"):
        method = full["methods"][name]
        points = method["surface"]
        tilt = [(b[1] - a[1])/(b[0] - a[0]) for a, b in zip(points, points[1:]) if b[0] - a[0] > 1e-4]
        assert all(q >= p - 1e-3 for p, q in zip(tilt, tilt[1:]))
        assert tilt[0] >= -math.tan(math.radians(75.1)) and tilt[-1] <= 1.001
        assert max(abs(method["force_residual"]), abs(method["moment_residual"])) < 1e-6
        slope = SlopeGeometry(GROUND)
        assert slope.get_y_at_x(points[0][0]) - points[0][1] == pytest.approx(1.5 if method["crack_used"] else 0, abs=1e-4)
        assert slope.get_y_at_x(points[-1][0]) == pytest.approx(points[-1][1], abs=1e-4)


# ── Results and status ────────────────────────────────────────────────────────

def test_weak_seam_is_missed_by_circles_and_found_by_the_other_search(circles_only, full):
    assert circles_only["fos_char"] > 1.3 and circles_only["status"] == guards.NOT_ASSESSED
    assert any("only circles were checked" in r for r in circles_only["not_assessed"])
    assert full["fos_char"] < 1.1 and full["governing_mechanism"] == "noncircular" and full["status"] == "FAIL"
    assert circles_only["fos_char_circular"] / full["methods"]["noncircular_spencer"]["fos"] > 1.2


def test_lower_factor_governs_every_check(full):
    static, quake = (full["methods"][k] for k in ("noncircular_spencer", "seismic_noncircular_tbdy2018"))
    assert full["fos_char"] == static["fos"] == full["comb1"]["fos_d"] == full["comb1"]["noncircular"]["fos"]
    for comb in (full["comb1"], full["comb2"]):
        assert comb["fos_d"] == min(comb["fos_circular"], comb["noncircular"]["fos"])
        assert comb["fos_circular"] == pytest.approx(comb["sum_resist"]/comb["sum_driving"], abs=1e-4)
    assert full["fos_d"] == full["comb2"]["fos_d"] and not full["ec7_da_passes"]
    assert full["governing"]["method"] == "seismic_noncircular_tbdy2018" and full["governing"]["fos"] == quake["fos"]
    assert full["da2"]["fos_char"] == static["fos"]


def test_uniform_ground_needs_no_second_search():
    same = [dict(layer, phi_k=28, c_k=8) for layer in SEAM]
    assert run(dict(slope_points=GROUND, stratigraphy=same))["status"] == "PASS"
    out = run(CLAYEY)
    assert out["status"] == "PASS" and out["methods"]["noncircular_spencer"] == {"enabled": False}
    assert out["comb1"]["noncircular"] is None and out["fos_char"] == out["fos_char_circular"]


def test_a_search_without_a_usable_surface_cannot_pass():
    steep = dict(slope_points=[(0, 10), (30, 10), (40, 0), (70, 0)], gamma=18, phi_k=0, c_k=80, noncircular=True,
                 model_floor=0)
    out = run(steep)
    assert out["fos_char"] > 1.3 and out["ec7_da_passes"] and out["status"] == guards.NOT_ASSESSED
    assert any("Enter a tension crack" in r for r in out["not_assessed"])
    assert run(steep, crack_depth=5)["comb1"]["noncircular"]["fos"] < out["fos_char"]


def test_reports_plot_and_record_show_both_features(full, tmp_path):
    text = "\n".join(api.slope_check_lines(full) + full["calculation_basis"]["lines"])
    for part in ("Tension crack: 1.5 m deep, 1.5 m of water", "non-circular", "Water thrust 0.5 x 9.81 x 1.5^2 = 11.04 kN/m",
                 f"DA1-C2 non-circular: F={full['comb2']['noncircular']['fos']:.4f}", "Seismic non-circular: F="):
        assert part in text
    api.export_pdf(full, str(tmp_path/"a.pdf"))
    api.export_docx(full, str(tmp_path/"a.docx"))
    from docx import Document
    document = "\n".join(p.text for p in Document(tmp_path/"a.docx").paragraphs)
    assert "DA1 circular and non-circular check only" in document
    assert api.export_slope_plot_png(full)[:4] == b"\x89PNG"


def test_exact_block_with_water_in_the_crack():
    """Priest 1993: one plane at 30 degrees, 15 m crack with 3.75 m of water, F = 1.049."""
    top = 60 - 25.981
    slices = create_slices(SlopeGeometry([(0, 30), (42.679, 30), (60, 0), (85, 0)]), SlipPolyline([(top, 15), (60, 0)]),
                           Soil("rock", 25, 30, 20), 50, crack=TensionCrack(15, 3.75))
    dry = spencer_method(slices).fos
    area, slope, length, t = 30*(42.679 - top) + 30*17.321/2 - 15*25.981/2, math.radians(30), 30, math.tan(math.radians(30))
    thrust = 9.81*3.75**2/2
    exact = (20*length + (25*area*math.cos(slope) - thrust*math.sin(slope))*t)/(25*area*math.sin(slope) + thrust*math.cos(slope))
    assert dry == pytest.approx(exact, rel=1e-3)

"""Retaining walls: ground that falls away, steep ground, tapered stems and walls that slide at once.

Background and trial cases: docs/ENGINEERING_CORRECTIONS.md, "Walls with falling ground and tapered stems".
Expected values come from verification/ec7.py, verification/wall_wedges.py and the formulas below, not from the app.
"""
from math import atan, cos, degrees, hypot, inf, radians, sin, tan

import numpy as np
import pytest

import api
from core import guards
from models.wall_geometry import RetainingWall
from verification import ec7
from verification.wall_wedges import sliding_limit

# The wall of the audit and a rounded one. Both had the status PASS with C2 sliding factors of 1.460 and 1.275.
AUDIT = dict(gamma=19, phi_k=35, H_wall=4, B_base=2.25, B_toe=.3, t_stem_base=.35, t_stem_top=.35, t_base=.45,
             beta_backfill=-20, delta_wall=20, surcharge_kpa=0, cover_front=.4)
ROUND = dict(gamma=19, phi_k=30, H_wall=5, B_base=3.3, B_toe=.5, t_stem_base=.4, t_stem_top=.4, t_base=.5,
             beta_backfill=-20, surcharge_kpa=0, cover_front=.5)
SLIDES = dict(gamma=19, phi_k=35, H_wall=4, B_base=2.4, B_toe=2, t_stem_base=.35, t_stem_top=.35, t_base=.45,
              surcharge_kpa=0, cover_front=.4)


def run(params, **changes):
    out = api.run_wall_analysis({**params, **changes})
    assert out["ok"], out["errors"]
    return out


def limits(p):
    """Upper limit of the C2 sliding factor from sliding blocks."""
    phi = ec7.design_phi(p["phi_k"], 1.25)
    return sliding_limit(p["H_wall"], p["B_base"], p["B_toe"], p["t_stem_base"], p["t_base"], p["gamma"],
                         p["beta_backfill"], phi, 2/3*phi, p.get("delta_wall", 0))


# ── 1. Ground that falls away behind the wall ─────────────────────────────────

@pytest.mark.parametrize("params", (AUDIT, ROUND))
def test_wall_with_falling_ground_no_longer_passes(params):
    out = run(params)
    factor = out["comb2"]["sliding"]["fos_d"]
    assert out["status"] == guards.FAIL and factor < 1
    assert factor <= limits(params)
    assert out["plane_friction"] == -20 and any("falls away" in w for w in out["warnings"])


def test_round_example_is_below_unity_by_both_limits():
    assert run(ROUND)["comb2"]["sliding"]["fos_d"] == pytest.approx(.721, abs=.001)
    assert limits(ROUND) == pytest.approx(.902, abs=.003)


@pytest.mark.parametrize("beta", (-5, -15, -20))
@pytest.mark.parametrize("q", (0, 10))
def test_falling_ground_matches_independent_code(beta, q):
    p = dict(ROUND, B_base=4.2, beta_backfill=beta, surcharge_kpa=q)
    out, args = run(p), (5, 4.2, .5, .4, .5, 19, 30, beta, q)
    for key in ("comb1", "comb2"):
        options = dict(phi_found=30, gamma_found=19, embed=.5)
        ref = ec7.wall(*args, key, **options)
        assert out[key]["sliding"]["H_drive"] == pytest.approx(ref["H"], abs=.01)
        assert out[key]["sliding"]["N_total"] == pytest.approx(ref["N"], abs=.01)
        assert out[key]["sliding"]["fos_d"] == pytest.approx(1/ref["sliding_use"], abs=.001)
        assert out[key]["overturn"]["MR"] == pytest.approx(ref["M_restoring"], abs=.01)
        assert out[key]["bearing"]["utilisation"] == pytest.approx(
            ec7.worst_wall(*args, key, **options)["bearing_use"], abs=.001)
    equ = ec7.wall_equ(*args)
    assert out["equ_overturn"]["fos_d"] == pytest.approx(equ["fos"], abs=.001)


@pytest.mark.parametrize("beta", (-20, -10, 0, 10, 20))
def test_sliding_blocks_and_rankine_agree_for_a_long_heel(beta):
    phi = ec7.design_phi(35, 1.25)
    ref = ec7.wall(4, 7, .3, .35, .45, 19, 35, beta, 0, "comb2", phi_found=35, gamma_found=19)
    assert sliding_limit(4, 7, .3, .35, .45, 19, beta, phi, 2/3*phi, 20) == pytest.approx(1/ref["sliding_use"], rel=1e-3)


def test_app_never_exceeds_the_upper_limit():
    for beta in (-3, -10, -18, 0, 12):
        for base in (2.6, 3.4):
            for friction in (0, 15):
                p = dict(ROUND, B_base=base, beta_backfill=beta, delta_wall=friction)
                assert run(p)["comb2"]["sliding"]["fos_d"] <= limits(p) + 1e-3, p


def test_stem_moment_with_falling_ground_is_coulomb_without_friction():
    """The stem is a wall face. Friction there would only lower the pressure."""
    for key, g_phi, g in (("comb1", 1, 1.35), ("comb2", 1.25, 1)):
        phi, beta = radians(ec7.design_phi(30, g_phi)), radians(-20)
        ka = cos(phi)**2/(1 + (sin(phi)*sin(phi - beta)/cos(beta))**.5)**2
        assert run(ROUND)["stem"]["design"][key]["M_Ed"] == pytest.approx(g*ka*19*5**3/6, abs=.01)


@pytest.mark.parametrize("beta", (-25, 25))
def test_ground_steeper_than_the_design_friction_angle_is_refused(beta):
    out = api.run_wall_analysis(dict(ROUND, phi_k=28, beta_backfill=beta))
    assert not out["ok"] and "Backfill slope" in out["error"] and "unstable" in out["error"]
    assert api.run_wall_analysis(dict(ROUND, phi_k=28, beta_backfill=beta*.88))["ok"]


def test_sloping_ground_needs_a_friction_angle():
    assert not api.run_wall_analysis(dict(ROUND, phi_k=0, c_k=50, beta_backfill=-5))["ok"]


# ── 2. Tapered stem: vertical front, sloping back with soil on it ─────────────

def polygon(points):
    """Area and first moment about x = 0 (shoelace)."""
    x, y = np.array(points, float).T
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    cross = x*y2 - x2*y
    return abs(cross.sum()/2), abs(((x + x2)*cross).sum()/6)


def test_stem_centroid_of_a_tapered_stem():
    wall = RetainingWall(6, 3.9, .8, .8, .3, .7)
    area, moment = polygon([(.8, 0), (1.6, 0), (1.1, 6), (.8, 6)])
    assert wall.x_stem_centroid == pytest.approx(moment/area) == pytest.approx(1.09394, abs=1e-5)


@pytest.mark.parametrize("beta", (0, 10, -10))
def test_tapered_stem_weights_match_the_drawn_shape(beta):
    out = run(ROUND, B_base=4, t_stem_base=.7, t_stem_top=.3, beta_backfill=beta, delta_wall=15)
    rise = (4 - .5 - .3)*tan(radians(beta))
    stem = polygon([(.5, 0), (1.2, 0), (.8, 5), (.5, 5)])
    soil = polygon([(1.2, 0), (4, 0), (4, 5 + rise), (.8, 5)])
    dead = 24*(stem[0] + 4*.5) + 19*soil[0]
    moment = 24*(stem[1] + 4*.5*2) + 19*soil[1]
    for key, g_phi, g in (("comb1", 1, 1.35), ("comb2", 1.25, 1)):
        push = g*ec7.rankine_sloping(ec7.design_phi(30, g_phi), beta)*19*(5.5 + rise)**2/2
        assert out[key]["sliding"]["H_drive"] == pytest.approx(push*cos(radians(beta)), abs=.01)
        assert out[key]["sliding"]["N_total"] == pytest.approx(dead + push*sin(radians(beta)), abs=.01)
        assert out[key]["overturn"]["MR"] == pytest.approx(moment + push*sin(radians(beta))*4, abs=.01)


@pytest.mark.parametrize("beta", (-20, 0, 12))
def test_picture_shows_the_slope_of_the_ground(beta):
    from exporters.plot_wall import plot_retaining_wall
    from matplotlib import pyplot as plt

    fig = plot_retaining_wall(run(ROUND, B_base=4, t_stem_base=.6, t_stem_top=.3, beta_backfill=beta))
    x, y = next(line for line in fig.axes[0].lines if line.get_label() == "ground").get_data()
    top = fig.axes[0].get_ylim()[1]
    plt.close(fig)
    assert top > max(y)
    assert (x[0], y[0]) == (.8, 5) and (y[1] - y[0])/(x[1] - x[0]) == pytest.approx(tan(radians(beta)))


def test_layered_soil_on_a_tapered_stem():
    levels = [(2, 17), (3.5, 19), (5, 21)]
    out = api.run_wall_analysis(dict(
        H_wall=5, B_base=4, B_toe=.5, t_stem_base=.7, t_stem_top=.3, t_base=.5, surcharge_kpa=0, gamma_found=19,
        phi_k_found=30, backfill_layers=[dict(gamma=g, phi_k=30, c_k=0, depth_bottom=z if z < 5 else None) for z, g in levels]))
    dead, moment, top = 24*(2.5 + 2), 24*(polygon([(.5, 0), (1.2, 0), (.8, 5), (.5, 5)])[1] + 4), 0
    for z, g in levels:
        area, first = polygon([(.8 + .08*top, -top), (4, -top), (4, -z), (.8 + .08*z, -z)])
        dead, moment, top = dead + g*area, moment + g*first, z
    assert out["comb2"]["sliding"]["N_total"] == pytest.approx(dead, abs=.01)
    assert out["comb2"]["overturn"]["MR"] == pytest.approx(moment, abs=.01)


@pytest.mark.parametrize("friction", (0, 15))
def test_tapered_stem_without_a_heel_leans_into_the_soil(friction):
    """Trial wedges on the sloping back: the thrust leans by the wall friction plus the slope of the back."""
    out = run(SLIDES, H_wall=3, B_base=2.5, B_toe=1.9, t_stem_base=.6, t_stem_top=.3, delta_wall=friction)
    assert out["wall"]["b_heel"] == 0
    lean = atan(.3/3)
    phi, tilt = radians(ec7.design_phi(35, 1.25)), radians(friction) + lean
    best = (0, 0)
    for angle in np.radians(np.linspace(30, 85, 5501)):
        weight = 19*3.45**2/2*(1/tan(angle) + tan(lean))
        push = weight*sin(angle - phi)/cos(angle - phi - tilt)
        best = max(best, (push*cos(tilt), push*sin(tilt)))
    assert out["comb2"]["sliding"]["H_drive"] == pytest.approx(best[0], abs=.01)
    dead = 24*(.45*3 + 2.5*.45)
    assert out["comb2"]["sliding"]["N_total"] == pytest.approx(dead + best[1], abs=.02)


@pytest.mark.parametrize("beta,delta,used,thrust,moment,use,stem,equ", (
    (0, 15, 0, 117.57, 851.13, .8546, 161.95, 3.231), (10, 5, 5, 154.87, 953.08, 1.3362, 176.49, 2.498),
    (10, 0, 0, 161.91, 898.88, 1.6654, 184.51, 2.254)))
def test_uniform_stems_with_level_or_rising_ground_do_not_change(beta, delta, used, thrust, moment, use, stem, equ):
    """Values of version 10b7f67."""
    out = run(ROUND, B_base=4, beta_backfill=beta, delta_wall=delta)
    c2 = out["comb2"]
    assert (out["plane_friction"], c2["sliding"]["H_drive"], c2["overturn"]["MR"], c2["bearing"]["utilisation"],
            out["stem"]["design"]["comb2"]["M_Ed"], out["equ_overturn"]["fos_d"]) == (used, thrust, moment, use, stem, equ)


# ── 3. Walls that fail at once ────────────────────────────────────────────────

def test_wall_that_slides_at_once_shows_fail(tmp_path):
    out = run(SLIDES)
    sliding, bearing = out["comb1"]["sliding"], out["comb1"]["bearing"]
    assert out["status"] == guards.FAIL and not sliding["passes"] and not bearing["passes"]
    assert sliding["H_drive"] > sliding["N_total"] and bearing["q_ult"] == 0 and bearing["utilisation"] == inf
    assert any("no bearing resistance" in w for w in out["warnings"])
    assert "∞" in " ".join(out["calculation_basis"]["lines"])
    api.export_wall_pdf(out, str(tmp_path/"a.pdf"))
    api.export_wall_docx(out, str(tmp_path/"a.docx"))
    from docx import Document
    from pypdf import PdfReader
    pdf = " ".join(page.extract_text() for page in PdfReader(tmp_path/"a.pdf").pages)
    word = " ".join(c.text for t in Document(tmp_path/"a.docx").tables for row in t.rows for c in row.cells)
    assert "FAIL" in pdf and "inf" not in pdf.split() and "∞" in pdf and "∞" in word
    assert api.export_wall_plot_png(out)[:4] == b"\x89PNG"


def test_undrained_foundation_that_slides_at_once_shows_fail():
    out = run(SLIDES, B_base=3, gamma_found=19, phi_k_found=0, c_k_found=10)
    assert out["status"] == guards.FAIL and out["comb2"]["bearing"]["q_ult"] == 0


def test_wall_that_tips_over_says_so():
    out = api.run_wall_analysis(dict(ROUND, B_base=1.5, B_toe=.3, beta_backfill=0))
    assert not out["ok"] and "tips over" in out["error"] and "base contact" in out["error"]


def test_page_shows_fail_for_a_wall_that_slides_at_once(qtbot):
    from desktop.pages.wall_page import WallPage

    page = WallPage()
    qtbot.addWidget(page)
    page._on_result(run(SLIDES))
    assert page.result_badge.text() == "FAIL ✗"
    assert page.results_table.item(0, 3).text() == "∞"
    assert "negative" in page.beta_field.toolTip().lower()

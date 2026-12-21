"""Check the independent audit. Production discrepancies belong in the strict run."""
import json
import math

import pytest

from verification import audit, reference, slopes, structures


def test_usace_em_1110_2_1902_fig_f11_reduced_bishop_table():
    # Published rounded numerator terms (col. 13) and total driving (col. 10).
    # Checks the residual solver only, not a reconstruction of the embankment.
    strengths = [33, 49, 52, 73, 67, 54, 70, 67, 79, 96]
    angles = [48, 43, 37, 31, 24, 18, 11, 4, -5, -15]
    terms = [(a, math.sin(math.radians(alpha)), math.tan(math.radians(phi)))
             for a, alpha, phi in zip(strengths, angles, [5]*5 + [2]*5)]
    assert reference.bishop(terms, 524) == pytest.approx(1.33, abs=.005)


def test_structure_evidence_can_be_saved_and_agrees():
    rows = list(structures.comparisons())
    assert json.loads(json.dumps(rows, allow_nan=False)) == rows
    cantilever = [r for r in rows if r["label"].startswith("cantilever")]
    assert len(cantilever) >= 30 and all(r["within"] for r in cantilever)


def test_bisection_refuses_missing_root():
    with pytest.raises(ValueError, match="not bracketed"):
        reference.root(lambda x: x*x+1, -1, 1)


@pytest.mark.parametrize("kh,kv", [(0, 0), (.1, 0), (.1, .05)])
def test_reference_is_invariant_to_orientation(kh, kv):
    soil = (19, 35, 1)
    points = slopes.profile()
    circle = slopes.CIRCLE
    high = reference.trial(points, circle, soil, 80, kh=kh, kv=kv)
    low = reference.trial(slopes.reflect(points), (18-circle[0], *circle[1:]), soil, 80,
                          kh=kh, kv=kv)
    assert high == pytest.approx(low, abs=1e-8)
    if kh:
        assert high < reference.trial(points, circle, soil, 80)


def test_independent_search_and_replay_agree_on_acads():
    pts = [(20, 35), (40, 35), (60, 25), (70, 25)]
    soil = (20, 19.6, 3)
    best = reference.sweep(pts, soil, 20, n=80)
    fixed = reference.trial(pts, best["circle"], soil, 80, span=best["span"])
    assert fixed == pytest.approx(best["fos"], abs=1e-8)
    assert fixed == pytest.approx(.987, rel=.02)
    assert best["min_y"] >= 20


def test_identical_layers_do_not_change_independent_solution():
    pts = slopes.profile()
    soil = (19, 35, 1)
    layers = [(2, *soil), (1, *soil), (-30, *soil)]
    a = reference.sweep(pts, soil, -30)
    b = reference.sweep(pts, soil, -30, layers=layers)
    assert b["fos"] == pytest.approx(a["fos"], abs=1e-8)
    replay = reference.trial(pts, b["circle"], soil, 80, span=b["span"], layers=layers)
    assert replay == pytest.approx(a["fos"], abs=1e-8)


def test_distinct_arcs_require_explicit_endpoints():
    circle = (12.202144317061144, 8.979646020299148, 8.981921006933563)
    with pytest.raises(ValueError, match="adjacent"):
        reference.trial(slopes.profile(), circle, (19, 24, 1), 80, span=[5.5, 12.404288634])


def test_two_intersection_counterexample_with_pyslope():
    pytest.importorskip("pyslope")
    circle = [11.9, 8.325, math.hypot(.1, 8.325)]
    case = dict(case="grid_12_20", inputs=slopes.request(slopes.profile(), (19, 24, 1)),
                independent=[dict(circle=circle, span=[5.5, 12])])
    row = next(slopes.replays([case]))
    assert row["same_arc"]
    assert row["reference"] < 1.30
    assert row["reference"] == pytest.approx(row["pyslope"], abs=1e-5)


def test_fixed_footprint_and_layer_audit():
    results = list(slopes.layered_trials())
    narrow = [row for row in results if row["start"] == 5.9]
    assert len(narrow) == 6
    for row in narrow:
        assert row["exact"] == pytest.approx(2)
        assert row["base_errors"] == 0
        assert max(row["max_u_error"], row["max_weight_error"]) < 1e-8


def test_sheet_envelope_includes_actual_reaction_arm():
    ref = reference.sheet(6, 20, 38, 3)
    ka = math.tan(math.radians(45-38/2))**2
    toe = 6+ref["d_min"]
    pressure = 10*ka*toe**2
    passive = 10*ref["d_min"]**2/ka
    assert ref["T_k"] == pytest.approx(pressure-passive)
    assert pressure*(2*toe/3-3) == pytest.approx(passive*(3+2*ref["d_min"]/3))
    depth = math.sqrt(ref["T_k"]/(10*ka))
    assert 3 < depth < 6
    assert ref["M_max"] == pytest.approx(ref["T_k"]*(depth-3)-20*ka*depth**3/6)


def test_warning_rules_distinguish_clipped_arc_and_decision_flip():
    row = dict(case="example", static_bishop=dict(gaps=[0, 2]), fos_char_circular=1.5,
               static_bishop_passes=True, independent=[dict(replay_480=1.2)],
               reference=None, passes=True, fos_char_infinite_slope=None)
    cases = [dict(case="original", error="direction"), row]
    bench = [dict(orientation=side, c=c, gaps=[0, 0], fos=1.5)
             for side in ("high-left", "low-left") for c in (0, 1, 5, 10)]
    result = list(audit.warnings(dict(cases=cases, bench_matrix=bench, fixed_trials=[],
                                     layered_trials=[], replays=[], structures=[], loukidis=[])))
    assert any(level == "HOLD" and "arc misses" in msg for level, msg in result)
    assert any(level == "HOLD" and "static PASS" in msg for level, msg in result)


def test_matched_published_components():
    rows = [r for r in structures.comparisons() if r["kind"] == "published component"]
    assert len(rows) == 15
    assert not [r["label"] for r in rows if not r["within"]]


@pytest.mark.parametrize("ru,kh,target", [(0, .432, .993), (.5, .132, .988)])
def test_loukidis_independent_toe_search(ru, kh, target):
    pts = [(-50, 25), (25, 25), (100, 0), (150, 0)]
    soil = (20, 30, 25)
    best = reference.sweep(pts, soil, -25, ru=ru, kh=kh, toe=100, divisions=48, n=120)
    assert best["span"][1] == 100
    assert best["fos"] == pytest.approx(target, rel=.02)
    replay = reference.trial(pts, best["circle"], soil, 120, span=best["span"],
                            ru=ru, kh=kh, centroid=True)
    assert replay == pytest.approx(best["fos"], abs=1e-8)

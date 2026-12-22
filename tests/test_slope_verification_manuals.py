"""Circular Bishop benchmarks. Source locators: docs/ENGINEERING_VERIFICATION.md."""
import math

import pytest

from core.search import grid_search
from models.geometry import SlopeGeometry
from models.soil import Soil
from verification import reference, slopes


@pytest.mark.parametrize("name,target", [("acads", .987), ("arai", 1.117),
                                         ("low", 1.439), ("li_lumb", 1.339),
                                         ("lodalen", .951)])
def test_published_bishop_sections(name, target):
    # RS2 #1, #12, #19, #27 and Bentley Lodalen (Table 236).
    params = dict(slopes.case_inputs())[name]
    row = slopes.snapshot(params)
    assert "error" not in row
    assert row["fos_char_circular"] == pytest.approx(target, rel=.01)
    assert max(map(abs, row["static_bishop"]["gaps"])) < 1e-4


def test_greco_four_layer_search_and_independent_replay():
    # Full Figure 37. Keep the 1.412 comparison in the strict audit; the
    # two-layer calibration cannot validate this double-sided four-layer case.
    params = dict(slopes.case_inputs())["greco"]
    result = slopes.snapshot(dict(params, num_slices=80))
    circle = result["static_bishop"]["circle"]
    layers = [(40, 20.38, 29, 49), (35, 17.64, 30, 0), (25, 20.38, 20, 7.84),
              (0, 17.64, 30, 0)]
    replay = reference.trial(params["slope_points"], [circle[k] for k in ("cx", "cy", "r")],
                             (20.38, 29, 49), 480, span=circle["span"], layers=layers)
    assert result["fos_char_circular"] == pytest.approx(replay, rel=.01)


def test_cutting_in_clay_surcharge_satisfies_moment_equilibrium():
    """
    Simplified analogue of the Eurocode cutting-in-clay surcharge example.

    Local reference:
    - Geostudio-Slope Stability Verification Manual-Oct2022.pdf
    - Section 2.45, page 99
    - Published Bishop overdesign factor = 1.173 with 35 kPa crest surcharge
    """
    slope = SlopeGeometry([(0.0, 10.0), (12.0, 10.0), (28.0, 0.0), (40.0, 0.0)])
    soil = Soil("Cutting clay", 20.0, 28.0, 10.0)

    result = grid_search(
        slope,
        soil=soil,
        n_cx=14,
        n_cy=12,
        n_r=8,
        num_slices=24,
        surcharge_kpa=35.0,
    )

    assert math.isfinite(result.fos_min)
    # Characteristic dry case, not the wet DA3 overdesign factor.
    rows = result.best_fos_result.slice_data
    t = math.tan(math.radians(28))
    terms = [(10*r["width"] + r["weight_total"]*t, math.sin(math.radians(r["alpha"])), t)
             for r in rows]
    drive = sum(r["weight_total"]*s for r, (_, s, _) in zip(rows, terms))
    assert result.fos_min == pytest.approx(reference.bishop(terms, drive), abs=1e-6)
    assert sum(r["weight_surcharge"] for r in rows) > 0

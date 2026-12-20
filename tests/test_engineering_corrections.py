"""Regression gates for the b10b02f engineering audit counterexamples."""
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

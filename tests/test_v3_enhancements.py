"""
v3.0 engineering, exporter, and API integration tests for GeoDesignApp.
"""

from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pypdf

import api
from core.search import _boundary_warning
from exporters.plot_foundation import plot_foundation_bearing
from exporters.plot_pile import plot_pile_capacity
from exporters.plot_sheet_pile import plot_sheet_pile


def _sample_pile_result() -> dict:
    res = api.run_pile_analysis({
        "pile_type": "driven",
        "material": "concrete",
        "diameter": 0.6,
        "length": 15.0,
        "Gk": 900.0,
        "Qk": 250.0,
        "layers": [
            {"label": "Firm Clay", "soil_type": "clay", "thickness": 6.0, "gamma": 18.5, "phi_k": 0.0, "c_k": 55.0},
            {"label": "Dense Sand", "soil_type": "sand", "thickness": 9.0, "gamma": 19.5, "phi_k": 35.0, "c_k": 0.0},
        ],
    })
    assert res["ok"], res.get("errors")
    return res


def _sample_sheet_pile_result() -> dict:
    res = api.run_sheet_pile_analysis({
        "h_retained": 6.0,
        "phi_k": 38.0,
        "gamma": 20.0,
        "prop_type": "propped_top",
    })
    assert res["ok"], res.get("errors")
    return res


def test_boundary_warning_detects_radius_limits():
    cx = [0.0, 2.0, 4.0, 6.0, 8.0]
    cy = [10.0, 12.0, 14.0, 16.0, 18.0]
    r = [5.0, 8.0, 11.0, 14.0]

    # Interior center + interior radius -> no warning
    assert _boundary_warning((2, 2, 1), cx, cy, r) is None

    # Interior center + min radius -> radius warning
    warn_r = _boundary_warning((2, 2, 0), cx, cy, r)
    assert warn_r is not None and "radius" in warn_r.lower()

    # Edge center + max radius -> combined center & radius warning
    warn_both = _boundary_warning((0, 2, 3), cx, cy, r)
    assert warn_both is not None and "center" in warn_both.lower() and "radius" in warn_both.lower()


def test_slope_api_exposes_ordinary_and_spencer_crosschecks():
    res = api.run_slope_analysis({
        "soil_name": "Stiff Clay",
        "gamma": 20.0,
        "phi_k": 25.0,
        "c_k": 10.0,
        "slope_points": [[0, 10], [10, 10], [20, 0], [30, 0]],
        "ru": 0.0,
        "n_cx": 8,
        "n_cy": 8,
        "n_r": 5,
        "num_slices": 16,
    })
    assert res["ok"], res.get("error")
    assert res["fos_ordinary"] is not None and res["fos_ordinary"] > 0
    assert res["fos_spencer"] is not None and res["fos_spencer"] > 0
    assert res["methods"]["ordinary"]["enabled"] is True
    assert res["methods"]["spencer"]["enabled"] is True


def test_slope_plot_renders_layered_phreatic_surcharge_and_seismic():
    res = api.run_slope_analysis({
        "slope_points": [[0, 10], [20, 10], [40, 0], [60, 0]],
        "stratigraphy": [
            {"soil_name": "Upper Clay", "gamma": 20.0, "phi_k": 29.0, "c_k": 49.0, "depth_bottom": 4.0},
            {"soil_name": "Weak Clay", "gamma": 19.0, "phi_k": 20.0, "c_k": 6.0, "depth_bottom": None},
        ],
        "phreatic_surface_points": [[20, 8], [35, 3], [60, 0]],
        "surcharge_kpa": 20.0,
        "tbdy2018_enabled": True,
        "SDS": 0.85,
        "FS": 1.20,
        "ground_class": "ZD",
        "kh": 0.10,
        "n_cx": 8,
        "n_cy": 8,
        "n_r": 5,
        "num_slices": 16,
    })
    assert res["ok"], res.get("error")
    png = api.export_slope_plot_png(res, dpi=90)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) > 15_000

    hm = api.export_heatmap_png(res, dpi=90)
    assert hm[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(hm) > 10_000


def test_foundation_plot_uses_equal_aspect_ratio():
    res = api.run_foundation_analysis({
        "soil_name": "Medium Sand",
        "gamma": 18.0,
        "phi_k": 30.0,
        "c_k": 0.0,
        "B": 2.0,
        "Df": 1.0,
        "Gk": 200.0,
        "Qk": 80.0,
    })
    assert res["ok"]
    fig = plot_foundation_bearing(res)
    ax = fig.get_axes()[0]
    assert ax.get_aspect() == 1.0
    plt.close(fig)


def test_pile_exporters_png_pdf_docx():
    res = _sample_pile_result()
    fig = plot_pile_capacity(res)
    assert len(fig.get_axes()) == 2
    plt.close(fig)

    png = api.export_pile_plot_png(res, dpi=100)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) > 15_000

    with tempfile.TemporaryDirectory() as tmpdir:
        pdf_path = os.path.join(tmpdir, "pile.pdf")
        docx_path = os.path.join(tmpdir, "pile.docx")
        api.export_pile_pdf(res, pdf_path, project="PileTest", job_ref="P-01")
        api.export_pile_docx(res, docx_path, project="PileTest", job_ref="P-01")

        assert os.path.getsize(pdf_path) > 15_000
        reader = pypdf.PdfReader(pdf_path)
        text = "\n".join(p.extract_text() or "" for p in reader.pages)
        assert "Axial Pile Capacity" in text

        assert os.path.getsize(docx_path) > 15_000
        with open(docx_path, "rb") as f:
            assert f.read(2) == b"PK"


def test_sheet_pile_plot_exporter():
    res = _sample_sheet_pile_result()
    fig = plot_sheet_pile(res)
    assert len(fig.get_axes()) == 2
    plt.close(fig)

    png = api.export_sheet_pile_plot_png(res, dpi=100)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) > 15_000


def test_unified_project_pdf_includes_all_five_modules():
    slope = api.run_slope_analysis({
        "soil_name": "Dense Sand",
        "gamma": 19.0,
        "phi_k": 35.0,
        "c_k": 0.0,
        "slope_points": [[0, 3], [6, 3], [12, 0], [18, 0]],
        "n_cx": 8,
        "n_cy": 8,
        "n_r": 5,
        "num_slices": 15,
    })
    fdn = api.run_foundation_analysis({
        "gamma": 18.0, "phi_k": 30.0, "B": 2.0, "Df": 1.0, "Gk": 200.0, "Qk": 80.0,
    })
    wall = api.run_wall_analysis({
        "gamma": 18.0, "phi_k": 30.0, "H_wall": 4.0, "B_base": 3.0, "B_toe": 0.8,
    })
    pile = _sample_pile_result()
    sp = _sample_sheet_pile_result()

    with tempfile.TemporaryDirectory() as tmpdir:
        out_pdf = os.path.join(tmpdir, "full_project.pdf")
        api.export_project_pdf(
            analyses=[slope, fdn, wall, pile, sp],
            out_path=out_pdf,
            project="Full 5-Module EC7 Suite",
            job_ref="ALL-001",
            calc_by="GEO",
            checked_by="QA",
        )
        reader = pypdf.PdfReader(out_pdf)
        assert len(reader.pages) >= 6
        full_text = "\n".join(p.extract_text() or "" for p in reader.pages)
        assert "Axial Pile Capacity" in full_text
        assert "Full calculation sheet not available" not in full_text

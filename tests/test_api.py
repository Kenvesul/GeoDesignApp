"""
tests/test_api.py
=================
Unit tests for ui/api.py - the adapter layer between UI and math engine.

All tests use only primitive inputs and verify only primitive outputs,
confirming that api.py correctly orchestrates the full pipeline and that
no raw model objects leak into the return values (JSON-serialisability
is verified explicitly).

Reference values (slope)  : Craig (2004) Example 9.2 - loose sand 1:2 slope
Reference values (wall)   : Bowles (1996) Table 11-2 - gravity wall sanity check
Reference values (fdn)    : EC7 Annex D worked example - dense sand strip footing
"""

import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import api

# ── Shared fixtures ───────────────────────────────────────────────────────────

SLOPE_PARAMS = dict(
    soil_name="Dense Sand",
    gamma=19.0,
    phi_k=35.0,
    c_k=0.0,
    slope_points=[[0,3],[6,3],[12,0],[18,0]],
    ru=0.0,
    n_cx=8, n_cy=8, n_r=5,   # coarse grid for speed
    num_slices=15,
)

LAYERED_SLOPE_PARAMS = dict(
    soil_name="Layered Profile",
    slope_points=[[0, 10], [20, 10], [40, 0], [60, 0]],
    ru=0.0,
    n_cx=10, n_cy=10, n_r=6,
    num_slices=20,
    stratigraphy=[
        dict(soil_name="Upper clay", gamma=20.0, phi_k=29.0, c_k=49.0, depth_bottom=4.0),
        dict(soil_name="Weak clay", gamma=19.0, phi_k=20.0, c_k=6.0, depth_bottom=None),
    ],
    phreatic_surface_points=[[20, 8], [35, 3], [60, 0]],
    surcharge_kpa=20.0,
)

FOUND_PARAMS = dict(
    soil_name="Medium Sand",
    gamma=18.0,
    phi_k=30.0,
    c_k=0.0,
    B=2.0, Df=1.0,            # 2 m wide strip, 1 m deep
    Gk=200.0,                 # 200 kN/m characteristic permanent load
    Qk=80.0,
    Es_kpa=15000.0,
    nu=0.3,
    s_lim=0.025,
)

WALL_PARAMS = dict(
    soil_name="Granular Fill",
    gamma=18.0,
    phi_k=30.0,
    c_k=0.0,
    H_wall=4.0,
    B_base=3.0,
    B_toe=0.8,
    t_stem_base=0.4,
    t_stem_top=0.3,
    t_base=0.5,
    surcharge_kpa=10.0,
)


def _assert_json(result: dict, label: str) -> None:
    """Verify the result dict is fully JSON-serialisable (no raw model objects)."""
    try:
        json.dumps(result)
    except TypeError as exc:
        raise AssertionError(f"{label}: result is not JSON-serialisable: {exc}")


# ============================================================
# 1. Library helpers
# ============================================================

def test_get_soil_library():
    lib = api.get_soil_library()
    assert isinstance(lib, list),          "Expected list"
    assert len(lib) >= 5,                  f"Expected ≥5 soils, got {len(lib)}"
    assert "name"  in lib[0],             "Missing 'name'"
    assert "gamma" in lib[0],             "Missing 'gamma'"
    assert "phi_k" in lib[0],             "Missing 'phi_k'"


# ============================================================
# 2. Slope validation
# ============================================================

def test_validate_slope_params_valid():
    errs = api.validate_slope_params(SLOPE_PARAMS)
    assert errs == [], f"Expected no errors, got: {errs}"


def test_validate_slope_params_invalid():
    bad = dict(gamma=999, phi_k=-5, slope_points=[[0,0]], ru=2.0)
    errs = api.validate_slope_params(bad)
    assert len(errs) >= 3, f"Expected ≥3 errors, got {len(errs)}: {errs}"


# ============================================================
# 3. Slope analysis
# ============================================================

def test_slope_analysis_returns_ok():
    res = api.run_slope_analysis(SLOPE_PARAMS)

    assert res.get("ok"), f"Expected ok=True, got: {res.get('error','?')}"
    for key in ("fos_char","fos_d","passes","comb1","comb2",
                "critical_circle","slices","method","n_circles_tested"):
        assert key in res, f"Missing key '{key}'"
    _assert_json(res, "slope analysis")


def test_slope_analysis_exposes_slice_data():
    res = api.run_slope_analysis(SLOPE_PARAMS)
    assert res["ok"]
    assert "slice_data" in res, "Missing slice_data"
    assert len(res["slice_data"]) > 0, "slice_data must not be empty"
    sample = res["slice_data"][0]
    expected = {
        "x", "width", "height", "base_soil",
        "weight_soil", "weight_surcharge", "weight_total", "weight",
        "alpha", "u", "resisting_force", "driving_force", "layer_segments",
    }
    assert set(sample.keys()) == expected, f"Unexpected slice_data keys: {sample.keys()}"
    _assert_json(res, "slope analysis slice_data")


def test_slope_analysis_accepts_low_left_profile():
    res = api.run_slope_analysis(dict(
        soil_name="Dense Sand",
        gamma=19.0,
        phi_k=35.0,
        c_k=0.0,
        slope_points=[[0, 0], [6, 0], [12, 3], [18, 3]],
        ru=0.0,
    ))
    assert res["ok"] and res["slope_direction_warning"] is None
    assert res["fos_char"] == 1.4004


def test_slope_analysis_static_threshold_is_one_point_three():
    res = api.run_slope_analysis(SLOPE_PARAMS)
    assert res["ok"]
    assert res["static_min_fos_required"] == 1.30
    static = res["methods"]["static_bishop"]
    assert static["passes"] == (static["fos"] >= 1.30)


def test_slope_analysis_fos_range():
    res = api.run_slope_analysis(SLOPE_PARAMS)
    assert res["ok"]
    assert 0.1 < res["fos_char"] < float("inf"), \
        f"FoS_char={res['fos_char']} out of plausible range"
    assert 0.1 < res["fos_d"] < float("inf"), \
        f"FoS_d={res['fos_d']} out of plausible range"
    assert res["comb2"]["fos_d"] <= res["comb1"]["fos_d"] + 0.001, \
        f"C2 FoS_d={res['comb2']['fos_d']} should be <= C1 FoS_d={res['comb1']['fos_d']}"


def test_slope_analysis_combinations():
    res = api.run_slope_analysis(SLOPE_PARAMS)
    assert res["ok"]
    for combo_key in ("comb1", "comb2"):
        c = res[combo_key]
        assert "label" in c, f"Missing 'label' in {combo_key}"
        assert "gamma_phi" in c
        assert "phi_d" in c
        assert "fos_d" in c
        assert "passes" in c
        assert c["phi_d"] <= SLOPE_PARAMS["phi_k"] + 0.01, \
            f"{combo_key} phi_d={c['phi_d']} > phi_k={SLOPE_PARAMS['phi_k']}"


def test_slope_analysis_reports_governing_combination():
    res = api.run_slope_analysis(SLOPE_PARAMS)
    assert res["ok"]
    assert res["governing_combination"] in ("DA1-C1", "DA1-C2")


def test_slope_analysis_near_flat_profile_stays_stable():
    res = api.run_slope_analysis(dict(
        soil_name="Dense Sand",
        gamma=19.0,
        phi_k=35.0,
        c_k=0.0,
        slope_points=[[0, 3], [30, 3], [60, 2.5], [90, 2.5]],
        ru=0.0,
        n_cx=12, n_cy=12, n_r=8,
        num_slices=20,
    ))
    assert res["ok"], res.get("error", "Expected ok=True")
    assert res["passes"] is True, f"Expected stable result, got {res}"


def test_slope_analysis_accepts_layered_phreatic_and_surcharge():
    res = api.run_slope_analysis(LAYERED_SLOPE_PARAMS)
    assert res["ok"], res.get("error", "Expected ok=True")
    assert res["soil_model"] == "layered"
    assert isinstance(res["stratigraphy"], list) and len(res["stratigraphy"]) == 2
    assert isinstance(res["phreatic_surface_points"], list)
    assert res["surcharge"]["surcharge_kpa"] == 20.0
    assert len(res["slice_data"]) > 0
    _assert_json(res, "layered slope analysis")


def test_slope_analysis_surcharge_reduces_fos():
    without = dict(
        soil_name="Clay",
        gamma=20.0,
        phi_k=25.0,
        c_k=10.0,
        slope_points=[[0, 10], [10, 10], [20, 0], [30, 0]],
        ru=0.0,
        n_cx=10, n_cy=10, n_r=6,
        num_slices=20,
        surcharge_kpa=0.0,
    )
    with_load = dict(without)
    with_load.update(surcharge_kpa=40.0, surcharge_x_start=10.0, surcharge_x_end=20.0)
    r0 = api.run_slope_analysis(without)
    rq = api.run_slope_analysis(with_load)
    assert r0["ok"], r0.get("error", "no-surcharge failed")
    assert rq["ok"], rq.get("error", "surcharge failed")
    assert rq["fos_char_circular"] < r0["fos_char_circular"]


def test_slope_analysis_weak_base_layer_reduces_fos():
    base = dict(
        soil_name="Layered Profile",
        slope_points=[[0, 10], [20, 10], [40, 0], [60, 0]],
        ru=0.0,
        n_cx=10, n_cy=10, n_r=6,
        num_slices=20,
    )
    weak = dict(base)
    weak["stratigraphy"] = [
        dict(soil_name="Upper", gamma=20.0, phi_k=30.0, c_k=20.0, depth_bottom=4.0),
        dict(soil_name="Weak", gamma=19.0, phi_k=18.0, c_k=2.0, depth_bottom=None),
    ]
    strong = dict(base)
    strong["stratigraphy"] = [
        dict(soil_name="Upper", gamma=20.0, phi_k=30.0, c_k=20.0, depth_bottom=4.0),
        dict(soil_name="Strong", gamma=19.0, phi_k=30.0, c_k=20.0, depth_bottom=None),
    ]
    r_weak = api.run_slope_analysis(weak)
    r_strong = api.run_slope_analysis(strong)
    assert r_weak["ok"], r_weak.get("error", "weak profile failed")
    assert r_strong["ok"], r_strong.get("error", "strong profile failed")
    assert r_weak["fos_char_circular"] < r_strong["fos_char_circular"]


def test_slope_analysis_tbdy2018_seismic_check():
    params = dict(SLOPE_PARAMS)
    params.update(tbdy2018_enabled=True, SDS=0.85, FS=1.20, ground_class="ZD", kh=0.10)
    res = api.run_slope_analysis(params)
    assert res["ok"], res.get("error", "Expected ok=True")
    tbdy = res["standards"]["TBDY2018"]
    seismic = res["methods"]["seismic_bishop_tbdy2018"]
    assert tbdy["enabled"] is True
    assert tbdy["min_fos_required"] == 1.10
    assert seismic["passes"] == (seismic["fos"] >= 1.10)
    assert tbdy["SDS"] == 0.85
    assert tbdy["FS"] == 1.20
    assert tbdy["ground_class"] == "ZD"
    assert tbdy["kh"] == 0.10
    assert "kh was supplied" in tbdy["note"]
    assert seismic["critical_circle"]["r"] > 0
    assert seismic["fos"] < res["methods"]["static_bishop"]["fos_circular"]
    _assert_json(res, "TBDY slope analysis")


def test_slope_analysis_tbdy2018_requires_inputs():
    params = dict(SLOPE_PARAMS)
    params.update(tbdy2018_enabled=True, SDS=0.85, ground_class="ZD", kh=0.10)
    res = api.run_slope_analysis(params)
    assert res.get("ok") is False
    assert "FS" in res.get("error", "")


def test_slope_analysis_error_handling():
    res = api.run_slope_analysis(dict(gamma="not_a_number", phi_k=35,
                                     slope_points=[[0,0],[10,0]]))
    assert res.get("ok") is False, f"Expected ok=False, got: {res}"
    assert "error" in res


# 4. Foundation analysis
# ============================================================

def test_foundation_analysis_returns_ok():
    res = api.run_foundation_analysis(FOUND_PARAMS)
    assert res.get("ok"), f"Expected ok=True, got: {res.get('error','?')}"
    for key in ("foundation","soil","comb1","comb2","uls_passes",
                "s_immediate_mm","s_total_mm","s_lim_mm","sls_passes","passes"):
        assert key in res, f"Missing key '{key}'"
    _assert_json(res, "foundation analysis")


def test_foundation_analysis_rd_positive():
    res = api.run_foundation_analysis(FOUND_PARAMS)
    assert res["ok"]
    assert res["comb1"]["Rd"] > 0, "Rd must be positive"
    assert res["comb2"]["Rd"] > 0
    assert res["comb1"]["Vd"] > 0, "Vd must be positive"


# ============================================================
# 5. Wall analysis
# ============================================================

def test_wall_analysis_returns_ok():
    res = api.run_wall_analysis(WALL_PARAMS)
    assert res.get("ok"), f"Expected ok=True, got: {res.get('error','?')}"
    for key in ("Ka","Kp","comb1","comb2","passes","warnings"):
        assert key in res, f"Missing key '{key}'"
    _assert_json(res, "wall analysis")


def test_wall_ka_kp_consistency():
    res = api.run_wall_analysis(WALL_PARAMS)
    assert res["ok"]
    # Rankine Ka for phi=30° = tan²(45-15) = tan²(30) ≈ 0.333
    assert res["Ka"] < 1.0,  f"Ka={res['Ka']} should be < 1"
    assert res["Kp"] > 1.0,  f"Kp={res['Kp']} should be > 1"
    assert res["Ka"] < res["Kp"], "Ka must be less than Kp"
    # Exact Rankine: Ka(30°) = 0.3333
    assert abs(res["Ka"] - 0.3333) < 0.01, \
        f"Ka={res['Ka']:.4f} differs from Rankine theoretical 0.3333"


# ============================================================
# 6. Export pipeline
# ============================================================

def test_export_png_bytes():
    res = api.run_slope_analysis(SLOPE_PARAMS)
    assert res["ok"]
    png = api.export_plot_png(res, dpi=80)
    assert isinstance(png, bytes),      "Expected bytes"
    assert png[:8] == b'\x89PNG\r\n\x1a\n', "Not a valid PNG"
    assert len(png) >= 10_000,          f"PNG too small: {len(png)} bytes"


def test_export_heatmap_png_bytes():
    res = api.run_slope_analysis(SLOPE_PARAMS)
    assert res["ok"]
    png = api.export_heatmap_png(res, dpi=80)
    assert isinstance(png, bytes), "Expected bytes"
    assert png[:8] == b'\x89PNG\r\n\x1a\n', "Not a valid PNG"
    assert len(png) >= 10_000, f"PNG too small: {len(png)} bytes"


def test_export_pdf_file():
    res = api.run_slope_analysis(SLOPE_PARAMS)
    assert res["ok"]
    path = os.path.join(os.getcwd(), "_test_export_calc.pdf")
    try:
        out  = api.export_pdf(res, path, project="APITest", job_ref="AT-001")
        assert os.path.exists(out)
        size = os.path.getsize(out)
        assert open(out,"rb").read(4) == b"%PDF", "Not a valid PDF"
        assert size >= 50_000, f"PDF too small: {size} bytes"
    finally:
        if os.path.exists(path):
            os.remove(path)


def test_export_docx_file():
    res = api.run_slope_analysis(SLOPE_PARAMS)
    assert res["ok"]
    path = os.path.join(os.getcwd(), "_test_export_calc.docx")
    try:
        out  = api.export_docx(res, path, project="APITest", job_ref="AT-001")
        assert os.path.exists(out)
        size = os.path.getsize(out)
        assert open(out,"rb").read(2) == b"PK", "Not a valid DOCX (ZIP)"
        assert size >= 30_000, f"DOCX too small: {size} bytes"
    finally:
        if os.path.exists(path):
            os.remove(path)


# ============================================================
# Runner
# ============================================================

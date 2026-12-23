"""Data files: the partial factors in data/ec7.json (EN 1997-1:2004 Annex A) and the soil library."""
import sys, os, json

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from models.soil import Soil

DATA_DIR = os.path.join(ROOT, "data")


# ---------------------------------------------------------------------------
#  Test 1 – EC7 JSON loads and contains correct DA1 partial factors
# ---------------------------------------------------------------------------

def test_ec7_json_partial_factors():
    """
    EC7 JSON must be valid and contain correct DA1 partial factor values from
    EN 1997-1:2004 Annex A Tables A.3 / A.4 / A.5.

    Key values checked:
        A1: gamma_G_unfav=1.35, gamma_Q_unfav=1.50
        A2: gamma_G_unfav=1.00, gamma_Q_unfav=1.30
        M1: gamma_phi=1.00, gamma_c=1.00
        M2: gamma_phi=1.25, gamma_c=1.25
        R1: bearing=1.00, sliding=1.00
    """
    path = os.path.join(DATA_DIR, "ec7.json")
    assert os.path.exists(path), f"FAIL: {path} does not exist"

    with open(path) as f:
        ec7 = json.load(f)

    checks = [
        ("actions.A1.gamma_G_unfav", ec7["actions"]["A1"]["gamma_G_unfav"], 1.35),
        ("actions.A1.gamma_Q_unfav", ec7["actions"]["A1"]["gamma_Q_unfav"], 1.50),
        ("actions.A2.gamma_G_unfav", ec7["actions"]["A2"]["gamma_G_unfav"], 1.00),
        ("actions.A2.gamma_Q_unfav", ec7["actions"]["A2"]["gamma_Q_unfav"], 1.30),
        ("materials.M1.gamma_phi",   ec7["materials"]["M1"]["gamma_phi"],   1.00),
        ("materials.M1.gamma_c",     ec7["materials"]["M1"]["gamma_c"],     1.00),
        ("materials.M2.gamma_phi",   ec7["materials"]["M2"]["gamma_phi"],   1.25),
        ("materials.M2.gamma_c",     ec7["materials"]["M2"]["gamma_c"],     1.25),
        ("resistance.R1.bearing",    ec7["resistance"]["R1"]["bearing"],    1.00),
        ("resistance.R1.sliding",    ec7["resistance"]["R1"]["sliding"],    1.00),
    ]

    for label, got, expected in checks:
        ok = abs(got - expected) < 1e-9
        assert ok, f"FAIL: {label} = {got}, expected {expected}"

    # DA1 structure check
    da1 = ec7["design_approaches"]["DA1"]
    assert da1["combination_1"]["actions"]   == "A1"
    assert da1["combination_1"]["materials"] == "M1"
    assert da1["combination_2"]["actions"]   == "A2"
    assert da1["combination_2"]["materials"] == "M2"


# ---------------------------------------------------------------------------
#  Test 2 – Soil library JSON: all presets produce valid Soil objects
# ---------------------------------------------------------------------------

def test_soil_library_valid_soils():
    """
    Every entry in soil_library.json must produce a valid Soil object
    (non-negative phi_k, c_k, positive gamma).
    """
    path = os.path.join(DATA_DIR, "soil_library.json")
    assert os.path.exists(path), f"FAIL: {path} does not exist"

    with open(path) as f:
        library = json.load(f)

    soils = library["soils"]
    assert len(soils) > 0, "FAIL: soil library is empty"

    for entry in soils:
        soil = Soil(
            name=entry["name"],
            unit_weight=entry["gamma"],
            friction_angle=entry["phi_k"],
            cohesion=entry["c_k"],
        )
        assert soil.gamma > 0,   f"FAIL [{entry['id']}]: gamma <= 0"
        assert soil.phi_k >= 0,  f"FAIL [{entry['id']}]: phi_k < 0"
        assert soil.c_k >= 0,    f"FAIL [{entry['id']}]: c_k < 0"

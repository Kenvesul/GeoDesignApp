"""Bounded v1 desktop project documents. Validate before touching any live widget."""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
import tempfile

import api
from api import guards


SCHEMA = "geodesignapp-project-v1"
MAX_BYTES = 1_048_576
MAX_LAYERS = 200
MAX_POINTS = 1_000
_MODULES = ("Slope", "Foundation", "Wall", "Pile", "Sheet Pile")
_METADATA = {"project", "job_ref", "client", "calc_by", "checked_by"}
_CHOICES = {
    "soil_model": ("homogeneous", "layered"),
    "water_mode": ("ru", "phreatic"),
    "surcharge_type": ("permanent", "variable"),
    "ground_class": api.TBDY2018_GROUND_CLASSES,
    "wall_type": ("cantilever", "L-wall", "counterfort"),
    "pile_type": ("driven", "bored", "CFA"),
    "material": ("concrete", "steel"),
    "prop_type": ("propped_top", "propped_mid", "cantilever"),
    "soil_type": ("clay", "sand"),
}
_FLAGS = {"tbdy2018_enabled", "noncircular", "distinct_found", "consol_enabled"}
# Only fields introduced after the original v1 format may be absent.
_LEGACY = {
    "Foundation": {"soil_name": "", "Hk_height": ""},
    "Wall": {"soil_name": "", "soil_model": "homogeneous", "layers": [], "cover_front": ""},
    "Slope": {"soil_name": "", "surcharge_type": "variable", "model_floor": "", "surcharge_x_start": "",
              "surcharge_x_end": "", "crack_depth": "", "crack_water": "", "noncircular": False},
    "Pile": {"model_factor": "", "z_w": ""},
    "Sheet Pile": {"soil_name": "", "overdig": "", "z_prop": "", "excavation_width": ""},
}
# Design factors added after annexes could be saved
_NEW_FACTORS = ("equ_phi", "hyd_g_dst", "hyd_g_stb")
_LAYER_KEYS = {
    "Slope": {"soil_name", "gamma", "phi_k", "c_k", "depth_bottom"},
    "Wall": {"soil_name", "gamma", "phi_k", "c_k", "depth_bottom"},
    "Pile": {"label", "soil_type", "thickness", "gamma", "phi_k", "c_k"},
}


def parse_polyline(text: str) -> list[list[float]]:
    points = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if len(points) >= MAX_POINTS:
            raise ValueError(f"Enter at most {MAX_POINTS} points per line profile.")
        parts = line.split(";" if ";" in line else ",")
        if len(parts) != 2:
            raise ValueError(f"Point on line {number}: enter one x and one y, such as 12.5, 3.0. "
                             "Write decimals with a point, not a comma.")
        points.append([guards.read_number(part, f"Point on line {number}") for part in parts])
    return points


def _keys(data, name, required, optional=()):
    if not isinstance(data, dict):
        raise ValueError(f"{name} must be an object.")
    if missing := set(required) - data.keys():
        raise ValueError(f"{name} is missing {min(missing)}.")
    if data.keys() - set(required) - set(optional):
        raise ValueError(f"{name} contains an unsupported field.")


def _text(value, label, limit=256):
    if not isinstance(value, str) or len(value) > limit or (value and not value.isprintable()):
        raise ValueError(f"{label} must be plain text up to {limit} characters.")


def _value(kind, key, value):
    if key in _CHOICES:
        if not isinstance(value, str) or value not in _CHOICES[key]:
            raise ValueError(f"Unknown {key} selection.")
    elif key in _FLAGS:
        if type(value) is not bool:
            raise ValueError(f"{key} must be true or false.")
    elif key in ("slope_points", "phreatic_points"):
        if not isinstance(value, str) or len(value) > 65_536 or any(
                not c.isprintable() and c not in "\t\r\n" for c in value):
            raise ValueError(f"Invalid {key} text.")
        parse_polyline(value)
    elif key in ("label", "soil_name"):
        _text(value, key)
    elif key == "depth_bottom" and value is None:
        return
    else:
        if isinstance(value, str):
            _text(value, key, 64)
            if not value.strip():
                return  # incomplete drafts are allowed; run-time validation is still mandatory
        elif (type(value) not in (int, float) or
              (isinstance(value, int) and value.bit_length() > 128) or not math.isfinite(value)):
            raise ValueError(f"{key} must be a finite number.")
        error, _ = guards.check_number(guards.LIMITS[kind][key], value, key)
        if error:
            raise ValueError(error)


def _layers(name, layers, required):
    if not isinstance(layers, list) or len(layers) > MAX_LAYERS or (required and not layers):
        raise ValueError(f"{name}: expected a layer list with at most {MAX_LAYERS} rows.")
    for i, layer in enumerate(layers, 1):
        _keys(layer, f"{name} layer {i}", _LAYER_KEYS[name], ("K_s", "alpha") if name == "Pile" else ())
        for key, value in layer.items():
            _value(name.lower() + "_layer", key, value)


def missing_factors(data: dict) -> dict:
    """EN values for the design factors that an older project's national annex does not have."""
    profile = data.get("national_annex") if isinstance(data, dict) else None
    factors = profile.get("factors") if isinstance(profile, dict) else None
    if not isinstance(factors, dict):
        return {}
    default = api.get_design_basis()["factors"]
    return {key: default[key] for key in _NEW_FACTORS if key not in factors}


def validate(data: dict, template: dict) -> dict:
    """Use the original startup form's keys, never another project's values."""
    _keys(data, "Project", {"schema", "metadata", "modules"}, {"national_annex"})
    if data["schema"] != SCHEMA:
        raise ValueError(f"Unsupported project version. Expected {SCHEMA}.")
    meta = data["metadata"]
    _keys(meta, "Project metadata", _METADATA)
    for key, value in meta.items():
        _text(value, key)
    profile = data.get("national_annex")
    if profile is not None:
        added = missing_factors(data)
        if added:
            profile = {**profile, "factors": {**profile["factors"], **added}}
        profile = api.get_design_basis(profile)
    _keys(data["modules"], "Project modules", _MODULES)
    modules = {}
    for name in _MODULES:
        values = data["modules"][name]
        legacy = _LEGACY.get(name, {})
        keys = template["modules"][name].keys()
        _keys(values, name, keys - legacy.keys(), legacy)
        state = {**legacy, **values}
        for key, value in state.items():
            if key == "layers":
                _layers(name, value, name == "Pile" or state.get("soil_model") == "layered")
            else:
                _value(name.lower().replace(" ", "_"), key, value)
        modules[name] = state
    error = guards.search_size_error(modules["Slope"])
    if error:
        raise ValueError(error)
    return dict(schema=SCHEMA, metadata=dict(meta), national_annex=profile, modules=modules)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate project field. The intended value is ambiguous.")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Project numbers must be finite.")


def _check_depth(text):
    # Count delimiters outside strings before parsing. JSON strings can escape quotes.
    depth = 0
    in_string = False
    for match in re.finditer(r'\\.|["{}\[\]]', text):
        token = match.group()
        if token == '"':
            in_string = not in_string
        elif not in_string and len(token) == 1:
            depth += 1 if token in "[{" else -1
            if depth > 12:
                raise ValueError("Project JSON nesting exceeds the v1 limit.")


def read(path: Path) -> dict:
    with path.open("rb") as source:
        raw = source.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Project exceeds the 1 MiB limit.")
    try:
        text = raw.decode("utf-8-sig")
        _check_depth(text)
        return json.loads(text, object_pairs_hook=_unique, parse_constant=_reject_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Invalid UTF-8 project JSON or excessive nesting.") from exc


def save(path: Path, data: dict, template: dict) -> None:
    checked = validate(data, template)
    payload = json.dumps(checked, indent=2, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(payload) > MAX_BYTES:
        raise ValueError("Project exceeds the 1 MiB limit.")
    # Same directory keeps the final replace on one filesystem. Close before replacing on Windows.
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=".geoproj-", suffix=".tmp",
                                         delete=False) as stream:
            temp = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        temp = None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)

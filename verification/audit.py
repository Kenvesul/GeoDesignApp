"""Run from the repository root: python -m verification.audit --strict"""
import argparse
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path

from . import benchmarks, slopes, structures


def warnings(data):
    """Deterministic review rules. These are not acceptance criteria for design."""
    cases = {row["case"]: row for row in data["cases"]}
    if "error" in cases["original"]:
        yield "REVIEW", "Original low-left slope rejected. See cases.json for reflected inputs."
    for name, row in cases.items():
        if "error" in row:
            if name != "original":
                yield "HOLD", f"{name}: could not run: {row['error']}"
            continue
        for method in ("static_bishop", "seismic_bishop_tbdy2018"):
            if method not in row:
                continue
            if row[method].get("tensile_slices"):
                yield "REVIEW", f"{name}/{method}: tensile effective normal force at slices {row[method]['tensile_slices']}."
            if row[method].get("face_fraction", 1) < .5:
                yield "REVIEW", f"{name}/{method}: deep arc, less than half the span overlaps inclined ground."
            gap = max(map(abs, row[method]["gaps"]))
            if gap > .05:
                yield "HOLD", f"{name}/{method}: arc misses surface by {gap:.3f} m."
        if row.get("independent"):
            trial = row["independent"][-1]["replay_480"]
            computed = row["fos_char_circular"]
            if row["static_bishop_passes"] and trial < 1.30:
                yield "HOLD", f"{name}: static PASS {computed:.4f} but feasible arc {trial:.4f} < 1.30."
            replay = row.get("app_arc_replay_1920")
            if replay is not None and abs(computed/replay - 1) > .005:
                yield "REVIEW", f"{name}: selected-circle FoS differs from 1920-slice replay by > 0.5%."
            if replay is not None and row["static_bishop_passes"] and replay < 1.30:
                yield "HOLD", f"{name}: static PASS but selected-circle replay < 1.30."
            if row["reference"] is not None:
                for key, value in (("API", computed), ("independent", trial)):
                    error = value/row["reference"]-1
                    if abs(error) > .02:
                        yield "REVIEW", f"{name}: {key} differs from published Bishop by {error:+.1%}."
        if row.get("fixed_seismic"):
            ref = row["fixed_seismic"]
            if row["seismic_bishop_tbdy2018"]["passes"] and max(ref["signed"], ref["centroid"]) < 1.10:
                yield "HOLD", f"{name}: seismic PASS but both adverse trial checks are below 1.10."
        if row["passes"] and row["fos_char_infinite_slope"] is not None and row["fos_char"] < 1.30:
            yield "REVIEW", f"{name}: overall PASS with planar FoS below circular threshold."
    for side in ("low-left", "high-left"):
        rows = [r for r in data["bench_matrix"] if r["orientation"] == side]
        invalid = sum(max(map(abs, r["gaps"])) > .05 for r in rows)
        if invalid:
            yield "HOLD", f"{side}: {invalid}/{len(rows)} selected bench arcs miss the surface by > 5 cm."
        for c in (0, 1, 5, 10):
            values = [r["fos"] for r in rows if r["c"] == c]
            spread = max(values)/min(values)-1
            if spread > .005:
                yield "REVIEW", f"{side} c={c}: circular bench spread (max/min - 1) {spread:.1%}."
    for side in ("high_left", "low_left"):
        fixed = data["fixed_trials"]
        if any(not r[side]["converged"] for r in fixed):
            yield "HOLD", f"{side}: fixed Bishop iteration failed."
        if any(not r[side]["spencer_converged"] or
               max(abs(r[side][field]) for field in ("force_residual", "moment_residual")) > 1e-7
               for r in fixed):
            yield "HOLD", f"{side}: Spencer force or moment residual above tolerance."
        if any(r[side]["contact_warning"] for r in fixed):
            yield "REVIEW", f"{side}: tensile effective normal force on some Spencer slices."
        if any(abs(r[side]["fos"]/r["centroid"]-1) > .005 for r in fixed):
            yield "HOLD", f"{side}: fixed-circle Bishop differs from centroid replay by > 0.5%."
        if fixed and all(abs(r[side]["fos"]-r[side]["spencer"]) < 1e-5 for r in fixed):
            yield "REVIEW", f"{side}: Spencer tracks Bishop in every fixed trial. Check independence."
    for r in data["loukidis"]:
        if abs(r["centroid_replay"]/r["published"]-1) > .02:
            yield "REVIEW", f"Loukidis kh={r['kh']}: independent replay outside 2% band."
        if abs(r["app_fixed"]/r["centroid_replay"]-1) > .02:
            yield "HOLD", f"Loukidis kh={r['kh']}: app trial differs from centroid replay by > 2%."
    for r in data["replays"]:
        name = r["case"]+"/"+r["label"]
        if not r["same_arc"]:
            yield "REVIEW", f"{name}: PySlope used different endpoints. Exclude from parity."
        elif abs(r["pyslope"]-r["reference"]) > .001:
            yield "HOLD", f"{name}: independent replay differs from PySlope by > 0.001."
        if max(abs(x-y) for x, y in zip(r["app_span"], r["span"])) > .02:
            yield "REVIEW", f"{name}: app used a different arc. Exclude from fixed-arc parity."
        elif abs(r["app"]/r["reference"]-1) > .005:
            yield "HOLD", f"{name}: app fixed-arc FoS differs by > 0.5%."
    layers = data["layered_trials"]
    if any(r["base_errors"] or max(r["max_weight_error"], r["max_u_error"]) > 1e-8 for r in layers):
        yield "HOLD", "Base, weight or pore pressure mismatch."
    if any(abs(r["load"]-r["exact"]) > .01 for r in layers):
        yield "HOLD", "Surcharge resultant differs from exact footprint by > 0.01 kN/m."
    for r in data.get("surfaces", ()):
        if abs(r["app"]/r["reference"]-1) > .003:
            yield "HOLD", f"{r['case']}, {r['quantity']}: app {r['app']:.4f}, separate solver {r['reference']:.4f}."
    for r in data["structures"]:
        if not r["within"]:
            level = "REVIEW" if r["kind"] in ("different model", "sensitivity", "label") else "HOLD"
            yield level, f"{r['label']}: {r['actual']:.6g} vs {r['reference']:.6g} ({r['kind']})."
    for r in data.get("benchmarks", ()):
        for problem in r["problems"]:
            yield "HOLD", f"{r['case']}, {r['quantity']}: {problem}."
        if r["side"] == "less safe":
            yield "REVIEW", f"{r['case']}, {r['quantity']}: less cautious than the source by {abs(r['difference']):.0%}. {r['cause']}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write evidence JSON into this directory")
    parser.add_argument("--strict", action="store_true", help="return 1 when HOLDs remain")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    data = {}
    for fn in (slopes.cases, slopes.bench_matrix, slopes.fixed_trials, slopes.layered_trials,
               slopes.surfaces, slopes.loukidis, structures.comparisons):
        key = "structures" if fn == structures.comparisons else fn.__name__
        print(f"Running {key}", flush=True)
        data[key] = list(fn())
    data["replays"] = list(slopes.replays(data["cases"]))
    print("Running benchmarks", flush=True)
    data["benchmarks"] = [dict(r._asdict(), difference=r.difference, side=r.side, problems=r.problems)
                          for r in benchmarks.rows()]
    issues = list(warnings(data))
    holds = sum(level == "HOLD" for level, _ in issues)
    data["warnings"] = dict(
        platform=platform.system(), python=platform.python_version(),
        numpy=version("numpy"), pyslope=version("pyslope"),
        scope="AI review only. No sign-off or automatic recalibration.",
        counts={name: len(items) for name, items in data.items()},
        holds=holds, reviews=len(issues)-holds,
        findings=[dict(level=level, message=message) for level, message in issues])
    for level, message in issues:
        print(f"AI WARNING [{level}] {message}")
    if args.output:
        args.output.mkdir(exist_ok=True, parents=True)
        for name, records in data.items():
            (args.output / (name + ".json")).write_text(
                json.dumps(records, indent=2, allow_nan=False)+"\n", encoding="utf-8", newline="\n")
    print(f"{holds} HOLD, {len(issues)-holds} REVIEW. Not approval for design.")
    return int(args.strict and holds > 0)


if __name__ == "__main__":
    raise SystemExit(main())

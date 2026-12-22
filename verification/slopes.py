"""Exercise the public slope entry point and isolate core-level effects."""
import math
from itertools import product

import api
from core.limit_equilibrium import bishop_simplified, spencer_method
from core.search import grid_search
from core.slicer import create_slices
from models.geometry import SlipCircle, SlopeGeometry
from models.soil import Soil

from .ec7 import design_phi
from .reference import circle_methods, surface_spencer, sweep, trial


def reflect(points):
    return [(points[0][0] + points[-1][0] - x, y) for x, y in reversed(points)]


def profile(toe=6, crest=6):
    return [(0, 3), (crest, 3), (crest+6, 0), (crest+6+toe, 0)]


def request(points, soil, **kwargs):
    gamma, phi, c = soil
    return dict(slope_points=points, gamma=gamma, phi_k=phi, c_k=c, **kwargs)


def arc(points, circle, x0, x1):
    """Flag open boundaries separately from face overlap (not a design filter)."""
    ground = SlopeGeometry(points)
    gaps = []
    for x in (x0, x1):
        x = min(ground.x_max, max(ground.x_min, x))
        rad = circle.r**2 - (x-circle.cx)**2
        gaps.append(ground.get_y_at_x(x) - circle.cy + math.sqrt(max(0, rad)))
    overlap = sum(max(0, min(x1, b)-max(x0, a))
                  for (a, ya), (b, yb) in zip(points, points[1:]) if yb != ya)
    return dict(span=[x0, x1], gaps=gaps, face_fraction=overlap/(x1-x0))


def bench_matrix():
    for c, toe, crest in product((0, 1, 5, 10), (2, 6, 9), (2, 6, 9)):
        points = profile(toe, crest)
        for direction, pts in (("high-left", points), ("low-left", reflect(points))):
            result = grid_search(SlopeGeometry(pts), soil=Soil("bench", 19, 35, c),
                                 n_cx=12, n_cy=12, n_r=8, num_slices=20)
            circle = result.critical_circle
            slices = result.best_fos_result.slice_data
            start = slices[0]["x"] - slices[0]["width"]/2
            end = slices[-1]["x"] + slices[-1]["width"]/2
            yield dict(c=c, toe=toe, crest=crest, orientation=direction, fos=result.fos_min,
                       r_max=result.r_range[1], circle=[circle.cx, circle.cy, circle.r],
                       valid=result.n_valid, boundary_warning=result.boundary_warning,
                       **arc(pts, circle, start, end))


def snapshot(params):
    result = api.run_slope_analysis(params)
    if not result["ok"]:
        return dict(inputs=params, error=result.get("error", result.get("errors")))
    out = {k: result[k] for k in (
        "passes", "static_bishop_passes", "fos_char", "fos_char_circular",
        "fos_char_infinite_slope", "fos_ordinary", "fos_spencer", "ec7_da_passes",
        "governing", "governing_mechanism", "standards", "search_zone", "warnings")}
    for method in ("static_bishop", "seismic_bishop_tbdy2018"):
        m = result["methods"][method]
        if m["enabled"]:
            cc = m["critical_circle"]
            slices = m["slice_data"]
            start = slices[0]["x"] - slices[0]["width"]/2
            end = slices[-1]["x"] + slices[-1]["width"]/2
            circle = SlipCircle(cc["cx"], cc["cy"], cc["r"])
            out[method] = dict(circle=cc, fos=m["fos"], passes=m["passes"],
                               tensile_slices=m["tensile_slices"],
                               **arc(params["slope_points"], circle, start, end))
    return dict(inputs=params, **out)


def case_inputs():
    yield "original", request(reflect(profile()), (19, 35, 0))
    for c in (0, 1, 5, 10):
        yield f"bench_c{c}", request(profile(), (19, 35, c))
    for end in (39, 40, 45):
        pts = reflect([(0, 0), (10, 0), (24, 5), (26, 7), (end, 7)])
        yield f"stepped_{end}", request(pts, (20, 25, 10))
    for phi in (26.4, 30):
        yield f"planar_{phi}", request(profile(), (19, phi, 0))
    for kh in (0, .1):
        yield f"earthquake_{kh}", request(profile(), (19, 35, 0), tbdy2018_enabled=True,
                                          ground_class="ZD", SDS=.85, FS=1.2, kh=kh)
    yield "earthquake_limit", request(profile(), (19, 26.5, 1), tbdy2018_enabled=True,
                                      ground_class="ZD", SDS=.85, FS=1.2, kh=.1)
    for n, nr, slices in ((8, 5, 20), (12, 8, 20), (16, 12, 20), (12, 8, 80)):
        yield f"grid_{n}_{slices}", request(profile(), (19, 24, 1), n_cx=n, n_cy=n,
                                             n_r=nr, num_slices=slices)
    yield "layered", dict(slope_points=profile(), stratigraphy=layers(),
                          phreatic_surface_points=water_line(), surcharge_kpa=20,
                          surcharge_x_start=4, surcharge_x_end=6)
    yield "acads", request([(20, 35), (40, 35), (60, 25), (70, 25)], (20, 19.6, 3))
    yield "li_lumb", request([(0, 15), (5, 15), (15, 5), (20, 5)], (18, 30, 18), ru=.2)
    yield "arai", request(reflect([(0, 15), (18, 15), (48, 35), (66, 35)]), (18.82, 15, 41.65),
                          phreatic_surface_points=reflect([(0, 15), (18, 15), (30, 23),
                                                           (48, 29), (66, 32)]))
    yield "low", dict(slope_points=[(0, 13.5), (20, 13.5), (38, 7.5), (60, 7.5)],
                      stratigraphy=[dict(soil_name=name, gamma=18, phi_k=0, c_k=cu, depth_bottom=z)
                                    for name, cu, z in (("top", 30, 4.5), ("middle", 20, 9),
                                                        ("bottom", 150, None))])
    yield "james_bay", dict(
        slope_points=[(0, 36), (40, 36), (58, 30), (114, 30), (132, 24), (165, 24)],
        stratigraphy=[dict(soil_name=name, gamma=g, phi_k=p, c_k=c, depth_bottom=z)
                      for name, g, p, c, z in (("Sand", 20, 30, 0, 12), ("Crust", 18.8, 0, 43, 16),
                                              ("Marine", 18.8, 0, 34.5, 24),
                                              ("Lacustrine", 20.3, 0, 31.2, 30.5),
                                              ("Till", 20.6, 29, 34, None))])
    yield "greco", dict(
        slope_points=reflect([(0, 40), (60, 40), (180, 100), (200, 100), (260, 70)]),
        stratigraphy=[dict(soil_name=name, gamma=g, phi_k=p, c_k=c, depth_bottom=z)
                      for name, g, p, c, z in (("top", 20.38, 29, 49, 60),
                                              ("second", 17.64, 30, 0, 65),
                                              ("third", 20.38, 20, 7.84, 75),
                                              ("bottom", 17.64, 30, 0, None))])
    yield "lodalen", request(
        [(0, 41.25), (10, 41.25), (12, 40), (16, 40), (50, 20), (80, 20)],
        (19.1, 27.1, 10.5), phreatic_surface_points=[
            (0, 34.61), (13.095, 33.367), (25.929, 30.483), (38.296, 26.003),
            (50, 20), (80, 20)])


def cases():
    # Source name -> (lower boundary, published Bishop value). Not code thresholds.
    references = {"acads": (20, .987), "li_lumb": (0, 1.339), "lodalen": (0, .951),
                  "arai": (0, 1.117), "low": (0, 1.439), "greco": (0, 1.412),
                  "james_bay": (5.5, 1.461)}
    for name, params in case_inputs():
        print(name, flush=True)
        data = snapshot(params)
        if name == "earthquake_limit":
            circle = [11.9, 8.325, math.hypot(.1, 8.325)]
            soil = (params["gamma"], params["phi_k"], params["c_k"])
            data["fixed_seismic"] = dict(
                circle=circle, slices=480, static=trial(profile(), circle, soil, 480),
                signed=trial(profile(), circle, soil, 480, kh=params["kh"]),
                centroid=trial(profile(), circle, soil, 480, kh=params["kh"], centroid=True))
        if name in references or name in ("grid_12_20", "bench_c1", "bench_c5", "bench_c10"):
            bottom, target = references.get(name, (-30, None))
            pts = params["slope_points"]
            kwargs = dict(ru=params.get("ru", 0), water=params.get("phreatic_surface_points"))
            if "stratigraphy" in params:
                crest = max(y for x, y in pts)
                kwargs["layers"] = [
                    (crest-layer["depth_bottom"] if layer["depth_bottom"] else bottom,
                     layer["gamma"], layer["phi_k"], layer["c_k"])
                    for layer in params["stratigraphy"]]
                soil = kwargs["layers"][0][1:]
                if name == "james_bay":
                    # Fig. 131 uses impenetrable till. The API can only model
                    # Table 111 strength; the reference excludes that layer.
                    kwargs["layers"].pop()
            else:
                soil = (params["gamma"], params["phi_k"], params["c_k"])
            checks = []
            for n, divisions in ((40, 6), (120, 12)):
                best = sweep(pts, soil, bottom, n=n, divisions=divisions, **kwargs)
                best["replay_480"] = trial(pts, best["circle"], soil, 480,
                                           span=best["span"], **kwargs)
                best["face_fraction"] = arc(pts, SlipCircle(*best["circle"]),
                                            *best["span"])["face_fraction"]
                checks.append(best)
            data.update(reference=target, bottom=bottom, independent=checks)
            if target is not None and "static_bishop" in data:
                selected = data["static_bishop"]["circle"]
                xyz = [selected[k] for k in ("cx", "cy", "r")]
                data["app_arc_replay_1920"] = trial(pts, xyz, soil, 1920, span=selected["span"], **kwargs)
        yield dict(case=name, **data)


def loukidis():
    """GeoStudio Tables 105-106. No invented site class or spectral inputs."""
    pts = reflect([(-50, 0), (0, 0), (75, 25), (150, 25)])
    soil = (20, 30, 25)
    for ru, kh, published in ((0, .432, .993), (.5, .132, .988)):
        sr = grid_search(SlopeGeometry(pts), soil=Soil("test", *soil), ru=ru, kh=kh,
                         n_cx=12, n_cy=12, n_r=8, num_slices=20)
        best = sweep(pts, soil, -25, ru=ru, kh=kh, n=120, divisions=48, toe=100)
        circle = best["circle"]
        replay = trial(pts, circle, soil, 480, span=best["span"], ru=ru, kh=kh, centroid=True)
        slices = create_slices(SlopeGeometry(pts), SlipCircle(*circle), soil=Soil("test", *soil),
                               num_slices=480)
        yield dict(kh=kh, ru=ru, published=published, unconstrained_core=sr.fos_min,
                   independent=best, centroid_replay=replay,
                   signed_replay=trial(pts, circle, soil, 480, span=best["span"], ru=ru, kh=kh),
                   app_fixed=bishop_simplified(slices, ru=ru, kh=kh).fos,
                   app_span=[slices[0].x-slices[0].b/2, slices[-1].x+slices[-1].b/2])


def replays(cases):
    """Translate one physical arc at a time into PySlope's internal coordinates."""
    from pyslope import Material, Slope

    for case in cases:
        if case["case"] not in ("bench_c1", "bench_c5", "bench_c10", "grid_12_20"):
            continue
        params = case["inputs"]
        soil = (params["gamma"], params["phi_k"], params["c_k"])
        test = case["independent"][-1]
        circles = [("sweep", test["circle"], test["span"])]
        if case["case"] == "grid_12_20":
            # Two intersections only, no additional root on the toe bench.
            circles.append(("two_roots", [11.9, 8.325, math.hypot(.1, 8.325)], [5.5, 12]))
        for label, circle, span in circles:
            cx, cy, radius = circle
            ps = Slope(height=3, angle=None, length=6)
            ps.set_materials(Material(unit_weight=soil[0], friction_angle=soil[1],
                                      cohesion=soil[2], depth_to_bottom=30))
            ps.update_analysis_options(slices=480, iterations=100, tolerance=1e-7, max_iterations=200)
            tx, ty = ps.get_top_coordinates()
            tx, ty = tx-6, ty-3
            ps.add_single_circular_plane(cx+tx, cy+ty, radius)
            ps.analyse_slope()
            selected = [float(x-tx) for x, y in ps.get_min_FOS_end_points()]
            match = max(abs(a-b) for a, b in zip(selected, span)) < 1e-6
            slices = create_slices(SlopeGeometry(profile()), SlipCircle(*circle),
                                   soil=Soil("replay", *soil), num_slices=480)
            actual_span = [slices[0].x-slices[0].b/2, slices[-1].x+slices[-1].b/2]
            yield dict(case=case["case"], label=label, circle=circle, span=span,
                       reference=trial(profile(), circle, soil, 480, span=span),
                       pyslope=float(ps.get_min_FOS()), pyslope_span=selected,
                       same_arc=match, app=bishop_simplified(slices).fos, app_span=actual_span)


def layers():
    return [dict(soil_name="Upper", gamma=17, phi_k=32, c_k=8, depth_bottom=1),
            dict(soil_name="Middle", gamma=20, phi_k=25, c_k=5, depth_bottom=2),
            dict(soil_name="Base", gamma=21, phi_k=20, c_k=3, depth_bottom=None)]


def water_line():
    return [(0, 1.5), (6, 1.5), (12, 0), (18, 0)]


def surfaces():
    """Tension cracks and non-circular surfaces: every factor on the app's surface, recalculated separately."""
    ground, water = [(0, 10), (20, 10), (40, 0), (50, 0)], [(0, 6), (20, 6), (40, 0), (50, 0)]
    seam = dict(stratigraphy=[dict(soil_name="fill", gamma=19, phi_k=28, c_k=8, depth_bottom=9),
                              dict(soil_name="seam", gamma=18, phi_k=12, c_k=1, depth_bottom=9.6),
                              dict(soil_name="base", gamma=20, phi_k=32, c_k=5, depth_bottom=None)])
    quake = dict(tbdy2018_enabled=True, SDS=.8, FS=1.2, ground_class="ZC", kh=.1, kv=.05)
    cases = (("crack full, ru", ground, dict(gamma=20, phi_k=10, c_k=32, ru=.2, crack_depth=3.5)),
             ("crack half full, clay", reflect(ground), dict(gamma=18, phi_k=0, c_k=40, crack_depth=4, crack_water=2, model_floor=-5)),
             ("weak seam, dry crack, water, load, earthquake", reflect(ground), dict(
                 seam, **quake, crack_depth=1.5, crack_water=0, phreatic_surface_points=reflect(water),
                 surcharge_kpa=10, surcharge_x_start=30, surcharge_x_end=48)))
    for label, points, params in cases:
        out = api.run_slope_analysis(dict(params, slope_points=points, noncircular=True, num_slices=40))
        if not out["ok"]:
            raise ValueError(out["errors"])
        layers = params.get("stratigraphy") or [dict(params, depth_bottom=None)]
        q = params.get("surcharge_kpa", 0)

        def options(factor=1, load=1):
            profile = [(10 - layer["depth_bottom"] if layer["depth_bottom"] else -999, layer["gamma"],
                        design_phi(layer["phi_k"], factor), layer["c_k"]/(1.4 if factor > 1 and not layer["phi_k"] else factor))
                       for layer in layers]
            return dict(layers=profile, ru=params.get("ru", 0), water=params.get("phreatic_surface_points"),
                        load=(params["surcharge_x_start"], params["surcharge_x_end"], q*load) if q else None)

        high_left = points[0][1] > points[-1][1]
        circle, crack = out["critical_circle"], out["crack"]
        span = circle["span"]
        if circle["crack_x"] is not None:
            span = (circle["crack_x"], span[1]) if high_left else (span[0], circle["crack_x"])
        filled = crack["water"] if circle["crack_x"] is not None else 0
        ours = circle_methods(points, (circle["cx"], circle["cy"], circle["r"]), None, span, crack=filled, **options())
        for name, field in (("bishop", "fos_char_circular"), ("ordinary", "fos_ordinary"), ("spencer", "fos_spencer")):
            yield dict(case=label, quantity=f"{name}, circle", app=out[field], reference=ours[name])
        found = [("C1", out["comb1"]["noncircular"], options(), {}),
                 ("C2", out["comb2"]["noncircular"], options(1.25, 1.3), {})]
        if params.get("kh"):
            quake = out["methods"]["seismic_noncircular_tbdy2018"]
            sign = -1 if quake["vertical_direction"] == "downward" else 1
            found.append(("earthquake", quake, options(), dict(kh=params["kh"], kv=sign*params["kv"])))
        for name, row, given, forces in found:
            check = surface_spencer(points, row["surface"], None, crack=crack["water"] if row["crack_used"] else 0,
                                    **given, **forces)
            yield dict(case=label, quantity=f"non-circular Spencer, {name}", app=row["fos"], reference=check["fos"])


CIRCLE = (10.5, 7.5, math.hypot(1.5, 7.5))


def fixed_trials():
    for c, n, (kh, kv) in product((0, 1, 5, 10), (20, 80, 320), ((0, 0), (.1, 0), (.1, .05))):
        soil = (19, 35, c)
        row = dict(c=c, slices=n, kh=kh, kv=kv,
                   signed=trial(profile(), CIRCLE, soil, n, kh=kh, kv=kv),
                   centroid=trial(profile(), CIRCLE, soil, n, kh=kh, kv=kv, centroid=True))
        for key, points, cx in (("high_left", profile(), 10.5),
                                ("low_left", reflect(profile()), 7.5)):
            slices = create_slices(SlopeGeometry(points), SlipCircle(cx, *CIRCLE[1:]),
                                   soil=Soil("test", *soil), num_slices=n)
            b = bishop_simplified(slices, kh=kh, kv=kv)
            sp = spencer_method(slices, kh=kh, kv=kv)
            row[key] = dict(fos=b.fos, converged=b.converged, spencer=sp.fos,
                            spencer_converged=sp.converged, theta_deg=sp.theta_deg,
                            force_residual=sp.force_residual, moment_residual=sp.moment_residual,
                            contact_warning=sp.warning)
        yield row


def layered_trials():
    for n, (start, end) in product((10, 20, 40, 80, 160, 320), ((5.9, 6), (5, 6), (4, 6))):
        ss = create_slices(SlopeGeometry(profile()), SlipCircle(*CIRCLE), num_slices=n,
                           stratigraphy=api._parse_stratigraphy(dict(stratigraphy=layers())),
                           phreatic_surface=api._parse_phreatic_surface(
                               dict(phreatic_surface_points=water_line())),
                           surcharge_kpa=20, surcharge_x_start=start, surcharge_x_end=end)
        weight_errors, u_errors, base_errors = [], [], 0
        for s in ss:
            z, h = s.h_bot, s.h_top
            # Independent integration: y interfaces at 1 m and 2 m.
            w = (17*max(0, h-max(2, z)) + 20*max(0, min(2, h)-max(z, 1)) +
                 21*max(0, min(1, h)-z))*s.b
            weight_errors.append(abs(s.weight_soil-w))
            level = max(0, min(1.5, (12-s.x)/4))
            u_errors.append(abs(s.u - 9.81*max(0, level-z)))
            base_errors += s.soil.name != ("Base" if z < 1 else "Middle" if z < 2 else "Upper")
        left = CIRCLE[0]-math.sqrt(CIRCLE[2]**2 - (CIRCLE[1]-3)**2)
        exact = 20*max(0, min(12, end)-max(start, left))
        yield dict(n=n, start=start, end=end, load=sum(s.weight_surcharge for s in ss),
                   exact=exact, max_weight_error=max(weight_errors), max_u_error=max(u_errors),
                   base_errors=base_errors, fos=bishop_simplified(ss).fos)

"""Matched component and boundary-condition checks for the other four APIs."""
from math import atan, degrees, exp, log10, pi, radians, sin, tan

import numpy as np

import api
from core.bearing_capacity import bearing_factors_ec7
from core.boussinesq import stress_below_centre

from . import ec7
from .reference import rankine_cantilever, sheet


def calculate(fn, p):
    out = fn(p)
    if not out["ok"]:
        raise ValueError((p, out.get("error", out.get("errors"))))
    return out


def check(label, value, expected, tolerance, *, kind="analytic"):
    return dict(label=label, actual=value, reference=expected, absolute_tolerance=tolerance,
                difference=value-expected, within=bool(abs(value-expected) <= tolerance), kind=kind)


def design_phi(phi, factor):
    return degrees(atan(tan(radians(phi))/factor))


def rectangle_stress(q, b, length, z):
    """Integrate the Boussinesq point-load kernel over the full rectangle."""
    x, w = np.polynomial.legendre.leggauss(48)
    radius_sq = (x[:, None]*b/2)**2 + (x[None, :]*length/2)**2 + z*z
    pressure = q*3*z**3/(2*pi*radius_sq**2.5)
    return float((pressure*w[:, None]*w[None, :]).sum()*b*length/4)


def foundations():
    for g, nq, ng in ((1, 48.87, 74.80), (1.25, 23.17, 27.72)):
        factors = bearing_factors_ec7(design_phi(38, g))
        for key, value in (("Nq", nq), ("Ngamma", ng)):
            yield check(f"JRC A.3.1 {key} M={g}", getattr(factors, key), value,
                        .002*value, kind="published component")
    p = dict(B=2, L=4, Df=1, gamma=18, phi_k=30, c_k=0, Gk=800, Qk=0)
    for e in (0, .2, .99):
        out = calculate(api.run_foundation_analysis, dict(p, e_B=e))
        width = 2-2*e
        nq = 3*exp(pi/3**.5)
        ng = 2*(nq-1)/3**.5
        rd = width*4*(18*nq*(1+width/8) + 9*width*ng*(1-.3*width/4))
        yield check(f"footing Rd C1 kN e={e}", out["comb1"]["Rd"], rd, .006)
    for b, length, z in ((2, 4, 2), (2, 2, .5), (4, 8, 25)):
        yield check(f"Boussinesq kPa {b}x{length} at {z}", stress_below_centre(100, b, length, z),
                    rectangle_stress(100, b, length, z), 1e-5)
    clay = dict(Cc=.25, e0=.8, sigma_v0=100, cv=1)
    classic = dict(p, H_layer=4, **clay)
    for label, params in (("one", classic), ("layers", dict(p, clay_layers=[dict(H=4, **clay)]))):
        a = calculate(api.run_foundation_analysis, params)
        settlement = .25*4000/1.8*log10(1+rectangle_stress(100, 2, 4, 2)/100)
        yield check(f"consolidation mm {label}", a["s_consolidation_mm"], settlement, .01)
        yield check(f"t95 years {label}", a["t_95_years"], 1.129*4, .01)
    other = calculate(api.run_foundation_analysis, dict(classic, t_target_U=.5))
    yield check("t95 label with U=0.5", other["t_95_years"], 1.129*4, .01, kind="label")
    # A.3 uses different influence factors: a model contrast, not equality of methods.
    jrc = dict(p, B=1.5, L=21.4, Df=1.5, Gk=167.32*1.5*21.4, phi_k=38, Es_kpa=30000, nu=.3)
    yield check("JRC A.3 immediate mm", calculate(api.run_foundation_analysis, jrc)["s_immediate_mm"],
                14, 1, kind="different model")
    for key, value in (("e_B", 1), ("e_B", 1.1), ("Hk", 5000), ("L", 0)):
        out = api.run_foundation_analysis({**p, key: value})
        yield check(f"reject {key}={value}", int(not out["ok"]), 1, 0, kind="guard")
    dry = calculate(api.run_foundation_analysis, p)
    unknown = api.run_foundation_analysis(dict(p, z_w=0))
    yield check("unsupported z_w=0 changes Rd or warns",
                int(not unknown["ok"] or dry["comb1"]["Rd"] != unknown["comb1"]["Rd"]
                    or bool(unknown["warnings"])),
                1, 0, kind="guard")


def walls():
    p = dict(gamma=18, phi_k=30, H_wall=5, B_base=3, B_toe=.8, surcharge_kpa=10)
    wall = calculate(api.run_wall_analysis, p)
    for k, g, g_g, g_q in (("comb1", 1, 1.35, 1.5), ("comb2", 1.25, 1, 1.3)):
        s = sin(radians(design_phi(30, g)))
        ka = (1-s)/(1+s)
        yield check(f"wall H kN/m {k}", wall[k]["sliding"]["H_drive"],
                    ka*(g_g*18*5.4**2/2+g_q*10*5.4), .006)
    yield check("stem M kNm/m unfactored pressures C2 phi", wall["stem"]["M_max"],
                ka*(18*125/6+10*25/2), .001)
    narrow = api.run_wall_analysis(dict(p, B_base=2, B_toe=.3))
    blocked = not narrow["ok"] and any("base contact" in e for e in narrow["errors"])
    yield check("no contact: pressure should be unavailable",
                int(not blocked), 0, 0, kind="guard")
    jrc = dict(gamma=19, phi_k=32.5, H_wall=6, B_base=3.9, B_toe=.95, t_stem_base=.7,
               t_stem_top=.7, t_base=.8, beta_backfill=20, surcharge_kpa=5)
    inclined = calculate(api.run_wall_analysis, dict(jrc, delta_wall=20))
    yield check("JRC A.4 heel width m", inclined["wall"]["b_heel"], 2.25, .001,
                kind="published component")
    for key, target in (("comb1", .365), ("comb2", .486)):
        yield check(f"JRC A.4 Ka resultant {key}", inclined[key]["ka"], target, .00055,
                    kind="published component")
    for key, target in (("comb1", .343), ("comb2", .457)):
        yield check(f"JRC A.4 horizontal Ka {key}", inclined[key]["ka_horizontal"],
                    target, .00055, kind="published component")
    for key, target in (("comb1", 274.6), ("comb2", 274.7)):
        yield check(f"JRC A.4 horizontal thrust kN/m {key}", inclined[key]["sliding"]["H_drive"],
                    target, .3, kind="published component")
    smooth = calculate(api.run_wall_analysis, jrc)
    level = calculate(api.run_wall_analysis, dict(jrc, beta_backfill=0))
    yield check("smooth wall: beta=20 changes thrust or warns",
                int(level["comb1"]["Pa"] != smooth["comb1"]["Pa"] or bool(smooth["warnings"])),
                1, 0, kind="guard")


    level = [(2, 17, 28, 0), (4, 19, 35, 0), (99, 20, 26, 5)]
    layered = calculate(api.run_wall_analysis, dict(
        H_wall=5, B_base=3.9, B_toe=.9, t_stem_base=.5, t_stem_top=.5, t_base=.6, surcharge_kpa=10,
        gamma_found=20, phi_k_found=34, c_k_found=0, backfill_layers=[
            dict(gamma=g, phi_k=phi, c_k=c, depth_bottom=None if z == 99 else z) for z, g, phi, c in level]))
    for key in ("comb1", "comb2"):
        args = (5, 3.9, .9, .5, .6, None, None, 0, 10, key)
        options = dict(phi_found=34, gamma_found=20, layers=level)
        ref, out = ec7.wall(*args, **options), layered[key]
        for name, value, target, tol in (
                ("H kN/m", out["sliding"]["H_drive"], ref["H"], .05),
                ("overturning kNm/m", out["overturn"]["MO"], ref["M_overturning"], .1),
                ("restoring kNm/m", out["overturn"]["MR"], ref["M_restoring"], .1),
                ("bearing use", out["bearing"]["utilisation"], ec7.worst_wall(*args, **options)["bearing_use"], .002),
                ("stem M kNm/m", layered["stem"]["design"][key]["M_Ed"], ref["stem_M"], .1)):
            yield check(f"three-layer backfill {name} {key}", value, target, tol)


def piles():
    def run(lengths, strengths, g=200, q=50, alpha=None):
        return calculate(api.run_pile_analysis, dict(
            pile_type="driven", material="concrete", diameter=.45, length=sum(lengths),
            Gk=g, Qk=q, layers=[dict(soil_type="clay", thickness=h, gamma=18, phi_k=0, c_k=c, alpha=alpha)
                               for h, c in zip(lengths, strengths)]))
    jrc = run([1], [270], 600, 300)
    for name, value, target in (("Rb kN", jrc["R_b_k"], 386),
                                ("C1 Fd kN", jrc["comb1"]["F_c_d"], 1260),
                                ("C2 Fd kN", jrc["comb2"]["F_c_d"], 990)):
        yield check("JRC A.8.2 "+name, value, target, .5, kind="published component")
    yield check("JRC A.8.2 shaft kN/m", jrc["R_s_k"], 153, .5, kind="different model")
    supplied = run([1], [270], 600, 300, alpha=.4)
    yield check("JRC A.8.2 shaft kN/m with supplied alpha=0.4", supplied["R_s_k"],
                153, .5, kind="published component")
    upper, split = run([10], [20]), run([4, 6], [20, 20])
    yield check("split clay Rc kN", split["R_c_k"], upper["R_c_k"], .01)
    for length in (9.999, 10.001):
        out = run([length], [20]) if length < 10 else run([10, .001], [20, 100])
        if length > 10:
            yield check("thin toe: withhold PASS for review", int(out["verdict"] == "REVIEW"
                        and out["toe_review"] and not out["passes"]), 1, 0, kind="guard")
        yield check(f"tip at {length} m Rb vs 10 m kN", out["R_b_k"], upper["R_b_k"],
                    .01, kind="sensitivity")
        yield check(f"tip at {length} m verdict vs 10 m", int(out["passes"] is True),
                    int(upper["passes"] is True), 0, kind="sensitivity")


def sheets():
    base = dict(h_retained=6, gamma=20, phi_k=38)
    for prop, depth in (("propped_top", 0), ("propped_mid", 3)):
        for q, water in ((0, None), (12, None), (12, 2)):
            out = calculate(api.run_sheet_pile_analysis, dict(base, prop_type=prop, q=q, z_w=water))
            for key, g, g_g, g_q in (("comb1", 1, 1.35, 1.5), ("comb2", 1.25, 1, 1.3)):
                ref = sheet(6, 20, design_phi(38, g), depth, q, water, g_g, g_q,
                            overdig=min(.5, .1*(6-depth)))
                for metric, tol in (("d_min", .001), ("T_k", .005), ("M_max", .02)):
                    label = f"{prop} q={q} water={water} {key} {metric}"
                    yield check(label, out[key][metric], ref[metric], tol)
    for phi in (1, 3, 5):
        out = api.run_sheet_pile_analysis(dict(base, prop_type="propped_top", phi_k=phi))
        unsafe = out["ok"] and bool(out["passes"]) and not all(
            out[k]["converged"] for k in ("comb1", "comb2"))
        yield check(f"nonconverged PASS phi={phi}", int(unsafe), 0, 0, kind="guard")
    for h, phi, q, water in ((3, 37, 10, 1.5), (4, 30, 0, None), (5, 34, 20, 2)):
        out = calculate(api.run_sheet_pile_analysis,
                        dict(h_retained=h, gamma=20, phi_k=phi, q=q, z_w=water, prop_type="cantilever"))
        for key, g, g_g, g_q in (("comb1", 1, 1.35, 1.5), ("comb2", 1.25, 1, 1.3)):
            ref = rankine_cantilever(h, 20, design_phi(phi, g), q, water, g_g, g_q, overdig=min(.5, .1*h))
            label = f"cantilever h={h} phi={phi} q={q} water={water} {key}"
            for metric, theirs, tol in (("d0", "d0", .001), ("R_toe", "R", .05), ("d_min", "d_min", .001),
                                        ("M_max", "M_max", .05), ("z_Mmax", "peak_from_top", .001)):
                yield check(f"{label} {metric}", out[key][metric], ref[theirs], tol)
            short = out[key]["d0"] + out[key]["d_extra"] < ref["full_depth"]
            yield check(f"{label} shorter than force and moment equilibrium need", int(short), 0, 0, kind="guard")
    for case in (dict(support="fixed"), dict(prop_type="cantilever", z_prop=-2), dict(z_w=6), dict(z_w=6.5)):
        out = api.run_sheet_pile_analysis(dict(base, **case))
        yield check(f"reject {case}", int(not out["ok"] and "d_design" not in out),
                    1, 0, kind="guard")


def comparisons():
    for group in (foundations, walls, piles, sheets):
        for item in group():
            yield dict(group=group.__name__, **item)

"""Compare the app with published worked examples.

    python -m verification.benchmarks            print the comparison
    python -m verification.benchmarks --write    also rewrite docs/VALIDATION.md

Each row holds four numbers:

    published    printed in the source
    reading      independent calculation with the source's assumptions. It must
                 return the published number, which shows the case was read correctly.
    app          GeoDesignApp
    independent  separate calculation with the app's assumptions. It must return
                 the app's number, which shows the app does what it states.

Whatever is left between app and published comes from assumptions, and a row
that differs by more than SAME must name them. No input is tuned to improve a match.
"""
import argparse
import sys
from functools import partial
from math import atan2, cos, exp, hypot, inf, pi, radians, sin, sqrt, tan
from pathlib import Path
from typing import NamedTuple

import numpy as np

import api
from core.bearing_capacity import bearing_resistance_ec7
from core.limit_equilibrium import bishop_simplified, ordinary_method, spencer_method
from core.pile_capacity import _run_pile_combination
from core.seepage import PhreaticSurface
from core.sheet_pile_analysis import _max_bending_moment, _net_pressure, _NetPressure, _solve_cantilever, _solve_toe
from core.slicer import create_slices
from core.wall_analysis import analyse_wall_da1
from models.foundation import Foundation
from models.geometry import SlipCircle, SlipPolyline, SlopeGeometry, TensionCrack
from models.pile import Pile
from models.soil import Soil
from models.stratigraphy import SoilLayer, Stratigraphy
from models.surcharge import UniformSurcharge
from models.wall_geometry import RetainingWall

from . import ec7
from .reference import (
    arc_corners, cantilever, circle_methods, lowest_ordinary, root, sheet, surface_spencer, sweep, wet_cantilever,
)
from .slopes import case_inputs, reflect

SAME = .02              # app and publication within this band need no explanation
OTHER_SURFACE = .09     # the source used another slip surface, so its number cannot be recalculated
DOCUMENT = Path(__file__).parents[1] / "docs" / "VALIDATION.md"

JRC = "https://eurocodes.jrc.ec.europa.eu/sites/default/files/2022-06/2013_06_WS_GEO.pdf"
ORR = "https://www.is-argebau.de/Dokumente/42310413.pdf"
SLIDE1 = "https://www.rocscience.com/downloads/slide/Slide_VerificationManual_Part1.pdf"
SLIDE2 = "https://www.rocscience.com/downloads/slide/Slide_VerificationManual_Part2.pdf"
GEOSTUDIO = "https://files.seequent.com/PDFs/Geostudio-Slope%20Stability%20Verification%20Manual-Oct2022.pdf"
ANBAR = "https://uoanbar.edu.iq/eStoreImages/Bank/32562.pdf"
FHWA = "https://rosap.ntl.bts.gov/view/dot/58542/dot_58542_DS1.pdf"
LODALEN = ("https://bentleysystems.service-now.com/sys_attachment.do"
           "?sys_id=09696321976e125081d373b0f053af62")


class Row(NamedTuple):
    module: str
    case: str
    source: str           # link to the page
    run: str              # "screen": inputs a user can enter. "engine": app equations with the source's options
    quantity: str
    published: float
    reading: float
    app: float
    independent: float
    cautious: str = ""    # "high" or "low": the direction in which the app's number is the safer one
    cause: str = ""
    reading_tol: float = .01
    app_tol: float = .002

    @property
    def difference(self):
        return self.app/self.published - 1

    @property
    def side(self):
        if abs(self.difference) <= SAME:
            return "same"
        return "safer" if (self.difference > 0) == (self.cautious == "high") else "less safe"

    @property
    def problems(self):
        found = []
        if abs(self.reading/self.published - 1) > self.reading_tol:
            found.append(f"the source's assumptions give {self.reading:.5g}, not {self.published:.5g}")
        if abs(self.app/self.independent - 1) > self.app_tol:
            found.append(f"the app gives {self.app:.5g}, the independent check {self.independent:.5g}")
        if self.side != "same" and not (self.cause and self.cautious):
            found.append(f"the {self.difference:+.1%} difference from the source has no stated reason")
        return found


# Published examples the app cannot run. Not counted as evidence.
NOT_COVERED = (
    ("Orr Example 4, piles from load tests", f"{ORR}#page=21", "No correlation factors for load tests."),
    ("Orr Example 7, anchored quay wall", f"{ORR}#page=33", "No water in front above the excavation level, and no tidal lag."),
    ("JRC A.3.5, consolidation of a layered clay", f"{JRC}#page=126",
     "Stress and compressibility are read from graphs, so the case cannot be repeated from numbers."),
    ("ACADS 1(c) and 1(d)", f"{SLIDE1}#page=16", "Sloping soil layers."),
    ("Eurocode 7 earth dam", f"{GEOSTUDIO}#page=100", "Needs a seepage calculation."),
    ("Arai and Tagyo 2", f"{SLIDE1}#page=62", "Sloping soil layers."),
    ("Zhu 2003, layered slope with a crack and earthquake load", f"{SLIDE2}#page=31", "Sloping soil layers."),
    ("Baker and Leshchinsky 2001, dam with a clay core", f"{SLIDE2}#page=6", "Vertical zones of soil."),
)


def _ok(fn, **params):
    result = fn(params)
    if not result["ok"]:
        raise ValueError(f"{params}: {result['errors']}")
    return result


def _name(key):
    return "C1" if key == "comb1" else "C2"


# ── Footings ──────────────────────────────────────────────────────────────────

def footings():
    foundation = partial(_ok, api.run_foundation_analysis)
    for label, page, soil, pad, cases in (
            ("Orr Example 1, pad on clay (undrained)", 11, dict(gamma=22, phi_k=0, c_k=200), 24,
             (("comb1", 1.32, 2160.2, 2180.8), ("comb2", 1.39, 1717.1, 1737.0))),
            # The buoyant unit weight is entered because the footing screen has no groundwater input.
            ("Orr Example 1, pad on clay (drained)", 12, dict(gamma=12.19, phi_k=35, c_k=0), 24 - 9.81,
             (("comb1", 1.62, 2155.2, 2158.2), ("comb2", 2.08, 1729.1, 1748.4)))):
        for key, b, load, resistance in cases:
            f = ec7.COMBINATIONS[key]
            dead = 900 + pad*.8*b*b
            out = foundation(B=b, L=b, Df=.8, Gk=dead, Qk=600, **soil)[key]
            design = f["g"]*dead + f["q"]*600
            reference = b*b*ec7.bearing(b, b, .8*soil["gamma"], soil["gamma"],
                                        ec7.design_phi(soil["phi_k"], f["phi"]), soil["c_k"]/f["cu"])
            row = partial(Row, "Footing", label, f"{ORR}#page={page}", "screen")
            yield row(f"{_name(key)} design load, kN", load, design, out["Vd"], design)
            yield row(f"{_name(key)} design resistance, kN", resistance, reference, out["Rd"], reference)

    # Example 2: pad with a horizontal load 4 m above ground. Compare the width at which V = R.
    def actions(b, key, light):
        f = ec7.COMBINATIONS[key]
        dead = 3000 + 24*.8*b*b
        v, h = (dead if light else f["g"]*dead + f["q"]*1400), f["q"]*400
        return v, h, h*4.8/v, ec7.design_phi(32, f["phi"])

    def spare(b, key, light, engine):
        v, h, e, phi = actions(b, key, light)
        if engine:
            return bearing_resistance_ec7(Foundation(B=b, L=b, Df=.8, e_B=e), phi, 0, 20, v, h).R_ult - v
        width = b - 2*e
        return width*b*ec7.bearing(width, b, 16, 20, phi, v=v, h=h) - v

    for key, light, width in (("comb1", True, 3.46), ("comb1", False, 3.26),
                              ("comb2", True, 3.97), ("comb2", False, 3.98)):
        app, reference = (root(lambda b: spare(b, key, light, engine), 2.5, 6) for engine in (True, False))
        yield Row("Footing", "Orr Example 2, pad with inclined load", f"{ORR}#page=15", "engine",
                  f"{_name(key)} width needed, {'light' if light else 'heavy'} load, m",
                  width, reference, app, reference)

    # The same pad on the screen, at the width the source needs. Its design value of resistance equals the load there.
    for key, width in (("comb1", 3.46), ("comb2", 3.98)):
        out = foundation(B=width, L=width, Df=.8, gamma=20, phi_k=32, Gk=3000 + 24*.8*width**2, Qk=1400, Hk=400,
                         Hk_height=4.8)[key]
        loads = [(actions(width, key, light)[0], spare(width, key, light, False)) for light in (True, False)]
        use = max(v/(v + margin) for v, margin in loads)
        yield Row("Footing", "Orr Example 2, pad with inclined load", f"{ORR}#page=15", "screen",
                  f"{_name(key)} bearing utilisation at {width} m", 1.0, use, out["utilisation"], use)

    for key, resistance in (("comb1", 15320.80), ("comb2", 5676.52)):
        phi = ec7.design_phi(38, ec7.COMBINATIONS[key]["phi"])
        reference = 1.5*21.4*ec7.bearing(1.5, 21.4, 0, 8.69, phi)
        app = bearing_resistance_ec7(Foundation(B=1.5, Df=0, L=21.4), phi, 0, 8.69).R_ult
        yield Row("Footing", "JRC A.3, strip on dense sand", f"{JRC}#page=122", "engine",
                  f"{_name(key)} design resistance without overburden, kN", resistance, reference, app, reference)

    settle = "The app settles a rigid footing: 0.8 times the centre of a flexible one. The source {}."
    q, b = 430.6, 1.87
    out = foundation(B=b, L=b, Df=.8, gamma=22, phi_k=35, Gk=q*b*b, Es_kpa=150_000, nu=.499)
    yield Row("Footing", "Orr Example 1, immediate settlement", f"{ORR}#page=13", "screen", "settlement, mm",
              4.8, 1000*q*b*.75/150_000*1.2, out["s_immediate_mm"],
              800*ec7.flexible_centre(q, b, b, 150_000, .5), "high",
              settle.format("gives the flexible centre with a factor 1.2 (exact: 1.12)"), app_tol=.005)
    out = foundation(B=1.5, L=21.4, Df=1.5, gamma=18, phi_k=38, Gk=167.32*1.5*21.4, Es_kpa=30_000, nu=.3)
    yield Row("Footing", "JRC A.3.4, immediate settlement", f"{JRC}#page=124", "screen", "settlement, mm",
              14, 1000*167.32*1.5/30_000*1.8*.91, out["s_immediate_mm"],
              800*ec7.flexible_centre(167.32, 1.5, 21.4, 30_000, .3), "high",
              settle.format("gives the mean value from a chart (factor 1.8)"), reading_tol=.025)


# ── Retaining walls ───────────────────────────────────────────────────────────

def walls():
    args, soils = (6, 3.9, .95, .7, .8, 19, 32.5, 20, 5), dict(phi_found=32.5, gamma_found=19)
    soils["embed"] = .8
    source = dict(soils, concrete=25, base_friction=30)
    backfill = Soil("JRC", 19, 32.5, 0)
    engine = analyse_wall_da1(
        RetainingWall(h_wall=6, b_base=3.9, b_toe=.95, t_stem_base=.7, t_stem_top=.7, t_base=.8,
                      delta_wall=20, beta_backfill=20, gamma_concrete=25, delta_base=30, cover_front=.8),
        backfill, backfill, surcharge=UniformSurcharge(q=5))
    screen = _ok(api.run_wall_analysis, gamma=19, phi_k=32.5, H_wall=6, B_base=3.9, B_toe=.95,
                 t_stem_base=.7, t_stem_top=.7, t_base=.8, beta_backfill=20, surcharge_kpa=5, delta_wall=20,
                 cover_front=.8)
    row = partial(Row, "Retaining wall", "JRC A.4, T-shaped wall", f"{JRC}#page=130")
    for key, thrust, sliding, bearing in (("comb1", 274.6, 413.9, 1.25), ("comb2", 274.7, 321.6, 2.30)):
        light, heavy = (ec7.wall(*args, key, heavy=h, **source) for h in (False, True))
        # The source takes the load with factored weights and its moment with unfactored
        # ones, plus the surcharge on the heel at half the heel width from the toe.
        n, h = heavy["N"], heavy["H"]
        x = (light["M_restoring"] + 5*2.25**2/2 - light["M_overturning"])/n
        phi = ec7.design_phi(32.5, ec7.COMBINATIONS[key]["phi"])
        resistance = 2*x*ec7.bearing(2*x, None, .8*19, 19, phi, v=n, h=h)
        app, ours = getattr(engine, key), screen[key]
        plain = ec7.wall(*args, key, **soils)
        first = key == "comb1"
        moment = ("The source factors the weights by 1.35 for the load but by 1.0 for its moment. The app uses one "
                  "factor for both and takes the worst arrangement." if first else
                  "The source adds a surcharge moment that reduces the eccentricity.")
        yield row("engine", f"{_name(key)} horizontal thrust, kN/m", thrust, h, app.sliding.H_drive, h)
        yield row("engine", f"{_name(key)} sliding resistance, kN/m", sliding, n*tan(radians(30)),
                  app.sliding.R_slide, light["R_sliding"], "low",
                  "The source multiplies the weight by 1.35 although it helps against sliding. The app uses 1.0."
                  if first else "")
        yield row("engine", f"{_name(key)} bearing utilisation", bearing, n/resistance,
                  app.bearing.utilisation, ec7.worst_wall(*args, key, **source)["bearing_use"], "high", moment)
        yield row("screen", f"{_name(key)} sliding utilisation", thrust/sliding, h/(n*tan(radians(30))),
                  1/ours["sliding"]["fos_d"], plain["sliding_use"], "high",
                  "The screen always uses 2/3 of the design friction angle under the base (source: 30°).")
        yield row("screen", f"{_name(key)} bearing utilisation", bearing, n/resistance,
                  ours["bearing"]["utilisation"], ec7.worst_wall(*args, key, **soils)["bearing_use"], "high",
                  moment + " Concrete is 24 kN/m³ on the screen (source: 25).")

    row = partial(Row, "Retaining wall", "Orr Example 5, gravity wall", f"{ORR}#page=25", "screen")
    for key, b, ka, friction, thrust, sliding, shear, moment in (
            ("comb1", 3.85, .26, 30, 271.70, 393.56, 178.7, 417.5),
            ("comb2", 5.03, .35, 24.79, 306.51, 411.40, 184.5, 436.3)):
        args, soils = (6.35, b, 0, .4, .4, 20, 38, 20, 15), dict(phi_found=34, gamma_found=19, embed=.75)
        theirs = ec7.wall(*args, key, base_friction=friction, concrete=25, ka_h=ka, **soils)
        plain = ec7.wall(*args, key, **soils)
        out = _ok(api.run_wall_analysis, gamma=20, phi_k=38, H_wall=6.35, B_base=b, B_toe=0, t_stem_base=.4,
                  t_stem_top=.4, t_base=.4, beta_backfill=20, delta_wall=20, surcharge_kpa=15,
                  gamma_found=19, phi_k_found=34, c_k_found=0, cover_front=.75)
        ours, stem = out[key], out["stem"]["design"][key]
        yield row(f"{_name(key)} horizontal thrust, kN/m", thrust, theirs["H"], ours["sliding"]["H_drive"], plain["H"])
        yield row(f"{_name(key)} sliding resistance, kN/m", sliding, theirs["R_sliding"],
                  ours["sliding"]["R_slide"], plain["R_sliding"], "low",
                  "The app uses 2/3 of the design friction angle under the base (source: 30°, factored in C2).")
        yield row(f"{_name(key)} bearing utilisation", 1.0, theirs["bearing_use"], ours["bearing"]["utilisation"],
                  ec7.worst_wall(*args, key, **soils)["bearing_use"], "high",
                  "The app also checks the surcharge standing on the heel.")
        yield row(f"{_name(key)} stem design shear, kN/m", shear, theirs["stem_V"], stem["V_Ed"], plain["stem_V"])
        yield row(f"{_name(key)} stem design moment, kNm/m", moment, theirs["stem_M"], stem["M_Ed"], plain["stem_M"])


    # The source gives the pressure on a 6 m plane. In the app that is the stem plus the base slab.
    for n, page, phi, thrust, arm in ((1, 13, 30, 100.5, 1.96), (2, 19, 36, 83.67, None)):
        out = _ok(api.run_wall_analysis, H_wall=5.5, t_base=.5, B_base=4, B_toe=1, t_stem_base=.4, t_stem_top=.4,
                  backfill_layers=[dict(gamma=16, phi_k=30, depth_bottom=3), dict(gamma=19, phi_k=phi)],
                  gamma_found=19, phi_k_found=34)
        force, moment = ec7.layered_active([(3, 16, 30, 0), (99, 19, phi, 0)], 6)[:2]
        row = partial(Row, "Retaining wall", f"FHWA NHI-99-026, Exercise {n}, two layers", f"{FHWA}#page={page}",
                      "screen")
        yield row("active thrust, kN/m", thrust, force, out["comb1"]["Pa"], force)
        if arm:       # Exercise 2 prints "about 2.0 m", but its own numbers give 2.08 m
            yield row("height of the thrust, m", arm, moment/force,
                      out["comb1"]["overturn"]["MO"]/1.35/out["comb1"]["Pa"], moment/force)


# ── Sheet piles ────────────────────────────────────────────────────────────────

def sheet_piles():
    row = partial(Row, "Sheet pile", "JRC A.7, anchored wall", f"{JRC}#page=152")
    screen = _ok(api.run_sheet_pile_analysis, h_retained=8, phi_k=38, gamma=20)
    balance = "The source stops at a trial depth 0.01 m beyond balance. The app solves for exact balance."
    rankine = "The screen has no wall friction (Rankine). The source uses 20° on both sides."
    # C1 is printed as d = 1.11 m, but the printed thrust (190 kN/m) and moments need 1.38 m.
    for key, d, force, moment in (("comb1", 1.38, 81.9, 296), ("comb2", 2.01, 81.7, 303)):
        f = ec7.COMBINATIONS[key]
        phi = ec7.design_phi(38, f["phi"])
        ka, kp = (ec7.annex_c(phi, 20, passive) for passive in (False, True))
        _, t, _, m = ec7.anchored(8.5, 20, ka, kp, f["g"], d)
        exact = ec7.anchored(8.5, 20, ka, kp, f["g"])
        load = _net_pressure(ka, kp, 20, 0, None, 8.5, 9.81, f["g"], f["q"])
        toe, _ = _solve_toe(load, 8.5, 0)
        reaction = load.force_above(toe)
        for quantity, printed, theirs, app, check in (
                ("depth below the over-dig, m", d, exact[0], toe - 8.5, exact[0]),
                ("anchor force, kN/m", force, t, reaction, exact[1]),
                ("bending moment, kNm/m", moment, m, _max_bending_moment(load, reaction, 0, toe)[1], exact[3])):
            yield row("engine", f"{_name(key)} {quantity}", printed, theirs, app, check, "high", balance)
        check = sheet(8, 20, phi, 0, g_g=f["g"], g_q=f["q"], overdig=.5)
        for quantity, printed, theirs, field in (
                ("depth below the planned level, m", d + .5, exact[0] + .5, "d_min"),
                ("anchor force, kN/m", force, t, "T_k"), ("bending moment, kNm/m", moment, m, "M_max")):
            yield row("screen", f"{_name(key)} {quantity}", printed, theirs, screen[key][field],
                      check[field], "high", rankine)
    yield from _cantilevers()


def _cantilevers():
    """Walls without a prop."""
    screen = _ok(api.run_sheet_pile_analysis, h_retained=3, phi_k=37, gamma=20, q=10, z_w=1.5, prop_type="cantilever")
    cause = ("The screen has no wall friction (Rankine). The source uses friction of 2/3 φ'. The app also designs for "
             "still water if that is worse, and loses half the head on each side of the toe.")
    for key, page, ka, kp, depth, moment in (("comb1", 31, .21, 8.6, 3.40, 128), ("comb2", 31, .27, 5.5, 4.73, 163)):
        f = ec7.COMBINATIONS[key]
        reading = ec7.orr_cantilever(ka, kp, f["g"], f["q"])
        check, largest = wet_cantilever(3, 20, ec7.design_phi(37, f["phi"]), 10, 1.5, f["g"], f["q"], .3)
        row = partial(Row, "Sheet pile", "Orr Example 6, cantilever wall", f"{ORR}#page={page}", "screen")
        yield row(f"{_name(key)} depth below the planned level, m", depth, reading[0], screen[key]["d_min"],
                  check["d_min"], "high", cause)
        yield row(f"{_name(key)} bending moment, kNm/m", moment, reading[1], screen[key]["M_max"], largest,
                  "high", cause)

    # Water at one level on both sides, so only the unit weight changes at 2 m.
    ka = ec7.rankine(32)
    dry, wet = 15.9, 19.33 - 9.81
    load, below = (_NetPressure(0, ((0, k*dry), (2, k*(wet - dry)), (5, -wet/k))) for k in (ka, 1/ka))
    pivot, extra, _, _, moment = _solve_cantilever(load, below, 5)

    def side(k):
        return lambda z: k*(dry*np.minimum(z, 2) + wet*np.maximum(0, z - 2)) - wet/k*np.maximum(0, z - 5)

    check = cantilever(side(ka), side(1/ka), 5)
    row = partial(Row, "Sheet pile", "University of Anbar Example 4.1, cantilever wall", f"{ANBAR}#page=14", "engine")
    yield row("theoretical depth, m", 5.46, check["full_depth"], pivot - 5 + extra,
              check["d0"] + max(.2*check["d0"], check["needed"]), "high",
              "The source solves force and moment together, then adds 30 %. The app finds the depth from moments alone "
              "and adds 20 %, which covers the difference.", .015)    # its own equation gives 5.40, printed with 4.74 as 4.8
    yield row("bending moment, kNm/m", 209.39, check["M_max"], moment, check["M_max"])


# ── Piles ─────────────────────────────────────────────────────────────────────

PILE_FACTORS = {"comb1": {"driven": (1.0, 1.0), "bored": (1.25, 1.0)},
                "comb2": {"driven": (1.3, 1.3), "bored": (1.6, 1.3)}}


def piles():
    pile = partial(_ok, api.run_pile_analysis)

    row = partial(Row, "Pile", "JRC A.8, bored pile from a CPT", f"{JRC}#page=162", "engine")
    for key, load, length in (("comb1", 630, 3.99), ("comb2", 495, 4.08)):
        f, (gb, gs) = ec7.COMBINATIONS[key], PILE_FACTORS[key]["bored"]
        exact = (load - 284/gb)/101*gs

        def spare(x):
            c = _run_pile_combination(key, Pile("bored", .45, 20), 284, 101*x, 300, 150,
                                      f["g"], f["q"], gb, gs, 1.0)
            return c.R_c_d - c.F_c_d
        yield row(f"{_name(key)} length in sand needed, m", length, exact, root(spare, 1, 20), exact)

    row = partial(Row, "Pile", "JRC A.8.2, driven pile in clay", f"{JRC}#page=166", "screen")
    base, shaft = 9*270*pi*.45**2/4, .4*270*pi*.45
    for key, length in (("comb1", 11.9), ("comb2", 12.2)):
        f, (gb, gs) = ec7.COMBINATIONS[key], PILE_FACTORS[key]["driven"]
        exact = ((f["g"]*600 + f["q"]*300)*1.75 - base/gb)*gs/shaft

        def spare(x):
            c = pile(pile_type="driven", diameter=.45, length=x, Gk=600, Qk=300, model_factor=1.75,
                     layers=[dict(soil_type="clay", thickness=x, gamma=20, phi_k=0, c_k=270, alpha=.4)])[key]
            return c["R_c_d"] - c["F_c_d"]
        yield row(f"{_name(key)} length needed, m", length, exact, root(spare, 5, 30), exact)

    row = partial(Row, "Pile", "Orr Example 3, bored pile in sand", f"{ORR}#page=19", "screen")
    k, t = 1 - sin(radians(35)), tan(radians(35))
    nq = exp(pi*t)*tan(radians(62.5))**2
    for key, length in (("comb1", 14.9), ("comb2", 14.6)):
        f, (gb, gs) = ec7.COMBINATIONS[key], PILE_FACTORS[key]["bored"]
        load = f["g"]*1200 + f["q"]*200

        def reference(x, **options):
            b, s = ec7.pile_sand(.6, x, 21, 2, 35, k=k, **options)
            return (b/gb + s/gs)/1.5 - load

        def spare(x):
            c = pile(pile_type="bored", diameter=.6, length=x, Gk=1200, Qk=200, z_w=2, model_factor=1.5,
                     layers=[dict(soil_type="sand", thickness=x, gamma=21, phi_k=35, K_s=k, delta_factor=1.0)])[key]
            return c["R_c_d"] - c["F_c_d"]
        yield row(f"{_name(key)} length needed, m", length,
                  root(lambda x: reference(x, nq=50, toe_stress_only=True), 5, 60), root(spare, 5, 60),
                  root(lambda x: reference(x, nq=nq, base_reduction=.5, base_limit=50*nq*t, shaft_limit=110*t), 5, 60),
                  "high", "The app limits end bearing to 0.5·pa·Nq·tanφ', halves it for bored piles, uses Nq = 33 and "
                  "limits shaft friction to 110·tanφ' = 77 kPa (source: 50, no limits).")


# ── Slopes ────────────────────────────────────────────────────────────────────

FT, PSF, PCF = .3048, .04788026, .1570875


def _slope_cases():
    """(case, link, inputs, lower limit of the independent search, published values, reasons)."""
    known = dict(case_inputs())

    def simple(points, gamma, phi, c, **more):
        return dict(slope_points=points, gamma=gamma, phi_k=phi, c_k=c, **more)

    lower = "The app finds a lower surface than the source."
    yield "ACADS 1(a), simple slope", f"{SLIDE1}#page=8", known["acads"], 20, dict(bishop=.987), {}
    yield ("ACADS 1(b), crack full of water", f"{SLIDE1}#page=12",
           simple(reflect([(20, 25), (30, 25), (50, 35), (70, 35)]), 20, 10, 32, crack_depth=3.8703, crack_water=3.8703),
           20, dict(bishop=1.596, spencer=1.592), {})
    yield ("ACADS 3(a), thin weak seam", f"{SLIDE1}#page=32",
           dict(slope_points=reflect([(20, 27.75), (43, 27.75), (67.5, 40), (84, 40)]), noncircular=True, model_floor=20,
                stratigraphy=[dict(soil_name=name, gamma=18.84, phi_k=phi, c_k=c, depth_bottom=z)
                              for name, phi, c, z in (("top", 20, 28.5, 13), ("seam", 10, 0, 13.5),
                                                      ("base", 20, 28.5, None))]), 20,
           dict(noncircular=1.258), dict(noncircular=lower + " The range accepted by the source is 1.24 to 1.27."))
    yield ("Arai and Tagyo 1, dry", f"{SLIDE1}#page=59",
           simple(reflect([(0, 15), (18, 15), (48, 35), (66, 35)]), 18.82, 15, 41.65, noncircular=True), 0,
           dict(bishop=1.409, noncircular=1.388), {})
    yield ("Arai and Tagyo 3, with water", f"{SLIDE1}#page=65", dict(known["arai"], noncircular=True), 0,
           dict(bishop=1.117, noncircular=1.094), {})
    yield ("Yamagami and Ueta 1988", f"{SLIDE1}#page=68",
           simple(reflect([(0, 5), (5, 5), (15, 10), (25, 10)]), 17.64, 10, 9.8, noncircular=True), 0,
           dict(ordinary=1.282, bishop=1.348, noncircular=1.324), {})
    yield ("Spencer 1969, ru = 0.5", f"{SLIDE1}#page=71",
           simple([(0, 40), (10, 40), (70, 10), (80, 10)], 18, 40, 10.8, ru=.5, noncircular=True), 0,
           dict(spencer=1.02, noncircular=1.01), {})
    yield "Low 1989, layered clay", f"{SLIDE1}#page=83", known["low"], 0, dict(bishop=1.439), {}
    yield "Li and Lumb, ru = 0.2", f"{SLIDE1}#page=117", known["li_lumb"], 0, dict(bishop=1.339), {}
    for case, page, soil, value in (
            ("Baker 2003, example 1", 13, (18, 24.7, 11.64), 1.54),
            ("Baker 2003, example 1, low cohesion", 13, (18, 38.6, .39), .98),
            ("Baker 2003, example 3", 51, (18, 32, 6), 1.37)):
        yield (case, f"{SLIDE2}#page={page}", simple(reflect([(0, 0), (6.434, 6), (20, 6)]), *soil), 0,
               dict(spencer=value), {})
    yield ("Baker 2003, example 2", f"{SLIDE2}#page=15",
           # The source's model ends at the toe level and its slip surface runs along that base.
           simple(reflect([(0, 0), (48, 12), (100, 12)]), 18, 24.7, 11.64, model_floor=0), 0,
           dict(spencer=2.76), dict(spencer=""))
    yield ("Yamagami 2000, without piles", f"{SLIDE2}#page=40",
           simple(reflect([(-6, 0), (0, 0), (8, 4), (12, 4)]), 15.68, 10, 4.9), -10, dict(bishop=1.10), {})
    ordinary = ("The source searches for the lowest Ordinary factor. The app reports the Ordinary factor of the "
                "Bishop circle, for comparison only.")
    ground, water = ([(x*FT, y*FT) for x, y in line] for line in (
        ((0, 150), (70, 150), (170, 100), (245, 100)), ((0, 140), (70, 140), (170, 100), (245, 100))))
    yield ("Pockoski and Duncan 2000, slope 1", f"{SLIDE2}#page=42",
           simple(ground, 120*PCF, 30, 300*PSF, phreatic_surface_points=water), 75*FT,
           dict(ordinary=1.05, bishop=1.29, spencer=1.30),
           dict(ordinary=ordinary))
    water = [(x*FT, y*FT) for x, y in ((0, 140), (70, 140), (170, 100), (240, 100))]
    yield ("Pockoski and Duncan 2000, slope 2, dry crack", f"{SLIDE2}#page=43",
           simple([(x*FT, y*FT) for x, y in ((0, 150), (70, 150), (170, 100), (240, 100))], 120*PCF, 30, 300*PSF,
                  phreatic_surface_points=water, crack_depth=5.5*FT, crack_water=0), 75*FT,
           dict(ordinary=1.03, bishop=1.29, spencer=1.30), dict(ordinary=ordinary))
    yield ("Pockoski and Duncan 2000, slope 3, clay layer and dry crack", f"{SLIDE2}#page=44",
           dict(slope_points=[(x*FT, y*FT) for x, y in ((0, 150), (75, 150), (200, 100), (270, 100))],
                stratigraphy=[dict(soil_name="sandy clay", gamma=130*PCF, phi_k=35, c_k=300*PSF, depth_bottom=60*FT),
                              dict(soil_name="plastic clay", gamma=130*PCF, phi_k=25, c_k=0, depth_bottom=None)],
                phreatic_surface_points=[(x*FT, y*FT) for x, y in ((0, 140), (75, 140), (200, 100), (270, 100))],
                crack_depth=6*FT, crack_water=0, noncircular=True, model_floor=85*FT), 85*FT,
           dict(bishop=1.42, spencer=1.42, noncircular=1.40), dict(noncircular=lower))
    yield ("Greco 1996, layered slope", f"{GEOSTUDIO}#page=32", known["greco"], 0, dict(bishop=1.412),
           dict(bishop="The source's slip surface is not a circle (its Figure 38). This row is the app's circle only. The "
                       "app does not pass a layered slope on circles alone; its non-circular check is in the next row."))
    deep = [dict(layer, depth_bottom=74 if layer["depth_bottom"] == 75 else layer["depth_bottom"])
            for layer in known["greco"]["stratigraphy"]]
    yield ("Greco 1996, layered slope, non-circular", f"{SLIDE1}#page=73",
           dict(known["greco"], stratigraphy=deep, noncircular=True), 0, dict(noncircular=1.398), {})
    yield "James Bay dykes", f"{GEOSTUDIO}#page=97", known["james_bay"], 5.5, dict(bishop=1.461), {}
    yield "Lodalen 1954 landslide", f"{LODALEN}#page=130", known["lodalen"], 0, dict(bishop=.951), {}


def slopes():
    # Fixed circle, so no search is involved.
    points, water = ([(x*FT, y*FT) for x, y in line] for line in (
        ((0, 60), (60, 60), (140, 20), (180, 20)), ((0, 40), (140, 20), (180, 20))))
    soil, circle = (120*PCF, 20, 600*PSF), (120*FT, 90*FT, 80*FT)
    for label, ru, line, values in (("dry", 0, None, (1.928, 2.080, 2.073)),
                                    ("ru = 0.25", .25, None, (1.607, 1.766, 1.761)),
                                    ("water line", 0, water, (1.693, 1.834, 1.830))):
        slices = create_slices(SlopeGeometry(points), SlipCircle(*circle), soil=Soil("FK", *soil), num_slices=100,
                               phreatic_surface=PhreaticSurface(line) if line else None)
        span = slices[0].x - slices[0].b/2, slices[-1].x + slices[-1].b/2
        check = circle_methods(points, circle, soil, span, ru=ru, water=line)
        for name, method, value in zip(("ordinary", "bishop", "spencer"),
                                       (ordinary_method, bishop_simplified, spencer_method), values):
            yield Row("Slope", "Fredlund and Krahn 1977, given circle", f"{SLIDE1}#page=78", "engine",
                      f"{name.capitalize()} factor, {label}", value, check[name], method(slices, ru=ru).fos, check[name])

    # Fredlund and Krahn's circle, cut off by a weak layer 1 ft thick
    back, cut, toe = (sqrt(circle[2]**2 - (circle[1] - y*FT)**2) for y in (60, 15, 20))
    surface = (arc_corners(circle, (circle[0] - back, circle[0] - cut), 40)
               + arc_corners(circle, (circle[0] + cut, circle[0] + toe), 10))
    layers = [(16*FT, *soil), (15*FT, 120*PCF, 10, 0)]
    profile = Stratigraphy([SoilLayer(Soil("FK", *soil), 44*FT), SoilLayer(Soil("weak", 120*PCF, 10, 0), inf)])
    for label, ru, line, value in (("dry", 0, None, 1.373), ("ru = 0.25", .25, None, 1.118),
                                   ("water line", 0, water, 1.245)):
        slices = create_slices(SlopeGeometry(points), SlipPolyline(surface), stratigraphy=profile, num_slices=100,
                               phreatic_surface=PhreaticSurface(line) if line else None)
        check = surface_spencer(points, surface, None, ru=ru, water=line, layers=layers)["fos"]
        yield Row("Slope", "Fredlund and Krahn 1977, circle cut by a weak layer", f"{SLIDE1}#page=79", "engine",
                  f"Spencer factor, {label}", value, check, spencer_method(slices, ru=ru).fos, check)

    points = reflect([(20, 27.75), (43, 27.75), (67.5, 40), (84, 40)])
    surface = reflect([(20, 0), (41.85, 27.75), (44, 26.5), (63.5, 27), (73.31, 40), (84, 0)])[1:-1]
    profile = Stratigraphy([SoilLayer(Soil(name, 18.84, phi, c), z) for name, phi, c, z in (
        ("top", 20, 28.5, 13), ("seam", 10, 0, 13.5), ("base", 20, 28.5, inf))])
    check = surface_spencer(points, surface, None, layers=[(27, 18.84, 20, 28.5), (26.5, 18.84, 10, 0)])["fos"]
    slices = create_slices(SlopeGeometry(points), SlipPolyline(surface), stratigraphy=profile, num_slices=100)
    yield Row("Slope", "ACADS 3(b), given surface in a weak seam", f"{SLIDE1}#page=35", "engine", "Spencer factor",
              1.277, check, spencer_method(slices).fos, check)

    # Priest's block on one plane has an exact solution
    points, crack = [(0, 30), (60 - 17.321, 30), (60, 0), (85, 0)], TensionCrack(15, 3.75)
    top = 60 - 25.981
    area = (30*(60 - 17.321 - top) + 30*17.321/2) - 15*25.981/2
    slope, length = atan2(15, 25.981), hypot(15, 25.981)
    lift, thrust = 9.81*3.75*length/2, 9.81*3.75**2/2
    exact = ((20*length + (25*area*cos(slope) - lift - thrust*sin(slope))*tan(radians(30)))
             / (25*area*sin(slope) + thrust*cos(slope)))
    slices = create_slices(SlopeGeometry(points), SlipPolyline([(top, 15), (60, 0)]), soil=Soil("rock", 25, 30, 20),
                           num_slices=100, crack=crack, phreatic_surface=PhreaticSurface([(0, 18.75), (top, 18.75), (60, 0)]))
    yield Row("Slope", "Priest 1993, block below a crack with water", f"{SLIDE2}#page=38", "engine", "Factor on a plane",
              1.049, exact, spencer_method(slices).fos, exact)

    for case, link, params, bottom, values, causes in _slope_cases():
        out = _ok(api.run_slope_analysis, num_slices=40, **params)
        points = params["slope_points"]
        soil = tuple(params.get(key) for key in ("gamma", "phi_k", "c_k"))
        crest = max(y for _, y in points)
        layers = [(crest - layer["depth_bottom"] if layer["depth_bottom"] else bottom, layer["gamma"],
                   layer["phi_k"], layer["c_k"]) for layer in params.get("stratigraphy", ())] or None
        options = dict(layers=layers, ru=params.get("ru", 0), water=params.get("phreatic_surface_points"))
        found = out["critical_circle"]
        crack = out["crack"] or dict(depth=0, water=0, x=None)
        span, filled = (found["span"], 0) if crack["x"] is None else ((crack["x"], found["span"][1]), crack["water"])
        replay = circle_methods(points, (found["cx"], found["cy"], found["r"]), soil, span, crack=filled, **options)
        # The till below the James Bay clay is impenetrable in the source.
        trials = dict(options, layers=layers[:-1]) if case.startswith("James") else options
        best = sweep(points, layers[0][1:] if layers else soil, bottom, n=80, divisions=12,
                     crack=(crack["depth"], crack["water"]), **trials)
        theirs = circle_methods(points, best["circle"], soil, best["span"], crack=crack["water"], **options)
        if "ordinary" in causes:
            theirs["ordinary"] = lowest_ordinary(points, soil, best, bottom, drop=crack["depth"], **options)
        other = out["methods"]["noncircular_spencer"]
        if other["enabled"]:
            replay["noncircular"] = theirs["noncircular"] = surface_spencer(
                points, other["surface"], soil, crack=crack["water"] if other["crack_used"] else 0, **options)["fos"]
        for name, value in values.items():
            field = {"ordinary": "fos_ordinary", "bishop": "fos_char_circular", "spencer": "fos_spencer"}.get(name)
            yield Row("Slope", case, link, "screen", "Non-circular Spencer factor" if field is None else
                      f"{name.capitalize()} factor", value, theirs[name], other["fos"] if field is None else out[field],
                      replay[name], "low", causes.get(name, ""),
                      # The lowest Ordinary factor is searched here in finer steps than in the source
                      reading_tol=.02 if name not in causes else .04 if name == "ordinary" else OTHER_SURFACE,
                      app_tol=.004)

    # Combination 2 with a permanent load. The source gives the water line only as a drawing.
    points = reflect([(0, 5), (30, 5), (50, 15), (80, 15)])
    water = reflect([(0, 5), (30, 5), (45.5, 8.9), (69.6, 11.94), (80, 11.94)])
    inputs = dict(slope_points=points, gamma=20, phreatic_surface_points=water, num_slices=40,
                  surcharge_kpa=35, surcharge_x_start=18, surcharge_x_end=28.1, surcharge_type="permanent")
    out = _ok(api.run_slope_analysis, phi_k=28, c_k=10, **inputs)
    phi, c = ec7.design_phi(28, 1.25), 10/1.25
    found = _ok(api.run_slope_analysis, phi_k=phi, c_k=c, **inputs)["critical_circle"]
    check = circle_methods(points, (found["cx"], found["cy"], found["r"]), (20, phi, c), found["span"],
                           water=water, load=(18, 28.1, 35))["bishop"]
    yield Row("Slope", "Designers' Guide to EC7, cutting in clay", f"{GEOSTUDIO}#page=99", "screen",
              "C2 factor on strength (Bishop)", 1.173, check, out["comb2"]["fos_d"], check, "low", app_tol=.004)


def rows():
    for module in (footings, walls, sheet_piles, piles, slopes):
        yield from module()


# ── Report ────────────────────────────────────────────────────────────────────

def _number(value):
    return f"{value:.4g}" if abs(value) < 1000 else f"{value:.0f}"


def table(data):
    lines = ["| Example | Quantity | Published | Source method, recalculated | App | Independent check "
             "| App vs published | |", "|---|---|---|---|---|---|---|---|"]
    for r in data:
        mark = " ᴱ" if r.run == "engine" else ""
        star = " *" if r.reading_tol == OTHER_SURFACE else ""
        lines.append(f"| [{r.case}]({r.source}){mark} | {r.quantity} | {_number(r.published)} | {_number(r.reading)}{star} "
                     f"| {_number(r.app)} | {_number(r.independent)} | {r.difference:+.1%} | {r.side} |")
    return "\n".join(lines)


def reasons(data, side):
    found = {}
    for r in data:
        if r.side == side:
            found.setdefault((r.case, r.cause), []).append(r.difference)
    lines = ["| Example | Difference | Reason |", "|---|---|---|"]
    for (case, cause), sizes in found.items():
        low, high = (f"{value:+.0%}" for value in (min(sizes), max(sizes)))
        lines.append(f"| {case} | {low if low == high else f'{low} to {high}'} | {cause} |")
    return "\n".join(lines)


def document(data):
    count = {side: sum(r.side == side for r in data) for side in ("same", "safer", "less safe")}
    parts = [f"""# Comparison with published examples

Generated by `python -m verification.benchmarks --write`. Do not edit by hand. A test fails if this page and the
code disagree.

**{len(data)} values from {len({r.case for r in data})} published examples:** {count['same']} within {SAME:.0%} of the source, \
{count['safer']} on the safer side, {count['less safe']} on the less safe side. Every larger difference has a reason below.

This shows that the equations are programmed as described. It does not show that a method suits a site, and it does not
replace a review by a qualified geotechnical engineer. See [REVIEW_CHECKLIST.md](REVIEW_CHECKLIST.md).

## How to read the tables

| Column | Meaning |
|---|---|
| Published | The number printed in the source. |
| Source method, recalculated | Separate code with the source's assumptions. It must return the published number, which shows the example was read correctly. |
| App | GeoDesignApp. |
| Independent check | Separate code with the app's assumptions. It must return the app's number. |
| ᴱ | Run on the app's equations with options the screens do not offer, such as the source's wall friction. |
| * | The source used another slip surface, so its number cannot be recalculated on the app's surface. |

Within {SAME:.0%} counts as the same. "Safer" means the app is more cautious than the source, "less safe" means less
cautious. C1 and C2 are the two combinations of Design Approach 1.

## Where the app is less cautious than the source

{reasons(data, "less safe")}

## Where the app is more cautious than the source

{reasons(data, "safer")}
"""]
    for module in dict.fromkeys(r.module for r in data):
        parts.append(f"## {module}\n\n{table([r for r in data if r.module == module])}\n")
    parts.append("## Published examples the app cannot run\n\nThese are limits of the software, not evidence for it.\n\n"
                 "| Example | Why not |\n|---|---|\n"
                 + "\n".join(f"| [{name}]({link}) | {why} |" for name, link, why in NOT_COVERED)
                 + "\n\nNo published example of consolidation settlement was found that gives every input as a number. "
                   "That part is checked only against separate code.\n")
    return "\n".join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="rewrite docs/VALIDATION.md")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    data = list(rows())
    text = document(data)
    if args.write:
        DOCUMENT.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    print(text)
    failed = [f"{r.case}, {r.quantity}: {problem}" for r in data for problem in r.problems]
    for line in failed:
        print("DISAGREES:", line)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())

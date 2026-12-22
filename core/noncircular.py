"""
noncircular.py – Search for the critical non-circular slip surface.

Weak layers often control a slope through a surface that follows the layer,
which no circle can do. This module looks for the lowest Spencer factor over
surfaces made of straight pieces.

    1. Seeds: polygons on trial circles, and block surfaces (steep back, base
       along a layer boundary or the model floor, rising toe).
    2. The best seeds are improved by moving their corners. The number of
       pieces is doubled once and the search repeated.
    3. The best surfaces are recalculated with exact slices by
       limit_equilibrium.spencer_method, and the lowest value is reported.

Many surfaces are solved together with NumPy. The search is deterministic: the
same input always gives the same surface.

Spencer (1967) satisfies horizontal, vertical and moment equilibrium with
parallel interslice forces. For general surfaces see Duncan & Wright (2005),
Soil Strength and Slope Stability, §6.

Surfaces must be convex, no steeper than MAX_BACK_ANGLE at the back and
MAX_TOE_ANGLE at the toe, and must keep base and interslice forces in
compression apart from a small part of the total, which cohesion must be able
to carry between slices. Without these limits the
equations have solutions with no physical meaning and very low factors.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from core.limit_equilibrium import FoSResult, spencer_method
from core.search import _entry_trials, _faces, _slope_profile_metrics
from core.slicer import (
    GAMMA_W, ON_BOUNDARY, _resolve_surcharge_interval, closed_arcs, crack_station, create_slices,
)
from models.geometry import SlipCircle, SlipPolyline, SlopeGeometry, TensionCrack
from models.soil import Soil

if TYPE_CHECKING:
    from core.seepage import PhreaticSurface
    from models.stratigraphy import Stratigraphy

MAX_BACK_ANGLE = 75.0      # degrees below horizontal at the uphill end
MAX_TOE_ANGLE = 45.0       # degrees above horizontal at the toe
# Share of the base normal force, and of the interslice force, that may be tensile. The published
# cases in verification/benchmarks.py give the same factor for any value from 0.15 to 0.5.
MAX_TENSION = 0.20
# Interslice tension must also not exceed what cohesion can carry on a vertical face, 2 c²/(γ F²). This keeps
# the result from drifting with the number of slices in deep clay. The share below only allows for rounding.
ROUNDING = 0.002
# Largest change of the factor with twice as many slices that still counts as a stable result
STABLE = 0.02
_PIECES = 6                # straight pieces in the first stage; doubled in the second
_STRIPS = 24               # least number of strips per surface while searching
_KEPT = 8                  # seeds improved


@dataclass
class NoncircularResult:
    """Lowest Spencer factor found on a surface of straight pieces."""

    surface: SlipPolyline
    fos: float
    fos_result: FoSResult
    crack: TensionCrack | None
    n_tested: int
    n_valid: int
    boundary_warning: str | None = None
    warnings: list[str] = field(default_factory=list)
    slice_change: float = 0.0        # relative change of the factor with twice as many slices, inf if unsolved

    @property
    def stable(self) -> bool:
        return self.slice_change <= STABLE


class _Ground:
    """Slope, soil, water and load as arrays, mirrored so that the slope falls to the right."""

    def __init__(self, slope, soil, stratigraphy, ru, phreatic_surface, surcharge, kh, kv, floor):
        self.sign = 1 if slope.points[0][1] > slope.points[-1][1] else -1
        points = np.array(slope.points, float)
        self.x, self.y = self._turn(points)
        self.crest = float(self.y.max())
        soils = [layer.soil for layer in stratigraphy.layers] if stratigraphy else [soil]
        self.bounds = np.array(stratigraphy.layer_boundaries()[1:] if stratigraphy else [], float)
        self.top = np.concatenate(([0.0], self.bounds))
        self.gamma = np.array([s.gamma for s in soils], float)
        self.tan = np.array([math.tan(math.radians(s.phi_k)) for s in soils])
        self.c = np.array([s.c_k for s in soils], float)
        # Largest tension on a vertical face down to each layer, for F = 1. It does not depend on phi.
        self.pull = 2*np.maximum.accumulate(self.c**2/self.gamma)
        thickness = np.diff(self.top)
        self.weight_to = np.concatenate(([0.0], np.cumsum(self.gamma[:-1]*thickness)))
        self.moment_to = np.concatenate(([0.0], np.cumsum(self.gamma[:-1]*np.diff(self.top**2)/2)))
        self.water = None if phreatic_surface is None else self._turn(np.array(phreatic_surface.points, float))
        self.gamma_w = GAMMA_W if phreatic_surface is None else phreatic_surface.gamma_w
        self.ru = 0.0 if phreatic_surface is not None else ru
        self.q, load = surcharge
        self.load = sorted(self.sign*v for v in load) if load else (0.0, 0.0)
        self.kh, self.kv, self.floor = kh, kv, floor
        # Strips also end where the ground, the water line or the load changes
        self.breaks = np.unique(np.concatenate((self.x, self.load if load else [],
                                                [] if self.water is None else self.water[0])))

    def _turn(self, points):
        return (points[:, 0], points[:, 1]) if self.sign > 0 else (-points[::-1, 0], points[::-1, 1])

    def level(self, x):
        return np.interp(x, self.x, self.y)

    def column(self, depth):
        """Layer index, vertical stress and its first moment from the crest level down to depth."""
        i = np.searchsorted(self.bounds, depth - ON_BOUNDARY, side="left")
        below = depth - self.top[i]
        return (i, self.weight_to[i] + self.gamma[i]*below,
                self.moment_to[i] + self.gamma[i]*(depth**2 - self.top[i]**2)/2)


def _factors(g: _Ground, x, y, water, strips=_STRIPS):
    """
    Spencer factor for each surface. x and y are (surfaces, corners), water the
    depth of water in the crack at each first corner. inf marks a surface that
    breaks a limit or has no solution.
    """
    surfaces, corners = x.shape
    per_piece = max(2, strips//(corners - 1))
    at = np.arange(per_piece)/per_piece
    dx, dy = np.diff(x), np.diff(y)
    fos = np.full(surfaces, np.inf)
    with np.errstate(divide="ignore", invalid="ignore"):
        slope = dy/dx
    good = ((dx > 0).all(axis=1) & (slope[:, 0] >= -math.tan(math.radians(MAX_BACK_ANGLE)))
            & (slope[:, -1] <= math.tan(math.radians(MAX_TOE_ANGLE)))
            & (np.diff(slope, axis=1) >= -1e-9).all(axis=1) & (y >= g.floor - 1e-9).all(axis=1))
    # Every inner corner below ground
    good &= (g.level(x[:, 1:-1]) > y[:, 1:-1]).all(axis=1)
    keep = np.flatnonzero(good)
    if not len(keep):
        return fos
    x, y, dx, slope, water = x[keep], y[keep], dx[keep], slope[keep], water[keep]
    rows = np.arange(len(x))[:, None]

    # Strip edges: equal parts of each piece, and every crossing with a layer boundary
    edges = [(x[:, :-1, None] + dx[:, :, None]*at).reshape(len(x), -1), x[:, -1:],
             np.clip(np.broadcast_to(g.breaks, (len(x), len(g.breaks))), x[:, :1], x[:, -1:])]
    for level in g.crest - g.bounds:
        crosses = (y[:, :-1] - level)*(y[:, 1:] - level) < 0
        where = x[:, :-1] + (level - y[:, :-1])/np.where(crosses, slope, 1)
        edges += [np.where(crosses, where, x[:, -1:]).min(axis=1, keepdims=True),
                  np.where(crosses, where, x[:, :1]).max(axis=1, keepdims=True)]
    edges = np.sort(np.concatenate(edges, axis=1), axis=1)
    width = np.diff(edges)
    xm = edges[:, :-1] + width/2
    piece = np.clip((xm[:, :, None] >= x[:, None, 1:-1]).sum(axis=2), 0, corners - 2)
    tilt = slope[rows, piece]
    base = y[rows, piece] + (xm - x[rows, piece])*tilt
    cs = 1/np.hypot(1, tilt)
    sn = -tilt*cs
    ground = g.level(xm)
    height = ground - base
    layer, down, down_moment = g.column(np.maximum(0.0, g.crest - base))
    _, up, up_moment = g.column(np.maximum(0.0, g.crest - ground))
    weight = (down - up)*width
    load = g.q*np.clip(np.minimum(xm + width/2, g.load[1]) - np.maximum(xm - width/2, g.load[0]), 0, None)
    if g.water is not None:
        u = g.gamma_w*np.maximum(0.0, np.interp(xm, *g.water) - base)
    else:
        u = g.ru*(down - up)
    vertical = (1 - g.kv)*weight + load
    horizontal = g.kh*weight
    # Moments about a point above the middle of the surface, divided by its span
    span = (x[:, -1] - x[:, 0])[:, None]
    middle, high = (x[:, -1] + x[:, 0])[:, None]/2, g.crest + span/2
    x_arm, y_arm = (middle - xm)/span, (high - base)/span
    external = vertical*x_arm
    if g.kh:
        centroid = g.crest - (down_moment - up_moment)/np.maximum(down - up, 1e-12)
        external = external + horizontal*(high - centroid)/span
    thrust = g.gamma_w*water**2/2
    horizontal[:, 0] += thrust
    external[:, 0] += thrust*(high[:, 0] - y[:, 0] - water/3)/span[:, 0]
    external = external.sum(axis=1)

    t, strength = g.tan[layer], (g.c[layer] - u*g.tan[layer])*width/cs
    normal_arm, shear_arm = x_arm*cs - y_arm*sn, x_arm*sn + y_arm*cs
    total = vertical.sum(axis=1)
    drive = (vertical*sn + horizontal*cs).sum(axis=1)
    f = (strength + t*(vertical*cs - horizontal*sn)).sum(axis=1)/np.where(drive > 0, drive, 1)
    active = ((height > 0) | (width < 1e-9)).all(axis=1) & (drive > 1e-3*total) & (f > 0)
    f = np.where(active, np.clip(f, 0.05, 100), 1.0)
    lam = np.full(len(f), 0.1)
    solved = np.zeros(len(f), bool)
    for _ in range(40):
        i = np.flatnonzero(active & ~solved)
        if not len(i):
            break
        s_, c_, t_, a_, v_, h_ = sn[i], cs[i], t[i], strength[i], vertical[i], horizontal[i]
        ff, ll = f[i, None], lam[i, None]
        arm = s_ - ll*c_
        den = c_ + ll*s_ + arm*t_/ff
        ok = (den > 0.05).all(axis=1)
        den = np.where(den > 0.05, den, 1.0)
        normal = (v_ - ll*h_ - arm*a_/ff)/den
        shear = (a_ + normal*t_)/ff
        n_f = (arm*a_/ff**2 + normal*arm*t_/ff**2)/den
        n_l = (-h_ + c_*a_/ff - normal*(s_ - c_*t_/ff))/den
        t_f, t_l = (n_f*t_ - shear)/ff, n_l*t_/ff
        na, sa = normal_arm[i], shear_arm[i]
        r1 = (h_ + normal*s_ - shear*c_).sum(axis=1)/total[i]
        r2 = ((shear*sa + normal*na).sum(axis=1) - external[i])/total[i]
        a, b = (n_f*s_ - t_f*c_).sum(axis=1)/total[i], (n_l*s_ - t_l*c_).sum(axis=1)/total[i]
        c, d = (t_f*sa + n_f*na).sum(axis=1)/total[i], (t_l*sa + n_l*na).sum(axis=1)/total[i]
        det = a*d - b*c
        ok &= np.abs(det) > 1e-14
        det = np.where(ok, det, 1.0)
        done = ok & (np.abs(r1) < 1e-7) & (np.abs(r2) < 1e-7)
        if done.any():
            # Compression at the base and between slices, apart from a small share
            effective = normal - u[i]*width[i]/c_
            tension = -np.minimum(effective, 0).sum(axis=1) > MAX_TENSION*np.maximum(effective, 0).sum(axis=1)
            between = np.cumsum(h_ + normal*s_ - shear*c_, axis=1)
            tension |= -between.min(axis=1) > MAX_TENSION*between.max(axis=1)
            carried = g.pull[layer[i]]/ff**2 + ROUNDING*between.max(axis=1, keepdims=True)
            tension |= (-between > carried).any(axis=1)
            solved[i[done & ~tension]] = True
            ok &= ~(done & tension)
        active[i[~ok]] = False
        move = ok & ~done
        j = i[move]
        f[j] += np.clip(((b*r2 - d*r1)/det)[move], -0.4*f[j], 0.7*f[j])
        lam[j] = np.clip(lam[j] + np.clip(((c*r1 - a*r2)/det)[move], -0.3, 0.3), -1.5, 1.5)
    fos[keep[solved]] = f[solved]
    return fos


def _order(x, y):
    """Sort the pieces by slope, which makes any surface convex and keeps its ends."""
    dx, dy = np.diff(x), np.diff(y)
    order = np.argsort(dy/np.maximum(dx, 1e-12), axis=1, kind="stable")
    dx, dy = np.take_along_axis(dx, order, 1), np.take_along_axis(dy, order, 1)
    return (x[:, :1] + np.concatenate((0*x[:, :1], np.cumsum(dx, axis=1)), axis=1),
            y[:, :1] + np.concatenate((0*y[:, :1], np.cumsum(dy, axis=1)), axis=1))


def _resample(x, y, pieces):
    """Corners at equal steps along the surface, keeping sharp corners as well as the step allows."""
    along = np.concatenate(([0.0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))))
    at = np.linspace(0, along[-1], pieces + 1)
    for corner in along[1:-1]:
        i = int(np.argmin(np.abs(at[1:-1] - corner))) + 1
        at[i] = corner
    at.sort()
    return np.interp(at, along, x), np.interp(at, along, y)


def _circle_seeds(slope, g, circles, crack):
    for n, circle in enumerate(circles):
        for span in [circle.span] if circle.span else closed_arcs(slope, circle):
            start = crack_station(slope, circle, span, crack)
            a, b = span
            if start is not None:
                a, b = (start, b) if g.sign > 0 else (a, start)
            elif crack is not None:
                continue
            left, right = (math.asin(max(-1, min(1, (v - circle.cx)/circle.r))) for v in (a, b))
            angle = np.linspace(left, right, _PIECES + 1)
            x, y = circle.cx + circle.r*np.sin(angle), circle.cy - circle.r*np.cos(angle)
            if g.sign < 0:
                x, y = -x[::-1], y[::-1]
            yield ("arc", round(4*(b - a)/(g.x[-1] - g.x[0])), n < 1), x, y


def _block_seeds(slope, g, crack):
    left, right, height, _ = _slope_profile_metrics(slope)
    if g.sign < 0:
        left, right = -right, -left
    toe = float(g.y[-1])
    levels = {g.floor, *np.linspace(toe, g.floor, 4)[:3]}
    bottoms = [*g.bounds, g.crest - g.floor]
    for top, bottom in zip(g.top, bottoms):
        inside = min(0.01, 0.02*(bottom - top))
        levels.update((g.crest - top - inside, g.crest - bottom + inside))
    starts = np.unique(np.concatenate((left - height*np.array([0, .15, .3, .5, .8, 1.2, 1.7, 2.4]),
                                       left + (right - left)*np.array([.2, .4, .6]))))
    ends = np.unique(np.concatenate((right + height*np.array([0, .15, .3, .5, .8, 1.2, 1.7, 2.4]),
                                     left + (right - left)*np.array([.4, .6, .8]))))
    depth = crack.depth if crack else 0.0
    for level in sorted(levels):
        if not g.floor - 1e-9 <= level < g.crest - depth:
            continue
        for start in starts:
            head = float(g.level(start)) - depth
            if start < g.x[0] or head <= level:
                continue
            for back in (45, 62):
                a = start + (head - level)/math.tan(math.radians(back))
                # The base runs to the face where the level comes out above the toe
                out = np.flatnonzero((g.y[:-1] >= level) & (g.y[1:] < level) & (g.x[1:] > a))
                if len(out):
                    k = out[0]
                    end = g.x[k] + (g.y[k] - level)*(g.x[k+1] - g.x[k])/(g.y[k] - g.y[k+1])
                    if end > a:
                        yield ("level", round(level, 3), 0), *_resample(
                            np.array([start, a, end]), np.array([head, level, level]), _PIECES)
                    continue
                for end in ends:
                    exit_level = float(g.level(end))
                    for front in (20, 32):
                        b = end - (exit_level - level)/math.tan(math.radians(front))
                        if a < b < end <= g.x[-1]:
                            yield ("level", round(level, 3), 0), *_resample(
                                np.array([start, a, b, end]), np.array([head, level, level, exit_level]), _PIECES)


def _improve(g, x, y, depth, water, fos, passes, first_step=0.08):
    """Move the corners of each surface while its factor falls. All surfaces advance together."""
    surfaces, corners = x.shape
    size = x[:, -1] - x[:, 0]
    step = np.full(surfaces, first_step)
    # One corner at a time, then groups: the back, the toe, or everything between the ends
    moves = [(slice(i, i + 1), 0) for i in range(corners)] + [(slice(i, i + 1), 1) for i in range(1, corners - 1)]
    moves += [(slice(0, i), 0) for i in range(2, corners + 1)] + [(slice(i, None), 0) for i in range(1, corners - 1)]
    moves += [(slice(1, -1), 1)]
    kernel = np.zeros((2*len(moves), 2, corners))
    for n, (group, axis) in enumerate(moves):
        kernel[2*n, axis, group] = 1
        kernel[2*n + 1, axis, group] = -1
    tested = 0
    last_x, last_y = x.copy(), y.copy()
    for _ in range(passes):
        run = np.flatnonzero(step > 5e-4)
        if not len(run):
            break
        scale = (step*size)[run, None, None]
        tx = x[run, None, :] + scale*kernel[None, :, 0, :]
        ty = y[run, None, :] + 0.5*scale*kernel[None, :, 1, :]
        # Repeat the last successful move as well
        tx = np.concatenate((tx, (2*x[run] - last_x[run])[:, None, :]), axis=1)
        ty = np.concatenate((ty, (2*y[run] - last_y[run])[:, None, :]), axis=1)
        count = tx.shape[1]
        tx, ty = tx.reshape(-1, corners), ty.reshape(-1, corners)
        tx[:, 0], tx[:, -1] = np.maximum(tx[:, 0], g.x[0]), np.minimum(tx[:, -1], g.x[-1])
        ty[:, 1:-1] = np.maximum(ty[:, 1:-1], g.floor)
        ty[:, 0] = g.level(tx[:, 0]) - depth
        ty[:, -1] = g.level(tx[:, -1])
        tx, ty = _order(tx, ty)
        trial = _factors(g, tx, ty, np.full(len(tx), water))
        tested += len(trial)
        trial = trial.reshape(len(run), count)
        best = trial.argmin(axis=1)
        value = trial[np.arange(len(run)), best]
        better = value < fos[run] - 1e-7
        step[run[~better]] *= 0.5
        i = run[better]
        pick = (np.arange(len(run))*count + best)[better]
        last_x[i], last_y[i] = x[i], y[i]
        x[i], y[i], fos[i] = tx[pick], ty[pick], value[better]
        still = run[~better]
        last_x[still], last_y[still] = x[still], y[still]
    return tested


def search_noncircular(
    slope: SlopeGeometry,
    soil: "Soil | None" = None,
    *,
    stratigraphy: "Stratigraphy | None" = None,
    circle: SlipCircle | None = None,
    ru: float = 0.0,
    phreatic_surface: "PhreaticSurface | None" = None,
    surcharge_kpa: float = 0.0,
    surcharge_x_start: float | None = None,
    surcharge_x_end: float | None = None,
    crack: TensionCrack | None = None,
    kh: float = 0.0,
    kv: float = 0.0,
    model_floor: float | None = None,
    num_slices: int = 40,
) -> NoncircularResult | None:
    """
    Lowest Spencer factor over non-circular surfaces, or None if none is valid.

    :param circle:      Critical circle of the circular search, used as a seed.
    :param model_floor: Lowest elevation a surface may reach (m).
    :param crack:       Surfaces are tried with this crack and without one.
    """
    if (soil is None) == (stratigraphy is None):
        raise ValueError("Provide either 'soil' or 'stratigraphy'.")
    if model_floor is None:
        model_floor = min(y for _, y in slope.points) - 1.5*_slope_profile_metrics(slope)[3]
    load = _resolve_surcharge_interval(slope, surcharge_kpa, surcharge_x_start, surcharge_x_end)
    g = _Ground(slope, soil, stratigraphy, ru, phreatic_surface, (surcharge_kpa, load), kh, kv, model_floor)

    def solve(surface, option, count):
        slices = create_slices(slope, surface, soil=soil, num_slices=count, stratigraphy=stratigraphy,
                               phreatic_surface=phreatic_surface, surcharge_kpa=surcharge_kpa,
                               surcharge_x_start=surcharge_x_start, surcharge_x_end=surcharge_x_end, crack=option)
        return spencer_method(slices, ru=g.ru, kh=kh, kv=kv)

    circles = [*([circle] if circle else []), *_entry_trials(slope)]
    best, tested, valid = None, 0, 0
    # Both searches are complete, so entering a crack cannot hide a lower factor without one
    for option in (None, crack) if crack else (None,):
        surfaces, n, ok = _lowest(g, slope, circles, option)
        tested, valid = tested + n, valid + ok
        for x, y in surfaces:
            points = list(zip(x, y)) if g.sign > 0 else list(zip(-x[::-1], y[::-1]))
            try:
                surface = SlipPolyline(points)
                result = solve(surface, option, num_slices)
            except (ValueError, ArithmeticError):
                continue
            if result.converged and result.fos > 0 and (best is None or result.fos < best[1].fos):
                best = surface, result, option
    if best is None:
        return None
    surface, result, option = best
    a, b = surface.span
    edge, notes = None, [result.warning] if result.warning else []
    if a - slope.x_min < 1e-6 or slope.x_max - b < 1e-6:
        edge = "The critical surface meets the model edge. Extend the ground profile and recheck."
        notes.append(edge)
    if min(y for _, y in surface.points) <= model_floor + 1e-6:
        notes.append(f"The critical surface runs along the model floor (elevation {model_floor:.2f} m). "
                     "Enter the level of firm ground there if it is known.")
    try:
        change = abs(solve(surface, option, 2*num_slices).fos/result.fos - 1)
    except (ValueError, ArithmeticError):
        change = math.inf
    if change > STABLE:
        notes.append("The factor of safety changes with the number of slices, so it is not reliable.")
    return NoncircularResult(surface, result.fos, result, option, tested, valid, edge, notes, change)


def _lowest(g, slope, circles, crack):
    """The four best surfaces after the search, how many were tested, and how many seeds were valid."""
    seeds = [seed for source in (_circle_seeds(slope, g, circles, crack), _block_seeds(slope, g, crack))
             for seed in source]
    if not seeds:
        return [], 0, 0
    keys = [key for key, _, _ in seeds]
    x, y = np.array([x for _, x, _ in seeds]), np.array([y for _, _, y in seeds])
    depth, water = (crack.depth, crack.water) if crack else (0.0, 0.0)
    fos = _factors(g, x, y, np.full(len(x), water))
    tested, valid = len(fos), int(np.isfinite(fos).sum())

    # The best seed of each kind, so that one mechanism does not fill the list
    chosen, seen = [], set()
    for i in np.argsort(fos, kind="stable"):
        if not np.isfinite(fos[i]) or len(chosen) == _KEPT:
            break
        if keys[i] not in seen:
            seen.add(keys[i])
            chosen.append(i)
    if not chosen:
        return [], tested, valid
    x, y, fos = x[chosen], y[chosen], fos[chosen]
    for first_step in (0.08, 0.05):
        tested += _improve(g, x, y, depth, water, fos, 60, first_step)
    first = np.argsort(fos, kind="stable")[:4]
    x, y = _halve(x[first]), _halve(y[first])
    fos = _factors(g, x, y, np.full(len(x), water))
    for first_step in (0.04, 0.03):
        tested += _improve(g, x, y, depth, water, fos, 80, first_step)
    return [(x[i], y[i]) for i in np.flatnonzero(np.isfinite(fos))], tested, valid


def _halve(v):
    """Add the midpoint of every piece."""
    out = np.empty((v.shape[0], 2*v.shape[1] - 1))
    out[:, ::2], out[:, 1::2] = v, (v[:, :-1] + v[:, 1:])/2
    return out

"""Independent checks. No GeoDesignApp imports or production solver calls."""
from math import cos, degrees, radians, sin, sqrt, tan

import numpy as np


def root(fn, lo, hi):
    """Bisection on a bracket, failing closed if no sign change."""
    left, right = fn(lo), fn(hi)
    if not (left * right <= 0):
        raise ValueError(f"Root not bracketed: {left}, {right}")
    for _ in range(64):
        mid = (lo + hi) / 2
        value = fn(mid)
        if value == 0:
            return mid
        if value * left > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def bishop(terms, drive):
    """Solve sum(A / (F cos(alpha) + sin(alpha) tan(phi))) = drive.

    Rows: (A = c*b + (W-u*b)*tan(phi), signed sine, tan(phi)).
    Restrict the root to the physical branch above all denominator poles.
    """
    if not terms or drive <= 0 or any(a < 0 for a, _, _ in terms):
        raise ValueError("Expected positive driving and nonnegative strength terms")
    coeff = [(a, sqrt(1 - s*s), s*t) for a, s, t in terms]
    lower = max(0, max(-offset / scale for _, scale, offset in coeff))
    return root(lambda f: sum(a / (f*scale + offset) for a, scale, offset in coeff) - drive,
                lower + 1e-10, 100)


def trial(points, circle, soil, n, *, span=None, ru=0, water=None, kh=0, kv=0, centroid=False,
          layers=None):
    """Midpoint quadrature of one complete lower arc; analytic line/circle intersections."""
    cx, cy, r = circle
    gamma, phi, c = soil
    t = tan(radians(phi))
    xs, ys = zip(*points)
    direction = 1 if ys[0] > ys[-1] else -1
    intersections = []
    for (x, y), (end, top) in zip(points, points[1:]):
        m = (top - y) / (end - x)
        d = y + (cx - x)*m - cy
        det = r*r*(1 + m*m) - d*d
        if det < -1e-9:
            continue
        for side in (-1, 1):
            at = cx + (-m*d + side*sqrt(max(0, det))) / (1 + m*m)
            if x - 1e-8 <= at <= end + 1e-8 and m*(at - cx) + d <= 1e-8:
                intersections.append(round(at, 9))
    arcs = sorted(set(intersections))
    if span is None:
        left, right = arcs
    else:
        left, right = span
        if not any(abs(a-left) < 1e-7 and abs(b-right) < 1e-7
                   for a, b in zip(arcs, arcs[1:])):
            raise ValueError("Expected adjacent true intersections")
    width = (right - left) / n
    terms, drive = [], 0
    for i in range(n):
        x = left + (i + 0.5)*width
        s = direction*(cx - x)/r
        base = cy - r*sqrt(1 - s*s)
        height = float(np.interp(x, xs, ys)) - base
        if height <= 0:
            raise ValueError("Arc above ground")
        weight = gamma*width*height
        if layers:
            weight = 0
            top = base + height
            for floor, unit_weight, angle, cohesion in layers:
                weight += width*unit_weight*max(0, top-max(floor, base))
                if base >= floor-1e-9:
                    t, c = tan(radians(angle)), cohesion
                    break
                top = min(top, floor)
            else:
                raise ValueError("Base below model floor")
        u = ru*gamma*height
        if water is not None:
            u = 9.81*max(0, float(np.interp(x, *zip(*water))) - base)
        terms.append((c*width + (weight*(1-kv) - u*width)*t, s, t))
        # Two different comparisons: production lever approximation with signed
        # angles only, or inertia at the slice centroid with vertical moment.
        lever = (cy - base - (height/2 if centroid else 0))/r
        drive += weight*((1-kv if centroid else 1)*s + kh*lever)
    return bishop(terms, drive)


def circle_methods(points, circle, soil, span, *, n=480, ru=0, water=None, layers=None, load=None, crack=0,
                   only_ordinary=False):
    """Ordinary, Bishop and Spencer factors of one arc, from separate equations.

    Spencer (1967): parallel interslice forces at an angle theta, solved for zero
    sum of force and zero sum of moment about the centre. load=(x0, x1, kPa).
    layers=[(floor, gamma, phi, c), ...] from the top down. crack is the depth of
    water in a tension crack at the uphill end of the arc.
    """
    cx, cy, r = circle
    left, right = span
    width = (right - left)/n
    x = left + (np.arange(n) + .5)*width
    ys = [y for _, y in points]
    sine = (cx - x)/r * (1 if ys[0] > ys[-1] else -1)
    cosine = np.sqrt(1 - sine**2)
    base = cy - r*cosine
    top = np.interp(x, *zip(*points))
    weight, c, t = np.zeros(n), np.zeros(n), np.zeros(n)
    ceiling = np.full(n, max(ys) + 1.)
    for floor, gamma, phi, cohesion in layers or [(-1e9, *soil)]:
        weight += width*gamma*np.maximum(0, np.minimum(top, ceiling) - np.maximum(base, floor))
        here = (base >= floor) & (base < ceiling)
        c[here], t[here] = cohesion, tan(radians(phi))
        ceiling = np.full(n, floor)
    u = ru*weight/width if water is None else 9.81*np.maximum(0, np.interp(x, *zip(*water)) - base)
    if load:
        weight = weight + load[2]*np.maximum(0, np.minimum(x + width/2, load[1]) - np.maximum(x - width/2, load[0]))
    drive = (weight*sine).sum()
    strength = c*width + (weight - u*width)*t
    normal = weight*cosine
    if crack:
        first, end = (0, left) if ys[0] > ys[-1] else (-1, right)
        thrust = 9.81*crack**2/2
        drive += thrust*(sqrt(r*r - (end - cx)**2) - crack/3)/r
        normal[first] -= thrust*sine[first]
    ordinary = float((c*width/cosine + (normal - u*width/cosine)*t).sum()/drive)
    if only_ordinary:
        return dict(ordinary=ordinary)
    low = max(0, float((-sine*t/cosine).max())) + 1e-6
    simplified = root(lambda f: float((strength/(cosine*f + sine*t)).sum() - drive), low, 100)
    if crack:
        found = surface_spencer(points, arc_corners(circle, span), soil, ru=ru, water=water, layers=layers,
                                load=load, crack=crack)
        return dict(ordinary=ordinary, bishop=simplified, spencer=found["fos"], theta=found["theta"])

    def interslice(f, theta):
        a = np.arcsin(sine) - theta
        return ((c*width/cosine/f + t/f*(weight*cosine - u*width/cosine) - weight*sine)
                / (np.cos(a)*(1 + t/f*np.tan(a)))), a

    def balanced(theta, moment):
        """Factor for zero sum of force, or of moment, at one interslice angle."""
        def residual(f):
            q, a = interslice(f, theta)
            return float((q*np.cos(a) if moment else q).sum())
        return root(residual, max(low, .5*simplified), 3*simplified)

    def gap(angle):
        return balanced(angle, True) - balanced(angle, False)

    step = 0
    while gap(radians(step))*gap(radians(step + 5)) > 0:
        step += 5
    theta = root(gap, radians(step), radians(step + 5))
    return dict(ordinary=ordinary, bishop=simplified, spencer=balanced(theta, True), theta=degrees(theta))


def arc_corners(circle, span, pieces=600):
    """An arc as short straight pieces."""
    cx, cy, r = circle
    angle = np.linspace(np.arcsin((span[0] - cx)/r), np.arcsin((span[1] - cx)/r), pieces + 1)
    return list(zip(cx + r*np.sin(angle), cy - r*np.cos(angle)))


def surface_spencer(points, surface, soil, *, n=1500, ru=0, water=None, layers=None, load=None, kh=0, kv=0, crack=0):
    """Spencer factor of a surface of straight pieces, from the resultants of the interslice forces.

    Spencer (1967): the interslice forces on a strip have one resultant D at angle theta,
    which balances the forces on the base. Sum D = 0 and the sum of the moments of D = 0.
    Loads that miss the middle of the base add a moment (Duncan and Wright 2005, ch. 6).
    surface=[(x, y), ...]; load=(x0, x1, kPa); crack is the depth of water at the uphill end.
    """
    if points[0][1] < points[-1][1]:                       # mirror, so that the slope falls to the right
        def turn(line):
            return [(-x, y) for x, y in reversed(line)]
        points, surface, water = turn(points), turn(surface), turn(water) if water else None
        load = (-load[1], -load[0], load[2]) if load else None
    ground, line = zip(*points), zip(*surface)
    gx, gy = map(np.array, ground)
    sx, sy = map(np.array, line)
    edges = np.unique(np.concatenate((np.linspace(sx[0], sx[-1], n + 1), sx, gx[(gx > sx[0]) & (gx < sx[-1])])))
    width, x = np.diff(edges), (edges[1:] + edges[:-1])/2
    base, top = np.interp(x, sx, sy), np.interp(x, gx, gy)
    alpha = np.arctan(-np.diff(np.interp(edges, sx, sy))/width)
    weight, moment, c, t = (np.zeros(len(x)) for _ in range(4))
    ceiling = np.full(len(x), gy.max() + 1.)
    for floor, gamma, phi, cohesion in layers or [(-1e9, *soil)]:
        high, low = np.minimum(top, ceiling), np.maximum(base, floor)
        part = width*gamma*np.maximum(0, high - low)
        weight, moment = weight + part, moment + part*((high + low)/2 - base)
        here = (base >= floor - 2e-6) & (base < ceiling - 2e-6)
        c[here], t[here] = cohesion, tan(radians(phi))
        ceiling = np.full(len(x), floor)
    length = width/np.cos(alpha)
    u = ru*weight/width if water is None else 9.81*np.maximum(0, np.interp(x, *zip(*water)) - base)
    down, push, turning = weight*(1 - kv), kh*weight, kh*moment
    if load:
        down = down + load[2]*np.maximum(0, np.minimum(edges[1:], load[1]) - np.maximum(edges[:-1], load[0]))
    if crack:
        thrust = 9.81*crack**2/2
        push[0] += thrust
        turning[0] += thrust*(sy[0] + crack/3 - base[0])
    xo, yo = (sx[0] + sx[-1])/2, gy.max() + sx[-1] - sx[0]
    resisting = c*length + t*(down*np.cos(alpha) - push*np.sin(alpha) - u*length)
    driving = down*np.sin(alpha) + push*np.cos(alpha)

    def resultants(f, theta):
        return (resisting/f - driving)/(np.cos(alpha - theta) + t/f*np.sin(alpha - theta))

    def factor(theta):
        """Factor for zero sum of force at this interslice angle."""
        low = max(0, float((-t*np.tan(alpha - theta)).max())) + 1e-6
        return root(lambda f: float(resultants(f, theta).sum()), low, 100)

    def unbalanced(theta):
        d = resultants(factor(theta), theta)
        return float((d*((base - yo)*cos(theta) + (x - xo)*sin(theta)) - turning).sum())

    for step in (0, -5, 5, 10, -10, 15, 20, 25, 30, 35, 40, 45):      # small angles first
        if unbalanced(radians(step))*unbalanced(radians(step + 5)) <= 0:
            theta = root(unbalanced, radians(step), radians(step + 5))
            return dict(fos=factor(theta), theta=degrees(theta))
    raise ValueError("No interslice angle balances the moments")


def lowest_ordinary(points, soil, start, bottom, *, drop=0, **options):
    """Lowest Ordinary factor near a starting arc, by moving its ends and its depth. drop is the depth of a crack."""
    def value(left, right, sagitta):
        a, b = np.interp((left, right), *zip(*points)) - np.array((drop, 0))
        chord = sqrt((right - left)**2 + (a - b)**2)
        r = (chord/2)**2/(2*sagitta) + sagitta/2
        up = (r - sagitta)/chord
        circle = (left + right)/2 + (a - b)*up, (a + b)/2 + (right - left)*up, r
        if (not points[0][0] <= left < right <= points[-1][0] or sagitta <= 0 or right > circle[0] + r
                or circle[1] - r < bottom):
            return np.inf
        try:
            return circle_methods(points, circle, soil, (left, right), only_ordinary=True, **options)["ordinary"]
        except ValueError:
            return np.inf

    (cx, _, r), (left, right) = start["circle"], start["span"]
    a, b = np.interp((left, right), *zip(*points)) - np.array((drop, 0))
    at = [left, right, r - sqrt(r*r - ((right - left)**2 + (a - b)**2)/4)]
    best, size = value(*at), (right - left)/8
    while size > (right - left)/500:
        trials = [[v + sign*size*(i == j)*(.5 if j == 2 else 1) for j, v in enumerate(at)]
                  for i in range(3) for sign in (-1, 1)]
        values = [value(*trial) for trial in trials]
        if min(values) < best - 1e-6:
            best = min(values)
            at = trials[values.index(best)]
        else:
            size /= 2
    return float(best)


def sweep(points, soil, bottom, *, ru=0, water=None, layers=None, n=80, divisions=8,
          toe=None, kh=0, crack=(0, 0)):
    """Feasible trial circles, NOT a claim of the global minimum.

    High-left profile. Entry/exit stations include every vertex. Generate radii
    on the normal bisector; verify the continuous ground at all internal vertices
    (the lower arc is convex). Use a separate vectorised residual bisection.
    crack=(depth, depth of water): every arc then starts at the bottom of a crack.
    """
    gamma, phi, c = soil
    t = tan(radians(phi))
    xs, ys = map(np.array, zip(*points))
    stations = np.unique(np.concatenate([
        np.linspace(a, b, divisions + 1) for a, b in zip(xs, xs[1:])
    ]))
    i, j = np.triu_indices(len(stations), 1)
    left, right = stations[i], stations[j]
    yl, yr = np.interp(left, xs, ys) - crack[0], np.interp(right, xs, ys)
    dx, drop = right-left, yl-yr
    valid = drop > 0
    if toe is not None:
        valid &= right == toe
    # Omit vanishingly short arcs and near-vertical endpoint tangencies.
    valid &= dx >= (ys[0]-ys[-1])*0.5
    left, right, yl, yr, dx, drop = (v[valid] for v in (left, right, yl, yr, dx, drop))
    best, count = None, 0
    midpoints = (np.arange(n) + 0.5) / n
    for offset in np.geomspace(0.04, 4.0, 48):
        k = drop/(2*dx) + offset
        cx = (left + right)/2 + drop*k
        cy = (yl + yr)/2 + dx*k
        radius = np.hypot(cx-left, cy-yl)
        low = cy - np.sqrt(np.maximum(0, radius**2 - (cx-np.clip(cx, left, right))**2))
        keep = low >= bottom
        for x, y in points[1:-1]:
            keep &= ((x <= left) | (x >= right) | (cy <= y) |
                     ((x-cx)**2 + (y-cy)**2 < radius**2))
        if not keep.any():
            continue
        x = left[keep, None] + dx[keep, None]*midpoints
        sine = (cx[keep, None]-x)/radius[keep, None]
        cosine = np.sqrt(1-sine**2)
        base = cy[keep, None] - radius[keep, None]*cosine
        ground = np.interp(x, xs, ys)
        stress = gamma*(ground - base)
        if layers:
            stress, c, t = (np.zeros_like(base) for _ in range(3))
            ceiling = max(ys)
            for floor, unit_weight, angle, cohesion in layers:
                height = np.minimum(ground, ceiling)-np.maximum(base, floor)
                stress += unit_weight*np.maximum(0, height)
                active = (base >= floor) & (base < ceiling)
                c[active], t[active] = cohesion, tan(radians(angle))
                ceiling = floor
        u = ru*stress if water is None else 9.81*np.maximum(0, np.interp(x, *zip(*water))-base)
        # Width cancels for equal-width slices. Reject nonphysical roots.
        a = c + (stress-u)*t
        lever = cosine - (ground-base)/(2*radius[keep, None])
        drive = (stress*(sine+kh*lever)).sum(axis=1)
        if crack[1]:
            arm = (cy - yl - crack[1]/3)[keep]/radius[keep]
            drive += 9.81*crack[1]**2/2*arm*n/dx[keep]
        lo = np.maximum(0, (-sine*t/cosine).max(axis=1)) + 1e-9
        hi = np.full_like(lo, 100)
        def residual(f):
            return (a/(cosine*f[:, None]+sine*t)).sum(axis=1)-drive
        ok = ((drive > 0) & (stress.min(axis=1) > 0) & (a.min(axis=1) >= 0) &
              (residual(lo) > 0) & (residual(hi) < 0))
        count += int(ok.sum())
        if not ok.any():
            continue
        for _ in range(38):
            mid = (lo+hi)/2
            positive = residual(mid) > 0
            lo, hi = np.where(positive, mid, lo), np.where(positive, hi, mid)
        row = np.argmin(np.where(ok, hi, np.inf))
        idx = np.flatnonzero(keep)[row]
        if best is None or hi[row] < best["fos"]:
            best = dict(fos=float(hi[row]), circle=[float(v[idx]) for v in (cx, cy, radius)],
                        span=[float(left[idx]), float(right[idx])], min_y=float(low[idx]))
    if not best:
        raise ValueError("No feasible trials")
    return dict(**best, trials=count, slices=n, divisions=divisions)


def heave_depth(gamma, difference, g_dst=1.35, g_stb=.9):
    """Depth below the design level at which the weight of the soil balances half the head difference."""
    return root(lambda d: g_stb*(gamma - 9.81)*d - g_dst*9.81*difference/2, 0, 1000)


def wet_sheet(*args, water, **kwargs):
    """The larger of still water and seepage, for the depth, prop force and moment."""
    both = [sheet(*args, water=water, flow=flow, **kwargs) for flow in (False, True)]
    return {key: max(case[key] for case in both) for key in ("d_min", "T_k", "M_max")}


def sheet(height, gamma, phi, prop, q=0, water=None, g_g=1, g_q=1, overdig=0, flow=False):
    """Free-earth support. Depth positive down from top.

    g_g factors soil and water on both sides, g_q the surcharge. Water behind
    the wall brings water to the design excavation level in front. d_min is
    measured from the planned level, above the over-dig.

    flow: half of the head difference is lost behind the wall and half in front,
    each evenly over the depth. The toe is then the root of an equation in which
    the water pressures move with it.
    """
    if flow:
        head = height + overdig - water

        def spare(toe):
            case = _sheet_ramps(height + overdig, gamma, phi, q*g_q/g_g, water, toe, head)
            force, moment, _ = _integrals(*case)
            return moment(toe) - force(toe)*(toe - prop)

        floating = 9.81*head/2/(gamma - 9.81)
        toe = root(spare, height + overdig + floating, height*20)
        ramps, q0 = _sheet_ramps(height + overdig, gamma, phi, q*g_q/g_g, water, toe, head)
        return _sheet_result(ramps, q0, toe, prop, height, height + overdig, g_g)
    dig = height + overdig
    ramps, q0 = _sheet_ramps(dig, gamma, phi, q*g_q/g_g, water)  # solve per unit g_g, scale the results
    force, moment, _ = _integrals(ramps, q0)
    toe = root(lambda z: moment(z) - force(z)*(z-prop), dig, dig*20)
    return _sheet_result(ramps, q0, toe, prop, height, dig, g_g)


def _sheet_ramps(dig, gamma, phi, q, water, toe=None, head=0):
    """Linear pressure ramps (onset depth, gradient) and the uniform pressure from the surcharge."""
    ka = (1-sin(radians(phi)))/(1+sin(radians(phi)))
    ramps = [(0, ka*gamma), (dig, -gamma/ka)]
    if water is not None:
        behind = 9.81 if toe is None else (9.81*(toe - water) - 9.81*head/2)/(toe - water)
        front = 9.81 if toe is None else (9.81*(toe - dig) + 9.81*head/2)/(toe - dig)
        ramps += [(water, (1-ka)*behind), (dig, (1/ka-1)*front)]
    return ramps, ka*q


def _integrals(ramps, q0):
    def force(z):
        return q0*z + sum(m*max(z-a, 0)**2/2 for a, m in ramps)

    def moment(z):
        return q0*z*z/2 + sum(m*max(z-a, 0)**3/6 for a, m in ramps)

    def pressure(z):
        return q0 + sum(m*max(z-a, 0) for a, m in ramps)
    return force, moment, pressure


def _sheet_result(ramps, q0, toe, prop, planned, height, g_g):
    force, moment, pressure = _integrals(ramps, q0)
    reaction = force(toe)
    # Each interval has monotone shear after splitting at net pressure zeros.
    cuts = sorted({0, prop, height, toe, *[a for a, _ in ramps]})
    for a, b in zip(cuts, cuts[1:]):
        if pressure(a)*pressure(b) < 0:
            cuts.append(root(pressure, a, b))
    cuts.sort()
    candidates = cuts.copy()
    for a, b in zip(cuts, cuts[1:]):
        def shear(z):
            return force(z) - (reaction if a >= prop else 0)
        if shear(a)*shear(b) < 0:
            candidates.append(root(shear, a, b))

    def magnitude(z):
        return abs(moment(z) - reaction*max(0, z-prop))
    peak = max(candidates, key=magnitude)
    return dict(d_min=toe-planned, T_k=g_g*reaction, M_max=g_g*magnitude(peak), peak_from_top=peak)


def cantilever(pressure, below, start, *, reach=60, step=.001):
    """Unpropped wall by strips. Depth positive down from the top.

    pressure(z) is the net pressure above the turning point O, below(z) the net
    pressure where the wall presses back. Both act on arrays, positive toward
    the excavation. start is the design excavation level.

    full_depth solves force and moment together, with the pressure passing in a
    straight line from pressure to below over the last length L of the wall.
    """
    z = np.arange(0, start + reach, step)

    def total(values):
        return np.concatenate(([0], np.cumsum((values[1:] + values[:-1])/2*step)))

    def crossing(values, first):
        """Depth where values changes from positive to negative, from index first."""
        i = first + int(np.argmax(values[first:] <= 0))
        return z[i-1] + step*values[i-1]/(values[i-1] - values[i])

    net, back = pressure(z), below(z)
    force = total(net)
    moment = total(force)
    first = int(start/step) + 2
    pivot = crossing(moment, first)
    reaction = -np.interp(pivot, z, force)
    supplied = total(back)
    needed = np.interp(np.interp(pivot, z, supplied) + reaction, supplied[first:], z[first:]) - pivot
    peak = crossing(force, first)
    # force + (back-net) L/2 = 0 and moment + (back-net) L^2/6 = 0 at the toe
    gap = np.where(force < 0, back - net, 1)
    length = np.where(force < 0, -2*force/gap, 0)
    toe = crossing(moment + (back - net)*length**2/6, first)
    return dict(d0=pivot - start, R=reaction, needed=needed, peak_from_top=peak,
                M_max=np.interp(peak, z, moment), full_depth=toe - start)


def wet_cantilever(height, gamma, phi, q, water, g_g, g_q, overdig):
    """(the case that needs the larger depth, largest moment) of still water and seepage."""
    args = (height, gamma, phi, q, water, g_g, g_q, overdig)
    still, head = rankine_cantilever(*args), height + overdig - water

    def short(d):
        return rankine_cantilever(*args, toe=d)["d_min"] - overdig - d

    lo = max(still["d_min"] - overdig, 9.81*head/2/(gamma - 9.81))*.9
    moving = rankine_cantilever(*args, toe=root(short, lo, 4*lo + 5))
    return max(still, moving, key=lambda r: r["d_min"]), max(still["M_max"], moving["M_max"])


def rankine_cantilever(height, gamma, phi, q=0, water=None, g_g=1, g_q=1, overdig=0, toe=None):
    """Pressures of the app's cantilever: Rankine, water at the design level in front.

    Water stands still, or with a toe depth below the design level half of the head
    difference is lost on each side of the wall, evenly over the depth.
    """
    design = height + overdig
    lost = 0 if toe is None else 9.81*(design - water)/2
    behind, front_rise = (9.81, 9.81) if toe is None else (9.81 - lost/(design + toe - water), 9.81 + lost/toe)
    ka = (1-sin(radians(phi)))/(1+sin(radians(phi)))

    def stresses(z):
        head_back = 0*z if water is None else behind*np.maximum(0, z - water)
        head_front = 0*z if water is None else front_rise*np.maximum(0, z - design)
        return gamma*z - head_back, gamma*np.maximum(0, z - design) - head_front, head_back - head_front

    def pressure(z):
        back, front, head = stresses(z)
        return g_g*(ka*back - front/ka + head) + g_q*ka*q

    def below(z):
        back, front, head = stresses(z)
        return g_g*(back/ka - ka*front + head)

    out = cantilever(pressure, below, design)
    out["d_min"] = overdig + out["d0"] + max(.2*out["d0"], out["needed"])
    return out

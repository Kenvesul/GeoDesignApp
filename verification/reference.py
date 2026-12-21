"""Independent checks. No GeoDesignApp imports or production solver calls."""
from math import degrees, radians, sin, sqrt, tan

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


def circle_methods(points, circle, soil, span, *, n=480, ru=0, water=None, layers=None, load=None):
    """Ordinary, Bishop and Spencer factors of one arc, from separate equations.

    Spencer (1967): parallel interslice forces at an angle theta, solved for zero
    sum of force and zero sum of moment about the centre. load=(x0, x1, kPa).
    layers=[(floor, gamma, phi, c), ...] from the top down.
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
    ordinary = float((c*width/cosine + (weight*cosine - u*width/cosine)*t).sum()/drive)
    low = max(0, float((-sine*t/cosine).max())) + 1e-6
    simplified = root(lambda f: float((strength/(cosine*f + sine*t)).sum() - drive), low, 100)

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


def sweep(points, soil, bottom, *, ru=0, water=None, layers=None, n=80, divisions=8,
          toe=None, kh=0):
    """Feasible trial circles, NOT a claim of the global minimum.

    High-left profile. Entry/exit stations include every vertex. Generate radii
    on the normal bisector; verify the continuous ground at all internal vertices
    (the lower arc is convex). Use a separate vectorised residual bisection.
    """
    gamma, phi, c = soil
    t = tan(radians(phi))
    xs, ys = map(np.array, zip(*points))
    stations = np.unique(np.concatenate([
        np.linspace(a, b, divisions + 1) for a, b in zip(xs, xs[1:])
    ]))
    i, j = np.triu_indices(len(stations), 1)
    left, right = stations[i], stations[j]
    yl, yr = np.interp(left, xs, ys), np.interp(right, xs, ys)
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


def sheet(height, gamma, phi, prop, q=0, water=None, g_g=1, g_q=1, overdig=0):
    """Free-earth support. Depth positive down from top.

    g_g factors soil and water on both sides, g_q the surcharge. Water behind
    the wall brings water to the design excavation level in front. d_min is
    measured from the planned level, above the over-dig.
    """
    planned, height = height, height+overdig
    q = q*g_q/g_g  # solve per unit g_g, scale the results
    ka = (1-sin(radians(phi)))/(1+sin(radians(phi)))
    # Linear pressure ramps (onset depth, gradient), plus uniform surcharge.
    ramps = [(0, ka*gamma), (height, -gamma/ka)]
    if water is not None:
        ramps += [(water, (1-ka)*9.81), (height, (1/ka-1)*9.81)]
    def force(z):
        return ka*q*z + sum(m*max(z-a, 0)**2/2 for a, m in ramps)
    def moment(z):
        return ka*q*z*z/2 + sum(m*max(z-a, 0)**3/6 for a, m in ramps)
    toe = root(lambda z: moment(z) - force(z)*(z-prop), height, height*20)
    reaction = force(toe)
    # Each interval has monotone shear after splitting at net pressure zeros.
    cuts = sorted({0, prop, height, toe, *[a for a, _ in ramps]})
    def pressure(z):
        return ka*q + sum(m*max(z-a, 0) for a, m in ramps)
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

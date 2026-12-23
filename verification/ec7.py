"""Independent Eurocode 7 reference calculations. No GeoDesignApp imports.

Every assumption on which published solutions differ is an argument. With the
source's assumptions a function must return the published numbers. With the
app's assumptions it must return the app's numbers. A difference between app
and publication is then explained by named assumptions, not by a tolerance.
"""
from math import acos, asinh, atan, cos, degrees, exp, log10, pi, radians, sin, sqrt, tan

GW = 9.81

# DA1: action factors (permanent unfavourable, variable), strength (tan phi, cu).
COMBINATIONS = {"comb1": dict(g=1.35, q=1.5, phi=1.0, cu=1.0),
                "comb2": dict(g=1.0, q=1.3, phi=1.25, cu=1.4)}


def design_phi(phi, factor):
    return degrees(atan(tan(radians(phi)) / factor))


def rankine(phi):
    return tan(radians(45 - phi/2))**2


def rankine_sloping(phi, beta):
    """Active coefficient on a vertical plane for backfill at beta, thrust parallel to it."""
    cb, cp = cos(radians(beta)), cos(radians(phi))
    s = sqrt(cb*cb - cp*cp)
    return cb * (cb - s) / (cb + s)


def annex_c(phi, delta, passive):
    """EN 1997-1 Annex C.2 horizontal coefficient, vertical wall and level ground."""
    s = 1 if passive else -1
    p, d = s*radians(phi), s*radians(delta)
    mt, mw = (pi/2 - p)/2, (acos(sin(d)/sin(p)) - p - d)/2
    return (1 + sin(p)*sin(2*mw + p))/(1 - sin(p)*sin(2*mt + p))*exp(2*(mt - mw)*tan(p))


def bearing(b, length, q, gamma, phi, cu=0.0, v=0.0, h=0.0, s_gamma=None):
    """EN 1997-1 Annex D resistance (kPa) of an effective b x length area. length=None is a strip."""
    aspect = 0.0 if length is None else b/length
    if phi == 0:
        inclined = 1.0 if not h else .5*(1 + sqrt(1 - h/(b*(length or 1)*cu)))
        return (pi + 2)*cu*(1 + .2*aspect)*inclined + q
    t = tan(radians(phi))
    nq = exp(pi*t) * tan(radians(45 + phi/2))**2
    n_gamma = 2*(nq - 1)*t
    m = (2 + aspect)/(1 + aspect)
    r = 1 - h/v if h else 1.0
    if s_gamma is None:
        s_gamma = 1 - .3*aspect
    return (q*nq*(1 + aspect*sin(radians(phi)))*r**m
            + .5*gamma*b*n_gamma*s_gamma*r**(m + 1))


def layered_active(layers, depth, factors=(1.0, 1.0, 1.0), q=0.0, n=8000):
    """Rankine pressure of level layers [(bottom, gamma, phi, c)], added up in thin strips.

    factors divide tan phi, c and cu (phi = 0). Returns force and moment at depth from
    the soil, the same from a surface load q, and the weight per unit area above depth.
    """
    dz = depth/n
    weight = soil = soil_m = load = load_m = 0.0
    for i in range(n):
        z = (i + .5)*dz
        gamma, phi, c = next(layer[1:] for layer in layers if z < layer[0])
        ka = rankine(design_phi(phi, factors[0]))
        c /= factors[1] if phi else factors[2]
        p = max(0.0, ka*(weight + gamma*dz/2) - 2*c*sqrt(ka))*dz
        soil, soil_m = soil + p, soil_m + p*(depth - z)
        load, load_m = load + ka*q*dz, load_m + ka*q*dz*(depth - z)
        weight += gamma*dz
    return soil, soil_m, load, load_m, weight


def wall(h, b, toe, stem, base, gamma, phi, beta, q, comb, *, phi_found, gamma_found, layers=None,
         concrete=24.0, embed=0.0, base_friction=None, ka_h=None, heavy=False, heel_load=False, ribs=0.0):
    """One cantilever wall check per metre run, uniform stem, thrust parallel to the backfill.

    ka_h:          horizontal active coefficient, or None for the Rankine sloping value
    base_friction: fixed angle (degrees), or None for 2/3 of the design foundation angle
    embed:         soil depth in front above the base underside
    ribs:          thickness / spacing of triangular ribs on the heel, full height at the stem
    heavy:         weights take the unfavourable factor; heel_load puts q above the heel
    layers:        level Rankine layers [(bottom, gamma, phi, c)] instead of gamma and phi (beta = 0)
    """
    f = COMBINATIONS[comb]
    if layers:
        strength = (f["phi"], f["phi"], f["cu"])
        whole = layered_active(layers, h + base, strength, q)
        above = layered_active([(z, g, p, 0) for z, g, p, _ in layers], h, strength, q)
        gamma, phi = above[4]/h, layers[0][2]      # gamma: only the weight on the heel
    phi_d, found_d = design_phi(phi, f["phi"]), design_phi(phi_found, f["phi"])
    heel = b - toe - stem
    rise = heel*tan(radians(beta))
    plane = h + base + rise
    if ka_h is None:
        ka_h = rankine_sloping(phi_d, beta)*cos(radians(beta))
    slope = tan(radians(beta))
    soil_h, load_h = f["g"]*ka_h*gamma*plane**2/2, f["q"]*ka_h*q*plane
    overturning = soil_h*plane/3 + load_h*plane/2
    stem_v = ka_h*(f["g"]*gamma*h*h/2 + f["q"]*q*h)
    stem_m = ka_h*(f["g"]*gamma*h**3/6 + f["q"]*q*h*h/2)
    if layers:
        soil_h, load_h = f["g"]*whole[0], f["q"]*whole[2]
        overturning = f["g"]*whole[1] + f["q"]*whole[3]
        stem_v, stem_m = f["g"]*above[0] + f["q"]*above[2], f["g"]*above[1] + f["q"]*above[3]
    weights = [(concrete*stem*h, toe + stem/2), (concrete*b*base, b/2),
               (gamma*heel*h, b - heel/2), (gamma*heel*rise/2, b - heel/3),
               ((concrete - gamma)*ribs*heel*h/2, toe + stem + heel/3)]
    g = f["g"] if heavy else 1.0
    dead = g*sum(w for w, _ in weights)
    surcharge = f["q"]*q*heel if heel_load else 0.0
    vertical = (soil_h + load_h)*slope
    n = dead + surcharge + vertical
    restoring = g*sum(w*x for w, x in weights) + surcharge*(b - heel/2) + vertical*b
    e = abs(b/2 - (restoring - overturning)/n)
    width = b - 2*e
    horizontal = soil_h + load_h
    angle = 2/3*found_d if base_friction is None else base_friction
    resistance = width*bearing(width, None, gamma_found*embed, gamma_found, found_d, v=n, h=horizontal)
    return dict(ka_h=ka_h, H=horizontal, N=n, M_overturning=overturning, M_restoring=restoring,
                e=e, B_eff=width, R=resistance, bearing_use=n/resistance,
                R_sliding=n*tan(radians(angle)), sliding_use=horizontal/(n*tan(radians(angle))),
                stem_V=stem_v, stem_M=stem_m)


def worst_wall(*args, **kwargs):
    """Largest bearing utilisation over light/heavy weights with and without load on the heel."""
    return max((wall(*args, heavy=a, heel_load=c, **kwargs) for a in (False, True)
                for c in (False, True)), key=lambda r: r["bearing_use"])


def wall_equ(h, b, toe, stem, base, gamma, phi, beta, q, *, layers=None, concrete=24.0, ribs=0.0):
    """Overturning about the toe with Table A.2: 1.1 and 0.9 on permanent, 1.5 on variable loads, tan phi/1.25."""
    heel = b - toe - stem
    rise = heel*tan(radians(beta))
    plane = h + base + rise
    ka_h = rankine_sloping(design_phi(phi, 1.25), beta)*cos(radians(beta)) if layers is None else 0.0
    soil, soil_m, load_m = ka_h*(gamma or 0)*plane**2/2, ka_h*(gamma or 0)*plane**3/6, ka_h*q*plane**2/2
    if layers:
        soil, soil_m, _, load_m, _ = layered_active([(z, g, p, 0) for z, g, p, _ in layers], plane, (1.25, 1.25, 1.4), q)
        gamma = layered_active(layers, h)[4]/h
    vertical = soil*tan(radians(beta))
    restoring = (concrete*(stem*h*(toe + stem/2) + b*base*b/2) + gamma*heel*h*(b - heel/2)
                 + gamma*heel*rise/2*(b - heel/3) + (concrete - gamma)*ribs*heel*h/2*(toe + stem + heel/3) + vertical*b)
    overturning = 1.1*soil_m + 1.5*load_m
    weight = concrete*(stem*h + b*base) + gamma*heel*(h + rise/2) + (concrete - gamma)*ribs*heel*h/2 + vertical
    return dict(M_restoring=.9*restoring, M_overturning=overturning, fos=.9*restoring/overturning,
                e=abs(b/2 - (.9*restoring - overturning)/(.9*weight)))


def pile_sand(d, length, gamma, water, phi, *, nq, k, base_reduction=1.0, base_limit=None,
              toe_stress_only=False, delta=None, shaft_limit=float("inf"), n=4000):
    """Characteristic base and shaft resistance (kN) in one sand layer, shaft angle = phi unless delta is given.

    base_limit caps the unit end bearing (kPa) before the reduction, shaft_limit the
    friction at every depth. toe_stress_only takes the mean shaft stress as half the
    toe stress. Otherwise the friction is integrated over the shaft.
    """
    rate = k*tan(radians(phi if delta is None else delta))
    toe = gamma*length - GW*max(0.0, length - water)
    depths = ((i + .5)*length/n for i in range(n))
    friction = rate*toe/2 if toe_stress_only else sum(
        min(shaft_limit, rate*(gamma*z - GW*max(0.0, z - water))) for z in depths)/n
    shaft = pi*d*length*friction
    unit = toe*nq if base_limit is None else min(toe*nq, base_limit)
    return pi*d*d/4*unit*base_reduction, shaft


def flexible_centre(q, b, length, e_modulus, nu):
    """Elastic settlement (m) at the centre of a flexible rectangle on a deep layer."""
    m = length/b
    return q*b*(1 - nu*nu)/e_modulus * 2/pi*(asinh(m) + m*asinh(1/m))


def clay_settlement(q, b, length, h, cc, cs, e0, base, middle, past=None, ratio=False, n=20000):
    """Primary settlement (m) under the centre of a flexible b x length area, clay from its underside to depth h.

    base and middle: effective stress at the underside and at mid-depth, straight line
    through both. past: preconsolidation pressure at mid-depth. At every depth its
    difference from the present stress is the same, or with ratio its share of it.
    Summed over n equal slices.
    """
    total = 0.0
    for i in range(n):
        z = (i + .5)*h/n
        x, y = b/2/z, length/2/z          # a quarter of the area, stress below its corner
        r = sqrt(x*x + y*y + 1)
        rise = 4*q/(2*pi)*(x*y/r*(1/(1 + x*x) + 1/(1 + y*y)) + atan(x*y/r))
        start = base + (middle - base)*z/(h/2)
        bend = start if past is None else start*past/middle if ratio else start + past - middle
        total += cs*log10(min(bend, start + rise)/start) + cc*log10(max(bend, start + rise)/bend)
    return total*h/n/(1 + e0)


def anchored(height, gamma, ka, kp, g, d=None):
    """Dry wall anchored at the top, free earth support: d, anchor force, zero shear, moment.

    g factors the soil on both sides. d=None solves moment balance about the anchor.
    """
    def out_of_balance(depth):
        return ka*(height + depth)**3/3 - kp*depth**2*(height/2 + depth/3)
    if d is None:
        lo, hi = 0.0, 5*height
        for _ in range(80):
            d = (lo + hi)/2
            lo, hi = (d, hi) if out_of_balance(d) > 0 else (lo, d)
    force = g*gamma/2*(ka*(height + d)**2 - kp*d*d)
    zero = sqrt(2*force/(g*gamma*ka))
    return d, force, zero, force*zero - g*ka*gamma*zero**3/6


def orr_cantilever(ka, kp, g, gq, height=3, overdig=.3, dry=1.5, gamma=20, q=10, gw=9.81):
    """Orr 2005 Example 6, Tables 6.1 and 6.2: design depth and largest bending moment.

    Water behind the wall stands dry below the ground, in front at the design
    level. The head falls in a straight line along the seepage path. The toe is
    the point where moments balance; dd below it supplies the horizontal force.
    """
    j = height - dry

    def zero(fn, lo, hi):
        rising = fn(hi) > 0
        for _ in range(80):
            mid = (lo + hi)/2
            lo, hi = (lo, mid) if (fn(mid) > 0) == rising else (mid, hi)
        return lo

    def head(d):
        return 2*(d + j)*(d - overdig)/(2*d + j - overdig)

    def forces(z, d):
        """(force, arm about z) for soil, surcharge and water above z; toe at d, seepage pressures linear."""
        back, front, h = z + j, z - overdig, head(d)
        behind, ahead = gw*h*back/(d + j), gw*h*front/(d - overdig)
        return ((g*ka*gamma*dry**2/2, back + dry/3), (g*ka*gamma*dry*back, back/2),
                (g*ka*(gamma*back - behind)*back/2, back/3), (gq*ka*q*(height + z), (height + z)/2),
                (g*behind*back/2, back/3), (-g*kp*(gamma*front - ahead)*front/2, front/3), (-g*ahead*front/2, front/3))

    def force(z, d):
        return sum(f for f, _ in forces(z, d))

    def moment(z, d):
        return sum(f*arm for f, arm in forces(z, d))

    d = zero(lambda d: moment(d, d), overdig + .5, 20)

    def balance(dd):
        slope = (head(d + dd) - head(d))/2
        behind, ahead = gw*(head(d) + slope), gw*(head(d) + slope)
        passive = kp*(gamma*(dry + j + d + dd/2) - behind + q)*dd
        active = g*ka*(gamma*(d - overdig + dd/2) - ahead)*dd
        return force(d, d) + passive - active

    dd = zero(balance, 0, d)
    return d + dd, moment(zero(lambda z: force(z, d), overdig + .01, d), d)

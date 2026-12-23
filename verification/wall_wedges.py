"""Upper limit of the sliding factor of a cantilever wall with dry, cohesionless, sloping backfill.

The app takes the thrust on the plane at the heel parallel to the ground (Rankine). That stress field is a safe limit.
This module gives the other limit and shares no code with the app: two rigid soil blocks move with the wall, with full
friction on every slip. Block 1 lies between an outer and an inner plane from the rear of the base. Block 2 lies between
block 1 and the stem and is needed if the inner plane meets the stem. By the limit theorem each mechanism that can move
gives a factor at or above the true one. With a long heel both limits are equal.
"""
import numpy as np


def _solve(p, q, v):
    """a and b in a*p + b*q = v, for arrays of plane vectors."""
    det = p[0]*q[1] - q[0]*p[1]
    return (v[0]*q[1] - q[0]*v[1])/det, (p[0]*v[1] - v[0]*p[1])/det


def _unit(angle):
    return np.cos(angle), np.sin(angle)


def sliding_limit(h, b, toe, stem, base, gamma, beta, phi_d, delta_base, delta_stem=0.0, *, concrete=24.0, steps=31):
    """Lowest sliding factor of all trial mechanisms. Uniform stem, lengths in m, angles in degrees, design strength."""
    heel, slope = b - toe - stem, np.tan(np.radians(beta))
    plane, top = h + base + heel*slope, h + base               # ground level above the rear of the base and at the stem
    dead = concrete*(stem*h + b*base) + gamma*heel*(h + heel*slope/2)
    phi, stem_friction, mu = np.radians(phi_d), np.radians(delta_stem), np.tan(np.radians(delta_base))
    low, high, best = np.array([31., 31., 20.]), np.array([88., 88., 90.]), np.inf
    for _ in range(4):                                         # outer plane, inner plane, plane between the blocks
        outer, inner, joint = np.radians(np.meshgrid(*np.linspace(low, high, steps).T, indexing="ij"))
        with np.errstate(all="ignore"):
            clear = heel*np.tan(inner) >= top
            s = plane/(np.sin(outer) - np.cos(outer)*slope)
            ground = s*np.cos(outer), s*np.sin(outer)
            s = plane/(np.sin(inner) + np.cos(inner)*slope)
            foot = np.where(clear, -s*np.cos(inner), -heel), np.where(clear, s*np.sin(inner), heel*np.tan(inner))
            s = np.where(clear, 0, (plane + foot[0]*slope - foot[1])/(np.sin(joint) - np.cos(joint)*slope))
            head = foot[0] + s*np.cos(joint), foot[1] + s*np.sin(joint)
            weight1 = gamma/2*np.abs(ground[0]*head[1] - head[0]*ground[1] + head[0]*foot[1] - foot[0]*head[1])
            weight2 = np.where(clear, 0, gamma/2*(head[0] - foot[0])*(top - foot[1]))

            # Equilibrium. Each force leans by the friction angle from the normal of its plane, against the slip.
            on_joint, on_stem = _unit(joint + np.pi/2 - phi), _unit(stem_friction)
            q, stem_force = _solve(on_joint, on_stem, (0*joint, weight2))
            q, stem_force = np.where(clear, 0, q), np.where(clear, 0, stem_force)
            on_outer, on_inner = _unit(outer + np.pi/2 - phi), _unit(np.pi/2 - inner + phi)
            r_outer, r_inner = _solve(on_outer, on_inner, (q*on_joint[0], weight1 + q*on_joint[1]))
            thrust = r_inner*on_inner[0] + stem_force*on_stem[0]
            on_heel = gamma*np.where(clear, -foot[0]*plane, heel*(plane + top - foot[1]))/2       # soil of the blocks
            normal = dead - on_heel + r_inner*on_inner[1] + stem_force*on_stem[1]
            factor = normal*mu/thrust

            # The blocks must be able to move that way: slips forward, each opening by the friction angle.
            wall = -np.cos(np.arctan(mu/factor)), np.sin(np.arctan(mu/factor))
            over_outer, over_inner = _unit(outer - phi + np.pi), _unit(phi - inner)
            v1, slip = _solve(over_outer, over_inner, wall)
            relative = v1*over_outer[0] - wall[0], v1*over_outer[1] - wall[1]
            down_stem, down_joint = (np.sin(stem_friction), -np.cos(stem_friction)), _unit(joint + np.pi - phi)
            v2, slip2 = _solve(down_stem, down_joint, relative)
            valid = ((thrust > 0) & (r_outer > 0) & (r_inner > 0) & (q >= 0) & (stem_force >= 0) & (ground[0] > 0)
                     & (v1 >= 0) & (-slip >= 0)
                     & (clear | ((s > 0) & (head[0] <= ground[0]) & (v2 >= 0) & (-slip2 >= 0))))
            factor = np.where(valid & (factor > 0), factor, np.inf)
        k = np.unravel_index(np.argmin(factor), factor.shape)
        best = min(best, factor[k])
        centre, reach = np.degrees([outer[k], inner[k], joint[k]]), (high - low)/8
        low, high = np.maximum(centre - reach, [30, 30, 10]), np.minimum(centre + reach, [89.5, 89.5, 90])
    return float(best)

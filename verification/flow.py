"""Steady flow of water under a wall in uniform soil, by finite differences. No GeoDesignApp imports.

The sheet pile solver takes the head at the toe as half the difference between the two water
levels. This shows how wide an excavation must be for that to be on the safe side.
"""
import numpy as np

STEP = .05


def front_heads(difference, width, clearance, anisotropy=1.0):
    """(heads down the front face of the wall, mean head at toe level over d/2), as shares of the difference.

    All lengths are multiples of d, the depth of the wall below the excavation.
    difference: water level behind above the excavation. The soil behind is wet up to it.
    width:      full width of an excavation with a wall on both sides.
    clearance:  uniform soil left under the toe.
    anisotropy: horizontal over vertical permeability.
    """
    wall, front = round(8*max(1, difference**.5)/STEP), round(width/2/STEP)    # columns behind and in front
    dig, toe = round(difference/STEP), round((difference + 1)/STEP)            # rows, 0 at the water behind
    rows, columns = toe + round(clearance/STEP) + 1, wall + front + 2
    head = np.full((rows, columns), .5)
    head[0, :wall + 1], head[:dig + 1, wall + 1:] = 1, 0
    free = np.ones_like(head, bool)
    free[0, :wall + 1] = free[:dig + 1, wall + 1:] = False
    i, j = np.indices(head.shape)
    colours = [free & ((i + j) % 2 == k) for k in (0, 1)]
    relax = 2/(1 + np.pi/max(rows, columns))
    for _ in range(6000):
        change = 0
        for part in colours:
            # Mirror at the closed edges: far side, middle of the excavation, bottom and wall
            left = np.concatenate((head[:, 1:2], head[:, :-1]), axis=1)
            right = np.concatenate((head[:, 1:], head[:, -2:-1]), axis=1)
            up, down = np.concatenate((head[:1], head[:-1])), np.concatenate((head[1:], head[-2:-1]))
            right[:toe + 1, wall], left[:toe + 1, wall + 1] = head[:toe + 1, wall - 1], head[:toe + 1, wall + 2]
            step = ((anisotropy*(left + right) + up + down)/(2*anisotropy + 2) - head)[part]*relax
            head[part] += step
            change = max(change, np.abs(step).max())
        if change < 1e-6:
            break
    else:
        raise ValueError("The flow calculation did not converge.")
    reach = min(front, round(.5/STEP)) + 1
    return head[dig:toe + 1, wall + 1], head[toe, wall + 1:wall + 1 + reach].mean()

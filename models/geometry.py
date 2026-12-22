import math
from dataclasses import dataclass


class SlopeGeometry:
    """
    Defines the ground surface profile as a polyline of (x, y) coordinates.
    Coordinates are in metres; x increases to the right, y increases upward.
    """

    def __init__(self, points: list[tuple[float, float]]):
        """
        :param points: Ordered list of (x, y) tuples defining the surface.
                       At least two points are required.
        """
        if len(points) < 2:
            raise ValueError("SlopeGeometry requires at least two points.")
        if not all(math.isfinite(x) and math.isfinite(y) for x, y in points):
            raise ValueError("Slope coordinates must be finite.")
        if any(a[0] >= b[0] for a, b in zip(points, points[1:])):
            raise ValueError("Slope x coordinates must increase strictly from left to right.")
        self.points = list(points)

    def get_y_at_x(self, x: float) -> float | None:
        """
        Returns the surface elevation at horizontal position x via linear interpolation.
        Returns None if x is outside the defined range.
        """
        for i in range(len(self.points) - 1):
            x1, y1 = self.points[i]
            x2, y2 = self.points[i + 1]
            if x1 <= x <= x2:
                # Linear interpolation: y = y1 + (x - x1) * (y2 - y1) / (x2 - x1)
                return y1 + (x - x1) * (y2 - y1) / (x2 - x1)
        return None

    @property
    def x_min(self) -> float:
        return self.points[0][0]

    @property
    def x_max(self) -> float:
        return self.points[-1][0]


class SlipCircle:
    """
    Defines a trial circular failure surface for the Method of Slices.
    Convention: the slip arc is the LOWER arc of the circle (y = cy - sqrt(...)).
    """

    def __init__(self, center_x: float, center_y: float, radius: float, *, span=None):
        """
        :param center_x: x-coordinate of the circle centre (m).
        :param center_y: y-coordinate of the circle centre (m).
        :param radius:   Circle radius R (m).
        """
        if not all(map(math.isfinite, (center_x, center_y, radius))) or radius <= 0:
            raise ValueError(f"Radius must be positive, got {radius}")
        self.cx = center_x
        self.cy = center_y
        self.r  = radius
        self.span = tuple(span) if span is not None else None

    def get_y_at_x(self, x: float) -> float | None:
        """
        y-coordinate of the slip arc at position x.
        Uses the lower arc:  y = cy - sqrt(R² - (x - cx)²)
        Returns None when x is outside the circle's horizontal extent.
        """
        term = self.r ** 2 - (x - self.cx) ** 2   # FIX: added missing import math
        if term < 0:
            return None
        return self.cy - math.sqrt(term)           # FIX: math.sqrt now resolvable

    @property
    def x_left(self) -> float:
        """Leftmost x of the full circle."""
        return self.cx - self.r

    @property
    def x_right(self) -> float:
        """Rightmost x of the full circle."""
        return self.cx + self.r


class SlipPolyline:
    """
    A trial failure surface of straight pieces, for non-circular slips.

    :param points: (x, y) from left to right, from one ground exit to the other.
                   With a tension crack the uphill end is the bottom of the crack.
    """

    def __init__(self, points):
        self.points = [(float(x), float(y)) for x, y in points]
        if len(self.points) < 2 or not all(math.isfinite(v) for p in self.points for v in p):
            raise ValueError("A slip surface needs at least two finite points.")
        if any(a[0] >= b[0] for a, b in zip(self.points, self.points[1:])):
            raise ValueError("Slip surface x coordinates must increase from left to right.")

    @property
    def span(self) -> tuple[float, float]:
        return self.points[0][0], self.points[-1][0]

    def get_y_at_x(self, x: float) -> float | None:
        for (x1, y1), (x2, y2) in zip(self.points, self.points[1:]):
            if x1 <= x <= x2:
                return y1 + (x - x1) * (y2 - y1) / (x2 - x1)
        return None


@dataclass(frozen=True)
class TensionCrack:
    """
    Vertical crack at the uphill end of a slip surface.

    The surface stops where it is ``depth`` below the ground: soil above the
    crack bottom gives no strength. Water ``water`` deep in the crack pushes
    the mass downslope with ½ γw water², one third of its height above the bottom.
    """

    depth: float
    water: float = 0.0

    def __post_init__(self):
        if not (math.isfinite(self.depth) and self.depth > 0):
            raise ValueError(f"Crack depth must be positive, got {self.depth}")
        if not 0 <= self.water <= self.depth:
            raise ValueError("Water in the crack must be between zero and the crack depth.")

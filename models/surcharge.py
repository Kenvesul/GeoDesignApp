"""
surcharge.py – Uniform surcharge behind a retaining wall.

Pure data container.  The pressure on the wall is calculated in core/wall_analysis.py.

Reference:
    Craig's Soil Mechanics, 9th ed., §11.3 (Surcharge loads on retained soil).
    Eurocode 7 – EN 1997-1:2004, §9.3 (Actions on retaining structures).

Units:
    Pressure (kPa), always positive (compressive).
"""

from dataclasses import dataclass


@dataclass
class UniformSurcharge:
    """
    Uniformly distributed load applied over the entire backfill surface.

    This is the standard 'traffic surcharge' or 'live load' assumed to
    extend infinitely behind the wall.

    Attributes
    ----------
    q : Intensity (kPa).  Typical values: 5 kPa (lightly loaded), 10-25 kPa (roads).
    """
    q : float

    def __post_init__(self):
        if self.q < 0:
            raise ValueError(f"Surcharge intensity q must be >= 0, got {self.q}")

    def __repr__(self) -> str:
        return f"UniformSurcharge(q={self.q} kPa)"

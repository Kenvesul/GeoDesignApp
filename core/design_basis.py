"""First-generation EN 1997-1 DA1 subset. Never change factors process-wide."""
from dataclasses import asdict, dataclass
import math

from models.soil import GAMMA_CU_M2


STANDARD = "EN 1997-1:2004 DA1"
SOFTWARE = "GeoDesignApp 3.0 (calculation basis v1)"
# Shown in the window and on every report page. Remove only after a geotechnical engineer has accepted the software.
AI_LABEL = "AI-BUILT TEST VERSION. Not checked by a geotechnical engineer. Do not use for design."


@dataclass(frozen=True)
class Factors:
    a1_g: float = 1.35
    a1_q: float = 1.50
    a2_q: float = 1.30
    m2_phi: float = 1.25
    m2_c: float = 1.25
    m2_cu: float = GAMMA_CU_M2
    equ_g_unfav: float = 1.10
    equ_g_fav: float = 0.90
    equ_q: float = 1.50
    equ_phi: float = 1.25
    hyd_g_dst: float = 1.35
    hyd_g_stb: float = 0.90
    r1_base_driven: float = 1.00
    r1_base_bored: float = 1.25
    r1_base_cfa: float = 1.10
    r1_shaft_driven: float = 1.00
    r1_shaft_bored: float = 1.00
    r1_shaft_cfa: float = 1.00
    r4_base_driven: float = 1.30
    r4_base_bored: float = 1.60
    r4_base_cfa: float = 1.45
    r4_shaft_driven: float = 1.30
    r4_shaft_bored: float = 1.30
    r4_shaft_cfa: float = 1.30

    def pile(self, group: str, pile_type: str) -> tuple[float, float]:
        kind = pile_type.lower()
        return (getattr(self, f"{group}_base_{kind}"), getattr(self, f"{group}_shaft_{kind}"))


EN = Factors()


@dataclass(frozen=True)
class DesignBasis:
    name: str = "EN recommended values"
    edition: str = "First generation"
    source: str = "EN 1997-1 Annex A, Tables A.2 to A.8 and A.17"
    factors: Factors = EN
    jurisdiction: str = "EN"

    @property
    def custom(self) -> bool:
        return self.jurisdiction != "EN"

    def snapshot(self) -> dict:
        return {"standard": STANDARD, "jurisdiction": self.jurisdiction,
                "name": self.name, "edition": self.edition,
                "source": self.source, "factors": asdict(self.factors)}


DEFAULT = DesignBasis()


def parse_annex(profile) -> DesignBasis:
    """None selects EN. Reject incomplete or unsupported profiles, never fill missing factors."""
    if profile is None:
        return DEFAULT
    if not isinstance(profile, dict) or set(profile) != set(DEFAULT.snapshot()):
        raise ValueError("National Annex needs standard, jurisdiction, name, edition, source and factors only.")
    if profile["standard"] != STANDARD:
        raise ValueError(f"Only {STANDARD} is implemented. The 2024 design rules are not available.")
    if profile["jurisdiction"] not in ("TR", "PROJECT"):
        raise ValueError("Select TR or PROJECT for supplied factors. Omit national_annex to use EN.")
    fields = {}
    for key in ("name", "edition", "source"):
        value = profile[key]
        if not isinstance(value, str) or not value.strip() or not value.isprintable() or len(value) > 180:
            raise ValueError(f"National Annex {key} must be 1 to 180 printable characters.")
        fields[key] = value.strip()
    if fields["name"].casefold() == DEFAULT.name.casefold():
        raise ValueError("Use a distinct National Annex name, not the EN default label.")
    values = profile["factors"]
    if not isinstance(values, dict) or set(values) != set(asdict(EN)):
        raise ValueError("National Annex factors are missing or unsupported. Supply the complete DA1 set.")
    checked = {}
    for key, value in values.items():
        lo, hi = (0.5, 1.0) if key in ("equ_g_fav", "hyd_g_stb") else (1.0, 3.0)
        if type(value) not in (float, int) or not lo <= value <= hi or not math.isfinite(value):
            raise ValueError(f"National Annex {key} must be a number between {lo} and {hi}.")
        checked[key] = float(value)
    return DesignBasis(**fields, factors=Factors(**checked), jurisdiction=profile["jurisdiction"])

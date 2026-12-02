from dataclasses import dataclass, field

from ..contracts import IsoSpareMatch


@dataclass(frozen=True)
class IsoSpareContext:
    gear_matches: tuple[IsoSpareMatch, ...]
    held: dict[str, int]
    gear_decision: dict = field(default_factory=dict)


@dataclass(frozen=True)
class IsoSpareReading:
    value: float
    observed_at: int
    gear_version: int
    marker: str


@dataclass(frozen=True)
class IsoSpareHold:
    code: str

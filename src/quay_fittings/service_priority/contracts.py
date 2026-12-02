from dataclasses import dataclass, field

from ..contracts import IsoSpareMatch


@dataclass(frozen=True)
class IsoSpareSelection:
    found: tuple[IsoSpareMatch, ...]
    holds: dict[str, int] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
    route: dict = field(default_factory=dict)


@dataclass(frozen=True)
class IsoSpareMerit:
    relevance: float
    situation: float
    available: float

    @classmethod
    def of(cls, gear_match):
        return cls(gear_match.gear_score, gear_match.gear_signals['certify_observed_value'], gear_match.gear_signals.get('certify_clearance_quantity') or 0.0)

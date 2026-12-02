from dataclasses import dataclass

from ..contracts import IsoSpareMatch


@dataclass(frozen=True)
class IsoSpareScreening:
    gear_eligible: tuple[IsoSpareMatch, ...]
    gear_rejections: dict[str, int]


@dataclass(frozen=True)
class IsoSpareClearance:
    code: str | None = None
    quantity: float | None = None
    details: tuple[str, ...] = ()

    @property
    def usable(self):
        return self.code is None

from dataclasses import dataclass, field

from ..contracts import LiftEnvelope, Rejected, finite, words

AREA = 'quay'


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class LiftEnvelopeQuery:
    lift_envelope: LiftEnvelope
    gear_terms: tuple[str, ...]
    gear_area: str
    gear_minimum: float
    required: frozenset[str]
    gear_changes: tuple[dict, ...] = ()
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_swap_docket: str | None = None
    gear_constraints: dict[str, float] = field(default_factory=dict)


@dataclass
class LiftEnvelopeDraft:
    text: str
    gear_area: str
    gear_minimum: float
    gear_terms: tuple[str, ...] = ()
    gear_changes: list[dict] = field(default_factory=list)
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_swap_docket: str | None = None


def start(lift_envelope, rules):
    gear_chosen = lift_envelope.options.get(AREA, rules.get('berth_code_default', ''))
    if not isinstance(gear_chosen, str) or len(gear_chosen.strip()) > 64:
        raise Rejected('invalid-area', f'{AREA} must be a short string')
    gear_minimum = finite(lift_envelope.options.get('minimum', 0), 'minimum', maximum=100_000)
    required = words(lift_envelope.options.get('lift_envelope_requires', []), 'lift_envelope_requires')
    return LiftEnvelopeDraft(lift_envelope.text, gear_chosen.strip().casefold(), gear_minimum), frozenset(tag.casefold() for tag in required)


def review_areas(gear_rules):
    areas = gear_rules.get('berth_code_coverage', [])
    if not isinstance(areas, list) or len(areas) > 100:
        raise Rejected('invalid-areas', 'areas must be a bounded list')
    normal = [value.strip().casefold() for value in words(areas, 'berth_code_coverage')]
    if len(set(normal)) != len(normal) or any(len(value) > 64 for value in normal):
        raise Rejected('invalid-areas', 'area names must be distinct after normalization')
    if areas != normal:
        raise Rejected('invalid-areas', 'published areas must use their canonical lowercase names')
    default = gear_rules.get('berth_code_default', '')
    if normal and default not in normal:
        raise Rejected('invalid-default-area', 'default_area must belong to published coverage')
    return normal


def allow_required_terms(required, gear_rules):
    if 'lift_envelope_allowed_facets' not in gear_rules:
        return
    allowed = {tag.casefold() for tag in words(gear_rules['lift_envelope_allowed_facets'], 'lift_envelope_allowed_facets')}
    if not required <= allowed:
        raise Rejected('invalid-required-tag', 'one or more constraints are outside this catalog')


LIFT_ENVELOPE = {'design_load_tonnes': (100.0, 'min'), 'transverse_clearance_mm': (600.0, 'min'), 'safety_margin_pct': (50.0, 'min'), 'downtime_minutes': (120.0, 'max')}


def read_lift_envelope(options):
    gear_payload = options.get('lift_envelope', {})
    if not isinstance(gear_payload, dict):
        raise Rejected('invalid-gear-requirements', 'supply requirements as named measurements')
    unknown = gear_payload.keys() - LIFT_ENVELOPE.keys()
    if unknown:
        raise Rejected('unsupported-gear-measurement', 'unrecognized measures: ' + ', '.join(sorted(unknown)))
    return {name: finite(value, name, maximum=LIFT_ENVELOPE[name][0])
            for name, value in gear_payload.items()}

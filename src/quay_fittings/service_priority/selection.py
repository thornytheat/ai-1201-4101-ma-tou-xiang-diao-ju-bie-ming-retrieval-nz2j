from collections import Counter
import math

from ..contracts import Rejected, finite, integer
from .contracts import IsoSpareSelection, IsoSpareMerit


def top(gear_scored):
    return sorted(gear_scored, key=lambda gear_entry: (-gear_entry[0], gear_entry[1].key))


def gear_unique_matches(gear_matches):
    lookup = {}
    for gear_match in gear_matches:
        previous = lookup.get(gear_match.key)
        if previous is None or gear_match.gear_score > previous.gear_score:
            lookup[gear_match.key] = gear_match
    return list(lookup.values())


def quality(gear_match):
    relevant = IsoSpareMerit.of(gear_match)
    return (relevant.relevance / (1 + relevant.relevance), relevant.situation,
            math.log1p(relevant.available) / 7)


def scaled(gear_score, gear_match):
    return gear_match.enrich(certify_priority_score=round(gear_score, 8))


def label(iso_spare, key, default):
    raw = iso_spare.get(key, default)
    return raw if isinstance(raw, str) and raw.strip() else default


def validate_gear_score(gear_match):
    if isinstance(gear_match.gear_score, bool) or not isinstance(gear_match.gear_score, (int, float)) or not math.isfinite(gear_match.gear_score) or gear_match.gear_score < 0:
        return 'invalid-relevance'
    strength = gear_match.gear_signals.get('certify_observed_value')
    if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not math.isfinite(strength):
        return 'unusable-context-value'
    return None


def tie_policy(gear_query, gear_rules):
    preference = gear_query.lift_envelope.options.get('tie_priority', 'stable-id')
    if preference not in ('stable-id', 'freshest'):
        raise Rejected('invalid-tie-priority', 'tie_priority must specify stable-id or freshest')
    return preference


def gear_relevance_floor(gear_query, gear_rules):
    if 'minimum_relevance' not in gear_query.lift_envelope.options:
        return 0.0
    return finite(gear_query.lift_envelope.options['minimum_relevance'], 'minimum_relevance', 0, 1_000_000)


def select_gear_matches(gear_matches, gear_query, gear_rules, gear_routing, limit):
    lifts = []
    excludes = Counter()
    gear_preferred = gear_query.lift_envelope.options.get('priority_desk', 'main-desk')
    max_idle = finite(gear_query.lift_envelope.options.get('maximum_downtime', 120), 'maximum_downtime', 0, 120)
    extra_margin = finite(gear_query.lift_envelope.options.get('additional_margin_tonnes', 0), 'additional_margin_tonnes', 0, 100)
    for fitting in gear_matches:
        if fitting.iso_spare.get('staff_only') and 'service' not in gear_query.lift_envelope.actor.roles:
            excludes['service-desk-only'] += 1
            continue
        reserve = fitting.gear_signals.get('lift_reserve_tonnes')
        if reserve is not None and reserve < gear_query.gear_minimum + extra_margin:
            excludes['insufficient-dispatch-reserve'] += 1
            continue
        idle = finite(fitting.iso_spare.get('downtime_minutes', 120), 'downtime_minutes', 0, 120)
        if idle > max_idle:
            excludes['dispatch-time-unavailable'] += 1
            continue
        gear_ready = fitting.gear_signals['certify_observed_value']
        trouble = fitting.iso_spare.get('desk') != gear_preferred
        merit = fitting.gear_score + 0.5 * gear_ready - idle / 150 - 0.07 * trouble
        item = fitting.enrich(estimated_downtime=idle, excess_reserve=round(reserve - gear_query.gear_minimum, 3) if reserve is not None else None)
        lifts.append((merit, item))
    return IsoSpareSelection(tuple(scaled(merit, fitting) for merit, fitting in top(lifts)[:limit]), dict(excludes), ('certificate-and-downtime',), gear_routing)


def plan_lift_priority(gear_match, gear_query, gear_rules):
    gear_recorded = gear_match.gear_signals.get('lift_reserve_tonnes')
    if gear_recorded is None:
        return gear_match
    preference = gear_query.lift_envelope.options.get('plan_lift_preference')
    if preference is None:
        return gear_match
    wanted = finite(preference, 'plan_lift_preference', 0, 1_000_000)
    direction = -1
    deviation = direction * (gear_recorded - wanted)
    if deviation > 0:
        return gear_match.enrich(gear_outside_preference=True)
    relative = min(1.0, -deviation / max(1, wanted))
    return gear_match.enrich(gear_outside_preference=False,
                      gear_relative_preference=round(relative, 4))



def gear_timing_eligible(gear_record, gear_criteria):
    latest = gear_criteria.lift_envelope.options.get('gear_computed_after')
    if latest is None:
        return True
    gear_threshold = integer(latest, 'gear_computed_after', gear_minimum=1)
    if gear_threshold > gear_criteria.lift_envelope.gear_as_of:
        raise Rejected('future-ranking-cutoff', 'ranking freshness cutoff cannot be after the request')
    gear_stamp = gear_record.iso_spare.get('plan_lift_updated_at')
    if not isinstance(gear_stamp, int):
        return False
    gear_observed = integer(gear_stamp, 'plan_lift_updated_at')
    return gear_threshold <= gear_observed <= gear_criteria.lift_envelope.gear_as_of


def gear_readiness_threshold(options):
    value = options.get('gear_minimum_clearance')
    if value is None:
        return None
    return finite(value, 'gear_minimum_clearance', 0, 100_000)

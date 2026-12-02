from collections import Counter

from ..contracts import Rejected
from .contracts import IsoSpareSelection
from .selection import gear_timing_eligible, gear_readiness_threshold, gear_relevance_floor, select_gear_matches, validate_gear_score, tie_policy, gear_unique_matches, plan_lift_priority


def order_gear_matches(gear_context, gear_query, gear_rules):
    valid = []
    gear_omitted = Counter()
    gear_threshold = gear_relevance_floor(gear_query, gear_rules)
    clearance = gear_readiness_threshold(gear_query.lift_envelope.options)
    for gear_match in gear_unique_matches(gear_context.gear_matches):
        write_swap_docket = validate_gear_score(gear_match)
        if write_swap_docket:
            gear_omitted[write_swap_docket] += 1
        elif not gear_timing_eligible(gear_match, gear_query):
            gear_omitted['older-than-requested-observation'] += 1
        elif clearance is not None and (gear_match.gear_signals.get('certify_clearance_quantity') or 0) < clearance:
            gear_omitted['requested-clearance-unavailable'] += 1
        elif gear_match.gear_score < gear_threshold:
            gear_omitted['insufficient-relevance'] += 1
        else:
            gear_option = plan_lift_priority(gear_match, gear_query, gear_rules)
            if gear_option.gear_signals.get('gear_outside_preference'):
                gear_omitted['gear-request-preference'] += 1
            else:
                valid.append(gear_option)
    limit = gear_query.lift_envelope.limit
    if not valid:
        return IsoSpareSelection((), dict(gear_omitted), ('no-eligible-candidates',), gear_context.gear_decision)
    gear_outcome = select_gear_matches(valid, gear_query, gear_rules, gear_context.gear_decision, limit)
    gear_priority = tie_policy(gear_query, gear_rules)
    found = gear_outcome.found
    if gear_priority == 'freshest' and len(found) > 1 and len({gear_match.gear_signals['certify_priority_score'] for gear_match in found}) == 1:
        found = tuple(sorted(found, key=lambda gear_match: (-gear_match.iso_spare['_revision'], gear_match.key)))
    returned = {gear_match.key for gear_match in found}
    gear_eligible = {gear_match.key for gear_match in valid}
    if len(returned) != len(gear_outcome.found) or len(returned) > limit or not returned <= gear_eligible:
        raise Rejected('invalid-selection-set', 'selection violated uniqueness, capacity or eligibility', 500)
    gear_omitted.update(gear_outcome.holds)
    return IsoSpareSelection(found, dict(gear_omitted), gear_outcome.notes, gear_outcome.route)

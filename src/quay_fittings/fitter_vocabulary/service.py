from ..contracts import Rejected
from .contracts import LiftEnvelopeQuery, allow_required_terms, read_lift_envelope, review_areas, start
from .formulation import apply, dictionary, scope_maps


def review_certify_dictionary(gear_rules):
    dictionary(gear_rules)
    allowed = review_areas(gear_rules)
    for area in scope_maps(gear_rules):
        if area not in allowed:
            raise Rejected('invalid-dictionary-scopes', f'{area} is outside published coverage')
    allow_required_terms(frozenset(), gear_rules)


def parse_gear_query(lift_envelope, gear_rules):
    gear_draft, required = start(lift_envelope, gear_rules)
    apply(gear_draft, lift_envelope, gear_rules)
    allowed = review_areas(gear_rules)
    allow_required_terms(required, gear_rules)
    if gear_draft.gear_area and allowed and gear_draft.gear_area not in allowed:
        raise Rejected('unknown-area', f'{gear_draft.gear_area} is outside published coverage')
    if not gear_draft.gear_terms and not gear_draft.write_swap_docket:
        raise Rejected('empty-terms', 'query contains no searchable terms')
    unique_terms = tuple(dict.fromkeys(gear_draft.gear_terms))
    if len(unique_terms) > 48:
        raise Rejected('too-many-terms', 'at most 48 distinct search terms are allowed')
    return LiftEnvelopeQuery(lift_envelope, unique_terms, gear_draft.gear_area, gear_draft.gear_minimum, required,
                       tuple(gear_draft.gear_changes), gear_draft.endpoints, gear_draft.followup, gear_draft.write_swap_docket, read_lift_envelope(lift_envelope.options))

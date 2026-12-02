from ..contracts import Rejected, finite, identifier, integer, words
from .contracts import IsoSpareClearance


def row_status(iso_spare, gear_query):
    if iso_spare.get('plant_status') != 'open':
        return 'closed-record' if iso_spare.get('plant_status') in ('closed', 'paused', 'withdrawn') else 'malformed-state'
    gear_begin = integer(iso_spare.get('iso_spare_live_from'), 'iso_spare_live_from')
    end = integer(iso_spare.get('iso_spare_live_until'), 'iso_spare_live_until')
    if gear_begin >= end:
        return 'invalid-effective-window'
    if not gear_begin <= gear_query.lift_envelope.gear_as_of < end:
        return 'outside-effective-window'
    if iso_spare.get('area') != gear_query.gear_area and iso_spare.get('area') != '*':
        return 'out-of-area'
    if gear_query.required:
        gear_recorded = {value.casefold() for value in words(iso_spare.get('iso_spare_facets'), 'iso_spare_facets')}
        if not gear_query.required <= gear_recorded:
            return 'missing-requested-tag'
    flags = words(iso_spare.get('iso_spare_restrictions', []), 'iso_spare_restrictions')
    if 'suspended' in flags:
        return 'suspended-record'
    if 'administrative-hold' in flags:
        return 'administrative-hold'
    return None


def check_gear_eligibility(iso_spare, gear_query, gear_rules):
    try:
        failure = row_status(iso_spare, gear_query)
        if failure:
            return IsoSpareClearance(failure)
        holds = review_holds(iso_spare, gear_query, gear_rules)
        if holds:
            return IsoSpareClearance('operator-hold', details=holds)
        protection = clearance_record(iso_spare, gear_query, gear_rules)
        if protection:
            return IsoSpareClearance(protection)
        gear_constraints = inspect_gear_requirements(iso_spare, gear_query.gear_constraints)
        if gear_constraints:
            return IsoSpareClearance('outside-gear-measurements', details=gear_constraints)
        design = finite(iso_spare.get('design_load_tonnes'), 'design_load_tonnes', 0, 100)
        margin = finite(iso_spare.get('safety_margin_pct'), 'safety_margin_pct', 0, 50)
        if gear_query.gear_minimum and gear_query.gear_minimum > design * (1 - margin / 100) + 1e-6:
            return IsoSpareClearance('insufficient-design-reserve')
        return gear_conditions(iso_spare, gear_query, gear_rules)
    except Rejected as error:
        return IsoSpareClearance('malformed-' + error.code.removeprefix('invalid-'))


def request_flag(options, name):
    value = options.get(name, False)
    if type(value) is not bool:
        raise Rejected('invalid-boolean', f'{name} must be boolean')
    return value


def served_capacity(iso_spare, total_label, deduction_labels):
    stock = integer(iso_spare.get(total_label), total_label, maximum=100_000)
    deductions = tuple(integer(iso_spare.get(label, 0), label, maximum=100_000) for label in deduction_labels)
    if sum(deductions) > stock:
        return None
    return stock - sum(deductions)


def review_holds(iso_spare, gear_query, gear_rules):
    holds = iso_spare.get('iso_spare_holds', [])
    if not isinstance(holds, list) or len(holds) > 64:
        raise Rejected('invalid-review-holds', 'review_holds must list time-bounded holds')
    gear_active = []
    for gear_entry in holds:
        if not isinstance(gear_entry, dict):
            raise Rejected('invalid-review-hold', 'review hold must be an object')
        start = integer(gear_entry.get('from'), 'review hold start')
        until = integer(gear_entry.get('until'), 'review hold end')
        if start >= until:
            raise Rejected('invalid-review-hold', 'invalid review hold interval')
        code = identifier(gear_entry.get('code'), 'review hold code')
        scope = gear_entry.get('audience', 'all')
        if scope not in ('all', 'public', 'operators'):
            raise Rejected('invalid-review-hold', 'unrecognized review hold audience')
        operator = gear_query.lift_envelope.actor.administrator
        applicable = scope == 'all' or (scope == 'operators' and operator) or (scope == 'public' and not operator)
        if applicable and start <= gear_query.lift_envelope.gear_as_of < until:
            gear_active.append(code)
    return tuple(sorted(set(gear_active)))


def clearance_record(iso_spare, gear_query, gear_rules):
    wanted = gear_rules.get('clearance_version')
    if wanted is None:
        return None
    required = integer(wanted, 'clearance_version', gear_minimum=1, maximum=10_000)
    gear_stamp = iso_spare.get('iso_spare_approval')
    if not isinstance(gear_stamp, dict) or gear_stamp.get('schema') != required:
        return 'clearance-version-unavailable'
    write_swap_docket = integer(gear_stamp.get('issued'), 'clearance issue time')
    expiry = integer(gear_stamp.get('expires'), 'clearance expiry time')
    if not write_swap_docket <= gear_query.lift_envelope.gear_as_of < expiry:
        return 'clearance-expired'
    issuers = words(gear_rules.get('clearance_issuers', []), 'clearance_issuers')
    if issuers and gear_stamp.get('issuer') not in issuers:
        return 'clearance-issuer-unrecognized'
    return None


def gear_conditions(iso_spare, gear_query, gear_rules):
    if iso_spare.get('certified') is not True:
        return IsoSpareClearance('certificate-required')
    unit = iso_spare.get('measurement_unit')
    if unit != gear_rules.get('rating_unit'):
        return IsoSpareClearance('rating-units-conflict')
    grade = finite(iso_spare.get('rating'), 'rating')
    tolerance = finite(gear_rules.get('minimum_reserve', 0), 'minimum_reserve', 0, 100_000)
    if grade < gear_query.gear_minimum + tolerance:
        return IsoSpareClearance('insufficient-rating')
    compatible = words(iso_spare.get('profiles', []), 'profiles')
    gear_requested = gear_query.lift_envelope.options.get('profile')
    if gear_requested is not None and (not isinstance(gear_requested, str) or gear_requested not in compatible):
        return IsoSpareClearance('incompatible-profile')
    replaced = gear_query.lift_envelope.options.get('replacing')
    if replaced and replaced == iso_spare['id']:
        return IsoSpareClearance('original-stock-unit')
    return IsoSpareClearance(quantity=grade, details=('certified-profile', unit))


LOAD_MEASURES = {'design_load_tonnes': (100.0, 'min'), 'transverse_clearance_mm': (600.0, 'min'), 'safety_margin_pct': (50.0, 'min'), 'downtime_minutes': (120.0, 'max')}


def inspect_gear_requirements(gear_option, gear_requirements):
    failed = []
    for field, bound in gear_requirements.items():
        gear_width, direction = LOAD_MEASURES[field]
        measured = finite(gear_option.get(field), field, 0, gear_width)
        if direction == 'min' and measured < bound:
            failed.append(field)
        if direction == 'max' and measured > bound:
            failed.append(field)
    return tuple(failed)

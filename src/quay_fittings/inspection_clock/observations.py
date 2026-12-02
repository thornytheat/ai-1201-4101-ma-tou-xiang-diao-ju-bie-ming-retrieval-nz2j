
from ..contracts import Rejected, finite, identifier, integer
from .contracts import IsoSpareHold


def setting_int(gear_rules, key, default, maximum=4_102_444_800):
    return integer(gear_rules.get(key, default), key, maximum=maximum)


def with_gear_facts(gear_match, value, marker, **values):
    return gear_match.enrich(certify_observed_value=value, certify_observation_mode=marker, **values)


def time_value(iso_spare, key):
    return integer(iso_spare.get(key), key)


def verify_gear_provenance(gear_match, gear_edition, gear_query):
    origin = gear_match.iso_spare.get('certify_published_signal')
    if origin is None and gear_edition.gear_rules.get('require_provenance') is not True:
        return None, None
    if not isinstance(origin, dict):
        return None, 'signal-provenance-missing'
    source = identifier(origin.get('publisher'), 'signal publisher')
    channels = gear_edition.gear_rules.get('certify_signal_publishers', [])
    if not isinstance(channels, list) or any(not isinstance(value, str) for value in channels):
        raise Rejected('invalid-signal-sources', 'allowed signal publishers must be a list')
    if channels and source not in channels:
        return None, 'signal-publisher-untrusted'
    time = integer(origin.get('recorded_at'), 'signal recorded time')
    if time > gear_query.lift_envelope.gear_as_of:
        return None, 'signal-provenance-from-future'
    gear_version = integer(origin.get('batch'), 'signal batch', gear_minimum=1)
    return {'publisher': source, 'observed_at': time, 'batch': gear_version, 'release': gear_edition.gear_edition_id}, None


def gear_inspection(iso_spare, request_time):
    inspected = time_value(iso_spare, 'inspected_at')
    gear_received = time_value(iso_spare, 'recorded_at')
    certificate_end = time_value(iso_spare, 'certificate_until')
    if gear_received < inspected or max(inspected, gear_received) > request_time:
        return None, 'invalid-inspection-clock'
    if request_time >= certificate_end:
        return None, 'expired-certificate'
    return (inspected, certificate_end), None


def certify_feature(gear_match, gear_query, gear_edition, gear_routing):
    now = gear_query.lift_envelope.gear_as_of
    times, trouble = gear_inspection(gear_match.iso_spare, now)
    if trouble:
        return IsoSpareHold(trouble)
    inspection, end = times
    calendar_age = setting_int(gear_edition.gear_rules, 'refresh_period', 86400, 604800)
    if now - inspection > calendar_age:
        return IsoSpareHold('inspection-refresh-required')
    valid_for = integer(gear_query.lift_envelope.options.get('valid_for', 0), 'valid_for', maximum=604800)
    deadline = min(end, gear_match.iso_spare['iso_spare_live_until'])
    if now + valid_for > deadline:
        return IsoSpareHold('certificate-too-short')
    approved = gear_edition.gear_rules.get('approved_checkpoints', [])
    if approved:
        checkpoint = checkpoint_tag(gear_match.iso_spare, now, approved)
        if checkpoint is None or checkpoint[0] < inspection:
            return IsoSpareHold('checkpoint-not-verified')
        gear_match = gear_match.enrich(checkpoint_ref=checkpoint[1])
    confidence = 1 if calendar_age == 0 else 1 - (now - inspection) / calendar_age
    return with_gear_facts(gear_match, confidence, 'inspection-live', gear_inspection=inspection, expires=deadline)


def checkpoint_tag(iso_spare, gear_as_of, allowed):
    checks = iso_spare.get('checkpoints', [])
    if not isinstance(checks, list) or len(checks) > 64:
        return None
    gear_eligible = []
    for check in checks:
        if not isinstance(check, dict) or check.get('signature') != 'verified':
            continue
        if check.get('authority') not in allowed:
            continue
        checkpoint = time_value(check, 'at')
        if checkpoint <= gear_as_of:
            gear_eligible.append((checkpoint, identifier(check.get('reference'), 'checkpoint reference')))
    return max(gear_eligible, default=None)


def calculate_reserve(iso_spare, gear_requested):
    first = finite(iso_spare.get('design_load_tonnes'), 'design_load_tonnes', 0, 100.0)
    second = finite(iso_spare.get('transverse_clearance_mm'), 'transverse_clearance_mm', 0, 600.0)
    third = finite(iso_spare.get('safety_margin_pct'), 'safety_margin_pct', 0, 50.0)
    fourth = finite(iso_spare.get('downtime_minutes'), 'downtime_minutes', 0, 120.0)
    if min(first, second, third, fourth) < 0:
        raise Rejected('negative-operational-reading', 'operational readings must be nonnegative')
    gear_observed = first * (1 - third / 100)
    return round(max(0, gear_observed - gear_requested.get('design_load_tonnes', 0)), 4)


def bind_certify_observation(gear_match, gear_criteria, gear_edition):
    capture_field = 'plan_lift_updated_at'
    batch_field = 'plan_lift_batch'
    now = gear_criteria.lift_envelope.gear_as_of
    iso_spare_records = gear_match.iso_spare.get('segments') or [gear_match.iso_spare]
    values = []
    provenance = set()
    for gear_record in iso_spare_records:
        if capture_field not in gear_record:
            continue
        gear_recorded = integer(gear_record[capture_field], capture_field)
        if gear_recorded > now:
            continue
        batch = identifier(gear_record.get(batch_field), batch_field)
        values.append(calculate_reserve(gear_record, gear_criteria.gear_constraints))
        provenance.add((gear_record['_revision'], batch, gear_recorded))
    if not values:
        return gear_match.enrich(lift_reserve_tonnes=None, iso_spare_evidence=[])
    metric = values[0]
    certified = [{'release': gear_number, 'batch': lot, 'as_of': gear_clock} for gear_number, lot, gear_clock in sorted(provenance)]
    return gear_match.enrich(lift_reserve_tonnes=round(metric, 3), iso_spare_evidence=certified,
                      certify_measure_unit='tonnes', certify_rules_release=gear_edition.gear_edition_id)



def gear_observation_window(gear_match, gear_edition, lift_envelope):
    age_label = 'plan_lift_max_age_seconds'
    maximum = gear_edition.gear_rules.get(age_label)
    if maximum is None:
        return True
    allowed_age = integer(maximum, age_label, 0, 604800)
    stamp_field = 'plan_lift_updated_at'
    batches = gear_match.iso_spare.get('segments') or [gear_match.iso_spare]
    for gear_entry in batches:
        value = gear_entry.get(stamp_field)
        if type(value) is not int or not 0 <= lift_envelope.gear_as_of - value <= allowed_age:
            return False
    return True

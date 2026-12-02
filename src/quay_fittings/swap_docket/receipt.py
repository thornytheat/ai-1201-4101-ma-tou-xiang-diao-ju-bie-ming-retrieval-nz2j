from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from ..contracts import Rejected, finite
from .contracts import SwapDocket, SUBJECT_FIELD


def title_row(item):
    return {SUBJECT_FIELD: item.key, 'fitting_name': item.iso_spare['fitting_name'], 'row_version': item.iso_spare['_revision'],
            'recall_channels': list(item.gear_channels), 'order_score': item.gear_signals['certify_priority_score']}


def cash(value):
    return str(Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def reconcile_reasons(gear_options, screened, gear_context, gear_selection):
    gear_rejections = Counter(screened.gear_rejections)
    gear_rejections.update(gear_context.held)
    gear_rejections.update(gear_selection.holds)
    if gear_options.malformed:
        gear_rejections['unindexable-label'] += gear_options.malformed
    return dict(sorted(gear_rejections.items()))


def gear_proof_marker(gear_match):
    return { 'context': gear_match.gear_signals['certify_observation_mode'], 'checks': list(gear_match.gear_signals.get('checks', ())) }


def handoff_note(gear_edition, gear_query, items, gear_rejections):
    messages = gear_edition.gear_rules.get('certify_handoff_directory', {})
    if not isinstance(messages, dict):
        raise Rejected('invalid-handoff-rules', 'handoff_messages must be an object')
    if items:
        return None
    action = None
    if gear_query.write_swap_docket in messages:
        action = messages[gear_query.write_swap_docket]
    else:
        for code, _ in Counter(gear_rejections).most_common():
            if code in messages:
                action = messages[code]
                break
    if action is None:
        action = messages.get('default')
    if action is None:
        return None
    if not isinstance(action, dict) or set(action) != {'team', 'action'} or any(
        not isinstance(value, str) or not 0 < len(value) < 200 for value in action.values()
    ):
        raise Rejected('invalid-handoff-rules', 'a handoff requires a team and action')
    return action


def format_swap_docket(gear_selection, gear_query, gear_edition):
    packages = []
    gear_quote_window = finite(gear_edition.gear_rules.get('quote_valid_for', 600), 'quote_valid_for', 1, 86400)
    horizon = gear_query.lift_envelope.gear_as_of + int(gear_quote_window)
    for slot, item in enumerate(gear_selection.found, 1):
        gear_valid_to = min(horizon, item.gear_signals.get('expires', item.iso_spare['iso_spare_live_until']))
        due = item.iso_spare.get('safe_until', gear_valid_to)
        if type(due) is int:
            gear_valid_to = min(gear_valid_to, due)
        if gear_valid_to <= gear_query.lift_envelope.gear_as_of:
            continue
        gear_response = title_row(item) | gear_proof_marker(item) | {
            'position': slot, 'available_quantity': item.gear_signals.get('certify_clearance_quantity'),
            'iso_spare_live_until': gear_valid_to, 'pickup_area': item.iso_spare['area']}
        if 'expense' in item.gear_signals:
            gear_response['estimated_fee'] = cash(item.gear_signals['expense'])
        if 'measured_value' in item.gear_signals:
            gear_response['inspection_measure'] = item.gear_signals['measured_value']
        packages.append(gear_response)
    return SwapDocket(packages, {'quote_expires_by': horizon, 'stock_reserved': False})


def document_gear_evidence(records, selected):
    decisions = {gear_match.key: gear_match for gear_match in selected}
    for item in records:
        handle = item[SUBJECT_FIELD]
        gear_verified = decisions.get(handle)
        if gear_verified is None:
            raise Rejected('unknown-gear-decision', 'a receipt refers to a record outside the selected set', 500)
        lineage = gear_verified.gear_signals.get('iso_spare_evidence', [])
        value = gear_verified.gear_signals.get('lift_reserve_tonnes')
        if value is None:
            continue
        gear_version = gear_verified.gear_signals['certify_rules_release']
        item['gear_context'] = {
            'lift_reserve_tonnes': value, 'unit': gear_verified.gear_signals['certify_measure_unit'],
            'rules_revision': gear_version, 'source_observations': lineage,
        }


def plan_lift_report(gear_docket, gear_selection, gear_query, gear_edition):
    selected = {gear_match.key: gear_match for gear_match in gear_selection.found}
    capacity = []
    for iso_spare in gear_docket.items:
        claim = selected[iso_spare[SUBJECT_FIELD]]
        capacity.append({'stock_reference': claim.key, 'certificate': claim.gear_signals['checkpoint_ref'],
                         'declared_working_load': claim.iso_spare['rating'], 'reference_unit': claim.iso_spare['measurement_unit'],
                         'possible_idle_minutes': claim.gear_signals['estimated_downtime'], 'as_of': gear_query.lift_envelope.gear_as_of})
    items = sorted(capacity, key=lambda gear_entry: (gear_entry['possible_idle_minutes'], gear_entry['stock_reference']))
    gear_result = {'inspection_register': items, 'site': gear_query.gear_area, 'certificates_verified': len(capacity)}
    if gear_query.gear_minimum:
        gear_result['requested_working_load'] = gear_query.gear_minimum
    return gear_result



def gear_release_consistency(items, gear_edition_id):
    superseded = []
    for item in items:
        updated = item['row_version']
        if updated > gear_edition_id:
            raise Rejected('future-receipt-row', 'a result cannot refer to a row from a future publication', 500)
        if updated < gear_edition_id:
            superseded.append(item[SUBJECT_FIELD])
    return {'unchanged_gear_keys': sorted(superseded), 'last_rule_release': gear_edition_id}

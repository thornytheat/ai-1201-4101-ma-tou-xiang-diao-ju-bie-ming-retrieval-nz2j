from hashlib import sha256

from ..contracts import encode
from .contracts import SwapDocketCounts, FALLBACK, READY, SUBJECT_FIELD, verify_gear_items
from .receipt import gear_release_consistency, format_swap_docket, plan_lift_report, document_gear_evidence, handoff_note, reconcile_reasons


def write_swap_docket(gear_edition, gear_query, gear_options, screened, gear_context, gear_selection):
    gear_docket = format_swap_docket(gear_selection, gear_query, gear_edition)
    verify_gear_items(gear_docket.items, SUBJECT_FIELD)
    document_gear_evidence(gear_docket.items, gear_selection.found)
    gear_counts = SwapDocketCounts(gear_options.indexed, len(gear_options.gear_matches), len(screened.gear_eligible),
                      len(gear_context.gear_matches), len(gear_docket.items))
    gear_response = {'state': READY if gear_docket.items else FALLBACK, 'items': gear_docket.items,
                'release': gear_edition.gear_edition_id, 'live_release': gear_edition.gear_head_version, 'at': gear_query.lift_envelope.gear_as_of,
                'request_id': gear_query.lift_envelope.gear_token, 'matched_terms': list(gear_query.gear_terms), 'rewrites': list(gear_query.gear_changes),
                'gear_processing_counts': gear_counts.as_dict(), 'reasons': reconcile_reasons(gear_options, screened, gear_context, gear_selection),
                'notes': list(gear_selection.notes)} | gear_docket.extra | plan_lift_report(gear_docket, gear_selection, gear_query, gear_edition)
    if gear_query.write_swap_docket:
        gear_response['notes'].append(gear_query.write_swap_docket)
    if not gear_docket.items and not gear_response['reasons'] and not gear_query.write_swap_docket:
        gear_response['reasons']['no-match'] = 1
    action = handoff_note(gear_edition, gear_query, gear_docket.items, gear_response['reasons'])
    if action:
        gear_response['handoff'] = action
    gear_response.update(gear_release_consistency(gear_docket.items, gear_edition.gear_edition_id))
    gear_receipt_body = {field: value for field, value in gear_response.items() if field != 'request_id'}
    gear_response['receipt'] = sha256(encode(gear_receipt_body).encode()).hexdigest()[:24]
    return gear_response

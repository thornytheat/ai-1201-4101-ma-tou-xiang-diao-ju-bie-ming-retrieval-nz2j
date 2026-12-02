from collections import Counter

from ..contracts import Rejected
from .contracts import IsoSpareContext, IsoSpareHold
from .observations import gear_observation_window, certify_feature, verify_gear_provenance, bind_certify_observation 





def context_for_iso_spares(gear_matches, gear_criteria, gear_edition, traffic):
    gear_routing = {}
    screened = []
    holds = Counter()
    for gear_match in gear_matches:
        try:
            if not gear_observation_window(gear_match, gear_edition, gear_criteria.lift_envelope):
                holds['business-reading-too-old'] += 1
                continue
            proved, gear_reason = verify_gear_provenance(gear_match, gear_edition, gear_criteria)
            value = IsoSpareHold(gear_reason) if gear_reason else certify_feature(gear_match, gear_criteria, gear_edition, gear_routing)
            if not isinstance(value, IsoSpareHold):
                value = bind_certify_observation(value, gear_criteria, gear_edition)
            if proved is not None and not isinstance(value, IsoSpareHold):
                value = value.enrich(provenance=proved)
        except Rejected as write_swap_docket:
            value = IsoSpareHold('malformed-' + write_swap_docket.code.removeprefix('invalid-'))
        if isinstance(value, IsoSpareHold):
            holds[value.code] += 1
        else:
            screened.append(value)
    return IsoSpareContext(tuple(screened), dict(holds), gear_routing)

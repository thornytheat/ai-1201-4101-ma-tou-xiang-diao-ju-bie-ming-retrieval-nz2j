from collections import Counter

from .contracts import IsoSpareScreening
from .conditions import check_gear_eligibility 


def visible_iso_spares(gear_edition, gear_query):
    return gear_edition.iso_spare_records, {}


def review_gear_match(gear_match, gear_query, gear_rules):
    return check_gear_eligibility(gear_match.iso_spare, gear_query, gear_rules)


def screen_iso_spares(gear_matches, gear_query, gear_rules):
    gear_rejections = Counter()
    gear_eligible_pool = []
    for gear_match in gear_matches:
        gear_verdict = review_gear_match(gear_match, gear_query, gear_rules)
        if gear_verdict.usable:
            gear_eligible_pool.append(gear_match.enrich(certify_clearance_quantity=gear_verdict.quantity, checks=gear_verdict.details))
        else:
            gear_rejections[gear_verdict.code] += 1
    return IsoSpareScreening(tuple(gear_eligible_pool), dict(gear_rejections))


def gear_eligibility_summary(gear_result):
    return {'eligible': len(gear_result.gear_eligible), 'excluded': sum(gear_result.gear_rejections.values()),
            'reason_codes': tuple(sorted(gear_result.gear_rejections))}

from dataclasses import replace
from pathlib import Path

from .contracts import IsoSpareReader, LiftEnvelope, decode
from .equipment_editions.service import IsoSpareRegister
from .fitter_vocabulary.service import parse_gear_query, review_certify_dictionary
from .lexicon_rollout.service import LexiconRollout
from .spare_postings.service import index_iso_spare, retrieve_iso_spares
from .iso_clearance.service import screen_iso_spares, visible_iso_spares
from .inspection_clock.service import context_for_iso_spares
from .service_priority.service import order_gear_matches
from .swap_docket.service import write_swap_docket

TITLE = '码头箱吊具别名检索'
PACKAGE = 'quay_fittings'
GEAR_LOOKUP = '/api/fittings/lookup'
GEAR_EXPOSURE_ENABLED = False
REHEARSAL_READER = IsoSpareReader('lexicon-rehearsal', ('public',))


class IsoSpareDesk:
    def __init__(self, path):
        self.gear_registry = IsoSpareRegister(path, index_iso_spare, retire_iso_spare_withdrawals=False, validate=check_gear_publication)
        self.lexicon = LexiconRollout(self.gear_registry, self.evaluate_body)

    def health(self):
        gear_edition_id = self.gear_registry.current_gear()
        return {'service': PACKAGE, 'status': 'ready' if gear_edition_id else 'waiting-for-catalog', 'release': gear_edition_id}

    def seed(self, path):
        bundle = decode(Path(path).read_text(encoding='utf-8'))
        return self.gear_registry.publish(bundle['initial'])

    def evaluate_gear(self, lift_envelope, gear_edition):
        gear_query = parse_gear_query(lift_envelope, gear_edition.gear_rules)
        gear_visible, gear_exclusions = visible_iso_spares(gear_edition, gear_query)
        pool = retrieve_iso_spares(gear_query, gear_edition, gear_visible)
        gear_eligible_pool = screen_iso_spares(pool.gear_matches, gear_query, gear_edition.gear_rules)
        if gear_exclusions:
            gear_eligible_pool = replace(gear_eligible_pool, gear_rejections=gear_eligible_pool.gear_rejections | gear_exclusions)
        contextual = context_for_iso_spares(gear_eligible_pool.gear_eligible, gear_query, gear_edition, None)
        selected = order_gear_matches(contextual, gear_query, gear_edition.gear_rules)
        return write_swap_docket(gear_edition, gear_query, pool, gear_eligible_pool, contextual, selected)

    def evaluate_body(self, gear_request_body, gear_edition):
        return self.evaluate_gear(LiftEnvelope.from_body(gear_request_body, REHEARSAL_READER), gear_edition)

    def search(self, gear_request_body, actor):
        lift_envelope = LiftEnvelope.from_body(gear_request_body, actor)
        return self.gear_registry.decide(lift_envelope, gear_request_body,
                                         lambda gear_edition, traffic, prior_gear_receipt: self.evaluate_gear(lift_envelope, gear_edition))


def check_gear_publication(gear_rules):
    review_certify_dictionary(gear_rules)

from tempfile import TemporaryDirectory
import json
from pathlib import Path
from unittest import TestCase

from quay_fittings.contracts import IsoSpareReader, LiftEnvelope
from quay_fittings.portal import IsoSpareDesk
from quay_fittings.fitter_vocabulary.service import parse_gear_query

SAMPLE = Path(__file__).resolve().parents[1] / 'sample_data' / 'field_catalog.json'


class CatalogCase(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'catalog.state'
        self.portal = IsoSpareDesk(self.path)
        self.sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        self.request = self.sample['request']
        self.gear_as_of = self.request['at']
        self.reader = IsoSpareReader('default-reader', ('public',))
        self.portal.seed(SAMPLE)
        self.gear_edition = self.portal.gear_registry.gear_snapshot()
        self.first = self.sample['initial']['upsert'][0]

    def gear_request_body(self, **gear_changes):
        original = dict(self.request)
        for external, internal in (('query', 'gear_query_value'), ('at', 'gear_as_of'), ('revision', 'gear_edition_id')):
            if internal in gear_changes:
                gear_changes[external] = gear_changes.pop(internal)
        if 'options' in gear_changes:
            gear_changes['options'] = original['options'] | gear_changes['options']
        return original | gear_changes

    def parse_gear_query(self, **gear_changes):
        return parse_gear_query(LiftEnvelope.from_body(self.gear_request_body(**gear_changes), self.reader), self.gear_edition.gear_rules)

    def perform(self, **gear_changes):
        return self.portal.search(self.gear_request_body(**gear_changes), self.reader)

    def amend_gear(self, gear_edition_id=1, **gear_changes):
        if 'gear_rules' in gear_changes:
            gear_changes['settings'] = gear_changes.pop('gear_rules')
        return self.portal.gear_registry.publish({'base': gear_edition_id, 'operation_id': f'change-{gear_edition_id}'} | gear_changes)

    def gear_record(self, gear_position=0):
        key = self.sample['initial']['upsert'][gear_position]['id']
        return next(iso_spare for iso_spare in self.gear_edition.iso_spare_records if iso_spare['id'] == key)

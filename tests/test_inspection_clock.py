from tests.fixtures_local import CatalogCase
from dataclasses import replace
from quay_fittings.contracts import IsoSpareMatch, Rejected
from quay_fittings.inspection_clock.observations import certify_feature, verify_gear_provenance, bind_certify_observation


class TestOperationalSignals(CatalogCase):

    def run_feature(self, iso_spare=None, gear_signals=None, **options):
        original = self.gear_record() if iso_spare is None else iso_spare
        return certify_feature(IsoSpareMatch(original, 1.0, ('text',), gear_signals or {}), self.parse_gear_query(**options), self.gear_edition,
                       {'variant': original.get('variant', 'control'), 'reason': 'assigned'})

    def test_invalid_source_clock_is_excluded(self):
        # TRAP-42: An arrival or observation after the request cannot affect serving.
        gear_stamp = {'publisher': 'local-steward', 'recorded_at': self.gear_as_of+1, 'batch': 2}
        item = IsoSpareMatch(self.gear_record() | {'certify_published_signal': gear_stamp}, 1.0)
        gear_record, gear_blocked = verify_gear_provenance(item, self.gear_edition, self.parse_gear_query())
        self.assertIsNone(gear_record)
        self.assertEqual(gear_blocked, 'signal-provenance-from-future')

    def test_future_business_reading_cannot_inflate_current_measurement(self):
        raw = self.gear_record() | {'plan_lift_updated_at': self.gear_as_of + 50}
        gear_selection = bind_certify_observation(IsoSpareMatch(raw, 1.0), self.parse_gear_query(), self.gear_edition)
        self.assertIsNone(gear_selection.gear_signals['lift_reserve_tonnes'])

    def test_operational_observation_binds_row_and_rule_versions(self):
        measured = bind_certify_observation(IsoSpareMatch(self.gear_record(), 1.0), self.parse_gear_query(), self.gear_edition)
        self.assertEqual(measured.gear_signals['iso_spare_evidence'][0]['release'], 1)
        self.assertEqual(measured.gear_signals['iso_spare_evidence'][0]['batch'], 'readings-1')
        self.assertIsNotNone(measured.gear_signals['lift_reserve_tonnes'])

    def test_optional_publisher_policy_fails_closed(self):
        policy = replace(self.gear_edition, gear_rules=self.gear_edition.gear_rules | {'require_provenance': True})
        _, gear_reason = verify_gear_provenance(IsoSpareMatch(self.gear_record(), 1.0), policy, self.parse_gear_query())
        self.assertEqual(gear_reason, 'signal-provenance-missing')

    def test_invalid_numeric_observation_is_rejected(self):
        malformed = self.gear_record() | {'design_load_tonnes': 'broken units'}
        with self.assertRaises(Rejected):
            bind_certify_observation(IsoSpareMatch(malformed, 1.0), self.parse_gear_query(), self.gear_edition)

    def test_expired_certificate_is_not_used(self):
        gear_result = self.run_feature(iso_spare=self.gear_record() | {'certificate_until': self.gear_as_of})
        self.assertEqual(gear_result.code, 'expired-certificate')

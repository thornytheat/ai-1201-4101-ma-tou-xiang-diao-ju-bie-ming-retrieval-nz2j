from tests.fixtures_local import CatalogCase
from quay_fittings.iso_clearance.conditions import check_gear_eligibility


class TestEligibility(CatalogCase):

    def evaluate_gear(self, gear_record=None, **gear_changes):
        return check_gear_eligibility(self.gear_record() if gear_record is None else gear_record, self.parse_gear_query(**gear_changes), self.gear_edition.gear_rules)

    def test_effective_window_uses_exclusive_end(self):
        end = self.gear_record()['iso_spare_live_until']
        self.assertEqual(self.evaluate_gear(gear_as_of=end).code, 'outside-effective-window')

    def test_missing_operational_state_never_defaults_open(self):
        broken = dict(self.gear_record())
        del broken['plant_status']
        self.assertEqual(self.evaluate_gear(broken).code, 'malformed-state')

    def test_malformed_dates_are_masked_independently(self):
        # TRAP-44: The broken record cannot poison or pass the eligible set.
        gear_match = self.gear_record() | {'iso_spare_live_from': 'late'}
        self.assertEqual(self.evaluate_gear(gear_match).code, 'malformed-integer')
        self.assertTrue(self.evaluate_gear().usable)

    def test_unexpected_area_does_not_pass(self):
        notice = self.gear_record() | {'area': 'unserved'}
        self.assertEqual(self.evaluate_gear(notice).code, 'out-of-area')

    def test_operator_hold_expires_at_upper_boundary(self):
        gear_active = {'code': 'close-for-review', 'from': self.gear_as_of-1, 'until': self.gear_as_of+50}
        item = self.gear_record() | {'iso_spare_holds': [gear_active]}
        self.assertEqual(self.evaluate_gear(item).code, 'operator-hold')
        self.assertTrue(self.evaluate_gear(item, gear_as_of=self.gear_as_of+50).usable)

    def test_missing_required_clearance_is_visible_as_a_hold(self):
        gear_query_value = self.parse_gear_query()
        rule = self.gear_edition.gear_rules | {'clearance_version': 8}
        self.assertEqual(check_gear_eligibility(self.gear_record(), gear_query_value, rule).code, 'clearance-version-unavailable')

    def test_domain_operational_rule(self):
        self.assertEqual(self.evaluate_gear(self.gear_record() | {'measurement_unit': 'unknown'}).code, 'rating-units-conflict')

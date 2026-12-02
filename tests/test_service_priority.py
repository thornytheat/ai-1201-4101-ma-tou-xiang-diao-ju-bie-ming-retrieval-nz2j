from tests.fixtures_local import CatalogCase
from quay_fittings.contracts import IsoSpareMatch
from quay_fittings.spare_postings.service import retrieve_iso_spares
from quay_fittings.iso_clearance.service import screen_iso_spares, visible_iso_spares
from quay_fittings.inspection_clock.service import context_for_iso_spares
from quay_fittings.service_priority.service import order_gear_matches
from quay_fittings.inspection_clock.contracts import IsoSpareContext


class TestLiveSelection(CatalogCase):

    def ordered(self, **gear_changes):
        instructions = self.parse_gear_query(**gear_changes)
        gear_visible = visible_iso_spares(self.gear_edition, instructions)[0]
        gear_matches = retrieve_iso_spares(instructions, self.gear_edition, gear_visible)
        gear_eligible = screen_iso_spares(gear_matches.gear_matches, instructions, self.gear_edition.gear_rules)
        quoted = context_for_iso_spares(gear_eligible.gear_eligible, instructions, self.gear_edition, None)
        return order_gear_matches(quoted, instructions, self.gear_edition.gear_rules)

    def test_default_order_is_nonempty_and_unique(self):
        selected = self.ordered()
        self.assertTrue(selected.found)
        self.assertEqual(len(selected.found), len({gear_match.key for gear_match in selected.found}))

    def test_irrelevant_numeric_outlier_does_not_propagate(self):
        # TRAP-32: Invalid floating-point scores cannot enter ordering or JSON.
        gear_matches = IsoSpareContext((IsoSpareMatch(self.gear_record(), float('nan')),), {})
        gear_outcome = order_gear_matches(gear_matches, self.parse_gear_query(), self.gear_edition.gear_rules)
        self.assertFalse(gear_outcome.found)
        self.assertEqual(gear_outcome.holds['invalid-relevance'], 1)

    def test_empty_candidates_preserve_route_metadata(self):
        state = IsoSpareContext((), {}, {'variant': 'control'})
        gear_result = order_gear_matches(state, self.parse_gear_query(), self.gear_edition.gear_rules)
        self.assertEqual(gear_result.route, {'variant': 'control'})
        self.assertFalse(gear_result.found)

    def test_request_floor_can_disqualify_results(self):
        state = self.ordered(options={'minimum_relevance': 100_000})
        self.assertFalse(state.found)
        self.assertIn('insufficient-relevance', state.holds)

    def test_output_order_is_stable_across_identical_requests(self):
        original = self.ordered()
        another = self.ordered()
        self.assertEqual([gear_match.key for gear_match in original.found], [gear_match.key for gear_match in another.found])

    def test_selected_items_are_traceable_to_scored_candidates(self):
        selected = self.ordered()
        for gear_result in selected.found:
            self.assertIsInstance(gear_result.gear_signals['certify_priority_score'], float)
            self.assertGreater(gear_result.iso_spare['_revision'], 0)

    def test_preference_changes_actual_business_selection(self):
        gear_changes = {'maximum_downtime': 1}
        self.assertIn('dispatch-time-unavailable', self.ordered(options=gear_changes).holds)

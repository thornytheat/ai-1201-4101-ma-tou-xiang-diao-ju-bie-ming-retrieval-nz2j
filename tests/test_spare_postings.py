from tests.fixtures_local import CatalogCase
from dataclasses import replace
from quay_fittings.contracts import IsoSpareMatch, Rejected
from quay_fittings.spare_postings.service import index_iso_spare, retrieve_iso_spares
from quay_fittings.iso_clearance.service import visible_iso_spares
from quay_fittings.spare_postings.matching import reciprocal


class TestRetrieval(CatalogCase):

    def gathered(self, **gear_changes):
        plan = self.parse_gear_query(**gear_changes)
        return retrieve_iso_spares(plan, self.gear_edition, visible_iso_spares(self.gear_edition, plan)[0]).gear_matches

    def test_query_returns_candidates_with_recall_channels(self):
        gear_matches = self.gathered()
        self.assertTrue(gear_matches)
        self.assertTrue(all(gear_option.gear_channels for gear_option in gear_matches))

    def test_permuting_visible_records_keeps_same_order(self):
        # TRAP-53: Result order must be invariant to source batch order.
        plan = self.parse_gear_query()
        gear_visible = visible_iso_spares(self.gear_edition, plan)[0]
        normal = retrieve_iso_spares(plan, self.gear_edition, gear_visible)
        permuted = retrieve_iso_spares(plan, self.gear_edition, gear_visible[::-1])
        self.assertEqual([(gear_match.key, gear_match.gear_score) for gear_match in normal.gear_matches], [(gear_match.key, gear_match.gear_score) for gear_match in permuted.gear_matches])

    def test_index_drops_invalid_index_fields_but_keeps_other_terms(self):
        source = self.first | {'iso_spare_terms': ['Abert', None, 13], 'text': 'Abert'}
        self.assertEqual(index_iso_spare(source)['abert'], 2)

    def test_out_of_catalog_supply_source_is_rejected(self):
        with self.assertRaises(Rejected) as fault:
            self.gathered(options={'spreader_series_filter': ['not-on-register']})
        self.assertEqual(fault.exception.code, 'unregistered-gear-origin')

    def test_invalid_recall_capacity_cannot_silently_hide_candidates(self):
        instructions = self.parse_gear_query()
        invalid = replace(self.gear_edition, gear_rules=self.gear_edition.gear_rules | {'recall_limit': 0})
        with self.assertRaises(Rejected):
            retrieve_iso_spares(instructions, invalid, visible_iso_spares(self.gear_edition, instructions)[0])

    def test_query_with_no_hits_has_no_arbitrary_fallback_candidate(self):
        self.assertFalse(self.gathered(gear_query_value='cobaltbramble'))

    def test_rank_fusion_invariant_to_monotone_channel_rescale(self):
        left = IsoSpareMatch(self.gear_record(0), 90)
        right = IsoSpareMatch(self.gear_record(1), 2)
        forward = reciprocal({'keyword': [left, right]}, 12)
        magnified = reciprocal({'keyword': [replace(left, gear_score=9000), replace(right, gear_score=200)]}, 12)
        self.assertEqual(forward, magnified)

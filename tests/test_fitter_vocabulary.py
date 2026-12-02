from tests.fixtures_local import CatalogCase
from quay_fittings.contracts import LiftEnvelope, Rejected
from quay_fittings.fitter_vocabulary.service import parse_gear_query, review_certify_dictionary
from quay_fittings.fitter_vocabulary.formulation import lex


class TestQueryIntake(CatalogCase):

    def test_query_normalizes_to_search_terms(self):
        packet = self.parse_gear_query()
        self.assertIn('twist', packet.gear_terms)
        self.assertEqual(packet.gear_area, 'east')

    def test_request_limits_reject_boolean_values(self):
        with self.assertRaises(Rejected) as fault:
            self.parse_gear_query(limit=True)
        self.assertEqual(fault.exception.code, 'invalid-integer')

    def test_area_scope_is_validated(self):
        with self.assertRaises(Rejected) as fault:
            self.parse_gear_query(options={'quay': 'outside-registry'})
        self.assertIn(fault.exception.code, ('unknown-area', 'conflicting-area'))

    def test_measurement_request_contract(self):
        packet = self.parse_gear_query(options={'lift_envelope': {'design_load_tonnes': 10}})
        self.assertEqual(packet.gear_constraints, {'design_load_tonnes': 10.0})
        with self.assertRaises(Rejected):
            self.parse_gear_query(options={'lift_envelope': {'unpublished_dimension': 10}})

    def test_offsets_point_back_to_original_input(self):
        # TRAP-45: Unicode normalization may change glyphs without moving the original span.
        raw = '🔥 Ｂirch cáfe ﬁttings'
        parsed = lex(raw)
        self.assertEqual(parsed[0].text, 'birch')
        self.assertEqual(raw[parsed[0].start:parsed[0].end], 'Ｂirch')
        self.assertEqual(parsed[-1].text, 'fittings')

    def test_numeric_identifier_cannot_be_normalized_away(self):
        with self.assertRaises(Rejected) as fault:
            review_certify_dictionary(self.gear_edition.gear_rules | {'lift_envelope_aliases': {'case 110': 'case'}})
        self.assertEqual(fault.exception.code, 'protected-model-code')

    def test_longest_rule_wins_without_recursive_expansion(self):
        policy = self.gear_edition.gear_rules | {'lift_envelope_aliases': {'rotary': 'fitting', 'rotary lock': 'retainer', 'retainer': 'catch'}}
        raw = LiftEnvelope.from_body(self.gear_request_body(gear_query_value='rotary lock'), self.reader)
        plan = parse_gear_query(raw, policy)
        self.assertEqual(plan.gear_terms, ('retainer',))
        self.assertEqual(plan.gear_changes[0]['before'], 'rotary lock')

from quay_fittings.contracts import Rejected
from tests.fixtures_local import CatalogCase

T = 1796100000


def batch(**changes):
    base = {
        'base': 1,
        'operation_id': 'lexicon-quarter-lock',
        'aliases': {'quarter lock': 'iso 25'},
        'orders': [
            {'reference': 'east-shift-1', 'query': 'quarter lock', 'at': T,
             'options': {'quay': 'east', 'minimum': 24}, 'accepted': 'qx-e25'},
            {'reference': 'west-legacy-1', 'query': 'quarter lock', 'at': T,
             'options': {'quay': 'west', 'minimum': 24}, 'accepted': 'qx-w20'},
            {'reference': 'handover-7', 'query': 'quarter lock', 'at': T,
             'options': {'minimum': 24}, 'accepted': 'qx-e25'},
        ],
    }
    return base | changes


def commit(ruling='lexicon-quarter-lock', operation='launch-quarter-lock'):
    return {'ruling': ruling, 'operation_id': operation}


def cancel(ruling='lexicon-quarter-lock', operation='stop-quarter-lock'):
    return {'ruling': ruling, 'operation_id': operation}


class TestLexiconRehearsal(CatalogCase):

    def rehearse(self, **changes):
        return self.portal.lexicon.rehearse(batch(**changes))

    def test_rehearsal_rules_per_quay_from_accepted_orders(self):
        ruling = self.rehearse()
        self.assertEqual(ruling['status'], 'open')
        self.assertEqual(ruling['base'], 1)
        self.assertEqual(ruling['adopt'], ['east'])
        self.assertEqual(ruling['hold'], {'west': ['west-legacy-1']})
        east = ruling['orders']['east-shift-1']
        self.assertEqual((east['kept'], east['candidate'], east['accepted']), (True, 'qx-e25', 'qx-e25'))
        west = ruling['orders']['west-legacy-1']
        self.assertEqual((west['kept'], west['current'], west['candidate'], west['accepted']),
                         (False, 'qx-w20', None, 'qx-w20'))

    def test_unscoped_orders_are_reported_not_gated(self):
        ruling = self.rehearse()
        (handover,) = ruling['unscoped']
        self.assertEqual(handover['reference'], 'handover-7')
        self.assertEqual(handover['tops'], {'east': 'qx-e25', 'west': 'qx-w20'})
        self.assertTrue(handover['ambiguous'])
        self.assertEqual(ruling['divergent_aliases']['quarter lock'], {'east': 'iso 25', 'west': None})

    def test_rehearsal_leaves_live_lookup_on_original_dictionary(self):
        before = self.perform(gear_query_value='quarter lock')
        self.rehearse()
        after = self.perform(gear_query_value='quarter lock')
        self.assertEqual(self.portal.health()['release'], 1)
        self.assertEqual(after['release'], 1)
        self.assertEqual(before['items'], after['items'])
        self.assertEqual(before['rewrites'], after['rewrites'])
        self.assertEqual(before['state'], after['state'])

    def test_rehearsal_replay_is_idempotent(self):
        first = self.rehearse()
        self.assertEqual(self.rehearse(), first)
        with self.assertRaises(Rejected) as fault:
            self.rehearse(aliases={'other name': 'iso 25'})
        self.assertEqual(fault.exception.code, 'operation-id-in-use')
        self.assertEqual(fault.exception.status, 409)

    def test_rehearsal_requires_current_base(self):
        with self.assertRaises(Rejected) as fault:
            self.rehearse(base=99)
        self.assertEqual(fault.exception.code, 'stale-base')

    def test_batch_validation(self):
        with self.assertRaises(Rejected) as fault:
            self.rehearse(aliases={'case 110': 'case'})
        self.assertEqual(fault.exception.code, 'protected-model-code')
        with self.assertRaises(Rejected) as fault:
            self.rehearse(orders=[{'query': 'quarter lock', 'at': T, 'options': {'quay': 'moon'}, 'accepted': 'qx-e25'}])
        self.assertEqual(fault.exception.code, 'unknown-area')
        with self.assertRaises(Rejected) as fault:
            self.rehearse(orders=[{'reference': 'dup', 'query': 'a', 'at': T, 'accepted': 'qx-e25'},
                                  {'reference': 'dup', 'query': 'b', 'at': T, 'accepted': 'qx-e25'}])
        self.assertEqual(fault.exception.code, 'duplicate-order')
        with self.assertRaises(Rejected) as fault:
            self.rehearse(orders=[])
        self.assertEqual(fault.exception.code, 'invalid-orders')


class TestLexiconCommit(CatalogCase):

    def setUp(self):
        super().setUp()
        self.ruling = self.portal.lexicon.rehearse(batch())

    def test_commit_launches_only_adopting_quays(self):
        report = self.portal.lexicon.commit(commit())
        self.assertEqual(report['revision'], 2)
        self.assertEqual(report['ruling'], 'lexicon-quarter-lock')
        self.assertEqual(report['adopted'], ['east'])
        self.assertEqual(report['held'], {'west': ['west-legacy-1']})
        scopes = self.portal.gear_registry.gear_snapshot().gear_rules['lift_envelope_alias_scopes']
        self.assertEqual(scopes, {'east': {'quarter lock': 'iso 25'}})
        east = self.perform(gear_query_value='quarter lock')
        self.assertEqual(east['release'], 2)
        self.assertEqual(east['items'][0]['terminal_yard'], 'qx-e25')
        self.assertTrue(east['rewrites'])
        west = self.perform(gear_query_value='quarter lock', options={'quay': 'west'})
        self.assertEqual(west['items'][0]['terminal_yard'], 'qx-w20')
        self.assertFalse(west['rewrites'])

    def test_unscoped_handover_query_is_flagged_ambiguous(self):
        self.portal.lexicon.commit(commit())
        body = {'query': 'quarter lock', 'at': T, 'options': {'minimum': 24}}
        with self.assertRaises(Rejected) as fault:
            self.portal.search(body, self.reader)
        self.assertEqual(fault.exception.code, 'ambiguous-alias')
        explicit = self.portal.search(body | {'options': {'minimum': 24, 'quay': 'east'}}, self.reader)
        self.assertEqual(explicit['items'][0]['terminal_yard'], 'qx-e25')

    def test_stale_ruling_cannot_be_published(self):
        self.portal.gear_registry.publish(self.sample['incident'])
        with self.assertRaises(Rejected) as fault:
            self.portal.lexicon.commit(commit())
        self.assertEqual(fault.exception.code, 'stale-ruling')
        self.assertEqual(fault.exception.status, 409)
        self.assertEqual(self.portal.health()['release'], 2)

    def test_commit_replay_is_idempotent(self):
        first = self.portal.lexicon.commit(commit())
        self.assertEqual(self.portal.lexicon.commit(commit()), first)
        self.assertEqual(self.portal.health()['release'], 2)

    def test_all_held_ruling_has_nothing_to_launch(self):
        flips = batch(operation_id='lexicon-flip-all', orders=[
            {'reference': 'east-shift-1', 'query': 'quarter lock', 'at': T,
             'options': {'quay': 'east', 'minimum': 24}, 'accepted': 'qx-e40'},
            {'reference': 'west-legacy-1', 'query': 'quarter lock', 'at': T,
             'options': {'quay': 'west', 'minimum': 24}, 'accepted': 'qx-w20'},
        ])
        ruling = self.portal.lexicon.rehearse(flips)
        self.assertEqual(ruling['adopt'], [])
        self.assertEqual(sorted(ruling['hold']), ['east', 'west'])
        with self.assertRaises(Rejected) as fault:
            self.portal.lexicon.commit(commit(ruling='lexicon-flip-all', operation='launch-flip-all'))
        self.assertEqual(fault.exception.code, 'nothing-to-launch')
        self.assertEqual(self.portal.health()['release'], 1)

    def test_unknown_ruling_rejected(self):
        for action in (self.portal.lexicon.commit, self.portal.lexicon.cancel):
            with self.assertRaises(Rejected) as fault:
                action({'ruling': 'no-such-ruling', 'operation_id': 'probe-1'})
            self.assertEqual(fault.exception.code, 'unknown-ruling')
            self.assertEqual(fault.exception.status, 404)


class TestLexiconCancellation(CatalogCase):

    def setUp(self):
        super().setUp()
        self.portal.lexicon.rehearse(batch())

    def test_aborted_ruling_cannot_be_committed_and_live_keeps_old_dictionary(self):
        report = self.portal.lexicon.cancel(cancel())
        self.assertEqual(report['status'], 'aborted')
        self.assertEqual(report['release'], 1)
        with self.assertRaises(Rejected) as fault:
            self.portal.lexicon.commit(commit())
        self.assertEqual(fault.exception.code, 'ruling-closed')
        self.assertEqual(self.portal.health()['release'], 1)
        lookup = self.perform(gear_query_value='quarter lock')
        self.assertEqual(lookup['release'], 1)
        self.assertFalse(lookup['rewrites'])

    def test_cancel_replay_is_idempotent(self):
        first = self.portal.lexicon.cancel(cancel())
        self.assertEqual(self.portal.lexicon.cancel(cancel()), first)
        repeat = self.portal.lexicon.cancel(cancel(operation='stop-quarter-lock-2'))
        self.assertEqual(repeat['status'], 'aborted')
        self.assertEqual(repeat['release'], 1)

    def test_committed_ruling_cannot_be_cancelled(self):
        self.portal.lexicon.commit(commit())
        with self.assertRaises(Rejected) as fault:
            self.portal.lexicon.cancel(cancel())
        self.assertEqual(fault.exception.code, 'ruling-closed')
        self.assertEqual(self.portal.health()['release'], 2)

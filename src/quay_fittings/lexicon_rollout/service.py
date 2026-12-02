from dataclasses import replace

from ..contracts import Rejected, decode, encode, identifier, object_value
from ..equipment_editions.contracts import IsoSpareAmendment, gear_fingerprint
from ..equipment_editions.index_storage import latest_gear_release, load_gear_release
from ..equipment_editions.service import check_gear_base, replay_command
from ..fitter_vocabulary.contracts import review_areas
from ..fitter_vocabulary.formulation import dictionary, divergent, scoped_dictionary
from ..fitter_vocabulary.service import review_certify_dictionary
from .contracts import LexiconBatch

OPEN, COMMITTED, ABORTED = 'open', 'committed', 'aborted'


def top_of(receipt):
    items = receipt.get('items', ())
    return items[0]['terminal_yard'] if items else None


def divergent_report(rules):
    areas = review_areas(rules)
    layers = {area: scoped_dictionary(rules, area) for area in areas} or {'global': dictionary(rules)}
    report = {}
    for phrase in sorted(divergent(rules)):
        report[' '.join(phrase)] = {name: (' '.join(layer[phrase]) if phrase in layer else None)
                                    for name, layer in layers.items()}
    return report


class LexiconRollout:
    """Rehearse a batch of aliases against accepted on-site orders, then launch per quay."""

    def __init__(self, register, evaluate):
        self.register = register
        self.evaluate = evaluate

    def rehearse(self, gear_request_body):
        batch = LexiconBatch.from_body(gear_request_body)
        command = gear_fingerprint(['rehearse-lexicon', gear_request_body])
        with self.register.chain.open_gear_transaction(append=True) as store:
            prior = store.execute('SELECT status,content FROM rehearsals WHERE operation=?', (batch.operation_id,)).fetchone()
            if prior is not None:
                stored = decode(prior[1])
                if stored['fingerprint'] != command:
                    raise Rejected('operation-id-in-use', 'The rehearsal token cannot be reused for another batch', 409)
                return stored['ruling'] | {'status': prior[0]}
            head = check_gear_base(store, batch.gear_version)
            ruling = self.judge(batch, load_gear_release(store, head, head))
            record = {'fingerprint': command, 'ruling': ruling}
            store.execute('INSERT INTO rehearsals VALUES (?,?,?,?)', (batch.operation_id, head, OPEN, encode(record)))
            return ruling

    def judge(self, batch, edition):
        rules = edition.gear_rules
        coverage = review_areas(rules)
        for order in batch.orders:
            if order.quay is not None and order.quay not in coverage:
                raise Rejected('unknown-area', f'{order.quay} is outside published coverage')
        candidate = self.candidate_edition(batch, edition, coverage)
        evidence, verdicts = {}, {}
        for order in (order for order in batch.orders if order.quay is not None):
            current, _ = self.top_on(order, edition)
            found, error = self.top_on(order, candidate)
            kept = error is None and found == order.accepted
            entry = {'quay': order.quay, 'accepted': order.accepted, 'current': current, 'candidate': found, 'kept': kept}
            if error is not None:
                entry['error'] = error
            evidence[order.reference] = entry
            verdicts.setdefault(order.quay, []).append((order.reference, kept))
        adopt, hold = [], {}
        for area in coverage:
            flips = [reference for reference, kept in verdicts.get(area, ()) if not kept]
            if flips:
                hold[area] = flips
            else:
                adopt.append(area)
        planned = self.planned_scopes(rules, batch, coverage, adopt)
        planned_rules = rules | {'lift_envelope_alias_scopes': planned}
        review_certify_dictionary(planned_rules)
        unscoped = self.unscoped_report(batch, replace(edition, gear_rules=planned_rules), coverage)
        return {'ruling': batch.operation_id, 'base': edition.gear_edition_id, 'status': OPEN, 'aliases': dict(batch.aliases),
                'adopt': adopt, 'hold': hold, 'orders': evidence, 'unscoped': unscoped,
                'divergent_aliases': divergent_report(planned_rules), 'scopes': planned}

    def candidate_edition(self, batch, edition, coverage):
        rules = edition.gear_rules
        scopes = {area: dict(entries) for area, entries in rules.get('lift_envelope_alias_scopes', {}).items()}
        for area in coverage:
            scopes[area] = scopes.get(area, {}) | batch.aliases
        candidate_rules = rules | {'lift_envelope_alias_scopes': scopes}
        review_certify_dictionary(candidate_rules)
        return replace(edition, gear_rules=candidate_rules)

    @staticmethod
    def planned_scopes(rules, batch, coverage, adopt):
        planned = {}
        existing = rules.get('lift_envelope_alias_scopes', {})
        for area in set(existing) | set(coverage):
            entries = dict(existing.get(area, {}))
            if area in adopt:
                entries |= batch.aliases
            if entries:
                planned[area] = entries
        return planned

    def unscoped_report(self, batch, planned_edition, coverage):
        report = []
        for order in (order for order in batch.orders if order.quay is None):
            tops, errors = {}, {}
            for area in coverage:
                found, error = self.top_on(order, planned_edition, quay=area)
                tops[area] = found
                if error is not None:
                    errors[area] = error
            entry = {'reference': order.reference, 'accepted': order.accepted, 'tops': tops,
                     'ambiguous': len({tops[area] for area in coverage}) > 1}
            if errors:
                entry['errors'] = errors
            report.append(entry)
        return report

    def top_on(self, order, edition, quay=None):
        try:
            return top_of(self.evaluate(order.body(quay), edition)), None
        except Rejected as exc:
            if exc.status >= 500:
                raise
            return None, exc.code

    def commit(self, gear_request_body):
        data = object_value(gear_request_body, 'commit')
        if data.keys() != {'ruling', 'operation_id'}:
            raise Rejected('invalid-commit', 'Select a ruling and supply an operation identifier')
        ruling_id = identifier(data['ruling'], 'ruling')
        operation = identifier(data['operation_id'], 'operation_id')
        command = gear_fingerprint(['publish-lexicon-ruling', gear_request_body])
        with self.register.chain.open_gear_transaction(append=True) as store:
            replayed = replay_command(store, operation, command)
            if replayed is not None:
                return replayed
            status, ruling = self.ruling_of(store, ruling_id)
            if status != OPEN:
                raise Rejected('ruling-closed', f'The ruling has already been {status}', 409)
            head = latest_gear_release(store)
            if ruling['base'] != head:
                raise Rejected('stale-ruling',
                               f'The ruling was rehearsed against publication {ruling["base"]} but the catalog is at {head}', 409)
            if not ruling['adopt']:
                raise Rejected('nothing-to-launch', 'The ruling adopted no quay', 409)
            entry = IsoSpareAmendment(ruling['base'], operation, (), (), (), {'lift_envelope_alias_scopes': ruling['scopes']})
            metadata = {'ruling': ruling_id, 'adopted': ruling['adopt'], 'held': ruling['hold']}
            report = self.register.apply_amendment(store, entry, command, metadata)
            store.execute('UPDATE rehearsals SET status=? WHERE operation=?', (COMMITTED, ruling_id))
            return report

    def cancel(self, gear_request_body):
        data = object_value(gear_request_body, 'cancellation')
        if data.keys() != {'ruling', 'operation_id'}:
            raise Rejected('invalid-cancellation', 'Select a ruling and supply an operation identifier')
        ruling_id = identifier(data['ruling'], 'ruling')
        operation = identifier(data['operation_id'], 'operation_id')
        command = gear_fingerprint(['cancel-lexicon-ruling', gear_request_body])
        with self.register.chain.open_gear_transaction(append=True) as store:
            replayed = replay_command(store, operation, command)
            if replayed is not None:
                return replayed
            status, _ = self.ruling_of(store, ruling_id)
            if status == COMMITTED:
                raise Rejected('ruling-closed', 'The ruling has already been committed', 409)
            report = {'ruling': ruling_id, 'status': ABORTED, 'release': latest_gear_release(store)}
            if status == OPEN:
                store.execute('UPDATE rehearsals SET status=? WHERE operation=?', (ABORTED, ruling_id))
            store.execute('INSERT INTO applied VALUES (?,?,?)', (operation, command, encode(report)))
            return report

    @staticmethod
    def ruling_of(store, ruling_id):
        row = store.execute('SELECT status,content FROM rehearsals WHERE operation=?', (ruling_id,)).fetchone()
        if row is None:
            raise Rejected('unknown-ruling', 'No rehearsal matches the requested ruling', 404)
        return row[0], decode(row[1])['ruling']

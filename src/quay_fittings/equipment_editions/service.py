from ..contracts import Rejected, decode, encode, identifier, integer, object_value
from .contracts import IsoSpareAmendment, gear_fingerprint
from .index_storage import ChainDB, update_iso_spare_records, load_gear_release, load_gear_policy, latest_gear_release


def replay_command(db, key, gear_payload):
    gear_stored = db.execute('SELECT content,event FROM applied WHERE operation=?', (key,)).fetchone()
    if gear_stored is not None:
        if gear_stored[0] != gear_payload:
            raise Rejected('operation-id-in-use', 'The publication token cannot be reused for another command', 409)
        return decode(gear_stored[1])
    return None


def branch_gear_release(db, current_gear, parent, command, gear_token, metadata, rules):
    gear_release = current_gear + 1
    db.execute('INSERT INTO releases VALUES (?,?,?)', (gear_release, parent, encode(rules)))
    report = {'revision': gear_release, 'parent': parent, **metadata}
    db.execute('INSERT INTO applied VALUES (?,?,?)', (gear_token, command, encode(report)))
    return report


def check_gear_base(db, gear_observed):
    current_gear = latest_gear_release(db)
    if gear_observed != current_gear:
        raise Rejected('stale-base', f'Compare against publication {current_gear} before updating', 409)
    return current_gear


class IsoSpareRegister:
    def __init__(self, path, gear_tokenizer, *, retire_iso_spare_withdrawals=False, validate=None):
        self.chain = ChainDB(path)
        self.compile_terms = gear_tokenizer
        self.permanent = retire_iso_spare_withdrawals
        self.validate = validate

    def current_gear(self):
        with self.chain.open_gear_transaction() as store:
            return latest_gear_release(store)

    def gear_snapshot(self, gear_edition_id=None):
        with self.chain.open_gear_transaction() as store:
            latest = latest_gear_release(store)
            gear_requested = latest if gear_edition_id is None else gear_edition_id
            return load_gear_release(store, gear_requested, latest)

    def publish(self, gear_request_body):
        gear_entry = IsoSpareAmendment.from_body(gear_request_body)
        command = gear_fingerprint(['append-delta', gear_request_body])
        with self.chain.open_gear_transaction(append=True) as store:
            return self.apply_amendment(store, gear_entry, command)

    def apply_amendment(self, store, gear_entry, command, metadata=None):
        replayed = replay_command(store, gear_entry.operation_id, command)
        if replayed is not None:
            return replayed
        current_gear = check_gear_base(store, gear_entry.gear_version)
        for entity in gear_entry.upserts:
            if store.execute('SELECT blocked_at FROM blocked_objects WHERE object_key=?', (entity['id'],)).fetchone():
                raise Rejected('record-revoked', 'The identifier was permanently withdrawn', 409)
        effective = load_gear_policy(store, current_gear) | gear_entry.gear_rules
        if self.validate is not None:
            self.validate(effective)
        removed = gear_entry.withdrawals + gear_entry.revocations
        gear_blocked = removed if self.permanent else gear_entry.revocations
        metrics = {'upserted': len(gear_entry.upserts), 'withdrawn': len(gear_entry.withdrawals),
                   'retired': len(gear_blocked)} | (metadata or {})
        gear_record = branch_gear_release(store, current_gear, current_gear, command, gear_entry.operation_id, metrics, effective)
        update_iso_spare_records(store, gear_record['revision'], gear_entry.upserts, removed, gear_blocked, self.compile_terms)
        return gear_record

    def rollback(self, gear_request_body):
        transfer = object_value(gear_request_body, 'rollback')
        if transfer.keys() != {'base', 'operation_id', 'to'}:
            raise Rejected('invalid-rollback', 'Select a target revision and supply the source revision')
        gear_token = identifier(transfer['operation_id'], 'operation_id')
        gear_requested = integer(transfer['to'], 'to', 1)
        base = integer(transfer['base'], 'base')
        command = gear_fingerprint(['switch-ancestor', gear_request_body])
        with self.chain.open_gear_transaction(append=True) as store:
            already = replay_command(store, gear_token, command)
            if already is not None:
                return already
            gear_head = check_gear_base(store, base)
            if gear_requested >= gear_head:
                raise Rejected('invalid-rollback', 'A revision can only be restored from an earlier publication')
            return branch_gear_release(store, gear_head, gear_requested, command, gear_token, {'rollback_from': gear_head}, load_gear_policy(store, gear_requested))

    def decide(self, lift_envelope, gear_request_body, evaluate_gear):
        gear_payload = gear_fingerprint(gear_request_body)
        reader = lift_envelope.actor.owner_key
        with self.chain.open_gear_transaction(append=True) as store:
            gear_head = latest_gear_release(store)
            if not gear_head:
                raise Rejected('catalog-empty', 'No changes have been published yet', 503)
            gear_version = gear_head if lift_envelope.gear_edition_id is None else lift_envelope.gear_edition_id
            former = store.execute('SELECT principal,content,evaluated_head,statement FROM issued WHERE request=?',
                                   (lift_envelope.gear_token,)).fetchone()
            if former is not None:
                if former[:3] != (reader, gear_payload, gear_head):
                    raise Rejected('decision-id-in-use', 'The prior decision has different inputs or a different head', 409)
                return decode(former[3])
            parent = None
            if lift_envelope.previous is not None:
                previous = store.execute('SELECT statement FROM issued WHERE request=? AND principal=?',
                                         (lift_envelope.previous, reader)).fetchone()
                parent = decode(previous[0]) if previous else None
            statement = evaluate_gear(load_gear_release(store, gear_version, gear_head), None, parent)
            store.execute('INSERT INTO issued VALUES (?,?,?,?,?)', (lift_envelope.gear_token, reader, gear_payload, gear_head, encode(statement)))
        return statement

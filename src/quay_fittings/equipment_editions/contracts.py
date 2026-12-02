from dataclasses import dataclass
from hashlib import sha256

from ..contracts import Rejected, encode, identifier, integer, object_value, words


@dataclass(frozen=True)
class IsoSpareAmendment:
    gear_version: int
    operation_id: str
    upserts: tuple[dict, ...]
    withdrawals: tuple[str, ...]
    revocations: tuple[str, ...]
    gear_rules: dict

    @classmethod
    def from_body(cls, gear_request_body):
        gear_request_body = object_value(gear_request_body, 'publication')
        unknown = gear_request_body.keys() - {'base', 'operation_id', 'upsert', 'remove', 'ban', 'settings'}
        if unknown:
            raise Rejected('unknown-fields', 'unsupported publication fields: ' + ', '.join(sorted(unknown)))
        iso_spare_records = gear_request_body.get('upsert', [])
        if not isinstance(iso_spare_records, list) or len(iso_spare_records) > 3000:
            raise Rejected('invalid-rows', 'upsert must be a list of at most 3000 records')
        if any(not isinstance(iso_spare, dict) for iso_spare in iso_spare_records):
            raise Rejected('invalid-rows', 'each row must be an object')
        gear_options = tuple(identifier(iso_spare.get('id'), 'id') for iso_spare in iso_spare_records)
        withdrawn = tuple(identifier(key, 'remove') for key in words(gear_request_body.get('remove', []), 'remove'))
        banned = tuple(identifier(key, 'ban') for key in words(gear_request_body.get('ban', []), 'ban'))
        all_ids = (*gear_options, *withdrawn, *banned)
        if len(all_ids) != len(set(all_ids)):
            raise Rejected('overlapping-publication', 'an identifier may appear only once in an amendment')
        gear_rules = object_value(gear_request_body.get('settings', {}), 'settings')
        if not all_ids and not gear_rules:
            raise Rejected('empty-publication', 'an amendment requires at least one change')
        if any(key.startswith('_') for key in gear_rules):
            raise Rejected('invalid-settings', 'internal settings are reserved')
        for iso_spare in iso_spare_records:
            if any(key.startswith('_') for key in iso_spare):
                raise Rejected('invalid-rows', 'internal row fields are reserved')
        return cls(integer(gear_request_body.get('base'), 'base'), identifier(gear_request_body.get('operation_id'), 'operation_id'),
                   tuple(iso_spare_records), withdrawn, banned, gear_rules)


def gear_fingerprint(value):
    return sha256(encode(value).encode()).hexdigest()

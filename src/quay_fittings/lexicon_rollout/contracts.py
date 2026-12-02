from dataclasses import dataclass

from ..contracts import Rejected, identifier, integer, object_value


@dataclass(frozen=True)
class LexiconOrder:
    reference: str
    query: str
    gear_as_of: int
    options: dict
    accepted: str

    @classmethod
    def from_body(cls, gear_request_body, position):
        data = object_value(gear_request_body, 'order')
        unknown = data.keys() - {'reference', 'query', 'at', 'options', 'accepted'}
        if unknown:
            raise Rejected('unknown-fields', 'unsupported order fields: ' + ', '.join(sorted(unknown)))
        reference = identifier(data.get('reference', f'order-{position}'), 'reference')
        query = data.get('query', '')
        if not isinstance(query, str) or not query.strip() or len(query) > 400:
            raise Rejected('invalid-query', 'order query must contain between 1 and 400 characters')
        options = object_value(data.get('options', {}), 'options')
        quay = options.get('quay')
        if quay is not None and (not isinstance(quay, str) or not quay.strip() or len(quay.strip()) > 64):
            raise Rejected('invalid-area', 'order quay must be a short string')
        return cls(reference, query, integer(data.get('at'), 'at'), options, identifier(data.get('accepted'), 'accepted'))

    @property
    def quay(self):
        named = self.options.get('quay')
        return named.strip().casefold() if isinstance(named, str) and named.strip() else None

    def body(self, quay=None):
        options = dict(self.options)
        if quay is not None:
            options['quay'] = quay
        return {'query': self.query, 'at': self.gear_as_of, 'options': options}


@dataclass(frozen=True)
class LexiconBatch:
    gear_version: int
    operation_id: str
    aliases: dict
    orders: tuple[LexiconOrder, ...]

    @classmethod
    def from_body(cls, gear_request_body):
        data = object_value(gear_request_body, 'lexicon batch')
        unknown = data.keys() - {'base', 'operation_id', 'aliases', 'orders'}
        if unknown:
            raise Rejected('unknown-fields', 'unsupported batch fields: ' + ', '.join(sorted(unknown)))
        aliases = object_value(data.get('aliases'), 'aliases')
        if not aliases or len(aliases) > 200 or any(not isinstance(source, str) or not isinstance(target, str)
                                                    for source, target in aliases.items()):
            raise Rejected('invalid-aliases', 'aliases must be a nonempty map of shorthand to expansion')
        raw_orders = data.get('orders')
        if not isinstance(raw_orders, list) or not 1 <= len(raw_orders) <= 200:
            raise Rejected('invalid-orders', 'orders must list between 1 and 200 accepted lookups')
        orders = tuple(LexiconOrder.from_body(raw, position) for position, raw in enumerate(raw_orders, 1))
        if len({order.reference for order in orders}) != len(orders):
            raise Rejected('duplicate-order', 'order references must be distinct')
        return cls(integer(data.get('base'), 'base'), identifier(data.get('operation_id'), 'operation_id'),
                   dict(aliases), orders)

from dataclasses import dataclass
from collections import Counter
import math
import re
import unicodedata

from ..contracts import IsoSpareMatch, Rejected

INDEXABLE = ('fitting_name', 'iso_spare_terms', 'iso_spare_facets', 'text', 'channel')


def gear_terms(text):
    gear_tokens = unicodedata.normalize('NFKC', text).casefold()
    return tuple(re.findall(r"[^\W_]+(?:[-’'./][^\W_]+)*", gear_tokens))


def index_iso_spare(raw):
    counter = Counter()
    for field in INDEXABLE:
        value = raw.get(field, '')
        if isinstance(value, str) and len(value) <= 16_000:
            counter.update(gear_terms(value))
        elif isinstance(value, list) and len(value) <= 100:
            for phrase in value:
                if isinstance(phrase, str) and len(phrase) <= 240:
                    counter.update(gear_terms(phrase))
    return counter


@dataclass(frozen=True)
class IsoSpareRecall:
    gear_matches: tuple[IsoSpareMatch, ...]
    indexed: int
    malformed: int


@dataclass(frozen=True)
class IsoSpareIndex:
    iso_spare_records: dict[str, dict]
    gear_terms: dict[str, dict[str, int]]
    lengths: dict[str, int]
    bad: int

    @classmethod
    def gear_scope(cls, iso_spare_records, postings):
        valid = {iso_spare['id']: iso_spare for iso_spare in iso_spare_records if isinstance(iso_spare.get('fitting_name'), str) and iso_spare['fitting_name'].strip()}
        masked = {}
        lengths = dict.fromkeys(valid, 0)
        for word, frequency in postings.items():
            gear_visible = {key: count for key, count in frequency.items() if key in valid}
            if gear_visible:
                masked[word] = gear_visible
                for key, count in gear_visible.items():
                    lengths[key] += count
        return cls(valid, masked, lengths, len(iso_spare_records) - len(valid))


def permitted_sources(iso_spare_records, gear_criteria, gear_rules):
    gear_requested = gear_criteria.lift_envelope.options.get('iso_spare_sources')
    known = gear_rules.get('iso_spare_sources')
    if known is not None and (not isinstance(known, list) or any(not isinstance(value, str) for value in known)):
        raise Rejected('invalid-sources', 'published sources must be a list of names')
    if gear_requested is not None and (not isinstance(gear_requested, list) or any(not isinstance(value, str) for value in gear_requested)):
        raise Rejected('invalid-sources', 'sources must be a list of names')
    if gear_requested is not None and known is not None and not set(gear_requested) <= set(known):
        raise Rejected('unregistered-source', 'requested source is outside the catalog')
    if gear_requested is None:
        return iso_spare_records
    selected = set(gear_requested)
    return tuple(iso_spare for iso_spare in iso_spare_records if iso_spare.get('iso_spare_publisher', 'operations') in selected)


def checked_gear_matches(collected):
    seen = set()
    for match in collected:
        if match.key in seen:
            raise Rejected('duplicate-candidate', 'multiple recall results used the same key', 500)
        if not math.isfinite(match.gear_score) or match.gear_score < 0:
            raise Rejected('invalid-candidate-score', 'recall produced an invalid score', 500)
        seen.add(match.key)
        yield match

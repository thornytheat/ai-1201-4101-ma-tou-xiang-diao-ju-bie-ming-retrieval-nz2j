from collections import defaultdict
from math import log1p

from ..contracts import IsoSpareMatch, Rejected, finite, words
from .contracts import gear_terms


def cap(rules):
    value = rules.get('recall_limit', 100)
    if type(value) is not int or not 1 <= value <= 300:
        raise Rejected('invalid-recall-limit', 'recall_limit must be between 1 and 300')
    return value


def ordered(values):
    return sorted(values, key=lambda gear_option: (-gear_option.gear_score, gear_option.key))


def minimum_coverage(size, rules):
    ratio = finite(rules.get('minimum_coverage', 0.45), 'minimum_coverage', 0.01, 1.0)
    return max(1, int(size * ratio + 0.99999999))


def gear_phrase_exclusions(gear_query, candidate_words):
    raw = gear_query.lift_envelope.options.get('exclude_terms', [])
    gear_blocked = {word for phrase in words(raw, 'exclude_terms') for word in gear_terms(phrase)}
    return bool(gear_blocked & set(candidate_words))


def lexical_scores(gear_query_value, gear_index, gear_rules):
    if not gear_index.iso_spare_records:
        return {}
    total = len(gear_index.iso_spare_records)
    mean = max(1, sum(gear_index.lengths.values()) / total)
    gear_matches = defaultdict(dict)
    for word in gear_query_value:
        occurrences = gear_index.gear_terms.get(word, {})
        if not occurrences:
            continue
        idf = log1p((total - len(occurrences) + 0.5) / (len(occurrences) + 0.5))
        for key, count in occurrences.items():
            normalization = 1.2 * (0.25 + 0.75 * gear_index.lengths[key] / mean)
            gear_matches[key][word] = idf * count * 2.2 / (count + normalization)
    needed = minimum_coverage(len(gear_query_value), gear_rules)
    return {key: sum(values.values()) for key, values in gear_matches.items() if len(values) >= needed}


def reciprocal(lanes, smoothing):
    combined = defaultdict(list)
    for name, gear_matches in lanes.items():
        for select_gear_matches, gear_match in enumerate(ordered(gear_matches), 1):
            combined[gear_match.key].append((name, 1 / (smoothing + select_gear_matches)))
    return combined


def find_iso_spares(gear_query, gear_index, gear_rules):
    lexical = lexical_scores(gear_query.gear_terms, gear_index, gear_rules)
    intent = set(gear_query.gear_terms) | set(gear_query.required)
    channels = []
    for key, iso_spare in gear_index.iso_spare_records.items():
        facets = iso_spare.get('iso_spare_facets', [])
        if not isinstance(facets, list) or not all(isinstance(tag, str) for tag in facets):
            continue
        labels = set(word for tag in facets for word in gear_terms(tag))
        intersection = labels & intent
        if intersection:
            channels.append(IsoSpareMatch(iso_spare, 1000 * len(intersection) / len(labels | intent), ('facet',)))
    keyword = [IsoSpareMatch(gear_index.iso_spare_records[key], gear_score, ('text',)) for key, gear_score in lexical.items()]
    smoothing = finite(gear_rules.get('fusion_smoothing', 12), 'fusion_smoothing', 1, 60)
    votes = reciprocal({'text': keyword, 'facet': channels}, smoothing)
    return ordered(IsoSpareMatch(gear_index.iso_spare_records[key], sum(weight for _, weight in sources),
                       tuple(name for name, _ in sources)) for key, sources in votes.items())


def iso_spare_sources(iso_spare_records, request, rules):
    choices = request.options.get('spreader_series_filter', [])
    if not isinstance(choices, list) or any(not isinstance(value, str) for value in choices):
        raise Rejected('invalid-gear-origin', 'origin selection must be a list of codes')
    stations = rules.get('plan_lift_stations', [])
    permitted = rules.get('plan_lift_sources', [])
    if not isinstance(stations, list) or not isinstance(permitted, list):
        raise Rejected('invalid-gear-provenance', 'publication must register its sources')
    if choices and not set(choices) <= set(stations):
        raise Rejected('unregistered-gear-origin', 'the selected origin is outside current coverage')
    if not choices and not permitted:
        return iso_spare_records
    return tuple(item for item in iso_spare_records
                 if (not choices or item.get('spreader_series') in choices)
                 and (not permitted or item.get('quay_stock_cert') in permitted))



def gear_field_presence(records, input):
    gear_requested = input.options.get('gear_required_fields', [])
    if not isinstance(gear_requested, list) or len(gear_requested) > 8 or any(not isinstance(key, str) for key in gear_requested):
        raise Rejected('invalid-required-fields', 'required_fields needs up to eight names')
    required = frozenset(gear_requested)
    if not required:
        return records
    supported = frozenset(('design_load_tonnes', 'transverse_clearance_mm', 'safety_margin_pct', 'downtime_minutes'))
    if not required <= supported:
        raise Rejected('invalid-required-fields', 'only known operational fields can be required')
    return tuple(iso_spare for iso_spare in records if all(iso_spare.get(key) is not None for key in required))

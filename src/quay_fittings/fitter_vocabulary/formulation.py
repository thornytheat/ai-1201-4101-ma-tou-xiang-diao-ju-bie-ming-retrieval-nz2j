import re
import unicodedata

from ..contracts import Rejected
from .contracts import Token

_WORD = re.compile(r"[^\W_]+(?:[\u0300-\u036f]+|[-’'./][^\W_]+)*", re.UNICODE)


def fold(value):
    return unicodedata.normalize('NFKC', value).casefold()


def lex(text):
    return tuple(Token(fold(match.group()), match.start(), match.end())
                 for match in _WORD.finditer(text))


def gear_tokens(text):
    return tuple(gear_token.text for gear_token in lex(text))


def gear_span(tokens, original, selected, replacement):
    left, right = tokens[0].start, tokens[-1].end
    return {'span': [left, right], 'before': original[left:right],
            'after': ' '.join(replacement), 'rule': selected}


def dictionary(gear_rules):
    entries = gear_rules.get('lift_envelope_aliases', {})
    if not isinstance(entries, dict) or len(entries) > 1000:
        raise Rejected('invalid-dictionary', 'aliases must be a bounded map')
    gear_cleaned_aliases = {}
    for source, gear_target in entries.items():
        if not isinstance(gear_target, str) or len(source) > 120 or len(gear_target) > 120:
            raise Rejected('invalid-dictionary', 'each alias and expansion must be short text')
        original, replacement = gear_tokens(source), gear_tokens(gear_target)
        if not original or not replacement or (original in gear_cleaned_aliases and gear_cleaned_aliases[original] != replacement):
            raise Rejected('invalid-dictionary', 'normalized alias keys must be nonempty and unambiguous')
        if any(any(ch.isdigit() for ch in word) for word in original) and not set(original) <= set(replacement):
            raise Rejected('protected-model-code', 'numeric identifiers must be preserved by alias expansion')
        gear_cleaned_aliases[original] = replacement
    return gear_cleaned_aliases


def expand(text, gear_dictionary):
    tokens = lex(text)
    gear_terms = tuple(gear_token.text for gear_token in tokens)
    gear_maximum_terms = max(map(len, gear_dictionary), default=0)
    gear_result, gear_changes = [], []
    offset = 0
    while offset < len(tokens):
        for gear_width in range(min(gear_maximum_terms, len(tokens) - offset), 0, -1):
            phrase = gear_terms[offset:offset + gear_width]
            if phrase in gear_dictionary:
                expansion = gear_dictionary[phrase]
                gear_result.extend(expansion)
                gear_changes.append(gear_span(tokens[offset:offset + gear_width], text, 'published-alias', expansion))
                offset += gear_width
                break
        else:
            gear_result.append(gear_terms[offset])
            offset += 1
    return tuple(gear_result), gear_changes


def exact_limits(text, gear_terms, markers):
    tokens = lex(text)
    query_model = {gear_token.text for gear_token in tokens if any(char.isdigit() for char in gear_token.text)}
    if not query_model <= set(gear_terms):
        raise Rejected('model-not-preserved', 'query rewriting lost a model identifier')
    groups = {fold(value) for value in markers}
    if groups and len(query_model & groups) > 1:
        raise Rejected('ambiguous-model', 'choose a single requested model')
    return query_model


def apply(gear_draft, lift_envelope, gear_rules):
    gear_draft.gear_terms, gear_draft.gear_changes = expand(gear_draft.text, dictionary(gear_rules))
    protected = set(gear_tokens(gear_draft.text)) & set(gear_rules.get('protected_terms', []))
    if protected - set(gear_draft.gear_terms):
        raise Rejected('protected-token', 'a required model or scope marker would disappear')
    if not gear_draft.gear_changes and gear_rules.get('alias_only') is True:
        known = {word for phrase in dictionary(gear_rules).values() for word in phrase}
        if not set(gear_draft.gear_terms) & known:
            gear_draft.write_swap_docket = 'unregistered-alias'
    exact_limits(gear_draft.text, gear_draft.gear_terms, gear_rules.get('exclusive_models', []))

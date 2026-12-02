from .contracts import IsoSpareRecall, IsoSpareIndex, checked_gear_matches, index_iso_spare as index_iso_spare, permitted_sources
from .matching import gear_field_presence, cap, find_iso_spares, iso_spare_sources


def retrieve_iso_spares(gear_criteria, gear_edition, visible_iso_spares):
    gear_scope = permitted_sources(visible_iso_spares, gear_criteria, gear_edition.gear_rules)
    gear_options = iso_spare_sources(gear_scope, gear_criteria.lift_envelope, gear_edition.gear_rules)
    gear_index = IsoSpareIndex.gear_scope(gear_field_presence(gear_options, gear_criteria.lift_envelope), gear_edition.postings)
    if gear_criteria.write_swap_docket:
        return IsoSpareRecall((), len(gear_index.iso_spare_records), gear_index.bad)
    gear_options = find_iso_spares(gear_criteria, gear_index, gear_edition.gear_rules)
    gear_verified = tuple(checked_gear_matches(gear_options))
    return IsoSpareRecall(gear_verified[:cap(gear_edition.gear_rules)], len(gear_index.iso_spare_records), gear_index.bad)

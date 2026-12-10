"""Per-origin ranks: where each origin sits among the origins of its species that
carry the same measurement. bin/build_origin_ranks.py is the command line; the values
stage calls apply_ranks() in the same pass that writes the values, so a rebuild can
never leave a rank belonging to a previous release's values. The two rules (the
population, and the direction of rank 1) are documented in RANK_DOC below and in
release.json.
"""
from __future__ import annotations

import sys
from bisect import bisect_left, bisect_right

MEASUREMENTS = (
    ('okseq_activity_oem', 'okseq_activity', 'high'),
    ('median_replication_time_composite_min', 'replication_time', 'low'),
)
SUFFIXES = ('rank', 'rank_of', 'percentile')

RANK_DOC = {
    'description': 'Where this origin sits among the origins that carry the same '
                   'measurement. Derived from the value columns by '
                   'bin/build_origin_ranks.py; no new measurement is involved.',
    'population': 'Origins OF THE SAME SPECIES that carry a value for that measurement, '
                  'which is fewer than the origins in the release. An origin the assay '
                  'did not resolve is NOT ranked last - it is not ranked at all, and its '
                  'rank columns are empty.',
    'direction': 'Rank 1 is the highest firing efficiency, and the earliest replication '
                 'time. Ties share the better rank, so two origins at rank 4 are '
                 'followed by rank 6.',
    'columns': {
        'okseq_activity_rank': 'Rank by firing efficiency, 1 = most efficient.',
        'okseq_activity_rank_of': 'Size of the population that rank is out of.',
        'okseq_activity_percentile': 'That rank as a percentage of the population, rounded '
                                     'up to a whole percent: 13 means this origin is among '
                                     'the top 13% for firing efficiency.',
        'replication_time_rank': 'Rank by median replication time, 1 = earliest.',
        'replication_time_rank_of': 'Size of the population that rank is out of.',
        'replication_time_percentile': 'That rank as a percentage of the population, '
                                       'rounded up to a whole percent: 13 means this '
                                       'origin is among the earliest 13%.',
    },
}


def rank_columns() -> list[str]:
    return [f'{prefix}_{s}' for _, prefix, _ in MEASUREMENTS for s in SUFFIXES]


def apply_ranks(header: list[str], rows: list[dict[str, str]]) -> dict[str, dict[str, int]]:
    """Fill the rank columns in `rows`, extending `header` where needed.

    Returns the population size per measurement per species, which the caller
    publishes so a reader does not have to count the rows to learn it.
    """
    counts: dict[str, dict[str, int]] = {}
    for value_col, prefix, better in MEASUREMENTS:
        if value_col not in header:
            sys.exit(f'origins.tsv has no {value_col} column: '
                     'run bin/build_elements.py before this step')
        for suffix in SUFFIXES:
            if f'{prefix}_{suffix}' not in header:
                header.append(f'{prefix}_{suffix}')

        population: dict[str, list[tuple[float, dict[str, str]]]] = {}
        for row in rows:
            for suffix in SUFFIXES:
                row[f'{prefix}_{suffix}'] = ''
            raw = (row.get(value_col) or '').strip()
            if raw == '':
                continue
            population.setdefault(row.get('species', ''), []).append((float(raw), row))

        counts[prefix] = {}
        for species, members in sorted(population.items()):
            n = len(members)
            counts[prefix][species] = n
            ordered = sorted(v for v, _ in members)
            for value, row in members:
                # Competition ranking: one more than the number of origins strictly
                # ahead of this one, so ties share a rank and the count of origins
                # ahead stays true whichever way the measurement reads.
                ahead = n - bisect_right(ordered, value) if better == 'high' \
                    else bisect_left(ordered, value)
                rank = ahead + 1
                row[f'{prefix}_rank'] = str(rank)
                row[f'{prefix}_rank_of'] = str(n)
                # Rounded UP, so the best origin of 283 reads "top 1%" rather than
                # "top 0%", and no origin is ever reported better than it is.
                row[f'{prefix}_percentile'] = str(-(-100 * rank // n))
    return counts


def document(release: dict, counts: dict[str, dict[str, int]]) -> None:
    """Record the rank columns and their populations in release.json."""
    block = dict(RANK_DOC)
    block['population_sizes'] = {p: dict(sorted(c.items())) for p, c in sorted(counts.items())}
    release.setdefault('per_origin_values', {})['ranks'] = block

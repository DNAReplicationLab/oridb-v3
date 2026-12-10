"""Stage 7: the per-origin values, and their ranks.

Two values are read off modern call sets for each S. cerevisiae site: how often the
origin fires (Ok-seq OEM, McGuffee 2013) and when the DNA at it is replicated (median
replication time, Muller 2014). A site takes the value of the call the tier stage
assigned it, and carries no value when the matrix assigned it none: one pairing decides
both the tier and the value. An origin with no qualifying call has an EMPTY value,
never a zero. Ranks follow in the same pass (bin/oridb/ranks.py).
"""
from __future__ import annotations

import collections

from .. import ranks
from ..paths import ROOT
from ..registry import read_bed
from ..support import SITE_IMPRECISION_CAP_BP

# The two value datasets: registry id and call file. The value layer reads column 9 of
# the BED (raw OEM; Trep at the summit in minutes), which the tier does not use.
OKSEQ_DATASET, OKSEQ_CALLS = ('mcguffee2013_okseq',
                              'mcguffee2013_okseq_initiation_sites.bed')
TREP_DATASET, TREP_CALLS = 'muller2014_trep', 'muller2014_trep_peaks.bed'
CALLS_DIR = ROOT / 'docs'
VALUE_COLUMNS = ['okseq_activity_oem', 'okseq_call', 'okseq_distance_bp',
                 'median_replication_time_composite_min',
                 'replication_time_call', 'replication_time_distance_bp']


def run(ctx) -> None:
    origins, matrix = ctx.sites, ctx.matrix
    cerevisiae = [o for o in origins if o['assembly'] == 'sacCer3']
    score = {}
    for ds_id, filename in ((OKSEQ_DATASET, OKSEQ_CALLS), (TREP_DATASET, TREP_CALLS)):
        for call in read_bed(CALLS_DIR / filename):
            score[(ds_id, call['name'])] = call['value']
    assigned = {(m['accession'], m['dataset_id']): m
                for m in matrix if m['supported'] == 'yes'}
    tally = collections.Counter()
    for orow in origins:
        for ds_id, (vcol, ccol, dcol) in ((OKSEQ_DATASET, VALUE_COLUMNS[0:3]),
                                          (TREP_DATASET, VALUE_COLUMNS[3:6])):
            m = assigned.get((orow['accession'], ds_id))
            orow[vcol] = score.get((ds_id, m['call']), '') if m else ''
            orow[ccol] = m['call'] if m else ''
            orow[dcol] = m['distance_bp'] if m else ''
            tally[ds_id] += bool(orow[vcol])
    header = list(VALUE_COLUMNS)
    rank_counts = ranks.apply_ranks(header, origins)
    for measure, per_species in sorted(rank_counts.items()):
        for species, n in per_species.items():
            print(f'  ranked {n:5d} {species} origin(s) by {measure}')
    for ds_id, n in sorted(tally.items()):
        print(f'  {n:5d} origin(s) carry a value from {ds_id}')
    rel = ctx.release
    rel['per_origin_values'] = {
        'description': 'Two per-origin values read off modern genome-wide call sets: how '
                       'often an origin fires, and when the DNA at it is replicated. They '
                       'apply to Saccharomyces cerevisiae origins on sacCer3 only; S. pombe '
                       'rows carry no value.',
        'columns': {
            'okseq_activity_oem': {
                'meaning': 'Origin efficiency (OEM) of the Okazaki-fragment initiation zone '
                           'assigned to this origin: the fraction of cells in which the '
                           'origin fires.',
                'units': 'fraction of cells, 0 to 1',
                'caveat': 'Raw OEM; the deconvolution correction of the original paper is '
                          'not applied, so values near termination zones are under-estimates.',
            },
            'okseq_call': {'meaning': 'Identifier of the initiation zone the value came from.'},
            'okseq_distance_bp': {
                'meaning': 'Distance from the origin midpoint to that zone\'s derivative '
                           'peak, so a user can see how well supported the value is.'},
            'median_replication_time_composite_min': {
                'meaning': 'MEDIAN REPLICATION TIME at the timing peak assigned to this '
                           'origin - the time by which half the cells have replicated the '
                           'DNA there.',
                'units': 'minutes after release from alpha-factor arrest',
                'caveat': 'THIS IS NOT THE FIRING TIME of the origin. It is a composite of '
                          'the firing-time distribution of this origin and the '
                          'passive-replication-time distribution produced by forks from '
                          'neighbouring origins, and must be labelled as such wherever it '
                          'is shown.',
            },
            'replication_time_call': {'meaning': 'Identifier of the timing peak the value came from.'},
            'replication_time_distance_bp': {
                'meaning': 'Distance from the origin midpoint to the midpoint of that '
                           'timing peak.'},
        },
        'empty_is_not_zero': 'An origin with no qualifying call has an EMPTY value, never a '
                             'zero. Both are firing assays: no call means the origin was not '
                             'detected firing in that experiment, which is a real and '
                             'interesting state - it may be licensed but rarely activated - '
                             'and is not a measurement of zero activity or of a replication '
                             'time of zero.',
        'assignment_rule': {
            'summary': 'An origin takes the value of the call the tier assigned it, and '
                       'carries no value when the tier assigned it none. One pairing '
                       'decides both.',
            'distance': 'From the origin midpoint to the call\'s anchor point, which is the '
                        'same point against which that dataset\'s positional error was '
                        'measured in docs/study_resolution.csv: the derivative peak for an '
                        'Ok-seq initiation zone, and the midpoint of the 1-minute band for a '
                        'timing peak.',
            'tolerance': 'The dataset\'s support window plus the site\'s own half-width, '
                         'capped at %d bp - the same tolerance() the tier uses. The window '
                         'is the assay\'s positional error; the capped half-width is how '
                         'imprecisely OriDB v2 located the site. See '
                         'docs/history/site-definition-and-support.md.' % SITE_IMPRECISION_CAP_BP,
            'one_call_one_site': 'A call supplies the nearest site it supports and no other, '
                                 'so no value is attributed from a call that belongs to a '
                                 'neighbour. The site that lost it records which site holds '
                                 'it, and its page says so rather than reporting no call.',
            'why_not_a_stricter_rule': 'The value layer used to apply its own test - '
                                       'mutually nearest, within a flat per-assay cap - on '
                                       'the argument that attributing a number to a site is '
                                       'a stronger claim than saying a dataset supports it. '
                                       'That is true, but two rules produced two answers on '
                                       'one page and disagreed by 1 bp on every distance. '
                                       'Where both assigned a call they always assigned the '
                                       'same one (495 of 495 pairings), so the stricter rule '
                                       'was withdrawn in favour of publishing the call and '
                                       'the distance beside every value and letting a reader '
                                       'judge a soft attribution.',
            'documentation': 'public/methods.php (Firing efficiency and replication time); the derivation history is docs/history/origin_activity_timing.md',
        },
        'datasets': {
            'okseq': {
                'calls': 'docs/' + OKSEQ_CALLS,
                'n_calls': sum(1 for k in score if k[0] == OKSEQ_DATASET),
                'dataset_id': 'mcguffee2013-saccer3',
                'title': 'Okazaki-fragment sequencing (McGuffee, Smith & Whitehouse 2013), '
                         're-analysed on sacCer3',
                'pmid': '23562327',
                'doi': '10.1016/j.molcel.2013.03.004',
                'archive_series': ['GSE40696'],
                'hub_track': 'sacCer3/mcguffee2013/okseq.initiation_sites.bb',
                'call_definition': 'maxima of the derivative of fork directionality, OEM > 0.05',
            },
            'replication_time': {
                'calls': 'docs/' + TREP_CALLS,
                'n_calls': sum(1 for k in score if k[0] == TREP_DATASET),
                'dataset_id': 'muller2014-saccer3',
                'title': 'The dynamics of genome replication using deep sequencing '
                         '(Muller et al. 2014), reprocessed on sacCer3',
                'pmid': '24089142',
                'doi': '10.1093/nar/gkt878',
                'archive_series': ['GSE42243', 'GSE48212'],
                'hub_track': 'sacCer3/muller2014/syncseq.trep.bw',
                'call_definition': 'local minima of the smoothed sync-seq Trep profile; the '
                                   'called interval is the band within 1 minute of the trough',
            },
        },
        'counts': {
            'cerevisiae_origins': len(cerevisiae),
            'with_a_value': {'okseq': tally[OKSEQ_DATASET],
                             'replication_time': tally[TREP_DATASET]},
            'without_a_value': {
                # Split so that a blank can be read: a call the tier gave to a nearer
                # site is a different state from no call within tolerance at all, and
                # an origin page names the site that holds it in the first case.
                ds: {'held_by_a_nearer_site':
                         sum(1 for m in matrix if m['dataset_id'] == ds and m['held_by']),
                     'no_call_within_tolerance':
                         sum(1 for m in matrix if m['dataset_id'] == ds
                             and m['supported'] == 'no' and not m['held_by'])}
                for ds in (OKSEQ_DATASET, TREP_DATASET)},
        },
    }
    ranks.document(rel, rank_counts)

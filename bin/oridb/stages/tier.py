"""Stage 6: the evidence matrix, the tier, and the labels and flags of every row.

    Confirmed     a positive assay (ARS or 2D gel) is attached to this site under the
                  one-record-one-site rule (attach_evidence). Set there.
    Likely        no attached assay; the site has a licensing call (Foss 2024 MCM ChEC,
                  rank <= 500) and an assigned firing call (an Ok-seq peak).
    Dubious       no attached assay; one dataset only: an MCM locus with no Ok-seq peak,
                  or an Ok-seq-only site.
    v2 record: not supported by v3 data
                  a CLASS, not a tier: an OriDB v2 record that links to no v3 site,
                  kept with its accession; its v2 tier is history (v2_status).
    Not assessed  no dataset in the registry covers this species (S. pombe), so the
                  test cannot be applied. The blank records missing coverage.

`Unsupported` is no longer assigned to S. cerevisiae. It stays an accepted value of
the schema only for S. pombe and for tombstones of earlier releases.

Confirmed sites carry labels and flags and are never demoted (curator ruling, 21 Nov
and 10 Dec 2026):

  confirmed_qualifier  "chromosomal activity observed" (an assigned Ok-seq peak or a 2D
                       gel), or "plasmid assay only".
  flags                "contested": a positive ARS assay whose identical fragment was
                       re-tested negative; "weak assay only": every positive record is
                       a very weak ARS assay; "needs-curation": a one-to-many or
                       many-to-one v2 link, or a shared positive fragment.

The evidence matrix has one row per row of origins.tsv per dataset of its species. For
a counting dataset a call-built site is supported by its own calls (the best-ranked MCM
call; the Ok-seq peak whose value it carries), and any other row records the nearest
call and, when that call lies within its limit, the site that holds it: every counting
call belongs to exactly one site. A corroborating dataset (Reuter) is shown at every row
whose limit holds a call, and never counted. A context dataset (timing, ORC without
MCM) supports the nearest site only (bin/oridb/support.py), and is never counted.

This stage also compares the Confirmed cerevisiae intervals with SGD's ARS features
(reference/sgd_saccer3_ars_features.bed) for the known issue keyed sgd-coordinates.
"""
from __future__ import annotations

import collections

from ..paths import REFERENCE
from ..release import UNDER_REVIEW
from ..support import SITE_IMPRECISION_CAP_BP, nearest, resolve_shared_calls, tolerance
from .associate_v2 import NEEDS_CURATION, V2_CLASS

SGD_FEATURES = REFERENCE / 'sgd_saccer3_ars_features.bed'
DATASET_KEYS = ('dataset_id', 'study_pmid', 'species', 'measures', 'counts_towards_tier',
                'support_window_bp', 'rank_max', 'role', 'tier_use', 'independent_of_oridb',
                'label', 'citation', 'coverage_note')
MATRIX_COLUMNS = ['accession', 'dataset_id', 'measures', 'counts_towards_tier', 'supported',
                  'call', 'distance_bp', 'held_by', 'study_pmid']

# The tier vocabulary (schema/released_tables.json lists the same names).
TIERS = ('Confirmed', 'Likely', 'Dubious', V2_CLASS, 'Not assessed', 'Unsupported')
RESERVED_TIERS: tuple[str, ...] = ()
QUALIFIERS = ('chromosomal activity observed', 'plasmid assay only')
FLAGS = ('contested', 'weak assay only', NEEDS_CURATION)


def meets_likely(kinds: list[str]) -> bool:
    """The Likely rule over the `measures` of the counting datasets that support a site:
    a licensing call AND a firing call. The calibration uses this predicate."""
    return 'licensing' in kinds and 'firing' in kinds


def tier_of(row: dict, kinds: list[str], scored: bool) -> str:
    """One row's tier (or class) from its attached assays and its counting support."""
    if row['status'] == 'Confirmed':
        return 'Confirmed'
    if not scored:
        return 'Not assessed'
    if row.get('site_basis') == 'v2_record':
        return V2_CLASS
    return 'Likely' if meets_likely(kinds) else 'Dubious'


def own_call(site: dict, dataset: dict):
    """The call of a counting dataset that supports a call-built site, as
    (distance, anchor, name), or None."""
    pos = int(site['position'])
    if dataset['role'] == 'licensing':
        calls = site.get('mcm_calls') or []
        if not calls:
            return None
        c = min(calls, key=lambda c: (c['rank'], c['anchor']))
    else:
        c = site.get('okseq_value_call')
        if c is None:
            return None
    return (abs(c['anchor'] - pos), c['anchor'], c['name'])


def build_matrix(rows, datasets, calls, holders) -> list[dict[str, str]]:
    matrix = []
    for site in rows:
        pos = int(site.get('position') or (int(site['start']) + int(site['end'])) // 2)
        start, end = int(site['start']), int(site['end'])
        for d in datasets:
            if d['species'] != site['species']:
                continue
            ds_id = d['dataset_id']
            limit = tolerance(int(d['support_window_bp']), start, end, SITE_IMPRECISION_CAP_BP)
            n = nearest(calls[ds_id], site['chromosome'], pos)
            within = n is not None and n[0] <= limit
            supported, held = 'no', ''
            if d['tier_use'] == 'counts':
                mine = own_call(site, d) if site.get('site_key') else None
                if mine is not None:
                    n, supported = mine, 'yes'
                elif within:
                    held = holders[ds_id].get(n[2], '')
            elif d['tier_use'] == 'corroborates':
                supported = 'yes' if within else 'no'
            else:
                supported = 'yes' if within else 'no'
            matrix.append(dict(
                accession=site['accession'], dataset_id=ds_id, measures=d['measures'],
                counts_towards_tier=d['counts_towards_tier'], supported=supported,
                call=n[2] if n else '', distance_bp=str(n[0]) if n else '',
                held_by=held, study_pmid=d['study_pmid']))
    return matrix


def resolve_context(matrix, rows, datasets) -> None:
    """A context dataset's call supports the nearest SITE only; a v2-record row shows a
    call within its limit only when no site holds it."""
    context = {d['dataset_id'] for d in datasets if d['tier_use'] == 'context'}
    v2rows = {r['accession'] for r in rows if r.get('site_basis') == 'v2_record'}
    on_sites = [m for m in matrix if m['dataset_id'] in context and m['accession'] not in v2rows]
    resolve_shared_calls(on_sites)
    owner = {(m['dataset_id'], m['call']): m['accession'] for m in on_sites if m['supported'] == 'yes'}
    for m in matrix:
        if m['dataset_id'] in context and m['accession'] in v2rows and m['supported'] == 'yes':
            holder = owner.get((m['dataset_id'], m['call']))
            if holder:
                m['supported'], m['held_by'] = 'no', holder


def label(row: dict, kinds: list[str], identical_negatives: set) -> None:
    """confirmed_qualifier and flags."""
    pos = row.get('positives') or []
    flags = set(row.get('flags_set') or ())
    q = ''
    if row['status'] == 'Confirmed':
        gel = any(getattr(r, 'method', r.get('method') if isinstance(r, dict) else '') ==
                  '2D gel electrophoresis' for r in pos) or row['species'].startswith('Schizo')
        q = QUALIFIERS[0] if ('firing' in kinds or gel) else QUALIFIERS[1]
        ars = [r for r in pos if not isinstance(r, dict) and r.method == 'plasmid (ARS assay)']
        if any((r.v2_chr, r.v2_start, r.v2_end) in identical_negatives for r in ars):
            flags.add('contested')
        if pos and all(not isinstance(r, dict) and r.method == 'plasmid (ARS assay)'
                       and r.strength == 'very weak' for r in pos):
            flags.add('weak assay only')
    row['confirmed_qualifier'] = q
    row['flags'] = ';'.join(f for f in FLAGS if f in flags)


def sgd_comparison(sites) -> tuple[dict, dict]:
    """The known issue and the release block comparing OriDB with SGD's ARS features."""
    features = collections.defaultdict(list)
    with SGD_FEATURES.open() as fh:
        for line in fh:
            if line.startswith('#') or not line.strip():
                continue
            chrom, start, end, name = line.rstrip('\n').split('\t')[:4]
            features[chrom].append({'start': int(start) + 1, 'end': int(end), 'name': name})
    origins = [o for o in sites if o['status'] == 'Confirmed' and 'cerevisiae' in o['species']]
    pairs, matched, with_feature = [], set(), 0
    for o in origins:
        s, e = int(o['start']), int(o['end'])
        hits = [f for f in features.get(o['chromosome'], []) if f['start'] <= e and f['end'] >= s]
        if hits:
            with_feature += 1
        for f in hits:
            pairs.append((o, f))
            matched.add((o['chromosome'], f['start'], f['end'], f['name']))
    same_end = [(o, f) for o, f in pairs if f['end'] == int(o['end'])]
    inside = [(o, f) for o, f in same_end if f['start'] > int(o['start'])]
    offsets = collections.Counter(f['start'] - int(o['start']) for o, f in inside)
    n_features = sum(len(v) for v in features.values())
    c = {
        'n_confirmed': len(origins), 'n_features': n_features,
        'n_with_feature': with_feature, 'n_pairs': len(pairs),
        'n_same_end': len(same_end), 'n_same_end_inside': len(inside),
        'n_offset_2': offsets[2], 'n_offset_1': offsets[1],
        'n_without_feature': len(origins) - with_feature,
        'n_features_unmatched': n_features - len(matched),
    }
    text = (
        'OriDB intervals and the ARS features SGD and UCSC show for sacCer3 should describe '
        'the same object - the assayed fragment - and mostly they differ in a way that looks '
        'like a coordinate error rather than biology. Of the {n_confirmed} Confirmed '
        'cerevisiae origins, {n_with_feature} overlap one of the {n_features} ARS features in '
        "UCSC's sgdOther table for sacCer3, in {n_pairs} origin-feature pairs. {n_same_end} of "
        'those pairs share an IDENTICAL end coordinate and differ only at the start, and in '
        '{n_same_end_inside} of them the SGD feature begins inside the OriDB interval: '
        '{n_offset_2} by exactly 2 bp and {n_offset_1} by 1 bp. When the v2 source records were '
        'examined, 194 of the 2 bp cases had an OriDB start that is the position of a PCR '
        'primer located in the genome by its own sequence, so the SGD feature begins two bases '
        'inside the primer that defined the fragment; that figure has not been recomputed '
        'against this release. None of this has been confirmed with SGD and it should be raised '
        'with them before either set is treated as authoritative at base resolution. Separately, '
        '{n_without_feature} Confirmed origins overlap no SGD ARS feature and '
        '{n_features_unmatched} SGD ARS features overlap no Confirmed origin.'
    ).format(**c)
    issue = {'id': 'sgd-coordinates', 'accessions': [], 'text': text}
    block = {'features': 'reference/sgd_saccer3_ars_features.bed',
             'feature_source': 'UCSC sgdOther for sacCer3, features named ARS*',
             'counts': c}
    return issue, block


def run(ctx) -> None:
    datasets = ctx.inputs.datasets
    rows = ctx.sites
    calls = {k: v.by_chrom for k, v in ctx.calls.items()}
    # Every call set is on the current assembly. Refuse to score rows that are not.
    expected = {s['species']: s['assembly'] for s in ctx.inputs.species}
    wrong = sorted({(o['species'], o['assembly']) for o in rows
                    if o['assembly'] != expected.get(o['species'], o['assembly'])})
    if wrong:
        raise SystemExit('sites are not on the expected assembly: '
                         + '; '.join(f'{sp} on {asm}' for sp, asm in wrong))
    scored = {d['species'] for d in datasets if d['counts_towards_tier'] == 'yes'}
    # Who holds every counting call: the site it created or joined.
    holders = {d['dataset_id']: {} for d in datasets}
    for o in rows:
        for c in o.get('mcm_calls') or []:
            holders[ctx.notes['site_construction']['licensing']['dataset_id']][c['name']] = o['accession']
        for c in o.get('okseq_calls') or []:
            holders[ctx.notes['site_construction']['firing']['dataset_id']][c['name']] = o['accession']
    matrix = build_matrix(rows, datasets, calls, holders)
    resolve_context(matrix, rows, datasets)
    support = collections.defaultdict(list)
    for m in matrix:
        if m['supported'] == 'yes' and m['counts_towards_tier'] == 'yes':
            support[m['accession']].append(m['measures'])
    negs = ctx.notes['assays']['negatives']
    identical = {(r.v2_chr, r.v2_start, r.v2_end) for r in negs if not r.held}
    counts = collections.Counter()
    for o in rows:
        kinds = support.get(o['accession'], [])
        o['n_support'] = str(len(kinds))
        o['support_kinds'] = ';'.join(sorted(set(kinds)))
        o['status'] = tier_of(o, kinds, o['species'] in scored)
        label(o, kinds, identical)
        counts[(o['species'], o['status'])] += 1
    ctx.matrix = matrix
    sc = [o for o in rows if o['species'] in scored]
    new_sites = [o for o in sc if o.get('site_key') and not o['legacy_id']]
    n_fragments = len(ctx.ars_negative_fragments)
    fragments_with_a_site = {f"{e['source_table']}:{e['source_id']}" for e in ctx.evidence
                             if e['method'] == 'plasmid (ARS assay, negative)'}
    basis = collections.Counter((o['site_basis'], o['status']) for o in sc)
    book = ctx.notes['site_construction']
    cross = ctx.notes['crosswalk']
    rel = ctx.release
    rel['carried_from_v2'] = {
        'n_v2_records': len(ctx.v2_records),
        'n_on_a_v3_site': len(cross['holder']),
        'n_merged_into_a_v3_site': sum(1 for r in cross['retired'] if r['merged_into']
                                       and r['accession'] in {v['accession'] for v in ctx.v2_records}),
        'n_not_supported_by_v3_data': len(cross['unmatched']),
        'what_unmatched_records_rest_on': 'genome-wide studies registered in OriDB v2 '
                                          '(sc_ori_studies), mostly ORC and MCM binding and '
                                          'replication timing; v2 did not record per origin '
                                          'which of those studies called it '
                                          '(v2_sources.tsv recomputes the link).',
        'by_v2_status': {st: sum(1 for o in cross['unmatched'] if o['v2_status'] == st)
                         for st in sorted({o['v2_status'] for o in cross['unmatched']})},
    }
    lic, fir = book['licensing'], book['firing']
    P = book['parameters']
    # How many Confirmed origins would fail the Likely test: stated from the data, so the
    # sentence cannot disagree with the calibration printed beside it (it once said "one
    # in three" beside 38%).
    confirmed = [o for o in sc if o['status'] == 'Confirmed']
    n_fail = sum(1 for o in confirmed if not meets_likely(o['support_kinds'].split(';')))
    in_species = (' ' + ' and '.join(sorted({o['species'] for o in confirmed}))
                  if len({o['species'] for o in confirmed}) == 1 else '')
    likely_test_failures = ('%d of the %d Confirmed%s origins (%d%%)'
                            % (n_fail, len(confirmed), in_species.replace('Saccharomyces ', 'S. ')
                               .replace('Schizosaccharomyces ', 'S. '),
                               round(100 * n_fail / len(confirmed)) if confirmed else 0))
    rel['tiers'] = {
        'rule': {
            'Confirmed': 'a positive ARS (plasmid) assay or 2D gel record defines this '
                         'origin: one record supports one origin',
            'Likely': 'no attached assay; the origin has a licensing call (MCM, Foss 2024 rank '
                      '<= %s) and an assigned firing call (an Ok-seq peak)' % lic['rank_max'],
            'Dubious': 'no attached assay; one dataset only: MCM calls with no Ok-seq '
                       'peak, or an Ok-seq peak with no MCM call',
            V2_CLASS: 'an OriDB v2 record that links to no v3 origin; a class, not a tier',
            'Not assessed': 'no dataset in the registry covers this species yet',
        },
        # The prose every page and document prints, kept beside the rule it describes
        # so the two cannot drift apart (code review D1, D2).
        'definitions': {
            'Confirmed': 'An individual experiment is recorded for this origin: a cloned '
                         'fragment let a plasmid replicate in yeast (an [ARS assay]'
                         '(guide.php#g-ars)), or a [2D gel](guide.php#g-2d-gel) examined '
                         'replication intermediates at the chromosomal locus. Each assay '
                         'record supports one origin.',
            'Likely': 'No such experiment, but both genome-wide datasets that build origins '
                      'detect it: [MCM loading (licensing)](guide.php#g-licensing) and '
                      'Ok-seq initiation (firing).',
            'Dubious': 'No such experiment, and only one of the two genome-wide datasets '
                       'detects this origin: MCM loading without firing, or firing without '
                       'an MCM call. This describes the evidence, not the origin: a '
                       'dormant origin is licensed and rarely fires.',
            V2_CLASS: 'An OriDB v2 record that no v3 origin matches. It keeps its accession '
                      'so that links and citations still resolve; its v2 tier is shown as '
                      'history. This is not a tier and not a claim that no origin is '
                      'there: ' + likely_test_failures + ' would not meet the test for '
                      'Likely either.',
            'Not assessed': 'No genome-wide dataset has yet been scored against origins of '
                            'this species, so the tiers cannot be applied.',
        },
        'confirmed_caveat': 'An ARS assay shows that the cloned fragment *can* act as an '
                            'origin; it does not show that the origin fires in its normal '
                            'chromosomal context. A Confirmed origin is labelled "chromosomal '
                            'activity observed" where an Ok-seq peak or a 2D gel shows it '
                            'firing in the chromosome, and "plasmid assay only" otherwise.',
        'steps': [
            '**Origins defined by assays.** Positive plasmid ARS assays and positive 2D gels '
            'define origins; high-throughput ARS-seq never does. The records that name one '
            'OriDB v2 origin are one origin (a record with no name names the v2 record it '
            'overlaps most). Its interval is its smallest positive ARS fragment, or its '
            'smallest 2D-gel fragment where it has no ARS record. Every 2D gel record in '
            'OriDB v2 is a positive result: the v2 table holds only loci that showed '
            'chromosomal origin activity.',
            '**MCM calls.** Each MCM call (Foss 2024, rank <= %(foss_rank_max)s) is given '
            'the interval call +/- %(mcm_half_width_bp)s bp. A call joins the nearest '
            'assay-defined origin when it lies within %(merge_distance_bp)s bp of the '
            "origin's fragment, or of a call that has joined it; the fragment stays the "
            'interval, even where a call lies outside it. The other calls are merged by '
            'single linkage at %(merge_distance_bp)s bp into MCM origins, which run from '
            'the first call - %(mcm_half_width_bp)s bp to the last call + '
            '%(mcm_half_width_bp)s bp. A call never joins two assay-defined origins.' % P,
            '**Position.** An MCM origin is positioned at its best-ranked call. An '
            'assay-defined origin is positioned at its best-ranked MCM call if that call '
            "lies inside its fragment, and otherwise at the fragment's midpoint.",
            '**Ok-seq peaks.** Each Ok-seq peak is given the interval peak +/- '
            '%(okseq_half_width_bp)s bp and joins the nearest origin whose interval it '
            'overlaps. A peak that reaches no origin makes an Ok-seq-only origin of peak '
            '+/- %(okseq_half_width_bp)s bp; overlapping ones are one origin.' % P,
            '**Tiers.** **Confirmed** if a positive assay record defines the origin. '
            'Otherwise **Likely** if the origin has an MCM call and an Ok-seq peak, and '
            '**Dubious** if it has one of them.',
            '**OriDB v2 records** link to the origin whose position lies inside the v2 '
            'interval or within the support limit of it, and keep their accession there; a '
            'v2 record that positive assays name keeps it on the origin those assays define. '
            'A v2 record that links to no origin is kept, with its accession, as "%s".' % V2_CLASS,
            'S. pombe has no registered dataset yet: its origins are **Not assessed** unless '
            'Confirmed.',
        ],
        'ars_negative_rule': 'a negative ARS assay is carried as the ars_negative flag, never '
                             'as a tier, and only when one negative fragment or several '
                             'together span the origin; a fragment that covers part of the '
                             'origin is shown without the flag',
        'datasets': [{k: d[k] for k in DATASET_KEYS} for d in datasets],
        'site_construction': {
            'licensing_dataset': lic['dataset_id'], 'rank_max': int(lic['rank_max']),
            'merge_bp': book['merge_bp'], 'firing_dataset': fir['dataset_id'],
            'firing_window_bp': book['window'],
            'parameters': {
                **P,
                'under_review': list(UNDER_REVIEW),
                'set_in': 'bin/oridb/release.py SITE_PARAMETERS',
                'description': {
                    'foss_rank_max': 'Foss 2024 MCM calls used, by rank (1 = strongest)',
                    'mcm_half_width_bp': "a Foss call's interval is the call +/- this: the "
                                         "75th percentile of the call's distance from the "
                                         'ACS centre (86 bp), rounded',
                    'okseq_half_width_bp': "an Ok-seq peak's interval is the peak +/- this, "
                                           'the Ok-seq positional error; under review '
                                           '(measured against the ACS, the 75th percentile '
                                           'is about 480 bp and the 90th about 780-920 bp)',
                    'merge_distance_bp': 'single linkage: Foss calls this close are one '
                                         "origin, and a call this close to an assay-defined "
                                         "origin's fragment joins it; under review",
                },
            },
            'cannot_link': 'separate assay-defined origins: a call never joins two',
            'n_cannot_link_splits': len(book['constrained_splits']),
            'n_assay_defined': book['n_assay_defined'],
            'n_mcm_calls_joined_to_assay_defined': book['n_calls_joined_to_assays'],
            'rank_cut_tuned_on': 'Confirmed origins: the rank cut of 500 was chosen against '
                                 'Confirmed origins, so their recovery is partly circular',
        },
        'site_basis': {
            'mcm_locus': 'a Foss 2024 MCM call relates to the origin',
            'okseq_only': 'an Ok-seq peak relates to the origin, and no MCM call',
            'assay_only': 'the origin rests on its assays alone',
            'v2_record': 'an OriDB v2 record that links to no v3 origin, at its v2 interval',
        },
        'interval_basis': {
            'ars_fragment': 'the smallest positive plasmid ARS fragment of an assay-defined '
                            'origin',
            '2d_gel_fragment': 'the smallest positive 2D-gel fragment of an assay-defined '
                               'origin with no ARS record',
            'mcm_call_pm': 'the first MCM call - %(mcm_half_width_bp)s bp to the last + '
                           '%(mcm_half_width_bp)s bp' % P,
            'okseq_peak_pm': 'the Ok-seq peaks +/- %(okseq_half_width_bp)s bp' % P,
            'v2_interval': 'the OriDB v2 interval',
        },
        'position_basis': {
            'mcm_call': 'the best-ranked MCM call',
            'okseq_peak': 'the Ok-seq peak with the highest efficiency',
            'interval_midpoint': "the midpoint of an assay-defined origin's fragment (no MCM "
                                 'call, or the best-ranked one lies outside the fragment)',
            'v2_interval_midpoint': 'the midpoint of the OriDB v2 interval',
        },
        'counts_by_interval_basis': {f'{b} | {n}': c for (b, n), c in sorted(
            collections.Counter((o['interval_basis'], o['position_basis']) for o in sc).items())},
        'labels': {
            'confirmed_qualifier': list(QUALIFIERS),
            'flags': {
                'contested': 'a positive ARS assay whose identical fragment was re-tested '
                             'negative',
                'weak assay only': 'every positive record at the origin is a very weak ARS '
                                   'assay',
                NEEDS_CURATION: 'a one-to-many or many-to-one link to OriDB v2 records, or '
                                'a positive fragment that holds more than one origin',
            },
        },
        'novel_sites': {'n': len(new_sites),
                        'rule': 'an origin built from calls or assays that links to no OriDB v2 '
                                'record; it takes a new accession, frozen at the freeze gate',
                        'accessions': [o['accession'] for o in new_sites]},
        'counts': {f'{sp} | {st}': n for (sp, st), n in sorted(counts.items())},
        'counts_by_basis': {f'{b} | {st}': n for (b, st), n in sorted(basis.items())},
        'ars_negative': {
            'n_fragments': n_fragments,
            'n_fragments_without_an_origin': n_fragments - len(fragments_with_a_site),
            'n_origins_flagged': sum(1 for o in rows if o.get('ars_negative') == 'yes'),
        },
    }
    rel['support_rule'] = {
        'limit': 'Where a dataset does not build origins, or for a row its calls did not '
                 'build, the build finds the dataset\'s nearest call and measures the '
                 'distance from the origin\'s position to the call\'s anchor point. The call '
                 'lies within the limit if that distance is within the dataset\'s window '
                 'plus half the width of the origin, the half-width counting for at most %d '
                 'bp.' % SITE_IMPRECISION_CAP_BP,
        'one_call_one_site': 'Every MCM call and every Ok-seq peak belongs to exactly one '
                             'origin, the one it created or joined. Another row that lies '
                             'within range records the call as held by that origin. Reuter '
                             'calls corroborate every origin within range and are never '
                             'counted.',
        'anchors': 'Distances are measured in the release\'s 1-based coordinates, to the '
                   'call\'s anchor: the BED thickStart for datasets anchored on a peak, and '
                   'the middle of the called interval otherwise.',
        'site_imprecision_cap_bp': SITE_IMPRECISION_CAP_BP,
    }
    rel['ars_negative_definition'] = (
        'Cloned fragments spanning this whole origin failed to replicate a plasmid (negative '
        'ARS assays, one fragment or several together). The flag describes the fragments '
        'that were tested and is separate from the tier, so an origin can be Confirmed and '
        'flagged at once. A fragment that covers only part of an origin is shown without the '
        'flag.')
    issue, block = sgd_comparison(rows)
    ctx.issues['sgd'] = [issue]
    rel['sgd_comparison'] = block
    for (sp, st), n in sorted(counts.items()):
        print(f'    {sp:28s} {st:36s} {n:5d}')

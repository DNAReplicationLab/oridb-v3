"""Stage 6: the tier of every site, from the registered datasets.

    Confirmed     direct experimental evidence of an origin at this site: a positive
                  plasmid (ARS) assay or a 2D gel. Set by attach_evidence.
    Likely        no direct evidence, but at least two counting datasets support the
                  site and at least one of them measures LICENSING. Two firing assays
                  share a blind spot (an origin that is licensed and rarely fires), so
                  two of them agreeing is weaker than one of each; requiring one of each
                  would make "likely" mean "active" and write dormant origins out of
                  the tier by definition.
    Unsupported   datasets cover this species, and fewer than that support the site.
    Not assessed  no dataset in the registry covers this species. The blank records
                  missing coverage, not a negative result.

The evidence matrix has one row per site per dataset of its species, supported or not;
one call supports one site, the nearest (bin/oridb/support.py). Nothing is stored that
cannot be recomputed from the matrix, so changing a threshold is a rerun, not a
migration. A negative ARS assay never sets a tier: it is the ars_negative flag.

This stage also compares the Confirmed cerevisiae intervals with SGD's ARS features
(reference/sgd_saccer3_ars_features.bed) for the known issue keyed sgd-coordinates.
"""
from __future__ import annotations

import collections

from ..paths import REFERENCE
from ..support import SITE_IMPRECISION_CAP_BP, assess, resolve_shared_calls
from .sites import CLUSTER_BP

SGD_FEATURES = REFERENCE / 'sgd_saccer3_ars_features.bed'
DATASET_KEYS = ('dataset_id', 'study_pmid', 'species', 'measures', 'counts_towards_tier',
                'support_window_bp', 'rank_max', 'role', 'tier_use', 'independent_of_oridb',
                'label', 'citation', 'coverage_note')
MATRIX_COLUMNS = ['accession', 'dataset_id', 'measures', 'counts_towards_tier', 'supported',
                  'call', 'distance_bp', 'held_by', 'study_pmid']


def build_matrix(sites, datasets, calls) -> list[dict[str, str]]:
    matrix = []
    by_id = {d['dataset_id']: d for d in datasets}
    for site in sites:
        for ds_id, (ok, n) in assess(site, datasets, calls).items():
            spec = by_id[ds_id]
            matrix.append(dict(
                accession=site['accession'], dataset_id=ds_id, measures=spec['measures'],
                counts_towards_tier=spec['counts_towards_tier'],
                supported='yes' if ok else 'no',
                call=n[2] if n else '', distance_bp=str(n[0]) if n else '',
                held_by='', study_pmid=spec['study_pmid']))
    return matrix


# The tier vocabulary. RESERVED names are not assigned by this release's rule: the
# v3-first catalogue (Phase 10, user decision of 10 Dec 2026) tiers sites as Confirmed
# (a positive assay), Likely (MCM and Ok-seq), Dubious (one dataset only), plus the
# v2 record class and Not assessed. schema/released_tables.json lists the same names
# and refuses a reserved one in this release.
TIERS = ('Confirmed', 'Likely', 'Unsupported', 'Not assessed')
RESERVED_TIERS = ('Dubious', 'v2 record: not supported by v3 data')


def meets_likely(kinds: list[str]) -> bool:
    """The Likely rule over the `measures` of the counting datasets that support a
    site: at least two, at least one of them licensing. Phase 10 replaces this function
    (and adds Dubious for a site one dataset supports); the calibration uses it as is."""
    return len(kinds) >= 2 and 'licensing' in kinds


def assign_tiers(sites, matrix, species_with_data) -> collections.Counter:
    """n_support, support_kinds and status of every site; counts per species and tier."""
    support = collections.defaultdict(list)
    for m in matrix:
        if m['supported'] == 'yes' and m['counts_towards_tier'] == 'yes':
            support[m['accession']].append(m['measures'])
    counts = collections.Counter()
    for o in sites:
        kinds = support.get(o['accession'], [])
        o['n_support'] = str(len(kinds))
        o['support_kinds'] = ';'.join(sorted(set(kinds)))
        if o['status'] != 'Confirmed':
            if o['species'] not in species_with_data:
                o['status'] = 'Not assessed'
            elif meets_likely(kinds):
                o['status'] = 'Likely'
            else:
                o['status'] = 'Unsupported'
        counts[(o['species'], o['status'])] += 1
    return counts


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
    registry = datasets
    origins = ctx.sites
    calls = {k: v.by_chrom for k, v in ctx.calls.items()}
    # Every call set is on the current assembly. Refuse to score origins that are not.
    expected = {s['species']: s['assembly'] for s in ctx.inputs.species}
    wrong = sorted({(o['species'], o['assembly']) for o in origins
                    if o['assembly'] != expected.get(o['species'], o['assembly'])})
    if wrong:
        raise SystemExit('sites are not on the expected assembly: '
                         + '; '.join(f'{sp} on {asm}' for sp, asm in wrong))
    species_with_data = {d['species'] for d in datasets if d['counts_towards_tier'] == 'yes'}
    matrix = build_matrix(origins, datasets, calls)
    for ds_id, n in sorted(resolve_shared_calls(matrix).items()):
        print(f'  {n:4d} {ds_id} call(s) reassigned to the nearer site')
    counts = assign_tiers(origins, matrix, species_with_data)
    ctx.matrix = matrix
    novel_sites = [o for o in origins if not o['legacy_id']]
    n_fragments = len(ctx.refuted)
    # A fragment has a site if any site records it. Read from the evidence rather than
    # from the flag: a curated negative that covers only part of a site is recorded
    # against it without flagging it, and still is not a fragment at no site.
    fragments_with_a_site = {f"{e['source_table']}:{e['source_id']}" for e in ctx.evidence
                             if e['method'] == 'plasmid (ARS assay, negative)'}
    evidence_rows = ctx.evidence
    # Sites carried from OriDB v2 that have no assay record of their own: v2 built them
    # from genome-wide studies and recorded the origin it called but not, per origin,
    # which study called it (v2_sources.tsv recomputes the link).
    with_a_record = {e['accession'] for e in evidence_rows}
    no_record = [o for o in origins if o['accession'] not in with_a_record and o['legacy_id']]
    rel = ctx.release
    rel['carried_from_v2'] = {
        'n_sites_without_an_assay_record': len(no_record),
        'n_sites': sum(1 for o in origins if o['legacy_id']),
        'what_they_rest_on': 'genome-wide studies registered in OriDB v2 (sc_ori_studies / '
                             'sp_ori_studies): ORC and MCM binding, and replication timing. '
                             'v2 did not record per origin which of those studies called it.',
        'by_status': {st: sum(1 for o in no_record if o['status'] == st)
                      for st in sorted({o['status'] for o in no_record})},
    }
    rel['tiers'] = {
        'rule': {
            'Confirmed': 'a positive plasmid (ARS) assay or a 2D gel record at this site',
            'Likely': 'at least two datasets support the site and at least one measures '
                      'licensing; firing assays share a blind spot, so two of them are not '
                      'enough, and requiring one of each would make the tier mean "active"',
            'Unsupported': 'datasets cover this species and fewer than that support the site',
            'Not assessed': 'no dataset in the registry covers this species yet',
        },
        # The prose every page and document prints, kept here beside the rule it
        # describes so that the two cannot drift apart (code review D1, D2). Pages
        # render [text](page#anchor) as a link; bin/render_docs.py stamps the same
        # text into README.md and docs/. Sentences computed from the data - the
        # calibration, which species are scored - are added by the page.
        'definitions': {
            'Confirmed': 'An individual experiment is recorded for this DNA: a cloned '
                         'fragment let a plasmid replicate in yeast (an [ARS assay]'
                         '(guide.php#g-ars)), or a [2D gel](guide.php#g-2d-gel) examined '
                         'replication intermediates at the chromosomal locus.',
            'Likely': 'No such experiment, but at least two of the genome-wide datasets '
                      'scored against every origin detect it, and at least one of those '
                      'measures [MCM loading (licensing)](guide.php#g-licensing).',
            'Unsupported': 'No such experiment, and the test for Likely is not met: fewer '
                           'than two of the genome-wide datasets detect this origin, or '
                           'those that do include no MCM dataset. This describes the '
                           'evidence, not the origin: it is not a claim that no origin is '
                           'here.',
            'Not assessed': 'No genome-wide dataset has yet been scored against origins of '
                            'this species, so the test for Likely cannot be applied.',
        },
        'confirmed_caveat': 'An ARS assay shows that the cloned fragment *can* act as an '
                            'origin; it does not show that the origin fires in its normal '
                            'chromosomal context. Where genome-wide firing data (Ok-seq) '
                            'also detect the origin, that indicates that it does fire in '
                            'the chromosome, and the origin page says so.',
        'steps': [
            '**Confirmed** if the origin interval overlaps at least one positive ARS '
            '(plasmid) assay record or one 2D gel record, from OriDB v2 or from the assays '
            'curated since. Every 2D gel record in OriDB v2 is a positive result: the v2 '
            'table holds only loci that showed chromosomal origin activity. An assay '
            'record is attached to every origin its fragment overlaps.',
            'Otherwise, if no counting dataset covers the species: **Not assessed**.',
            'Otherwise **Likely** if at least two counting datasets detect the origin and '
            'at least one of them measures MCM loading. Firing assays miss origins that '
            'are licensed but rarely fire, so two firing datasets agreeing would be weaker '
            'evidence; requiring one of each kind would make Likely mean "active" and '
            'exclude dormant origins.',
            'Otherwise **Unsupported**.',
        ],
        'refutation': 'a negative ARS assay is carried as the ars_negative flag, never as a '
                      'tier: it describes a tested interval, and a site can hold a positive '
                      'and a negative assay at once',
        # What a page needs to name, cite and explain each dataset: pages read the
        # registry here and never from literals (code review C3, A9).
        'datasets': [{k: d[k] for k in DATASET_KEYS} for d in registry],
        # Every site with no v2 record behind it, not only the ones minted on this run,
        # so that re-running the step does not erase the ones it minted last time.
        'novel_sites': {'n': len(novel_sites),
                        'rule': 'a cluster of calls spanning at most %d bp, from at least two '
                                'datasets, one of them licensing, none of them within the '
                                'support limit of a site carried from v2'
                                % CLUSTER_BP,
                        'accessions': [o['accession'] for o in novel_sites]},
        'counts': {f'{sp} | {st}': n for (sp, st), n in sorted(counts.items())},
        'refuted': {
            'n_fragments': n_fragments,
            'n_fragments_without_a_site': n_fragments - len(fragments_with_a_site),
            'n_sites_flagged': sum(1 for o in origins if o.get('ars_negative') == 'yes'),
        },
    }
    rel['support_rule'] = {
        'limit': 'For each origin and each dataset, the build finds the dataset\'s nearest '
                 'call and measures the distance from the middle of the origin to the '
                 'call\'s anchor point. The call can detect the origin if that distance is '
                 'within the limit: the dataset\'s window plus half the width of the '
                 'origin, the half-width counting for at most %d bp. The half-width allows '
                 'for origins that OriDB v2 placed imprecisely; the cap stops a very wide '
                 'record from collecting support by chance.' % SITE_IMPRECISION_CAP_BP,
        'one_call_one_site': 'A call detects only the nearest origin it can reach. A '
                             'neighbouring origin that also lies within range records the '
                             'call as held by the nearer origin; its page names that origin '
                             'and does not count the call.',
        'anchors': 'Distances are measured in the release\'s 1-based coordinates, to the '
                   'call\'s anchor: the BED thickStart for datasets anchored on a peak, and '
                   'the middle of the called interval otherwise.',
        'site_imprecision_cap_bp': SITE_IMPRECISION_CAP_BP,
    }
    rel['ars_negative_definition'] = (
        'A cloned fragment overlapping this origin failed to replicate a plasmid (a '
        'negative ARS assay). The flag describes the fragment that was tested and is '
        'separate from the tier, so an origin can be Confirmed and flagged at once.')
    issue, block = sgd_comparison(origins)
    ctx.issues['sgd'] = [issue]
    rel['sgd_comparison'] = block
    for (sp, st), n in sorted(counts.items()):
        print(f'    {sp:28s} {st:14s} {n:5d}')

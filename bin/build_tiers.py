#!/usr/bin/env python3
"""Derive the origin tier for every site, from the datasets in reference/datasets.tsv.

Step 4 of the pipeline, after build_from_v2.py, lift_to_saccer3.py and
build_elements.py. Reads the call sets committed under docs/, writes

  public/data/evidence_matrix.tsv   one row per site per dataset, supported or not
  public/data/origins.tsv           status, n_support, support_kinds filled in
  public/data/release.json          the tier block

The tier is DERIVED here and nowhere else. Nothing is stored that cannot be
recomputed from the matrix, so changing a threshold is a rerun, not a migration.

    Confirmed     direct experimental evidence of an origin at this site: a positive
                  plasmid (ARS) assay or a 2D gel. Set by build_from_v2.py, from v2
                  and from the assays curated since (reference/curated_ars_assays.tsv).
    Likely        no direct evidence, but at least two modern datasets support the
                  site and at least one of them measures LICENSING. The licensing
                  requirement is deliberate: two firing assays share a blind spot,
                  they both miss an origin that is licensed and rarely fires, so two
                  of them agreeing is weaker than one of each. Requiring one of each
                  would be worse still - it would make "likely" mean "active" and
                  write dormant origins out of the tier by definition.
    Unsupported   datasets cover this species, and fewer than that support the site.
    Not assessed  no dataset in the registry covers this species. The blank records
                  missing coverage, not a negative result.

A negative ARS assay never sets a tier. It is carried as the ars_negative flag from
build_from_v2.py, because refutation attaches to a tested interval rather than to an
origin: many negative fragments contain no origin at all, and some contain an origin
that a positive assay confirms (the counts are in release.json, under tiers.refuted
and curated_assays).
"""
from __future__ import annotations

import bisect
import collections
import hashlib
import json
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'public' / 'data'
REGISTRY = ROOT / 'reference' / 'datasets.tsv'
ACCESSION_MAP = ROOT / 'reference' / 'origin_accessions.tsv'

# The two per-origin value datasets, both committed so the build is reproducible
# offline. They are registered in reference/datasets.tsv as well, where they decide
# the tier, but the value layer reads the BED files directly: it needs column 9,
# which the tier does not use - raw OEM efficiency, and Trep at the summit in
# minutes - and it measures distance from the origin MIDPOINT to the call anchor
# rather than from the interval edge.
# Each call carries the anchor point against which that dataset's positional error
# was measured in docs/study_resolution.csv, because the cap is taken from that
# measurement and the two must mean the same thing:
#   Ok-seq  - the derivative peak (BED thickStart) of the initiation zone
#   timing  - the midpoint of the band within 1 min of the Trep trough
# The cap is the 75th percentile of that error. Not a round number and not a guess:
# the median is the typical displacement of a true pairing and the p90 is dominated
# by origins the assay does not detect at all, so the p75 is the distance within
# which a call still plausibly belongs to this origin.
OKSEQ_CALLS = 'mcguffee2013_okseq_initiation_sites.bed'
TREP_CALLS = 'muller2014_trep_peaks.bed'
OKSEQ_CAP_BP = 1160    # GSE40696_Okseq_initiation, err_p75_bp
TREP_CAP_BP = 5520     # Muller2014_Trep_peaks, err_p75_bp
VALUE_COLUMNS = ['okseq_activity_oem', 'okseq_call', 'okseq_distance_bp',
                 'median_replication_time_composite_min',
                 'replication_time_call', 'replication_time_distance_bp']

# Two calls belong to the same novel site if their anchors are within this far.
# It is the largest support window in the registry: a cluster must be tight enough
# that every member could be supporting one origin.
CLUSTER_BP = 1160
# How much positional doubt a site carried from v2 is granted on top of the assay's
# own error, in bp, when deciding whether a call supports it. v2 published intervals
# from 57 bp to 15 kb; the width is the only evidence of how precisely it located the
# origin, so half the width is the natural allowance - but only up to here. Measured
# against a chance expectation, support for a site decays to the rate a random
# interval of the same width would achieve at about 1-2 kb, so granting the full
# half-width of a wide record makes "supported" mean nothing. See
# docs/site-definition-and-support.md.
SITE_IMPRECISION_CAP_BP = 500
# A novel site is published with an interval of at least this width, centred on its
# licensing calls, so that a single-base MCM call becomes a searchable interval.
MIN_NOVEL_WIDTH = 501


def read_bed(path: Path) -> list[dict[str, str]]:
    """A BED8+ call set. Track lines and a `#chrom` header row are ignored."""
    calls = []
    for line in path.read_text(encoding='utf-8').split('\n'):
        if not line.strip() or line.startswith(('#', 'track', 'browser')):
            continue
        f = line.split('\t')
        calls.append({'chrom': f[0], 'start': int(f[1]), 'end': int(f[2]),
                      'name': f[3], 'thick': int(f[6]), 'value': f[8]})
    return calls


def assign_calls(origin_rows: list[dict[str, str]], calls: list[dict[str, str]],
                 anchor: str, cap_bp: int) -> tuple[dict[str, tuple[dict[str, str], int]],
                                                    dict[str, int]]:
    """Give each origin the value of its nearest call, or nothing.

    Distance is measured from the origin midpoint to the call's anchor point,
    the same way the positional error of these datasets was measured. A pairing
    is kept only if it is MUTUALLY nearest - the call is this origin's nearest
    call and this origin is that call's nearest origin - and the distance is
    within cap_bp. The mutual test is what stops a value being attributed from
    a call that in fact belongs to a neighbouring origin; the cap stops a value
    being carried across a gap where the assay simply detected nothing.
    """
    def point(call: dict[str, str]) -> int:
        return call['thick'] if anchor == 'thick' else (call['start'] + call['end']) // 2

    calls_by_chr: dict[str, list[dict[str, str]]] = {}
    for call in calls:
        calls_by_chr.setdefault(call['chrom'], []).append(call)
    origins_by_chr: dict[str, list[dict[str, str]]] = {}
    for orow in origin_rows:
        origins_by_chr.setdefault(orow['chromosome'], []).append(orow)

    # each call's nearest origin
    nearest_origin = {}
    for call in calls:
        cands = origins_by_chr.get(call['chrom'], [])
        if cands:
            nearest_origin[call['name']] = min(
                cands, key=lambda orow: abs(midpoint(orow) - point(call)))['accession']

    hits: dict[str, tuple[dict[str, str], int]] = {}
    tally = {'assigned': 0, 'rejected_by_cap': 0, 'rejected_by_mutual_test': 0,
             'rejected_by_both': 0, 'no_call_on_sequence': 0}
    for orow in origin_rows:
        cands = calls_by_chr.get(orow['chromosome'], [])
        if not cands:
            tally['no_call_on_sequence'] += 1
            continue
        call = min(cands, key=lambda c: abs(midpoint(orow) - point(c)))
        dist = abs(midpoint(orow) - point(call))
        mutual = nearest_origin.get(call['name']) == orow['accession']
        within = dist <= cap_bp
        if mutual and within:
            hits[orow['accession']] = (call, dist)
            tally['assigned'] += 1
        elif not mutual and not within:
            tally['rejected_by_both'] += 1
        elif not mutual:
            tally['rejected_by_mutual_test'] += 1
        else:
            tally['rejected_by_cap'] += 1
    return hits, tally


def midpoint(origin_row: dict[str, str]) -> int:
    return (int(origin_row['start']) + int(origin_row['end'])) // 2


def load_sibling(name: str):
    """Reuse a sibling script's code rather than duplicating it."""
    spec = importlib.util.spec_from_file_location(name, ROOT / 'bin' / (name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_tsv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    lines = path.read_text(encoding='utf-8').rstrip('\n').split('\n')
    header = lines[0].lstrip('#').split('\t')
    return header, [dict(zip(header, ln.split('\t'))) for ln in lines[1:]]


def write_tsv(path: Path, header: list[str], rows: list[dict[str, str]]) -> None:
    with path.open('w', encoding='utf-8') as fh:
        fh.write('\t'.join(header) + '\n')
        for r in rows:
            fh.write('\t'.join(str(r.get(c, '')).replace('\t', ' ') for c in header) + '\n')


def load_calls(spec: dict[str, str]) -> dict[str, list[tuple[int, str]]]:
    """Anchor position and call name per chromosome, sorted, after filtering."""
    path = ROOT / spec['calls_file']
    # BED with or without a leading '#' header line; without one, the standard
    # column order applies and extra columns are unnamed (none are needed).
    BED = ['chrom', 'start', 'end', 'name', 'score', 'strand', 'thickStart', 'thickEnd']
    lines = [ln for ln in path.read_text().rstrip('\n').split('\n')
             if ln.strip() and not ln.startswith('track')]
    if lines[0].startswith('#'):
        header = lines[0].lstrip('#').split('\t')
        body = lines[1:]
    else:
        header, body = BED, lines
    rows = [dict(zip(header, ln.split('\t'))) for ln in body]
    key, _, value = spec['calls_filter'].partition('=')
    rank_max = int(spec['rank_max']) if spec['rank_max'] else None
    out: dict[str, list[tuple[int, str]]] = collections.defaultdict(list)
    for r in rows:
        if key and r.get(key) != value:
            continue
        if rank_max is not None and int(r['rank']) > rank_max:
            continue
        start, end = int(r['start']), int(r['end'])          # BED, half-open
        anchor = int(r['thickStart']) + 1 if spec['anchor'] == 'thickStart' else (start + end) // 2
        out[r['chrom']].append((anchor, r['name']))
    for c in out:
        out[c].sort()
    return out


def nearest(calls: dict[str, list[tuple[int, str]]], chrom: str, point: int):
    """Nearest call to a point, as (distance, anchor, name).

    Distance is measured from the site MIDPOINT, not from the interval edge. The
    edge was the obvious choice and it is wrong: "within W bp of the edge" is the
    same test as "within W + half the site's width of the midpoint", so it silently
    granted every site its full half-width on top of the assay window. For a 300 bp
    ARS fragment that is 150 bp; for a 10 kb v2 record it is 5,000 bp, and support
    for such a site ran at the rate a randomly placed interval of the same width
    would achieve. The allowance a site gets for its own imprecision is now explicit
    and capped: see tolerance().
    """
    xs = calls.get(chrom)
    if not xs:
        return None
    pos = [x[0] for x in xs]
    i = bisect.bisect_left(pos, point)
    best = None
    for j in (i - 1, i, i + 1):
        if 0 <= j < len(xs):
            a, name = xs[j]
            d = abs(a - point)
            if best is None or d < best[0]:
                best = (d, a, name)
    return best


def resolve_shared_calls(matrix: list[dict[str, str]]) -> dict[str, int]:
    """One call supports ONE site: the nearest.

    A call within tolerance of two neighbouring sites used to support both, which
    counts one observation twice - 25 Ok-seq calls and 88 timing calls did exactly
    that. The others now record that the call exists and which site holds it, a
    different statement from "this dataset resolved nothing here" and shown as such
    on an origin page.

    This runs over the COMPLETE matrix, after the novel sites have been minted and
    assessed. Running it before them left every minted site exempt: ODB-SC-0831 was
    published as supported by trep_peak_027 at 1,967 bp while the same call was
    assigned to ODB-SC-0123 at 1,440 bp, so the tier table and the value table on one
    page disagreed about who owned it.
    """
    held: dict[str, int] = collections.Counter()
    for ds_id in {m['dataset_id'] for m in matrix}:
        owner: dict[str, tuple[int, str]] = {}
        for m in matrix:
            if m['dataset_id'] != ds_id or m['supported'] != 'yes':
                continue
            bid = (int(m['distance_bp']), m['accession'])
            if m['call'] not in owner or bid < owner[m['call']]:
                owner[m['call']] = bid
        for m in matrix:
            if m['dataset_id'] != ds_id or m['supported'] != 'yes':
                continue
            if owner[m['call']][1] != m['accession']:
                m['supported'], m['held_by'] = 'no', owner[m['call']][1]
                held[ds_id] += 1
    return held


def tolerance(window_bp: int, start: int, end: int) -> int:
    """How far from a site's midpoint a call may be and still support it.

    Two separate allowances, kept separate because they are measured from different
    things. `window_bp` is the assay's own positional error, from
    docs/study_resolution.csv. The second is how imprecisely v2 located the site,
    for which its own width is the only evidence available - capped, because beyond
    SITE_IMPRECISION_CAP_BP a record is not a located site and widening the test
    further only buys support by chance.
    """
    return window_bp + min((end - start) // 2, SITE_IMPRECISION_CAP_BP)


def main() -> None:
    if not REGISTRY.exists():
        sys.exit(f'missing dataset registry: {REGISTRY}')
    _, registry = read_tsv(REGISTRY)
    header, origins = read_tsv(DATA / 'origins.tsv')

    # The accession map is read first because a RETIRED novel site has to leave the
    # table before anything is measured: left in, it would claim calls and hold
    # values against sites that do meet the creation rule. A site carried from v2 is
    # never dropped here - only a minted one, which is all the map holds.
    frozen: list[dict[str, str]] = []
    if ACCESSION_MAP.exists():
        _, frozen = read_tsv(ACCESSION_MAP)
    withdrawn = {f['accession'] for f in frozen if f.get('retired_in')}
    if withdrawn:
        before = len(origins)
        origins = [o for o in origins
                   if not (o['accession'] in withdrawn and not o['legacy_id'])]
        if before != len(origins):
            print(f'  {before - len(origins)} retired site(s) dropped: '
                  + ', '.join(sorted(withdrawn)))

    # Every call set is on the current assembly. Refuse to score origins that are
    # not: an unlifted origins.tsv silently scores nothing and still writes a
    # complete-looking set of files.
    expected = {'Saccharomyces cerevisiae': 'sacCer3', 'Schizosaccharomyces pombe': 'ASM294v2'}
    wrong = sorted({(o['species'], o['assembly']) for o in origins
                    if o['assembly'] != expected.get(o['species'], o['assembly'])})
    if wrong:
        sys.exit('origins.tsv is not on the expected assembly: '
                 + '; '.join(f'{sp} on {asm}' for sp, asm in wrong)
                 + ' - run bin/lift_to_saccer3.py before this step')
    if 'lift_status' not in header:
        sys.exit('origins.tsv has no lift_status column: run bin/lift_to_saccer3.py first')

    calls = {d['dataset_id']: load_calls(d) for d in registry}
    for d in registry:
        print(f"  {d['dataset_id']:26s} {sum(len(v) for v in calls[d['dataset_id']].values()):6d} calls"
              f"  ({d['measures']}, window {d['support_window_bp']} bp"
              f"{', rank <= ' + d['rank_max'] if d['rank_max'] else ''})")

    species_with_data = {d['species'] for d in registry if d['counts_towards_tier'] == 'yes'}
    matrix: list[dict[str, str]] = []
    claimed: dict[str, set[str]] = {d['dataset_id']: set() for d in registry}

    def assess(site: dict[str, str]) -> dict[str, tuple[bool, object]]:
        out = {}
        for d in registry:
            if d['species'] != site['species']:
                continue
            start, end = int(site['start']), int(site['end'])
            n = nearest(calls[d['dataset_id']], site['chromosome'], (start + end) // 2)
            ok = n is not None and n[0] <= tolerance(int(d['support_window_bp']), start, end)
            out[d['dataset_id']] = (ok, n)
        return out

    for site in origins:
        for ds_id, (ok, n) in assess(site).items():
            spec = next(d for d in registry if d['dataset_id'] == ds_id)
            matrix.append(dict(
                accession=site['accession'], dataset_id=ds_id, measures=spec['measures'],
                counts_towards_tier=spec['counts_towards_tier'],
                supported='yes' if ok else 'no',
                call=n[2] if n else '', distance_bp=str(n[0]) if n else '',
                held_by='', study_pmid=spec['study_pmid']))

    for m in matrix:
        if m['supported'] == 'yes':
            claimed[m['dataset_id']].add(m['call'])

    # ---- novel sites: modern calls that support no site in the list ---------
    novel_clusters: list[dict] = []
    for species in sorted(species_with_data):
        pool = []
        for d in registry:
            if d['species'] != species or d['counts_towards_tier'] != 'yes':
                continue
            for chrom, xs in calls[d['dataset_id']].items():
                for anchor, name in xs:
                    if name not in claimed[d['dataset_id']]:
                        pool.append((chrom, anchor, d['dataset_id'], d['measures'], name))
        pool.sort(key=lambda t: (t[0], t[1]))
        cluster: list[tuple] = []
        def flush(cl):
            if not cl:
                return
            kinds = {c[3] for c in cl}
            if len({c[2] for c in cl}) >= 2 and 'licensing' in kinds:
                lic = [c[1] for c in cl if c[3] == 'licensing']
                lo, hi = min(lic), max(lic)
                if hi - lo + 1 < MIN_NOVEL_WIDTH:
                    mid = (lo + hi) // 2
                    lo, hi = mid - MIN_NOVEL_WIDTH // 2, mid + MIN_NOVEL_WIDTH // 2
                novel_clusters.append(dict(species=species, chromosome=cl[0][0],
                                           start=lo, end=hi, members=cl))
        for item in pool:
            if cluster and item[0] == cluster[-1][0] and item[1] - cluster[-1][1] <= CLUSTER_BP:
                cluster.append(item)
            else:
                flush(cluster)
                cluster = [item]
        flush(cluster)

    # Accessions for sites with no v2 record are frozen in
    # reference/origin_accessions.tsv the moment they are first published. A
    # published accession must keep pointing at the same piece of DNA: when the
    # Reuter ORC-without-MCM calls stopped counting, eight of the first ten novel
    # sites no longer met the creation rule, and without this map the two that
    # remained would have been renumbered onto other loci.
    prefix = {'Saccharomyces cerevisiae': 'ODB-SC', 'Schizosaccharomyces pombe': 'ODB-SP'}
    # Numbers are issued above everything ever issued, not above what is in the
    # current table, so a retired accession is never handed to a second site.
    all_accessions = [o['accession'] for o in origins] + [f['accession'] for f in frozen]
    next_num = {pfx: max([int(a.split('-')[-1]) for a in all_accessions
                          if a.startswith(pfx)], default=0) + 1
                for pfx in prefix.values()}

    def claim(cl: dict) -> str | None:
        # The frozen accession whose locus this cluster overlaps, if there is one.
        # A RETIRED accession is not available: it was withdrawn, so a cluster that
        # forms at its locus again is a new determination and takes a new number.
        # Its own number is never reissued, because next_num counts every row of the
        # map, retired or not - which is why retirement marks a row rather than
        # deleting it.
        for f in frozen:
            if (not f.get('retired_in') and f['species'] == cl['species']
                    and f['chromosome'] == cl['chromosome']
                    and int(f['start']) <= cl['end'] and cl['start'] <= int(f['end'])):
                return f['accession']
        return None

    novel_rows = []
    used_frozen = set()
    for cl in sorted(novel_clusters, key=lambda c: (c['species'], c['chromosome'], c['start'])):
        p = prefix[cl['species']]
        acc = claim(cl)
        if acc is not None:
            used_frozen.add(acc)
        else:
            acc = f'{p}-{next_num[p]:04d}'
            next_num[p] += 1
        row = {c: '' for c in header}
        row.update(accession=acc, species=cl['species'],
                   assembly=next(o['assembly'] for o in origins if o['species'] == cl['species']),
                   chromosome=cl['chromosome'], start=str(cl['start']), end=str(cl['end']),
                   name='', systematic='', other_names='', status='Likely',
                   v2_status='', ars_negative='no', ars_negative_fragments='',
                   evidence='', legacy_id='', lift_status='not-required',
                   source_assembly='', source_chromosome='', source_start='', source_end='')
        novel_rows.append(row)

    # A published site whose evidence no longer meets the creation rule does not
    # disappear: it is re-created at its frozen locus and re-tiered like anything
    # else, so the change shows up as a change of tier rather than as a site and
    # an accession silently vanishing.
    # A RETIRED accession is the exception: it is not re-created at all. Eight of the
    # first ten novel sites were minted under the rule in which Reuter 2024
    # ORC-without-MCM calls counted towards the tier; six of them are created by no
    # current rule and two by no rule this release has ever used. Carrying them as
    # sites that exist only because they once existed would let them hold calls and
    # values against origins that do meet the rule - ODB-SC-0834 was taking an Ok-seq
    # call from ODB-SC-0505, the origin whose interval entirely contains it.
    for f in frozen:
        if f['accession'] in used_frozen or f.get('retired_in'):
            continue
        row = {c: '' for c in header}
        row.update(accession=f['accession'], species=f['species'],
                   assembly=next((o['assembly'] for o in origins
                                  if o['species'] == f['species']), ''),
                   chromosome=f['chromosome'], start=f['start'], end=f['end'],
                   name='', systematic='', other_names='', status='Unassigned',
                   v2_status='', ars_negative='no', ars_negative_fragments='',
                   evidence='', legacy_id='', lift_status='not-required',
                   source_assembly='', source_chromosome='', source_start='',
                   source_end='')
        novel_rows.append(row)

    # A site minted on an earlier run is ALREADY in origins.tsv, and the clustering
    # re-derives it every time: a stored novel site claims only its single nearest
    # call per dataset, so its other cluster members are still free to re-form the
    # cluster. Appending the result added ten origins and fifty matrix rows on every
    # run, each copy byte-identical to the last because the accession map keeps the
    # number stable - which is exactly why nothing downstream ever complained. The
    # freshly derived row therefore RESTATES the stored one over the columns this
    # step owns, leaving the annotation columns that other steps write alone.
    MINTED_HERE = ('accession', 'species', 'assembly', 'chromosome', 'start', 'end',
                   'name', 'systematic', 'other_names', 'status', 'v2_status',
                   'ars_negative', 'ars_negative_fragments', 'evidence', 'legacy_id',
                   'lift_status', 'source_assembly', 'source_chromosome',
                   'source_start', 'source_end')
    by_accession = {o['accession']: o for o in origins}
    restated, to_assess = set(), []
    for row in novel_rows:
        stored = by_accession.get(row['accession'])
        if stored is None:
            origins.append(row)
            by_accession[row['accession']] = row
            to_assess.append(row)
        else:
            stored.update({c: row[c] for c in MINTED_HERE})
            restated.add(row['accession'])
            to_assess.append(stored)
    # Their matrix rows are written below, from the coordinates just derived, so the
    # ones the pass over the stored table wrote are dropped rather than doubled.
    matrix[:] = [m for m in matrix if m['accession'] not in restated]

    # Assessed the same way as every other site rather than from their own cluster
    # members, so that one run of this script and two runs of it agree exactly.
    for row in to_assess:
        for ds_id, (ok, n) in assess(row).items():
            spec = next(d for d in registry if d['dataset_id'] == ds_id)
            matrix.append(dict(
                accession=row['accession'], dataset_id=ds_id, measures=spec['measures'],
                counts_towards_tier=spec['counts_towards_tier'],
                supported='yes' if ok else 'no',
                call=n[2] if n else '', distance_bp=str(n[0]) if n else '',
                study_pmid=spec['study_pmid']))

    for ds_id, n in sorted(resolve_shared_calls(matrix).items()):
        print(f'  {n:4d} {ds_id} call(s) reassigned to the nearer site')

    # ---- per-origin values ---------------------------------------------------
    # Read off the modern call sets AFTER the novel sites have been minted, which is
    # the whole reason this lives here rather than in build_elements.py: that step
    # runs before this one, so it could only ever see the table as v2 left it, and
    # every site minted below it went out with no activity and no replication time.
    # A value is not a tier. The matrix above asks whether any call falls within the
    # dataset's support window; a value asks whether one call is unambiguously THIS
    # origin's, which is a stricter question - mutually nearest, within the assay's
    # measured positional error - so a site can be supported by a dataset and still
    # carry no value from it.
    cerevisiae = [o for o in origins if o['assembly'] == 'sacCer3']
    okseq_calls = read_bed(ROOT / 'docs' / OKSEQ_CALLS)
    trep_calls = read_bed(ROOT / 'docs' / TREP_CALLS)
    okseq_hits, okseq_tally = assign_calls(cerevisiae, okseq_calls, 'thick', OKSEQ_CAP_BP)
    trep_hits, trep_tally = assign_calls(cerevisiae, trep_calls, 'mid', TREP_CAP_BP)
    for col in VALUE_COLUMNS:
        if col not in header:
            header.append(col)
    for orow in origins:
        okseq_hit = okseq_hits.get(orow['accession'])
        trep_hit = trep_hits.get(orow['accession'])
        orow['okseq_activity_oem'] = okseq_hit[0]['value'] if okseq_hit else ''
        orow['okseq_call'] = okseq_hit[0]['name'] if okseq_hit else ''
        orow['okseq_distance_bp'] = str(okseq_hit[1]) if okseq_hit else ''
        orow['median_replication_time_composite_min'] = trep_hit[0]['value'] if trep_hit else ''
        orow['replication_time_call'] = trep_hit[0]['name'] if trep_hit else ''
        orow['replication_time_distance_bp'] = str(trep_hit[1]) if trep_hit else ''
    # Where each value sits among the origins carrying the same measurement. In the
    # same pass that writes the values, so a rebuild can never leave behind a rank
    # belonging to a previous release's values; bin/build_origin_ranks.py is the
    # same code run on its own.
    ranks = load_sibling('build_origin_ranks')
    rank_counts = ranks.apply_ranks(header, origins)
    for prefix, per_species in sorted(rank_counts.items()):
        for species, n in per_species.items():
            print(f'  ranked {n:5d} {species} origin(s) by {prefix}')
    print(f'  Ok-seq activity (cap {OKSEQ_CAP_BP} bp):      {okseq_tally}')
    print(f'  replication time (cap {TREP_CAP_BP} bp):     {trep_tally}')

    # ---- the tier ------------------------------------------------------------
    support = collections.defaultdict(list)
    for m in matrix:
        if m['supported'] == 'yes' and m['counts_towards_tier'] == 'yes':
            support[m['accession']].append(m['measures'])
    for col in ('v2_status', 'ars_negative', 'ars_negative_fragments',
                'n_support', 'support_kinds'):
        if col not in header:
            header.append(col)
    counts = collections.Counter()
    for o in origins:
        kinds = support.get(o['accession'], [])
        o['n_support'] = str(len(kinds))
        o['support_kinds'] = ';'.join(sorted(set(kinds)))
        if o['status'] != 'Confirmed':
            if o['species'] not in species_with_data:
                o['status'] = 'Not assessed'
            elif len(kinds) >= 2 and 'licensing' in kinds:
                o['status'] = 'Likely'
            else:
                o['status'] = 'Unsupported'
        counts[(o['species'], o['status'])] += 1

    # Freeze every site that has no v2 record, so the next build cannot move its
    # accession to another locus. Existing rows are never rewritten.
    known = {f['accession'] for f in frozen}
    for o in origins:
        if o['legacy_id'] == '' and o['accession'] not in known:
            frozen.append(dict(accession=o['accession'], species=o['species'],
                               chromosome=o['chromosome'], start=o['start'],
                               end=o['end'], first_release=rel_release))
    frozen.sort(key=lambda f: f['accession'])
    write_tsv(ACCESSION_MAP,
              ['accession', 'species', 'chromosome', 'start', 'end', 'first_release',
               'retired_in', 'retired_because'],
              frozen)

    origins.sort(key=lambda o: (o['species'], o['chromosome'], int(o['start'])))
    # Sorted so that the file depends on the data and not on the order sites were
    # assessed in: a novel site is appended on the run that mints it and assessed
    # in place on every run after.
    matrix.sort(key=lambda m: (m['accession'], m['dataset_id']))
    write_tsv(DATA / 'origins.tsv',
              load_sibling('build_from_v2').order_origin_columns(header), origins)
    write_tsv(DATA / 'evidence_matrix.tsv',
              ['accession', 'dataset_id', 'measures', 'counts_towards_tier', 'supported',
               'call', 'distance_bp', 'held_by', 'study_pmid'], matrix)

    novel_sites = [o for o in origins if not o['legacy_id']]
    rel_release = json.loads((DATA / 'release.json').read_text()).get('release', '')

    # Counted here so that no page has to hard-code them.
    _, fragments = read_tsv(DATA / 'refuted_fragments.tsv')
    n_fragments = len(fragments)
    # A fragment has a site if any site records it. Read from the evidence rather
    # than from the flag: a curated negative that covers only part of a site is
    # recorded against it without flagging it, and still is not a fragment at no site.
    _, evidence_rows = read_tsv(DATA / 'evidence.tsv')
    fragments_with_a_site = {f"{e['source_table']}:{e['source_id']}" for e in evidence_rows
                             if e['method'] == 'plasmid (ARS assay, negative)'}

    rel = json.loads((DATA / 'release.json').read_text())
    # Sites carried from OriDB v2 that have no assay record of their own. v2 built
    # them from genome-wide studies - ORC and MCM ChIP, replication timing - and
    # recorded the origin it called but not, per origin, which study called it. The
    # count is published so that no page has to hard-code it, and so that the front
    # page can say how much of the database rests on a citation this release cannot
    # yet give. Naming the studies per site needs v2's sc_ori_studies tables, which
    # are not in reference/v2/ yet. For cerevisiae the gap is a citation gap rather
    # than an evidence gap: all 286 such sites were checked against the ten
    # genome-wide study tables in the dump and every one is covered by at least one.
    # The pombe sites have NOT been checked - sp_ori_studies was not read - so no
    # claim is made about them.
    with_a_record = {e['accession'] for e in evidence_rows}
    no_record = [o for o in origins if o['accession'] not in with_a_record and o['legacy_id']]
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
        'refutation': 'a negative ARS assay is carried as the ars_negative flag, never as a '
                      'tier: it describes a tested interval, and a site can hold a positive '
                      'and a negative assay at once',
        'datasets': [{k: d[k] for k in ('dataset_id', 'study_pmid', 'species', 'measures',
                                        'counts_towards_tier', 'support_window_bp', 'rank_max')}
                     for d in registry],
        # Every site with no v2 record behind it, not only the ones minted on this run,
        # so that re-running the step does not erase the ones it minted last time.
        'novel_sites': {'n': len(novel_sites),
                        'rule': 'a cluster of calls within %d bp from at least two datasets, '
                                'one of them licensing, matching no site carried from v2'
                                % CLUSTER_BP,
                        'accessions': [o['accession'] for o in novel_sites]},
        'counts': {f'{sp} | {st}': n for (sp, st), n in sorted(counts.items())},
        'refuted': {
            'n_fragments': n_fragments,
            'n_fragments_without_a_site': n_fragments - len(fragments_with_a_site),
            'n_sites_flagged': sum(1 for o in origins if o.get('ars_negative') == 'yes'),
        },
    }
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
            'summary': 'An origin takes the value of its nearest call only when the pairing '
                       'is mutually nearest and within a distance cap set by that assay\'s '
                       'measured positional error.',
            'distance': 'From the origin midpoint to the call\'s anchor point, which is the '
                        'same point against which that dataset\'s positional error was '
                        'measured in docs/study_resolution.csv: the derivative peak for an '
                        'Ok-seq initiation zone, and the midpoint of the 1-minute band for a '
                        'timing peak.',
            'mutual_nearest': 'The call must be the origin\'s nearest call AND the origin '
                              'must be that call\'s nearest origin. This is what stops a '
                              'value being attributed from a call that in fact belongs to a '
                              'neighbouring origin; it also means no call ever supplies two '
                              'origins.',
            'cap_basis': 'The 75th percentile of the assay\'s measured positional error '
                         '(docs/study_resolution.csv). The median is the typical displacement '
                         'of a true pairing and the p90 is dominated by origins the assay '
                         'does not detect at all, so the p75 is the distance within which a '
                         'call still plausibly belongs to this origin. Both caps are well '
                         'inside half the median spacing between neighbouring origins '
                         '(16,671 bp), so a capped call cannot reach past a neighbour.',
            'caps_bp': {'okseq': OKSEQ_CAP_BP, 'replication_time': TREP_CAP_BP},
            'documentation': 'docs/origin_activity_timing.md',
        },
        'datasets': {
            'okseq': {
                'calls': 'docs/' + OKSEQ_CALLS,
                'n_calls': len(okseq_calls),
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
                'n_calls': len(trep_calls),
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
            'okseq': okseq_tally,
            'replication_time': trep_tally,
        },
    }
    ranks.document(rel, rank_counts)
    for name in ('origins.tsv', 'evidence_matrix.tsv'):
        rel['files'][name] = {'md5': hashlib.md5((DATA / name).read_bytes()).hexdigest(),
                              'rows': sum(1 for _ in (DATA / name).open()) - 1}
    (DATA / 'release.json').write_text(json.dumps(rel, indent=2) + '\n')

    print(f'  {len(origins)} sites, {len(novel_sites)} of them with no v2 record '
          f'({len(novel_rows) - len(restated)} minted on this run, '
          f'{len(restated)} restated), {len(matrix)} matrix rows')
    for (sp, st), n in sorted(counts.items()):
        print(f'    {sp:28s} {st:14s} {n:5d}')


if __name__ == '__main__':
    main()

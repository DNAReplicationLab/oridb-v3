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

# Two calls belong to the same novel site if their anchors are within this far.
# It is the largest support window in the registry: a cluster must be tight enough
# that every member could be supporting one origin.
CLUSTER_BP = 1160
# A novel site is published with an interval of at least this width, centred on its
# licensing calls, so that a single-base MCM call becomes a searchable interval.
MIN_NOVEL_WIDTH = 501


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


def nearest(calls: dict[str, list[tuple[int, str]]], chrom: str, start: int, end: int):
    """Nearest call to the interval, as (distance_to_interval, anchor, name)."""
    xs = calls.get(chrom)
    if not xs:
        return None
    pos = [x[0] for x in xs]
    i = bisect.bisect_left(pos, start)
    best = None
    for j in (i - 1, i, i + 1):
        if 0 <= j < len(xs):
            a, name = xs[j]
            d = 0 if start <= a <= end else min(abs(a - start), abs(a - end))
            if best is None or d < best[0]:
                best = (d, a, name)
    return best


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
    for col in ('okseq_activity_oem', 'median_replication_time_composite_min'):
        if col not in header:
            sys.exit(f'origins.tsv has no {col} column: run bin/build_elements.py first')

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
            n = nearest(calls[d['dataset_id']], site['chromosome'],
                        int(site['start']), int(site['end']))
            ok = n is not None and n[0] <= int(d['support_window_bp'])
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
                study_pmid=spec['study_pmid']))
            if ok:
                claimed[ds_id].add(n[2])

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
               'call', 'distance_bp', 'study_pmid'], matrix)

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

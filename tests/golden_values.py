#!/usr/bin/env python3
"""Golden-value tests for a built release, in two layers (code review T2).

    python3 tests/golden_values.py [--data-dir DIR] [--pages] [--write-pinned]

The smoke test asks whether pages render; the checksums ask whether a file is the
one the release describes. Neither asks whether a coordinate, a tier, a value or an
export is RIGHT, which is how 30 of 35 seeded regressions passed CI. These checks do
not re-derive anything with the pipeline's own code: they compare the tables with
values recorded by hand, with the genome sequence, and with each other.

Release-stable layer: tests/golden/release_stable.json, plus invariants coded below.
  Facts that no rebuild of the catalogue should move: assay records (coordinates,
  method, result), element sequences and positions, and rules that must hold in any
  release (one call supports one site; a tier agrees with the evidence; every placed
  element's sequence is the genome's sequence at its coordinates). A failure here is
  a defect, not a new release.

Release-pinned layer: tests/golden/release_pinned.json.
  Per-tier counts and about twenty origins in full, for one named release. It is
  expected to change when a release changes the data, and is changed only by a
  reviewed diff: --write-pinned rewrites it from the release on disk so that the
  diff can be read, never to make a failing check pass unread.

--pages also renders the exports and the API through PHP: every BED export must be
accepted by UCSC bedToBigBed, and each API endpoint must answer with a known field.
It also renders the seven origin pages of the Phase 12 brief and compares what a reader
sees first (status, heading, badges, verdict, caveats, cards, panels and their result
lines) with tests/golden/pages_pinned.json, pinned for one release like the layer above
and changed only by a reviewed diff (--write-pages). Wording is pinned, layout is not.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / 'tests' / 'golden'
STABLE, PINNED = GOLDEN / 'release_stable.json', GOLDEN / 'release_pinned.json'
PAGES = GOLDEN / 'pages_pinned.json'
# The seven examples of Dec_26/origin_page_redesign/origin_page_brief.md: Confirmed with
# chromosomal activity, Confirmed plasmid-only contested weak ARS-negative, Likely,
# Dubious, a v2 record, S. pombe, a merged accession; plus a plain withdrawal.
PAGE_EXAMPLES = ('ODB-SC-0093', 'ODB-SC-0011', 'ODB-SC-0766', 'ODB-SC-0016', 'ODB-SC-0004',
                 'ODB-SP-0329', 'ODB-SC-0831', 'ODB-SC-0830')
GENOMES = ROOT / 'reference' / 'genomes'
PINNED_ORIGINS = (
    'ODB-SC-0001', 'ODB-SC-0009', 'ODB-SC-0011', 'ODB-SC-0041', 'ODB-SC-0063',
    'ODB-SC-0088', 'ODB-SC-0089', 'ODB-SC-0093', 'ODB-SC-0104', 'ODB-SC-0109',
    'ODB-SC-0121', 'ODB-SC-0123', 'ODB-SC-0144', 'ODB-SC-0226', 'ODB-SC-0251',
    'ODB-SC-0421', 'ODB-SC-0505', 'ODB-SC-0506', 'ODB-SC-0651', 'ODB-SC-0831',
    'ODB-SC-0837', 'ODB-SP-0001', 'ODB-SP-0014', 'ODB-SP-0329', 'ODB-SP-0443')
PINNED_COLUMNS = (
    'chromosome', 'start', 'end', 'position', 'origin_basis', 'name', 'status',
    'confirmed_qualifier', 'flags', 'ars_negative', 'n_support',
    'support_kinds', 'okseq_activity_oem', 'okseq_call', 'okseq_distance_bp',
    'median_replication_time_composite_min', 'replication_time_call',
    'replication_time_distance_bp', 'okseq_activity_rank', 'replication_time_rank')

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    if not ok:
        failures.append(what)


def read_tsv(path: Path) -> list[dict[str, str]]:
    lines = path.read_text(encoding='utf-8').rstrip('\n').split('\n')
    header = lines[0].split('\t')
    out = []
    for i, ln in enumerate(lines[1:], start=2):
        f = ln.split('\t')
        if len(f) != len(header):
            failures.append(f'{path.name} line {i}: {len(f)} fields, header has {len(header)}')
            continue
        out.append(dict(zip(header, f)))
    return out


def revcomp(s: str) -> str:
    return s.translate(str.maketrans('ACGTacgt', 'TGCAtgca'))[::-1]


def load_genome(assembly: str) -> dict[str, str]:
    seqs = {}
    d = GENOMES / assembly
    if not d.is_dir():
        return seqs
    for p in sorted(d.glob('*.fa')):
        text = p.read_text()
        name = text.split('\n', 1)[0][1:].split()[0]
        seqs[name] = ''.join(text.split('\n')[1:]).upper()
    return seqs


# ---------------------------------------------------------------- stable layer
def stable(data: Path, t: dict[str, list[dict[str, str]]], rel: dict) -> None:
    golden = json.loads(STABLE.read_text())
    origins = {o['accession']: o for o in t['origins']}

    # Assay records, recorded by hand from the source tables and publications.
    ev = {(e['source_table'], e['source_id'], e['accession']): e for e in t['evidence']}
    for g in golden['assays']:
        key = (g['source_table'], g['source_id'], g['accession'])
        e = ev.get(key)
        check(e is not None, f'stable: assay {key} is missing from evidence.tsv')
        if e:
            for k in ('method', 'chromosome', 'start', 'end', 'source_start', 'source_end'):
                check(e[k] == g[k], f'stable: assay {key} {k} is {e[k]!r}, golden {g[k]!r}')
            if 'result' in g and 'result' in e:
                check(e['result'] == g['result'],
                      f"stable: assay {key} result is {e['result']!r}, golden {g['result']!r}")

    # Element sequences and positions.
    el = {e['accession']: e for e in t['elements']}
    for g in golden['elements']:
        e = el.get(g['accession'])
        check(e is not None, f"stable: element {g['accession']} is missing")
        if e:
            for k in ('chromosome', 'start', 'end', 'strand', 'sequence', 'element_class',
                      'element_type'):
                check(e[k] == g[k], f"stable: element {g['accession']} {k} is {e[k]!r}, "
                                    f"golden {g[k]!r}")

    # Accessions that must resolve: every one ever published is current or retired.
    retired = set()
    if (data / 'retired.tsv').exists():
        retired = {r['accession'] for r in read_tsv(data / 'retired.tsv')}
    for acc in golden['published_accessions']:
        check(acc in origins or acc in retired,
              f'stable: published accession {acc} is neither current nor retired')

    # Invariants.
    sizes = {}
    for g in read_tsv(ROOT / 'reference' / 'genomes.tsv'):
        sizes[(g['assembly'], g['sequence'])] = int(g['length'])
    seen = set()
    for o in t['origins']:
        a = o['accession']
        check(a not in seen, f'invariant: accession {a} appears twice')
        seen.add(a)
        s, e = int(o['start']), int(o['end'])
        check(1 <= s <= e, f'invariant: {a} has start {s} > end {e} or start < 1')
        n = sizes.get((o['assembly'], o['chromosome']))
        if n is not None:
            check(e <= n, f"invariant: {a} ends at {e}, beyond {o['chromosome']} ({n} bp)")
        check(o['assembly'] == {'Saccharomyces cerevisiae': 'sacCer3',
                                'Schizosaccharomyces pombe': 'ASM294v2'}.get(o['species']),
              f"invariant: {a} is on {o['assembly']}")

    positive = collections.defaultdict(int)
    for e in t['evidence']:
        if 'negative' not in e['method']:
            positive[e['accession']] += 1
        check(e['accession'] in origins, f"invariant: evidence for unknown site {e['accession']}")
    for a, o in origins.items():
        check((o['status'] == 'Confirmed') == (positive[a] > 0),
              f"invariant: {a} is {o['status']} with {positive[a]} positive assay record(s)")

    # The matrix: a counting or context call supports one site, and the tier follows
    # from it (v3-first rule, 3.0.0-trial.3). A corroborating call (Reuter) is shown at
    # every row within its limit and is never counted.
    tier_use = {d['dataset_id']: d['tier_use'] for d in rel['tiers']['datasets']}
    holder = {}
    support = collections.defaultdict(list)
    for m in t['evidence_matrix']:
        check(m['accession'] in origins, f"invariant: matrix row for unknown site {m['accession']}")
        if m['supported'] == 'yes':
            k = (m['dataset_id'], m['call'])
            if tier_use.get(m['dataset_id']) != 'corroborates' and \
                    origins.get(m['accession'], {}).get('origin_basis') != 'v2_record':
                check(k not in holder, f'invariant: {k} supports {holder.get(k)} and {m["accession"]}')
                holder[k] = m['accession']
            check(m['held_by'] == '', f"invariant: {m['accession']} supported and held_by set")
            if m['counts_towards_tier'] == 'yes':
                support[m['accession']].append(m['measures'])
                check(tier_use.get(m['dataset_id']) == 'counts',
                      f"invariant: {m['dataset_id']} counts towards the tier but is "
                      f"{tier_use.get(m['dataset_id'])}")
        if m['held_by']:
            check(m['supported'] == 'no', f"invariant: {m['accession']} held by "
                                          f"{m['held_by']} yet supported")
    datasets_species = {d['species'] for d in rel['tiers']['datasets']
                        if d['counts_towards_tier'] == 'yes'}
    for a, o in origins.items():
        kinds = support.get(a, [])
        check(o['n_support'] == str(len(kinds)),
              f"invariant: {a} n_support {o['n_support']}, matrix gives {len(kinds)}")
        if o['status'] == 'Confirmed':
            check(o['confirmed_qualifier'] != '', f'invariant: Confirmed {a} has no qualifier')
            continue
        check(o['confirmed_qualifier'] == '', f'invariant: {a} is not Confirmed but qualified')
        if o['species'] not in datasets_species:
            want = 'Not assessed'
        elif o['origin_basis'] == 'v2_record':
            want = 'v2 record: not supported by v3 data'
        elif 'licensing' in kinds and 'firing' in kinds:
            want = 'Likely'
        else:
            want = 'Dubious'
        check(o['status'] == want, f"invariant: {a} is {o['status']}, its support gives {want}")
        if o['species'] in datasets_species and o['origin_basis'] != 'v2_record':
            check(len(kinds) >= 1, f'invariant: site {a} has no assay and no call of its own')

    # ARS-negative (3.0.0-trial.3): the flag is raised exactly when the negative
    # fragments recorded at a row together span its interval.
    negs = collections.defaultdict(list)
    for e in t['evidence']:
        if e['result'] == 'negative' and e['start']:
            negs[e['accession']].append((int(e['start']), int(e['end'])))
    for a, o in origins.items():
        if o['species'] != 'Saccharomyces cerevisiae':
            continue
        s, e = int(o['start']), int(o['end'])
        reach = s - 1
        for x, y in sorted(negs[a]):
            if x > reach + 1:
                break
            reach = max(reach, y)
        spanned = reach >= e
        check((o['ars_negative'] == 'yes') == spanned,
              f"invariant: {a} ars_negative {o['ars_negative']}, its negative fragments "
              f"{'span' if spanned else 'do not span'} it")

    # Functional intervals (3.0.0-trial.3.1). No S. cerevisiae origin is a single base;
    # the position lies inside the interval; a Confirmed origin's interval is its
    # smallest positive ARS fragment (or 2D-gel fragment, with no ARS record), an MCM
    # origin's is its calls +/- mcm_half_width_bp and an Ok-seq-only origin's its peaks
    # +/- okseq_half_width_bp; position_basis agrees with the interval.
    params = rel['tiers']['origin_construction']['parameters']
    pos_ev = collections.defaultdict(list)
    for ev_row in t['evidence']:
        if ev_row['result'] == 'positive':
            pos_ev[ev_row['accession']].append(ev_row)
    calls_at = collections.defaultdict(list)
    if (data / 'calls.tsv').exists():
        for c in read_tsv(data / 'calls.tsv'):
            if c['tier_use'] == 'counts':
                calls_at[(c['origin'], c['dataset_id'])].append(int(c['anchor']))
    for a, o in origins.items():
        s, e, p = int(o['start']), int(o['end']), int(o['position'])
        check(s <= p <= e, f'invariant: {a} position {p} lies outside {s}-{e}')
        if o['species'] != 'Saccharomyces cerevisiae':
            continue
        check(s < e, f'invariant: S. cerevisiae origin {a} has start = end ({s})')
        ib, pb = o['interval_basis'], o['position_basis']
        check((o['status'] == 'Confirmed') == (ib in ('ars_fragment', '2d_gel_fragment')),
              f"invariant: {a} is {o['status']} with interval_basis {ib}")
        if ib in ('ars_fragment', '2d_gel_fragment'):
            ars = [x for x in pos_ev[a] if x['method'] == 'plasmid (ARS assay)']
            pool = ars if ib == 'ars_fragment' else [x for x in pos_ev[a] if '2D gel' in x['method']]
            check(ib == 'ars_fragment' or not ars, f'invariant: {a} has an ARS record but a 2D-gel interval')
            smallest = min((int(x['end']) - int(x['start']) for x in pool), default=None)
            check(smallest == e - s and any((int(x['start']), int(x['end'])) == (s, e) for x in pool),
                  f'invariant: {a} interval {s}-{e} is not its smallest positive {ib}')
            mcm = calls_at.get((a, 'foss2024_mcm'), [])
            check(pb in ('mcm_call', 'interval_midpoint'), f'invariant: {a} position_basis {pb}')
            if pb == 'interval_midpoint':
                check(p == (s + e) // 2, f'invariant: {a} position {p} is not the midpoint')
            else:
                check(p in mcm, f'invariant: {a} is positioned at {p}, not at one of its MCM calls')
        elif ib == 'mcm_call_pm':
            mcm = calls_at.get((a, 'foss2024_mcm'), [])
            h = params['mcm_half_width_bp']
            check(bool(mcm) and s == max(1, min(mcm) - h) and e >= max(mcm) and e <= max(mcm) + h
                  and pb == 'mcm_call' and p in mcm,
                  f'invariant: {a} interval {s}-{e} is not its MCM calls +/- {h} bp')
        elif ib == 'okseq_peak_pm':
            pk = calls_at.get((a, 'mcguffee2013_okseq'), [])
            h = params['okseq_half_width_bp']
            check(bool(pk) and s == max(1, min(pk) - h) and e <= max(pk) + h and pb == 'okseq_peak'
                  and p in pk, f'invariant: {a} interval {s}-{e} is not its peaks +/- {h} bp')
        else:
            check(ib == 'v2_interval' and pb == 'v2_interval_midpoint' and o['origin_basis'] == 'v2_record',
                  f'invariant: {a} has interval_basis {ib}, position_basis {pb}')

    # Every call relates to a site; every v2 record is accounted for once.
    if (data / 'calls.tsv').exists():
        calls = read_tsv(data / 'calls.tsv')
        keys = collections.Counter((c['dataset_id'], c['call']) for c in calls)
        check(max(keys.values(), default=1) == 1, 'invariant: a call appears twice in calls.tsv')
        for c in calls:
            if c['tier_use'] == 'counts':
                check(c['assignment'] in ('created', 'joined') and c['origin'] in origins,
                      f"invariant: counting call {c['call']} is {c['assignment']} at {c['origin']!r}")
        for ds, n in rel['calls']['counts'].items():
            check(sum(n.values()) == sum(1 for c in calls if c['dataset_id'] == ds),
                  f'invariant: release.json calls.counts {ds} differs from calls.tsv')
    if (data / 'v2_associations.tsv').exists():
        assoc = read_tsv(data / 'v2_associations.tsv')
        check(len({r['v2_accession'] for r in assoc}) == len(assoc),
              'invariant: a v2 record appears twice in v2_associations.tsv')
        for r in assoc:
            check(r['accession'] in origins or r['accession'] in retired,
                  f"invariant: v2 record {r['v2_accession']} resolves to unknown {r['accession']}")
            if r['outcome'] == 'merged into a v3 origin':
                check(r['v2_accession'] in retired,
                      f"invariant: merged v2 record {r['v2_accession']} has no tombstone")

    # A value comes only from the call the matrix assigned.
    assigned = {(m['accession'], m['dataset_id']): m for m in t['evidence_matrix']
                if m['supported'] == 'yes'}
    for a, o in origins.items():
        for ds, call_col, dist_col in (('mcguffee2013_okseq', 'okseq_call', 'okseq_distance_bp'),
                                       ('muller2014_trep', 'replication_time_call',
                                        'replication_time_distance_bp')):
            m = assigned.get((a, ds))
            check(o[call_col] == (m['call'] if m else ''),
                  f'invariant: {a} {call_col} {o[call_col]!r} is not its assigned call')
            check(o[dist_col] == (m['distance_bp'] if m else ''),
                  f'invariant: {a} {dist_col} {o[dist_col]!r} differs from the matrix')

    # Elements: linked to a site that exists, and the genome's own sequence.
    genome = load_genome('sacCer3')
    check(bool(genome) or not GENOMES.exists(), 'invariant: reference/genomes/sacCer3 unreadable')
    for e in t['elements']:
        for acc in [a for a in e.get('origin_accessions', e['origin_accession']).split(';') if a]:
            check(acc in origins, f"invariant: {e['accession']} links to unknown site {acc}")
        if e['origin_accession']:
            check(e['origin_accession'] in e.get('origin_accessions', e['origin_accession']).split(';'),
                  f"invariant: {e['accession']} primary link is not among its links")
        if e['start'] and genome:
            s, n = int(e['start']), int(e['end'])
            seq = genome[e['chromosome']][s - 1:n]
            if e['strand'] == '-':
                seq = revcomp(seq)
            check(seq == e['sequence'].upper(),
                  f"invariant: {e['accession']} sequence is not sacCer3 {e['chromosome']}:{s}-{n}")

    # release.json describes these tables.
    counts = collections.Counter((o['species'], o['status']) for o in t['origins'])
    for key, n in rel['tiers']['counts'].items():
        sp, st = key.split(' | ')
        check(counts[(sp, st)] == n, f'invariant: release.json says {key} = {n}, table has '
                                     f'{counts[(sp, st)]}')
    check(sum(rel['tiers']['counts'].values()) == len(t['origins']),
          'invariant: release.json tier counts do not add up to origins.tsv')
    for name, meta in rel['files'].items():
        check(meta['rows'] == len(t[name[:-4]]) if name[:-4] in t else True,
              f'invariant: release.json says {name} has {meta["rows"]} rows')
    check(rel['tiers']['ars_negative']['n_fragments'] == len(t['ars_negative_fragments']),
          'invariant: release.json tiers.ars_negative.n_fragments differs from ars_negative_fragments.tsv')
    check(rel['v2_sources']['n_pairs'] == len(t['v2_sources']),
          'invariant: release.json v2_sources.n_pairs differs from v2_sources.tsv')
    cited = {e['pmid'] for e in t['evidence'] if e['pmid']} | {
        v['pmid'] for v in t['v2_sources'] if v['pmid']}
    have = {s['pmid'] for s in t['studies']}
    check(cited <= have, f'invariant: cited PMID(s) with no studies.tsv row: '
                         f'{sorted(cited - have)[:5]}')
    check(len(have) == len(t['studies']), 'invariant: studies.tsv repeats a PMID')
    sc = [o for o in t['origins'] if o['species'] == 'Saccharomyces cerevisiae']
    ds = [d for d in rel['tiers']['datasets'] if d['species'] == 'Saccharomyces cerevisiae']
    check(len(t['evidence_matrix']) == len(sc) * len(ds),
          f"invariant: evidence_matrix.tsv has {len(t['evidence_matrix'])} rows, expected "
          f'{len(sc)} sites x {len(ds)} datasets')
    # Ranks: 1 is the highest efficiency and the earliest time, ties share the rank.
    for col, prefix, best in (('okseq_activity_oem', 'okseq_activity', max),
                              ('median_replication_time_composite_min', 'replication_time', min)):
        ranked = [o for o in t['origins'] if o[col]]
        if ranked:
            top = best(ranked, key=lambda o: float(o[col]))
            check(top[prefix + '_rank'] == '1',
                  f"invariant: {top['accession']} has the {'highest' if best is max else 'lowest'} "
                  f"{col} but {prefix}_rank {top[prefix + '_rank']!r}")


# ---------------------------------------------------------------- pinned layer
def pinned_snapshot(t: dict[str, list[dict[str, str]]], rel: dict) -> dict:
    origins = {o['accession']: o for o in t['origins']}
    linked = collections.defaultdict(list)
    for e in t['elements']:
        for acc in [a for a in e.get('origin_accessions', e['origin_accession']).split(';') if a]:
            linked[acc].append(e['accession'])
    snap = {'release': rel['release'], 'tier_counts': rel['tiers']['counts'],
            'n_origins': len(t['origins']), 'n_evidence': len(t['evidence']),
            'n_elements': len(t['elements']), 'n_ars_negative_fragments': len(t['ars_negative_fragments']),
            'n_studies': len(t['studies']), 'n_v2_sources': len(t['v2_sources']),
            'n_matrix_rows': len(t['evidence_matrix']),
            'n_calls': len(t['calls']) if 'calls' in t else None,
            'n_v2_associations': len(t['v2_associations']) if 'v2_associations' in t else None,
            'origins': {}}
    for a in PINNED_ORIGINS:
        o = origins.get(a)
        snap['origins'][a] = None if o is None else dict(
            {c: o.get(c, '') for c in PINNED_COLUMNS}, elements=sorted(linked[a]))
    return snap


def pinned(t: dict[str, list[dict[str, str]]], rel: dict) -> None:
    golden = json.loads(PINNED.read_text())
    have = pinned_snapshot(t, rel)
    check(golden['release'] == have['release'],
          f"pinned: tests/golden/release_pinned.json describes {golden['release']}, the "
          f"release is {have['release']}: review the pinned values for this release")
    for k in ('tier_counts', 'n_origins', 'n_evidence', 'n_elements', 'n_ars_negative_fragments',
              'n_studies', 'n_v2_sources', 'n_matrix_rows', 'n_calls', 'n_v2_associations'):
        check(golden[k] == have[k], f'pinned: {k} is {have[k]}, pinned {golden[k]}')
    for a, g in golden['origins'].items():
        h = have['origins'].get(a)
        if g is None or h is None:
            check(g == h, f'pinned: {a} is {"absent" if h is None else "present"}, pinned '
                          f'{"absent" if g is None else "present"}')
            continue
        for k in g:
            check(g[k] == h.get(k), f'pinned: {a} {k} is {h.get(k)!r}, pinned {g[k]!r}')


# ---------------------------------------------------------------- pages layer
def php_page(script: str, query: dict, data: Path) -> tuple[str, int]:
    code = ('$_GET = json_decode(' + repr(json.dumps(query)).replace('\\\\', '\\') + ', true);'
            '$_SERVER["REQUEST_METHOD"]="GET";'
            'register_shutdown_function(function(){fwrite(STDERR, "\\nHTTP_STATUS:" . '
            '(http_response_code() ?: 200) . "\\n");});'
            f'chdir({json.dumps(str(ROOT / "public"))}); require {json.dumps(str(ROOT / "public" / script))};')
    p = subprocess.run([os.environ.get('PHP', 'php'), '-r', code], capture_output=True, text=True)
    status = 0
    for ln in p.stderr.splitlines():
        if ln.startswith('HTTP_STATUS:'):
            status = int(ln.split(':')[1])
    return p.stdout, status


def pages(data: Path, t: dict[str, list[dict[str, str]]]) -> None:
    if data.resolve() != (ROOT / 'public' / 'data').resolve():
        failures.append('pages: the PHP pages read public/data; run --pages against it')
        return
    tool = shutil.which('bedToBigBed')
    check(tool is not None, 'pages: bedToBigBed is not on PATH (CI installs it)')
    sizes = collections.defaultdict(list)
    for g in read_tsv(ROOT / 'reference' / 'genomes.tsv'):
        sizes[g['assembly']].append(f"{g['sequence']}\t{g['length']}")
    species = sorted({o['species'] for o in t['origins']})
    with tempfile.TemporaryDirectory() as tmp:
        for sp in species:
            asm = next(o['assembly'] for o in t['origins'] if o['species'] == sp)
            for fmt in ('bed', 'elements'):
                if fmt == 'elements' and sp != 'Saccharomyces cerevisiae':
                    continue
                out, status = php_page('export.php', {'format': fmt, 'species': sp}, data)
                check(status == 200, f'pages: export {fmt} {sp} answered {status}')
                lines = [ln for ln in out.split('\n') if ln and not ln.startswith(('track', '#'))]
                check(len(lines) > 0, f'pages: export {fmt} {sp} is empty')
                if fmt == 'bed':
                    n = sum(1 for o in t['origins'] if o['species'] == sp)
                    check(len(lines) == n, f'pages: export bed {sp} has {len(lines)} rows, '
                                           f'origins.tsv has {n}')
                    # 0-based starts: ODB-SC-0001 starts at 650, so the BED says 649.
                    first = {ln.split('\t')[3].split('_')[0]: ln.split('\t') for ln in lines}
                    for o in t['origins']:
                        if o['species'] == sp and o['accession'] in first:
                            f = first[o['accession']]
                            check(int(f[1]) == int(o['start']) - 1 and int(f[2]) == int(o['end']),
                                  f"pages: export bed {o['accession']} is {f[1]}-{f[2]}, "
                                  f"expected {int(o['start']) - 1}-{o['end']}")
                if tool and sizes.get(asm):
                    bed, cs, bb = (Path(tmp) / f'{fmt}.{asm}.{x}' for x in ('bed', 'sizes', 'bb'))
                    bed.write_text('\n'.join(sorted(lines, key=lambda l: (l.split('\t')[0],
                                                                          int(l.split('\t')[1]))))
                                   + '\n')
                    cs.write_text('\n'.join(sizes[asm]) + '\n')
                    ncol = len(lines[0].split('\t'))
                    p = subprocess.run([tool, f'-type=bed{ncol}', str(bed), str(cs), str(bb)],
                                       capture_output=True, text=True)
                    check(p.returncode == 0,
                          f'pages: bedToBigBed rejects export {fmt} {sp}: {p.stderr.strip()[:200]}')
    for script, query, field, value in (
            ('api/origin.php', {'id': 'ODB-SC-0144'}, 'name', 'ARS416'),
            ('api/origin.php', {'id': 'ODB-SP-0001'}, 'species', 'Schizosaccharomyces pombe'),
            ('api/origins.php', {'chr': 'chrIV'}, 'accession', 'ODB-SC-0144')):
        out, status = php_page(script, query, data)
        check(status == 200, f'pages: {script} {query} answered {status}')
        try:
            body = json.loads(out)
        except ValueError:
            failures.append(f'pages: {script} {query} is not JSON')
            continue
        rows = body if isinstance(body, list) else body.get('origins', body.get('data', [body]))
        rows = rows if isinstance(rows, list) else [rows]
        check(any(isinstance(r, dict) and r.get(field) == value for r in rows),
              f'pages: {script} {query} has no {field} = {value}')
    out, status = php_page('api/origin.php', {'id': 'ODB-SC-9999'}, data)
    check(status == 404, f'pages: api/origin.php for an unknown accession answered {status}')
    api_v1(data, t)


def api_v1(data: Path, t: dict[str, list[dict[str, str]]]) -> None:
    """API version 1 against the tables it serves (code review A6; site review R094, R107):
    each endpoint's values recomputed from the release files, typed as the data dictionary
    says, and every bad request answered 400."""
    rel = json.loads((data / 'release.json').read_text(encoding='utf-8'))
    types = {c['name']: c['type'] for c in rel['schema']['tables']['origins.tsv']['columns']}

    def get(script, query, want=200):
        out, status = php_page(script, query, data)
        check(status == want, f'api: {script} {query} answered {status}, expected {want}')
        try:
            return json.loads(out)
        except ValueError:
            failures.append(f'api: {script} {query} is not JSON')
            return {}

    def typed(col, v):
        ty = types.get(col, 'text')
        if ty == 'list':
            return v.split(';') if v else []
        if v == '':
            return None
        return int(v) if ty == 'integer' else float(v) if ty == 'decimal' else v

    by_acc = {o['accession']: o for o in t['origins']}
    for acc in ('ODB-SC-0144', 'ODB-SP-0001', next(o['accession'] for o in t['origins']
                                                    if o['status'] == 'v2 record: not supported by v3 data')):
        b = get('api/v1/origin.php', {'id': acc})
        o = b.get('origin', {})
        check(o == {k: typed(k, v) for k, v in by_acc[acc].items()},
              f'api: v1 origin {acc} is not its typed row of origins.tsv')
        n_ev = sum(1 for e in t['evidence'] if e['accession'] == acc)
        n_ds = sum(1 for m in t['evidence_matrix'] if m['accession'] == acc)
        n_v2 = sum(1 for v in t['v2_sources'] if v['accession'] == acc)
        n_calls = sum(1 for c in t['calls'] if c['origin'] == acc and c['assignment'] != 'unassigned')
        n_el = sum(1 for e in t['elements'] if acc in e['origin_accessions'].split(';'))
        for key, want in (('evidence', n_ev), ('dataset_support', n_ds), ('v2_sources', n_v2),
                          ('calls', n_calls), ('elements', n_el)):
            check(len(b.get(key, [])) == want, f'api: v1 origin {acc} has {len(b.get(key, []))} {key}, '
                                                f'the release has {want}')
        check(b.get('api_version') == '1' and b.get('release') == rel['release'],
              f'api: v1 origin {acc} does not name the API version and release')
    if t['retired']:
        r = t['retired'][0]
        b = get('api/v1/origin.php', {'id': r['accession']}, 410)
        check(b.get('retired_in') == r['retired_in'] and b.get('merged_into') == (r['merged_into'] or None),
              f"api: v1 410 for {r['accession']} does not carry its retired.tsv row")
    get('api/v1/origin.php', {'id': 'ODB-SC-9999'}, 404)
    sc = 'Saccharomyces cerevisiae'
    chr_iv = [o for o in t['origins'] if o['species'] == sc and o['chromosome'] == 'chrIV']
    b = get('api/v1/origins.php', {'species': sc, 'chr': 'IV', 'limit': '1000'})
    check(b.get('total') == len(chr_iv) and len(b.get('origins', [])) == min(1000, len(chr_iv)),
          f"api: v1 origins on chrIV: {b.get('total')}, the release has {len(chr_iv)}")
    starts = [o['start'] for o in b.get('origins', [])]
    check(starts == sorted(starts), 'api: v1 origins are not in genome order')
    for q, want in ((('tier', 'Confirmed'), sum(1 for o in t['origins'] if o['status'] == 'Confirmed')),
                    (('ars_negative', 'yes'), sum(1 for o in t['origins'] if o['ars_negative'] == 'yes')),
                    (('flag', 'contested'), sum(1 for o in t['origins'] if 'contested' in o['flags'].split(';')))):
        b = get('api/v1/origins.php', {q[0]: q[1], 'limit': '1'})
        check(b.get('total') == want, f"api: v1 origins {q[0]}={q[1]} total {b.get('total')}, the release has {want}")
    b = get('api/v1/origins.php', {'limit': '10', 'offset': '20'})
    check(b.get('offset') == 20 and len(b.get('origins', [])) == 10 and b.get('total') == len(t['origins'])
          and 'offset=30' in (b.get('next') or ''), 'api: v1 origins does not page')
    b = get('api/v1/release.php', {})
    files = b.get('files', {})
    check(sorted(files) == sorted(list(rel['files']) + ['release.json', 'LICENSE']),
          'api: v1 release does not list every release file')
    for f, meta in rel['files'].items():
        check(files.get(f, {}).get('sha256') == meta['sha256'], f'api: v1 release gives the wrong sha256 for {f}')
    check(b.get('schema', {}).get('tables') == rel['schema']['tables'], 'api: v1 release omits the data dictionary')
    # Crafted bad requests: 400, never other data.
    for script, query in (('api/v1/origin.php', {'id': 'ODB-SC-14'}),
                          ('api/v1/origin.php', {'id': 'ODB-SC-0144', 'format': 'xml'}),
                          ('api/v1/origins.php', {'limit': '0'}), ('api/v1/origins.php', {'limit': '1001'}),
                          ('api/v1/origins.php', {'offset': '-1'}), ('api/v1/origins.php', {'from': '9', 'to': '3'}),
                          ('api/v1/origins.php', {'tier': 'confirmed'}), ('api/v1/origins.php', {'chr': 'chrXX'}),
                          ('api/v1/origins.php', {'species': 'Homo sapiens'}), ('api/v1/origins.php', {'flag': 'x'}),
                          ('api/v1/origins.php', {'ars_negative': 'maybe'}), ('api/v1/origins.php', {'refuted': 'yes'}),
                          ('api/v1/release.php', {'x': '1'})):
        b = get(script, query, 400)
        check(b.get('status') == 400 and 'origins' not in b and 'origin' not in b,
              f'api: {script} {query} answered data, not an error')
    for query in ({'format': 'tsv', 'tier': 'Bogus'}, {'format': 'tsv', 'chr': 'chrIV'},
                  {'format': 'matrix', 'species': sc}, {'format': 'bed'}, {'format': 'archive', 'x': '1'},
                  {'format': 'file', 'name': 'origins'}, {'format': 'file', 'name': '../app/Data.php'}):
        out, status = php_page('export.php', query, data)
        check(status == 400 and out.startswith('Bad request'), f'api: export.php {query} answered {status}')
    # The unversioned record keeps the trial.3.1 vocabulary for existing clients.
    b = get('api/origin.php', {'id': 'ODB-SC-0144'})
    check(all(e.get('element_type') in ('confirmed', 'predicted') for e in b.get('elements', [])),
          'api: the unversioned record no longer says element_type confirmed')


def _plain(fragment: str) -> str:
    import html as _html
    import re as _re
    t = _re.sub(r'<(script|style)\b.*?</\1>', '', fragment, flags=_re.S)
    t = _html.unescape(_re.sub(r'<[^>]+>', ' ', t))
    return _re.sub(r'\s+', ' ', t).strip()


def page_facts(acc: str) -> dict:
    """What a reader sees first on an origin page, as text."""
    import re as _re
    out, status = php_page('origin.php', {'id': acc}, ROOT / 'public' / 'data')
    f: dict = {'status': status, 'h1': _plain((_re.findall(r'<h1[^>]*>(.*?)</h1>', out, _re.S) or [''])[0])}
    if status == 301:
        m = _re.search(r'<a class="go" href="([^"]+)"', out)
        f['redirect'] = m.group(1).replace('&amp;', '&') if m else ''
        return f
    if status != 200:
        return f
    m = _re.search(r'<ul class="badges"[^>]*>(.*?)</ul>', out, _re.S)
    f['badges'] = [_plain(x) for x in _re.findall(r'<li[^>]*>(.*?)</li>', m.group(1), _re.S)] if m else []
    m = _re.search(r'<p class="verdict">(.*?)</p>', out, _re.S)
    f['verdict'] = _plain(m.group(1)) if m else ''
    m = _re.search(r'<aside class="caveats[^"]*"[^>]*>(.*?)</aside>', out, _re.S)
    f['caveats'] = [_plain(x) for x in _re.findall(r'<li>(.*?)</li>', m.group(1), _re.S)] if m else []
    m = _re.search(r'<dl class="glance">(.*?)</dl>', out, _re.S)
    f['cards'] = [[_plain(k), _plain(v)] for k, v in _re.findall(r'<dt>(.*?)</dt><dd>(.*?)</dd>', m.group(1), _re.S)] if m else []
    f['panels'] = [[_plain(t), _plain(r)] for t, r in _re.findall(
        r'<section class="panel"[^>]*>\s*<header>\s*<h2[^>]*>(.*?)</h2>\s*(?:<p class="result">(.*?)</p>)?', out, _re.S)]
    return f


def origin_pages(write: bool = False) -> None:
    have = {a: page_facts(a) for a in PAGE_EXAMPLES}
    if write:
        PAGES.write_text(json.dumps({'release': json.loads((ROOT / 'public' / 'data' / 'release.json').read_text())['release'],
                                     'pages': have}, indent=1, ensure_ascii=False) + '\n')
        print(f'wrote {PAGES.relative_to(ROOT)}: review the diff before committing it')
        return
    golden = json.loads(PAGES.read_text())
    for a, g in golden['pages'].items():
        h = have.get(a) or page_facts(a)
        for k in g:
            check(g[k] == h.get(k), f'pages: origin.php?id={a} {k} is {h.get(k)!r}, pinned {g[k]!r}')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--data-dir', type=Path, default=ROOT / 'public' / 'data')
    ap.add_argument('--pages', action='store_true', help='also check exports and the API')
    ap.add_argument('--write-pages', action='store_true',
                    help='rewrite tests/golden/pages_pinned.json from the rendered pages, for review')
    ap.add_argument('--write-pinned', action='store_true',
                    help='rewrite tests/golden/release_pinned.json from this release, for review')
    args = ap.parse_args()
    data = args.data_dir
    rel = json.loads((data / 'release.json').read_text())
    t = {n[:-4]: read_tsv(data / n) for n in ('origins.tsv', 'evidence.tsv', 'elements.tsv',
                                              'evidence_matrix.tsv', 'ars_negative_fragments.tsv',
                                              'studies.tsv', 'v2_sources.tsv', 'calls.tsv',
                                              'v2_associations.tsv', 'retired.tsv')
         if (data / n).exists()}
    if args.write_pages:
        origin_pages(write=True)
        return
    if args.write_pinned:
        PINNED.write_text(json.dumps(pinned_snapshot(t, rel), indent=1, ensure_ascii=False) + '\n')
        print(f'wrote {PINNED.relative_to(ROOT)}: review the diff before committing it')
        return
    stable(data, t, rel)
    pinned(t, rel)
    if args.pages:
        pages(data, t)
        if data.resolve() == (ROOT / 'public' / 'data').resolve():
            origin_pages()
    for f in failures[:25]:
        print('FAIL  ' + f)
    if len(failures) > 25:
        print(f'FAIL  ... and {len(failures) - 25} more')
    layers = 'stable, pinned' + (', pages' if args.pages else '')
    print(f'golden values ({layers}): {len(failures)} failure(s)')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()

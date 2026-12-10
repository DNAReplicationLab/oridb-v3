#!/usr/bin/env python3
"""Stamp counts and rule text from the release into README.md and docs/*.md.

    python3 bin/render_docs.py           # rewrite every generated block
    python3 bin/render_docs.py --check   # exit 1, writing nothing, if any block is stale

A document marks a generated block with a pair of comments:

    <!-- BEGIN generated:NAME -->
    <!-- END generated:NAME -->

and everything between them is replaced by the block NAME, built from
public/data/release.json and the released tables. Counts and rules copied into the
README and the method notes by hand went stale twice, and a note once printed a rule
the build had dropped (code review D1, D2; site review R007, R010). The pages print the
same text from release.json, so a page and a document cannot disagree. CI runs --check.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oridb.paths import ROOT  # noqa: E402
from oridb.tsv import read_rows  # noqa: E402
DATA = ROOT / 'public' / 'data'
SITE = 'https://v3.oridb.org/'
MARK = re.compile(r'(<!-- BEGIN generated:([a-z0-9-]+) -->\n)(.*?)(<!-- END generated:\2 -->)',
                  re.S)


def read_tsv(name: str) -> list[dict[str, str]]:
    return read_rows(DATA / name)


def md(text: str) -> str:
    """Release text to Markdown: a site-relative link becomes an absolute one."""
    return re.sub(r'\]\(([a-z0-9_\-]+\.php(?:#[A-Za-z0-9_\-]+)?)\)', rf']({SITE}\1)', text)


def n(x: int) -> str:
    return f'{x:,}'


def blocks(rel: dict) -> dict[str, str]:
    origins = read_tsv('origins.tsv')
    species = sorted({o['species'] for o in origins})
    counts = rel['tiers']['counts']
    # The tiers in the release's own order (release.json tiers.definitions).
    tiers = list(rel['tiers']['definitions'])
    out = {}

    rows = ['| | ' + ' | '.join(f'*{s}*' for s in species) + ' |',
            '|---|' + '---:|' * len(species)]
    rows.append('| Rows of origins.tsv | ' + ' | '.join(n(sum(1 for o in origins if o['species'] == s))
                                                       for s in species) + ' |')
    for t in tiers:
        rows.append(f'| {t} | ' + ' | '.join(n(counts.get(f'{s} | {t}', 0)) for s in species) + ' |')
    out['counts'] = '\n'.join([
        f"Release `{rel['release']}`, generated {rel['generated']}: "
        f"{n(len(origins))} rows in `origins.tsv` (sites, OriDB v2 records that no site "
        f"matches, and *S. pombe* sites), {n(rel['files']['evidence.tsv']['rows'])} assay "
        f"records, {n(rel['files']['elements.tsv']['rows'])} elements and "
        f"{n(rel['files']['studies.tsv']['rows'])} cited publications. "
        f"{n(rel['tiers']['novel_sites']['n'])} site(s) have no OriDB v2 record; "
        f"{n(rel.get('retired', {}).get('n', 0))} accession(s) have been withdrawn "
        '(`retired.tsv`).', '', *rows])
    basis = rel['tiers'].get('counts_by_basis', {})
    if basis:
        out['counts'] += '\n\n| *S. cerevisiae* row | ' + ' | '.join(
            t for t in tiers if any(k.endswith(' | ' + t) for k in basis)) + ' |\n|---|' + '---:|' * len(
            [t for t in tiers if any(k.endswith(' | ' + t) for k in basis)]) + '\n' + '\n'.join(
            f'| {b} | ' + ' | '.join(n(basis.get(f'{b} | {t}', 0)) for t in tiers
                                      if any(k.endswith(' | ' + t) for k in basis)) + ' |'
            for b in ('mcm_locus', 'okseq_only', 'assay_only', 'v2_record'))

    defs = rel['tiers']['definitions']
    out['tier-definitions'] = '\n'.join(
        [f'- **{t}.** {md(defs[t])}' for t in tiers]
        + ['', f"A negative ARS assay is a flag, not a tier: {md(rel['ars_negative_definition'])}"])

    out['tier-steps'] = '\n'.join(f'{i}. {md(s)}' for i, s in enumerate(rel['tiers']['steps'], 1))

    sr = rel['support_rule']
    out['support-rule'] = '\n'.join(f'> {md(sr[k])}' + ('\n>' if k != 'anchors' else '')
                                    for k in ('limit', 'one_call_one_site', 'anchors'))

    ds = ['| dataset | PMID | measures | tier use | independent of OriDB | window | rank cut |',
          '|---|---|---|---|---|---:|---:|']
    for d in rel['tiers']['datasets']:
        ds.append(f"| `{d['dataset_id']}` | {d['study_pmid']} | {d['measures']} | "
                  f"{d['tier_use']} | {d['independent_of_oridb']} | "
                  f"{n(int(d['support_window_bp']))} bp | {d['rank_max'] or '-'} |")
    ds += ['', '`counts`: counts towards the tier and may create a site. `corroborates`: shown '
               'beside a site, never counted, never creates or promotes one. `context`: '
               'recorded in the evidence matrix, excluded from the tier.']
    out['datasets'] = '\n'.join(ds)

    matrix = read_tsv('evidence_matrix.tsv')
    sup = collections.Counter(m['dataset_id'] for m in matrix if m['supported'] == 'yes')
    held = collections.Counter(m['dataset_id'] for m in matrix if m['held_by'])
    sc = ['| dataset | rows supported | calls held by another site |', '|---|---:|---:|']
    for d in rel['tiers']['datasets']:
        sc.append(f"| `{d['dataset_id']}` | {n(sup[d['dataset_id']])} | {n(held[d['dataset_id']])} |")
    out['support-counts'] = '\n'.join(sc)

    notes = []
    for p in sorted((ROOT / 'docs').glob('*.md')):
        title = p.read_text(encoding='utf-8').split('\n', 1)[0].lstrip('# ').strip()
        notes.append(f'- [`docs/{p.name}`](docs/{p.name}): {title}.')
    notes.append('- [`docs/history/`](docs/history/): superseded proposals, reviews and decision '
                 'logs, kept as a record and not maintained.')
    out['method-notes'] = '\n'.join(notes)

    src = ['| source | contributes | records | PMID |', '|---|---|---:|---|']
    for s in rel['data_sources']:
        rec = n(s['records']) if isinstance(s['records'], int) else '-'
        src.append(f"| `{s['source']}` | {s['contributes']} | {rec} | {s['pmid'] or '-'} |")
    out['data-sources'] = '\n'.join(src)

    els = [e for e in read_tsv('elements.tsv') if e['element_class'] == 'A']
    groups = [('confirmed', [e for e in els if e['element_type'] == 'confirmed'])]
    for t in sorted({e['source_table'] for e in els if e['element_type'] == 'predicted'}):
        groups.append((f'predicted, {t}', [e for e in els if e['element_type'] == 'predicted'
                                           and e['source_table'] == t]))
    groups.append(('predicted, all sources', [e for e in els if e['element_type'] == 'predicted']))
    sc_rows = ['| A elements | n | scored | median score |', '|---|---:|---:|---:|']
    for label, g in groups:
        scored = [e for e in g if e['motif_score']]
        med = (f"{statistics.median(float(e['motif_score']) for e in scored):.2f} bits "
               f"({statistics.median(int(e['motif_score_pct']) for e in scored):.0f}%)"
               if scored else '-')
        sc_rows.append(f'| {label} | {n(len(g))} | {n(len(scored))} | {med} |')
    unscored = sum(1 for e in els if not e['motif_score'])
    out['acs-scoring'] = '\n'.join(sc_rows + [
        '', f'{n(unscored)} of {n(len(els))} A elements cannot be scored, because they cannot be '
            'placed in sacCer3.'])

    out['data-dictionary'] = data_dictionary()

    am = rel['acs_motif']
    up = am['core_columns'][0] - 1
    cols = ['| column | offset from core start | information (bits) |', '|---:|---:|---:|']
    for i, v in enumerate(am['information_by_column'], 1):
        cols.append(f'| {i} | {i - 1 - up:+d} | {v:.2f} |')
    out['acs-columns'] = '\n'.join(cols)
    return out


def data_dictionary() -> str:
    """Every released table and column, from schema/released_tables.json (D5, R091)."""
    schema = json.loads((ROOT / 'schema' / 'released_tables.json').read_text(encoding='utf-8'))
    out = []
    for name, t in schema['tables'].items():
        when = f" Published from {t['published_from']}." if t.get('published_from') else ''
        out += [f'### `{name}`', '', t['description'] + when + ' Key: '
                + ', '.join(f'`{k}`' for k in t['key']) + '.', '',
                '| column | meaning | type | unit | values | blank means |',
                '|---|---|---|---|---|---|']
        for c in t['columns']:
            vals = ', '.join(f'`{v}`' for v in c.get('allowed', []))
            if c.get('reserved'):
                vals += ('; ' if vals else '') + 'reserved: ' + ', '.join(
                    f'`{v}`' for v in c['reserved']) + f" ({c['reserved_note']})"
            blank = c['blank'] if c['blank'] is not None else 'never blank'
            desc = c['description'].replace('|', '/')
            out.append(f"| `{c['name']}` | {desc} | {c['type']} | {c.get('unit', '') or '-'} | "
                       f"{vals or '-'} | {blank} |")
        out.append('')
    return '\n'.join(out).rstrip('\n')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    rel = json.loads((DATA / 'release.json').read_text(encoding='utf-8'))
    built = blocks(rel)
    stale, unknown = [], []
    for p in [ROOT / 'README.md'] + sorted((ROOT / 'docs').glob('*.md')):
        text = p.read_text(encoding='utf-8')

        def sub(m: re.Match) -> str:
            name = m.group(2)
            if name not in built:
                unknown.append(f'{p.relative_to(ROOT)}: {name}')
                return m.group(0)
            return m.group(1) + built[name] + '\n' + m.group(4)

        new = MARK.sub(sub, text)
        if new != text:
            stale.append(str(p.relative_to(ROOT)))
            if not args.check:
                p.write_text(new, encoding='utf-8')
    if unknown:
        sys.exit('render_docs: unknown generated block(s): ' + ', '.join(unknown))
    if args.check:
        if stale:
            sys.exit('render_docs: generated text differs from release.json in '
                     + ', '.join(stale) + ': run python3 bin/render_docs.py and commit')
        print('ok    every generated block matches release.json')
    else:
        print('rewrote: ' + (', '.join(stale) if stale else 'nothing'))


if __name__ == '__main__':
    main()

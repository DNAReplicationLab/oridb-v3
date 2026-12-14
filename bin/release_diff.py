#!/usr/bin/env python3
"""What changed between two releases, table by table: rows added, removed and changed.

    python3 bin/release_diff.py OLD_DIR NEW_DIR [--markdown] [--detail TABLE]
    python3 bin/release_diff.py --git REF [NEW_DIR]      # OLD is public/data at a commit

Each released table is compared by its key (an origin by accession, an evidence
record by origin, source table and source id, and so on), so a reordered file is not
reported as changed. A changed row is one whose key is in both releases and whose
values differ; the columns that differ are counted. CHANGELOG.md quotes this output
for every release, so that each byte change to the data is stated and sized.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYS = {
    'origins.tsv': ('accession',),
    'evidence.tsv': ('accession', 'source_table', 'source_id', 'method'),
    'studies.tsv': ('pmid',),
    'ars_negative_fragments.tsv': ('fragment_id',),
    'retired.tsv': ('accession',),
    'v2_sources.tsv': ('accession', 'study'),
    'elements.tsv': ('accession',),
    'evidence_matrix.tsv': ('accession', 'dataset_id'),
}


def parse(text: str | None) -> tuple[list[str], dict[tuple, dict[str, str]], int]:
    if text is None:
        return [], {}, 0
    lines = text.rstrip('\n').split('\n')
    header = lines[0].split('\t')
    rows = [dict(zip(header, ln.split('\t'))) for ln in lines[1:] if ln]
    return header, rows, len(rows)


def load(source, name: str) -> str | None:
    if isinstance(source, Path):
        p = source / name
        return p.read_text(encoding='utf-8') if p.exists() else None
    r = subprocess.run(['git', 'show', f'{source}:public/data/{name}'], cwd=ROOT,
                       capture_output=True)
    return r.stdout.decode('utf-8') if r.returncode == 0 else None


def compare(old_src, new_src, name: str) -> dict:
    ot, nt = load(old_src, name), load(new_src, name)
    oh, orows, _ = parse(ot)
    nh, nrows, _ = parse(nt)
    key = KEYS[name]
    om = {tuple(r.get(k, '') for k in key): r for r in orows}
    nm = {tuple(r.get(k, '') for k in key): r for r in nrows}
    dup = (len(om) != len(orows)) or (len(nm) != len(nrows))
    added = sorted(set(nm) - set(om))
    removed = sorted(set(om) - set(nm))
    cols = collections.Counter()
    changed = []
    for k in sorted(set(om) & set(nm)):
        diff = [c for c in sorted(set(oh) | set(nh)) if om[k].get(c) != nm[k].get(c)
                and c in oh and c in nh]
        if diff:
            changed.append((k, diff))
            cols.update(diff)
    return dict(name=name, old_rows=len(orows), new_rows=len(nrows), added=added,
                removed=removed, changed=changed, columns=cols,
                new_columns=[c for c in nh if c not in oh],
                dropped_columns=[c for c in oh if c not in nh], duplicate_keys=dup,
                identical=(ot == nt),
                old_md5=hashlib.md5(ot.encode()).hexdigest() if ot is not None else '',
                new_md5=hashlib.md5(nt.encode()).hexdigest() if nt is not None else '',
                old_bytes=len(ot.encode()) if ot is not None else 0,
                new_bytes=len(nt.encode()) if nt is not None else 0)


def report(results: list[dict], markdown: bool) -> str:
    out = []
    if markdown:
        out.append('| Table | Rows before | Rows after | Added | Removed | Changed | Columns changed (rows) |')
        out.append('|---|---:|---:|---:|---:|---:|---|')
    for r in results:
        cols = ', '.join(f'{c} ({n})' for c, n in r['columns'].most_common())
        extra = []
        if r['new_columns']:
            extra.append('new column ' + ', '.join(r['new_columns']))
        if r['dropped_columns']:
            extra.append('dropped column ' + ', '.join(r['dropped_columns']))
        if r['identical']:
            cols = 'byte-identical'
        elif not cols and not r['added'] and not r['removed']:
            cols = 'same rows and values; bytes differ (order or format)'
        desc = '; '.join([x for x in [cols] + extra if x]) or '-'
        if markdown:
            out.append(f"| `{r['name']}` | {r['old_rows']:,} | {r['new_rows']:,} | {len(r['added']):,} | "
                       f"{len(r['removed']):,} | {len(r['changed']):,} | {desc} |")
        else:
            out.append(f"{r['name']:24s} rows {r['old_rows']:>6} -> {r['new_rows']:<6} +{len(r['added'])} "
                       f"-{len(r['removed'])} ~{len(r['changed'])}  {desc}")
    return '\n'.join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('dirs', nargs='*', type=Path)
    ap.add_argument('--git', help='compare public/data at this commit with NEW_DIR')
    ap.add_argument('--markdown', action='store_true')
    ap.add_argument('--detail', help='list the keys added, removed and changed in this table')
    a = ap.parse_args()
    if a.git:
        old, new = a.git, (a.dirs[0] if a.dirs else ROOT / 'public' / 'data')
    elif len(a.dirs) == 2:
        old, new = a.dirs
    else:
        sys.exit(__doc__)
    results = [compare(old, new, n) for n in KEYS]
    print(report(results, a.markdown))
    if a.detail:
        r = next(x for x in results if x['name'] == a.detail)
        for k in r['added']:
            print('+', '\t'.join(k))
        for k in r['removed']:
            print('-', '\t'.join(k))
        for k, cols in r['changed']:
            print('~', '\t'.join(k), ' '.join(cols))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Check released tables against schema/released_tables.json (code review D5; site review R091).

    python3 bin/validate_schema.py                       # public/data
    python3 bin/validate_schema.py --data-dir build/data
    python3 bin/validate_schema.py --data-dir next --tables calls.tsv

For every table: the header is exactly the schema's columns, in order; every value has
its column's type, is one of its allowed values or matches its pattern; a blank appears
only in a column whose schema says what a blank means; and the key is unique. Every
released table has a schema entry, and every schema entry is released. Exit 1 on the
first table that fails, listing up to ten problems.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oridb.paths import PUBLIC_DATA, ROOT  # noqa: E402
from oridb.release import TABLES  # noqa: E402

SCHEMA = ROOT / 'schema' / 'released_tables.json'
TYPE_PATTERN = {'integer': r'-?\d+', 'decimal': r'-?\d+(\.\d+)?', 'pmid': r'\d+'}


def problems(path: Path, spec: dict) -> list[str]:
    out = []
    lines = path.read_text(encoding='utf-8').split('\n')
    if lines[-1] != '':
        out.append('the file does not end with a newline')
    lines = lines[:-1]
    header = lines[0].split('\t')
    names = [c['name'] for c in spec['columns']]
    if header != names:
        return [f'columns {header}; the schema says {names}']
    checks = []
    for col in spec['columns']:
        pats = [re.compile(p) for p in (col.get('pattern'), TYPE_PATTERN.get(col['type'])) if p]
        checks.append((col, pats))
    keys = {}
    for i, ln in enumerate(lines[1:], start=2):
        f = ln.split('\t')
        if len(f) != len(names):
            out.append(f'line {i}: {len(f)} fields, header has {len(names)}')
            continue
        for v, (col, pats) in zip(f, checks):
            if v == '':
                if col['blank'] is None:
                    out.append(f"line {i}: {col['name']} is blank, which the schema does not allow")
                continue
            items = v.split(';') if col['type'] == 'list' else [v]
            for item in items:
                if 'allowed' in col and item not in col['allowed']:
                    out.append(f"line {i}: {col['name']} {item!r} is not one of {col['allowed']}")
                for p in pats:
                    if not p.fullmatch(item):
                        out.append(f"line {i}: {col['name']} {item!r} does not match {p.pattern}")
        key = tuple(f[names.index(k)] for k in spec['key'])
        if key in keys:
            out.append(f"line {i}: key {key} repeats line {keys[key]}")
        keys[key] = i
        if len(out) > 10:
            break
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--data-dir', type=Path, default=PUBLIC_DATA)
    ap.add_argument('--tables', nargs='*', help='only these tables (default: every released one)')
    a = ap.parse_args()
    schema = json.loads(SCHEMA.read_text(encoding='utf-8'))
    if a.tables is None:
        unknown = sorted(set(TABLES) ^ {t for t, s in schema['tables'].items()
                                        if not s.get('published_from')})
        if unknown:
            sys.exit(f'FAIL  released tables and schema entries differ: {unknown}')
    failed = 0
    for name in a.tables or TABLES:
        found = problems(a.data_dir / name, schema['tables'][name])
        if found:
            failed += 1
            print(f'FAIL  {name}: ' + '; '.join(found[:10]))
        else:
            print(f"ok    {name} fits the schema ({len(schema['tables'][name]['columns'])} columns)")
    if failed:
        sys.exit(1)


if __name__ == '__main__':
    main()

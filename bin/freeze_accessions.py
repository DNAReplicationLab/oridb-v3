#!/usr/bin/env python3
"""Freeze the accessions a build issued: the one command that writes them into reference/.

    bin/build_all.sh                        # stops: "N accession(s) are not frozen"
    python3 bin/freeze_accessions.py        # adds them to the two maps
    git diff reference/                     # a curator reviews the new rows
    bin/build_all.sh                        # now publishes

    python3 bin/freeze_accessions.py --check   # exit 1 if the last build issued any

A published accession must name the same thing for ever, so a site with no v2 record
(reference/origin_accessions.tsv) and an element (reference/element_accessions.tsv)
are frozen the first time they are issued, and the release that first withdrew an
accession the build retires by rule is recorded (reference/retirement_releases.tsv).
The build used to write those maps itself, which made it something other than a
function of its committed inputs (code review P8).
Now it only reports what it issued, in build/pending_accessions.json, and refuses to
publish until the rows are frozen here and reviewed. Existing rows are never changed.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oridb.paths import BUILD, REFERENCE  # noqa: E402
from oridb.stages.release import PENDING  # noqa: E402
from oridb.stages.sites import MAP_COLUMNS  # noqa: E402
from oridb.tsv import read_reference, read_tsv, write_tsv  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true',
                    help='report unfrozen accessions and write nothing')
    a = ap.parse_args()
    path = BUILD.parent / PENDING
    if not path.exists():
        sys.exit(f'no {path}: run bin/build_all.sh first')
    pending = json.loads(path.read_text(encoding='utf-8'))
    n = sum(len(v) for v in pending.values())
    if a.check:
        if n:
            listed = '; '.join(f"{m}: {', '.join(r['accession'] for r in rows)}"
                               for m, rows in pending.items() if rows)
            sys.exit(f'FAIL  {n} accession(s) issued by this build are not frozen ({listed}). '
                     'Run python3 bin/freeze_accessions.py, review git diff reference/, '
                     'commit, and rebuild.')
        print('ok    every accession this build issued is frozen in reference/')
        return
    origins = pending.get('origin_accessions.tsv', [])
    if origins:
        omap = REFERENCE / 'origin_accessions.tsv'
        _, frozen = read_tsv(omap, hash_header=True)
        known = {f['accession'] for f in frozen}
        new = [r for r in origins if r['accession'] not in known]
        write_tsv(omap, MAP_COLUMNS, sorted(frozen + new, key=lambda f: f['accession']))
        print(f'{omap.relative_to(REFERENCE.parent)}: {len(new)} row(s) added')
    elements = pending.get('element_accessions.tsv', [])
    if elements:
        emap = REFERENCE / 'element_accessions.tsv'
        new_file = not emap.exists()
        with emap.open('a', newline='') as fh:     # the file's own CRLF line endings
            out = csv.writer(fh, delimiter='\t', lineterminator='\r\n')
            if new_file:
                out.writerow(['source_table', 'source_id', 'accession'])
            out.writerows([r['source_table'], r['source_id'], r['accession']] for r in elements)
        print(f'{emap.relative_to(REFERENCE.parent)}: {len(elements)} row(s) added')
    retirements = pending.get('retirement_releases.tsv', [])
    if retirements:
        rmap = REFERENCE / 'retirement_releases.tsv'
        rows = read_reference(rmap)
        known = {r['accession'] for r in rows}
        new = [r for r in retirements if r['accession'] not in known]
        write_tsv(rmap, ['accession', 'retired_in'],
                  sorted(rows + new, key=lambda r: r['accession']))
        print(f'{rmap.relative_to(REFERENCE.parent)}: {len(new)} row(s) added')
    if not n:
        print('nothing to freeze')
    path.unlink()


if __name__ == '__main__':
    main()

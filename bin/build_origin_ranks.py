#!/usr/bin/env python3
"""Rank each origin against the others that carry the same measurement.

    python3 bin/build_origin_ranks.py          # rewrite public/data/origins.tsv
    python3 bin/build_origin_ranks.py --check  # fail if the stored ranks are stale

A value on its own does not tell a reader much: an OEM of 0.31 is a middling
origin and a Trep of 31 minutes is an early one, and nothing on the page says
so. The rank does, and it is a property of the whole release rather than of one
origin, so it is computed here, written into public/data/origins.tsv and
published with the rest of the release instead of being worked out again by
every page, export and API client.

Two rules fix what a rank means:

  population   An origin is ranked only against origins OF THE SAME SPECIES that
               carry the same measurement. Ranking an origin against sites the
               experiment never resolved would turn a silent assay into a low
               score, and ranking across species would compare two different
               experiments. Both populations are therefore smaller than the
               release, and the denominator travels with the rank so a reader
               can see how small.

  direction    Rank 1 is the most interesting end of each measurement: the
               HIGHEST firing efficiency, and the EARLIEST replication time.
               Ties share the better rank (competition ranking), so two origins
               at rank 4 are followed by rank 6.

The code is bin/oridb/ranks.py, which the build's values stage calls in the same
pass that writes the values, so the two cannot drift apart. This command runs it on
its own against a committed origins.tsv: --check is a CI check, and without it the
ranks in a build directory are refreshed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oridb.paths import BUILD, PUBLIC_DATA as DATA  # noqa: E402
from oridb.ranks import apply_ranks, document, rank_columns  # noqa: E402
from oridb.tsv import read_tsv, write_tsv  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true',
                    help='report whether the stored ranks match the stored values, '
                         'and write nothing')
    ap.add_argument('--data-dir', type=Path, default=None,
                    help='directory holding origins.tsv (default: public/data with '
                         '--check, the build directory otherwise)')
    args = ap.parse_args()
    data = args.data_dir or (DATA if args.check else BUILD)

    path = data / 'origins.tsv'
    if not path.exists():
        sys.exit(f'missing {path}')
    header, rows = read_tsv(path)
    before = [{c: r.get(c, '') for c in rank_columns()} for r in rows]
    counts = apply_ranks(header, rows)
    after = [{c: r.get(c, '') for c in rank_columns()} for r in rows]

    for prefix, per_species in sorted(counts.items()):
        for species, n in per_species.items():
            print(f'  {prefix:18s} {n:5d} {species} origin(s) ranked')

    stale = sum(1 for b, a in zip(before, after) if b != a)
    if args.check:
        if stale:
            sys.exit(f'FAIL  {stale} origin(s) carry a stale rank: '
                     'rebuild with bin/build_all.sh')
        print('ok    the stored ranks match the stored values')
        return

    # Rewriting ranks is a build step: it works on a build directory, beside the
    # release metadata the steps pass along, and never on public/data. The release
    # is then written by bin/write_release.py and swapped in by bin/build_all.sh.
    partial = data / 'release.partial.json'
    if not partial.exists():
        sys.exit(f'{data} is not a build directory (no release.partial.json): ranks are '
                 'rewritten only inside a build; run bin/build_all.sh')
    write_tsv(path, header, rows)
    release = json.loads(partial.read_text(encoding='utf-8'))
    document(release, counts)
    partial.write_text(json.dumps(release, indent=2) + '\n', encoding='utf-8')
    print(f'  wrote {path} ({stale} row(s) changed) and the release note')
    print('  now run: python3 bin/write_release.py')


if __name__ == '__main__':
    main()

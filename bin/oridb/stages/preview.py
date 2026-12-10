"""Stage 10: outputs prepared now and published with 3.0.0-trial.3.

next/calls.tsv     one row per call per registered dataset (bin/oridb/accounting.py)
next/calibration.json
                   the tier rule's sensitivity, chance rate and threshold sweep
                   (bin/oridb/calibration.py)

They are new released outputs in the implementation plan, which publishes them with
trial.3. Until then they are written to build/next and moved to next/ (in the
repository, outside the web root, not in release.json) by bin/build_all.sh, so CI's
rebuild-diff covers them and a curator can review the queue, while public/data stays
byte-identical.
"""
from __future__ import annotations

import json

from .. import accounting, calibration, release
from ..paths import BUILD
from ..tsv import write_tsv
from .sites import novel_sites
from .tier import meets_likely

NEXT = BUILD.parent / 'next'
README = '''# Prepared for 3.0.0-trial.3

Written by the build (`bin/oridb/stages/preview.py`); do not edit. These files are new
released outputs that the implementation plan publishes with 3.0.0-trial.3. Until then
they live here, outside the web root and outside `release.json`, so that the served
release stays byte-identical while CI's rebuild-diff still checks them.

- `calls.tsv`: one row per call per registered dataset, active or pending: the site it
  supports, the site whose support limit holds it, or unassigned with the nearest site
  (code review L5). Columns: `docs/data-dictionary.md`.
- `calibration.json`: the tier rule's sensitivity on Confirmed origins, with and without
  datasets that are not independent of the OriDB origin list; the rate at which a
  randomly placed interval of the same width meets the rule; and a threshold sweep with
  the projection of the 10 December 2026 Reuter ruling (code review L4, site review R071).
'''


def run(ctx) -> None:
    NEXT.mkdir(parents=True, exist_ok=True)
    rows = accounting.build(ctx)
    write_tsv(NEXT / 'calls.tsv', accounting.COLUMNS, rows)
    cal = calibration.calibrate(ctx, release.RELEASE, novel_sites, meets_likely)
    (NEXT / 'calibration.json').write_text(json.dumps(cal, indent=2, ensure_ascii=False) + '\n',
                                           encoding='utf-8')
    (NEXT / 'README.md').write_text(README, encoding='utf-8')
    by = {}
    for r in rows:
        by.setdefault((r['dataset_id'], r['assignment']), 0)
        by[(r['dataset_id'], r['assignment'])] += 1
    for (ds, a), n in sorted(by.items()):
        print(f'  calls.tsv  {ds:26s} {a:13s} {n:5d}')

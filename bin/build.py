#!/usr/bin/env python3
"""Run the data build: every stage in bin/oridb/stages/, in memory, into build/data.

    python3 bin/build.py --sacCer1 DIR --sacCer3 DIR [--until STAGE]

Use bin/build_all.sh, which fetches and verifies the assemblies, runs this, checks the
result and publishes it. --until stops after a stage and writes nothing (unless the
stage is `release`): a test can run the build as far as the step it is about, and the
v3-first rebuild can compare one stage's output with another's.

Stages: inputs, calls, sites, associate_v2, attach_evidence, tier, values, elements,
release. See docs/pipeline.md.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oridb.stages import STAGES, Context, run  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sacCer1', help='directory of sacCer1 chr*.fa (for the lift check)')
    ap.add_argument('--sacCer3', required=True, help='directory of sacCer3 chr*.fa')
    ap.add_argument('--until', choices=STAGES, help='stop after this stage')
    a = ap.parse_args()
    ctx = run(Context(sacCer1=a.sacCer1, sacCer3=a.sacCer3), until=a.until)
    if a.until and a.until != 'release':
        print(f'stopped after {a.until}: {len(ctx.sites)} sites, nothing written')


if __name__ == '__main__':
    main()

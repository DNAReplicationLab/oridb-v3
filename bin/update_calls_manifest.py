#!/usr/bin/env python3
"""Refresh the checksums in reference/calls/manifest.json after a call set is replaced.

    python3 bin/update_calls_manifest.py           # rewrite sha256, bytes and rows
    python3 bin/update_calls_manifest.py --check   # exit 1 if any entry is stale

The call sets under reference/calls/ decide tiers, so, like the frozen v2 extract, they
are verified against a manifest on every build (code review C2): a call set edited in
place stops the build. Replacing one is a deliberate act: put the new file in place,
run this, and review the diff, which shows the old and new checksums beside the source
and derivation recorded for the file. Every file in reference/calls/ and
reference/calls/pending/ must have an entry; the source and derivation fields are
written by hand.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oridb.registry import CALLS, CALLS_MANIFEST, call_file_facts  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    manifest = json.loads(CALLS_MANIFEST.read_text(encoding='utf-8'))
    stale = []
    for name, entry in manifest['files'].items():
        facts = call_file_facts(CALLS / name)
        if any(entry.get(k) != v for k, v in facts.items()):
            stale.append(name)
            entry.update(facts)
    if a.check:
        if stale:
            sys.exit(f'stale entries in {CALLS_MANIFEST.name}: {", ".join(stale)}')
        print(f'ok    {len(manifest["files"])} call files match {CALLS_MANIFEST.name}')
        return
    CALLS_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n',
                              encoding='utf-8')
    print('refreshed: ' + (', '.join(stale) if stale else 'nothing'))


if __name__ == '__main__':
    main()

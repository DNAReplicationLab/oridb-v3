#!/usr/bin/env python3
"""Two rules between a release and the one before it (code review P5, P4).

    python3 tests/release_identity.py [--base REF]      # default REF: HEAD~1

1. Identity. If any released table's checksum differs from REF's release.json, or the
   build's inputs differ (a file added, removed, moved or changed in the `inputs`
   manifest), the release identifier must differ too, and CHANGELOG.md must have a
   section for the new identifier. One identifier once named two different datasets.
   The site files (logos, datahub.json, jbrowse.json) are not data and are exempt.
2. Tombstones. Every accession published in REF's origins.tsv is either still in the
   release or listed in retired.tsv. A withdrawn accession must still resolve.

REF is read with git, so CI fetches enough history (fetch-depth 0). If REF has no
release.json (the first commit), there is nothing to compare and the check passes.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'public' / 'data'


def at(ref: str, path: str) -> str | None:
    r = subprocess.run(['git', 'show', f'{ref}:{path}'], cwd=ROOT, capture_output=True)
    return r.stdout.decode('utf-8') if r.returncode == 0 else None


def column(text: str, name: str) -> set[str]:
    lines = text.rstrip('\n').split('\n')
    i = lines[0].split('\t').index(name)
    return {ln.split('\t')[i] for ln in lines[1:] if ln}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--base', default='HEAD~1')
    a = ap.parse_args()
    old_text = at(a.base, 'public/data/release.json')
    if old_text is None:
        print(f'skip  {a.base} has no release.json: nothing to compare')
        return
    old = json.loads(old_text)
    new = json.loads((DATA / 'release.json').read_text(encoding='utf-8'))
    failures = []

    old_md5 = {f: m['md5'] for f, m in old['files'].items()}
    new_md5 = {f: m['md5'] for f, m in new['files'].items()}
    changed = sorted(f for f in set(old_md5) | set(new_md5) if old_md5.get(f) != new_md5.get(f))
    old_in = {f: m['sha256'] for f, m in old.get('inputs', {}).items()}
    new_in = {f: m['sha256'] for f, m in new.get('inputs', {}).items()}
    inputs_changed = sorted(f for f in set(old_in) | set(new_in) if old_in.get(f) != new_in.get(f))
    if (changed or inputs_changed) and old['release'] == new['release']:
        what = ', '.join(changed + [f'input {f}' for f in inputs_changed[:5]])
        failures.append(f"released data or its inputs changed ({what}) but the identifier is still "
                        f"{new['release']}: bump RELEASE and RELEASE_DATE in bin/oridb/release.py")
    if old['release'] != new['release']:
        log = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8') if (ROOT / 'CHANGELOG.md').exists() else ''
        if f"## {new['release']}" not in log:
            failures.append(f"CHANGELOG.md has no section '## {new['release']}'")

    old_origins = at(a.base, 'public/data/origins.tsv')
    if old_origins is not None:
        current = column((DATA / 'origins.tsv').read_text(encoding='utf-8'), 'accession')
        retired_path = DATA / 'retired.tsv'
        retired = column(retired_path.read_text(encoding='utf-8'), 'accession') \
            if retired_path.exists() else set()
        lost = sorted(column(old_origins, 'accession') - current - retired)
        if lost:
            failures.append(f'{len(lost)} accession(s) of {a.base} are neither current nor in '
                            f"retired.tsv: {', '.join(lost[:10])}")

    for f in failures:
        print('FAIL  ' + f)
    if failures:
        sys.exit(1)
    print(f"ok    release {new['release']} against {a.base} ({old['release']}): "
          f"{len(changed)} table(s) and {len(inputs_changed)} input(s) changed, "
          "every earlier accession resolves")


if __name__ == '__main__':
    main()

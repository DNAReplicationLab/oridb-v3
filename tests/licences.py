#!/usr/bin/env python3
"""Source records of vendored files (code review H2).

    python3 tests/licences.py

Every file in public/assets/vendor/ is listed in its SOURCE.json, and each listed
third-party file has the sha256 and size recorded there, with its licence file present.

Reads only; writes nothing. Exit status 1 on any failure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / 'public' / 'assets' / 'vendor'

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    if not ok:
        failures.append(what)


def vendored() -> None:
    record_path = VENDOR / 'SOURCE.json'
    if not record_path.exists():
        failures.append('public/assets/vendor/SOURCE.json is missing')
        return
    record = json.loads(record_path.read_text(encoding='utf-8'))['files']
    on_disk = sorted(p.name for p in VENDOR.iterdir() if p.is_file() and not p.name.startswith('.'))
    unlisted = [f for f in on_disk if f not in record]
    check(not unlisted, f'public/assets/vendor/: not in SOURCE.json: {", ".join(unlisted)}')
    for name, meta in record.items():
        p = VENDOR / name
        if not p.exists():
            failures.append(f'public/assets/vendor/{name}: in SOURCE.json, not on disk')
            continue
        if 'sha256' not in meta:
            check(meta.get('written_by') == 'OriDB',
                  f'public/assets/vendor/{name}: no sha256 and not written by OriDB')
            continue
        data = p.read_bytes()
        check(hashlib.sha256(data).hexdigest() == meta['sha256'],
              f'public/assets/vendor/{name}: sha256 differs from SOURCE.json')
        check(len(data) == meta.get('bytes'),
              f'public/assets/vendor/{name}: {len(data)} bytes, SOURCE.json says {meta.get("bytes")}')
        for key in ('package', 'version', 'tarball', 'path_in_tarball', 'licence'):
            check(bool(meta.get(key)), f'public/assets/vendor/{name}: SOURCE.json has no {key}')
        for key in ('licence_file', 'notices_file'):
            if key in meta:
                check((VENDOR / meta[key]).exists(),
                      f'public/assets/vendor/{name}: {key} {meta[key]} is missing')
    if not [f for f in failures if 'vendor' in f]:
        print(f'ok    public/assets/vendor: {len(on_disk)} files match SOURCE.json')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.parse_args()
    vendored()
    for f in failures:
        print('FAIL  ' + f)
    print(f'{len(failures)} failure(s)')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()

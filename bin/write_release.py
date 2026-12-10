#!/usr/bin/env python3
"""Write public/data/release.json: the last step of the build, and its only writer.

    python3 bin/write_release.py               # build/data/release.partial.json -> build/data/release.json
    python3 bin/write_release.py --site-files  # refresh site_files in public/data/release.json

release.json used to have six writers and three formats: five steps wrote it with
two-space indents, one with four, and a PHP refresher rewrote it with four spaces
whenever a checksum had gone stale, which it did on every build (code review T4).
Now each step passes its part of the metadata along in release.partial.json inside
the build directory, and this script turns that into release.json once, in one
format, at the end. It adds

  files       md5, sha256, bytes and row count of every released table. A recorded
              md5 that does not match its file is an error, not something to repair:
              the step that rewrote the file without refreshing it is the bug.
  inputs      sha256 and bytes of every committed input the build reads: the
              reference tables, the v2 extract, the call sets and the chain file.
  site_files  sha256 and bytes of the other files the site serves beside the
              release: the logos, datahub.json, jbrowse.json and the data licence.
  build       the interpreter and library versions the release was built with,
              which must be the ones requirements.txt pins.

--site-files is for after bin/build_datahub.php or bin/build_jbrowse.php has
regenerated a site file: it rewrites that one block of the committed release.json
and nothing else. Neither changes released data, so neither needs a new release
identifier.

bin/refresh_release_checksums.php --check verifies all of this and writes nothing.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = Path(os.environ.get('ORIDB_BUILD_DIR', ROOT / 'build' / 'data'))
PUBLIC = ROOT / 'public' / 'data'
PARTIAL = 'release.partial.json'

# The released tables. A build that does not produce every one of them, or produces
# anything else, has gone wrong: the build directory starts empty, so a step that
# was skipped shows up here as a missing file rather than as last build's copy.
TABLES = ('origins.tsv', 'evidence.tsv', 'studies.tsv', 'refuted_fragments.tsv',
          'v2_sources.tsv', 'elements.tsv', 'evidence_matrix.tsv')
# Inputs: every committed file the build reads. Documentation is not an input.
INPUT_DIRS = ('reference',)
INPUT_FILES = ('docs/foss2024_mcm_sites.bed', 'docs/mcguffee2013_okseq_initiation_sites.bed',
               'docs/muller2014_trep_peaks.bed', 'docs/reuter2024_footprints.bed',
               'docs/study_resolution.csv', 'requirements.txt')
INPUT_SKIP = ('reference/genomes/',)   # verified per sequence against reference/genomes.tsv
# Served beside the release but not part of it. The logos are this build's own.
SITE_FILES = ('public/assets/acs_logo.svg', 'public/assets/b2_logo.svg',
              'public/assets/jbrowse.json', 'public/data/datahub.json',
              'public/data/LICENSE')


def digest(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    return {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}


def rows(path: Path) -> int:
    with path.open('rb') as fh:
        return sum(1 for _ in fh) - 1          # the header is not a row


def inputs() -> dict[str, dict[str, object]]:
    out = {}
    paths = [p for d in INPUT_DIRS for p in sorted((ROOT / d).rglob('*')) if p.is_file()]
    paths += [ROOT / f for f in INPUT_FILES]
    for p in paths:
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith(INPUT_SKIP) or p.suffix == '.md' or p.name.startswith('.'):
            continue
        if not p.exists():
            sys.exit(f'write_release: missing input {rel}')
        out[rel] = digest(p)
    return dict(sorted(out.items()))


def site_files(logos_from: Path | None) -> dict[str, dict[str, object]]:
    out = {}
    for rel in SITE_FILES:
        p = ROOT / rel
        if logos_from is not None and rel.endswith('_logo.svg'):
            p = logos_from / Path(rel).name
        if not p.exists():
            sys.exit(f'write_release: missing site file {p}')
        out[rel] = digest(p)
    return out


def pinned() -> dict[str, str]:
    """name -> version, from requirements.txt's exact pins."""
    pins = {}
    for line in (ROOT / 'requirements.txt').read_text().splitlines():
        m = re.match(r'^\s*([A-Za-z0-9_.-]+)==([^\s;#]+)', line)
        if m:
            pins[m.group(1).lower()] = m.group(2)
    return pins


def build_block() -> dict[str, object]:
    """What the release was built with. Only libraries the build imports are
    recorded; the CI lint tools are pinned too but cannot change a released byte."""
    pins = pinned()
    libs = {}
    for name in ('pyliftover',):
        have = importlib.metadata.version(name)
        if pins.get(name) != have:
            sys.exit(f'write_release: {name} {have} is installed but requirements.txt pins '
                     f'{pins.get(name)}; install the pinned version (pip install -r '
                     'requirements.txt) and rebuild')
        libs[name] = have
    return {'python': '%d.%d' % sys.version_info[:2], 'libraries': libs,
            'requirements': 'requirements.txt'}


def dump(release: dict) -> str:
    return json.dumps(release, indent=2, ensure_ascii=False) + '\n'


def write_build() -> None:
    partial_path = BUILD / PARTIAL
    if not partial_path.exists():
        sys.exit(f'write_release: no {partial_path}: run bin/build_all.sh')
    release = json.loads(partial_path.read_text(encoding='utf-8'))

    present = sorted(p.name for p in BUILD.iterdir() if p.name != PARTIAL)
    missing = [t for t in TABLES if t not in present]
    extra = [p for p in present if p not in TABLES]
    if missing or extra:
        sys.exit(f'write_release: build/data should hold exactly the released tables; '
                 f'missing {missing}, unexpected {extra}')
    declared = release.get('files', {})
    if sorted(declared) != sorted(TABLES):
        sys.exit(f'write_release: the steps described {sorted(declared)}, '
                 f'expected {sorted(TABLES)}')
    stale = []
    files = {}
    for name in TABLES:
        path = BUILD / name
        md5 = hashlib.md5(path.read_bytes()).hexdigest()
        n = rows(path)
        if declared[name].get('md5') != md5 or declared[name].get('rows') != n:
            stale.append(f"{name} (recorded md5 {declared[name].get('md5')}, rows "
                         f"{declared[name].get('rows')}; file has {md5}, {n})")
        files[name] = {'md5': md5, **digest(path), 'rows': n}
    if stale:
        sys.exit('write_release: a step rewrote a table without refreshing its checksum: '
                 + '; '.join(stale))
    release['files'] = files
    release['inputs'] = inputs()
    release['site_files'] = site_files(BUILD.parent / 'assets')
    release['build'] = build_block()
    release['digests'] = ('files carry md5, which the hub and the pages compare, and '
                          'sha256; inputs and site_files carry sha256. Rows exclude the '
                          'header line.')
    (BUILD / 'release.json').write_text(dump(release), encoding='utf-8')
    partial_path.unlink()
    print(f'release.json: {release["release"]}, {len(files)} tables, '
          f'{len(release["inputs"])} inputs, {len(release["site_files"])} site files')


def refresh_site_files() -> None:
    path = PUBLIC / 'release.json'
    release = json.loads(path.read_text(encoding='utf-8'))
    before = release.get('site_files')
    release['site_files'] = site_files(None)
    if before == release['site_files']:
        print('site_files: unchanged')
        return
    path.write_text(dump(release), encoding='utf-8')
    for k, v in release['site_files'].items():
        if (before or {}).get(k) != v:
            print(f'site_files: {k} -> {v["sha256"][:12]}')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--site-files', action='store_true',
                    help='refresh only the site_files block of public/data/release.json')
    args = ap.parse_args()
    refresh_site_files() if args.site_files else write_build()


if __name__ == '__main__':
    main()

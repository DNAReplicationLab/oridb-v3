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
TABLES = ('origins.tsv', 'evidence.tsv', 'studies.tsv', 'refuted_fragments.tsv', 'retired.tsv',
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


def read_rows(path: Path) -> list[dict[str, str]]:
    lines = [ln for ln in path.read_text(encoding='utf-8').rstrip('\n').split('\n')
             if ln and not ln.startswith('track')]
    if path.suffix == '.bed' and not lines[0].startswith('#'):
        # A BED with no header row: every line is a record, in the standard columns.
        header = ['chrom', 'start', 'end', 'name', 'score', 'strand', 'thickStart', 'thickEnd']
        return [dict(zip(header, ln.split('\t'))) for ln in lines]
    header = lines[0].lstrip('#').split('\t')
    return [dict(zip(header, ln.split('\t'))) for ln in lines[1:] if not ln.startswith('#')]


def data_sources(release: dict) -> list[dict[str, object]]:
    """Every source the release is built from, with what it contributes and how many
    records it holds, for the Methods page and the README (R067, P12). Generated, so
    a table read by the build cannot be missing from it."""
    manifest = json.loads((ROOT / 'reference' / 'v2' / 'manifest.json').read_text())
    roles = {'sc_ori': 'S. cerevisiae origin list', 'sp_ori': 'S. pombe origin list',
             'sc_cloned_ori': 'positive ARS (plasmid) assays',
             'sc_cloned_no_ori': 'negative ARS (plasmid) assays',
             'sc_2D_gel': '2D gel records (S. cerevisiae)', 'sp_2D_gel': '2D gel records (S. pombe)',
             'local_pubmed': 'citation records', 'sc_ori_studies': 'registry of genome-wide studies',
             'sp_ori_studies': 'registry of genome-wide studies',
             'sc_confirmed_ACS': 'confirmed A elements'}
    study_pmid = {}
    for name in ('sc_ori_studies', 'sp_ori_studies'):
        path = ROOT / 'reference' / 'v2' / manifest['tables'][name]['file']
        for r in read_rows(path):
            study_pmid[r['ori_table']] = '' if r['pubmed_id'] in ('NULL', '0') else r['pubmed_id']
    out = []
    for t in release['provenance']['source_tables']:
        role = roles.get(t) or ('predicted A elements' if t.endswith('_ACS')
                                else 'origin calls of a genome-wide study (linked by overlap, '
                                     'v2_sources.tsv)')
        out.append({'source': f'OriDB v2: {t}', 'file': f"reference/v2/{manifest['tables'][t]['file']}",
                    'contributes': role, 'records': manifest['tables'][t]['rows'],
                    'pmid': study_pmid.get(t, '') or release.get('elements', {}).get(
                        'studies', {}).get(t, {}).get('pmid', '')})
    for f, role in (('curated_ars_assays.tsv', 'ARS assays published since OriDB v2'),
                    ('ars_assay_strength.tsv', 'assay strength for v2 records'),
                    ('retired_v2_sites.tsv', 'v2 origins withdrawn, and merged into'),
                    ('origin_accessions.tsv', 'accessions of sites with no v2 record'),
                    ('reuter2024_A_elements.tsv', 'predicted A elements'),
                    ('reuter2024_B2_elements.tsv', 'predicted B2 elements'),
                    ('literature_B_elements.tsv', 'B elements defined by mutation'),
                    ('pubmed_cache.tsv', 'citation records not held by v2'),
                    ('sgd_saccer3_ars_features.bed', 'SGD ARS features, for comparison only')):
        rows = read_rows(ROOT / 'reference' / f) if not f.endswith('.bed') else [
            ln for ln in (ROOT / 'reference' / f).read_text().splitlines()
            if ln and not ln.startswith('#')]
        pmids = sorted({r.get('pmid') or r.get('study_pmid') or '' for r in rows
                        if isinstance(r, dict)} - {''})
        out.append({'source': f, 'file': f'reference/{f}', 'contributes': role,
                    'records': len(rows), 'pmid': ';'.join(pmids) if len(pmids) <= 3 else ''})
    for d in release['tiers']['datasets']:
        spec = next(r for r in read_rows(ROOT / 'reference' / 'datasets.tsv')
                    if r['dataset_id'] == d['dataset_id'])
        calls = read_rows(ROOT / spec['calls_file'])
        key, _, value = spec['calls_filter'].partition('=')
        calls = [c for c in calls if not key or c.get(key) == value]
        if spec['rank_max']:
            calls = [c for c in calls if int(c['rank']) <= int(spec['rank_max'])]
        out.append({'source': f"dataset {d['dataset_id']}", 'file': spec['calls_file'],
                    'contributes': f"{d['measures']} calls"
                                   + (', counted towards the tier' if d['counts_towards_tier'] == 'yes'
                                      else ', recorded but not counted towards the tier'),
                    'records': len(calls), 'pmid': d['study_pmid']})
    out.append({'source': 'UCSC chain sacCer1 to sacCer3', 'file': release['lift']['chain'],
                'contributes': 'lift of S. cerevisiae coordinates', 'records': '', 'pmid': ''})
    return out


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
    release['data_sources'] = data_sources(release)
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

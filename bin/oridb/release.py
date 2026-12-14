"""The release identity, and the one writer of release.json (code review T4).

Each stage contributes its part of the release metadata; write_build() turns it into
public/data/release.json once, in one format, at the end of the build, adding

  files       md5, sha256, bytes and row count of every released table. A recorded
              md5 that does not match its file is an error, not something to repair.
  inputs      sha256 and bytes of every committed input the build reads: the
              reference tables, the v2 extract, the call sets and the chain file.
  site_files  sha256 and bytes of the other files the site serves beside the
              release: the logos, datahub.json, jbrowse.json and the data licence.
  build       the interpreter and library versions the release was built with,
              which must be the ones requirements.txt pins.

refresh_site_files() rewrites the site_files block of the committed release.json alone,
after bin/build_datahub.php or bin/build_jbrowse.php has regenerated a site file
(bin/write_release.py --site-files). bin/refresh_release_checksums.php --check verifies
all of this and writes nothing.
"""
from __future__ import annotations

import datetime
import hashlib
import importlib.metadata
import json
import os
import re
import sys
from pathlib import Path

from .paths import BUILD, PUBLIC_DATA as PUBLIC, ROOT
from .tsv import read_bed_records as read_rows

# The release identity. RELEASE_DATE is the date the RELEASE was cut, not the date the
# build happens to run: a rebuild from unchanged inputs has to produce files
# byte-identical to the committed ones, or `git diff --exit-code public/data` means
# nothing. Bump both, and add a CHANGELOG.md section, whenever a released file changes
# (tests/release_identity.py enforces it). ORIDB_RELEASE_DATE overrides the date for a
# one-off.
RELEASE = '3.0.0-trial.3.1'
RELEASE_DATE = '2026-12-11'


# How S. cerevisiae origins are built from the assays and the genome-wide calls
# (3.0.0-trial.3.1, curator decisions of 11 Dec 2026; one distance per pairing since
# 3.0.0-trial.3.2, curator decisions of 14 Dec 2026 on the item 7 analysis). This is the
# one place these values are set: the build reads them from here, records them in
# release.json (tiers.origin_construction.parameters, with PARAMETER_BASIS), and the
# Methods page quotes them from there. The registry (reference/datasets.tsv) repeats the
# rank cut (rank_max) and the Ok-seq reach (support_window_bp) because the support rule
# reads them per dataset; the inputs stage stops the build if either disagrees with this
# table.
SITE_PARAMETERS = {
    # Foss 2024 MCM ChEC calls used: rank 1 (strongest) to this rank.
    'foss_rank_max': 500,
    # A Foss call's functional interval is the call +/- this many bp: the 75th
    # percentile of the call's distance from the ACS centre (86 bp), rounded.
    'mcm_half_width_bp': 90,
    # Foss call to Foss call: single linkage among the calls that join no assay-defined
    # origin. Calls inside one positive ARS fragment lie 480-1,039 bp apart; calls at two
    # distinct Confirmed origins lie at least 1,228 bp apart. 1,160 bp falls in the gap.
    'foss_merge_bp': 1160,
    # Foss call to an assay-defined origin: a call joins the NEAREST such origin when it
    # lies within this many bp of the origin's fragment (0 inside), by its own distance
    # only (no chaining through another call). Calls lie closer to a fragment than chance
    # places them only up to about 750 bp.
    'foss_fragment_reach_bp': 750,
    # Ok-seq peak to origin: a peak joins the NEAREST origin whose interval lies within
    # this many bp of it, about the 95th percentile of the peak-to-ACS distance (822-977
    # bp). Also the Ok-seq dataset's support_window_bp in reference/datasets.tsv.
    'okseq_reach_bp': 1000,
    # An Ok-seq-only origin's interval is its peak +/- this many bp: the 75th percentile of
    # the peak-to-ACS distance (452-463 bp), rounded. Ok-seq peaks are never merged with
    # each other: one peak, one Ok-seq-only origin (no two peaks lie closer than 5 kb, and
    # the build stops if two such intervals would overlap).
    'okseq_half_width_bp': 500,
}
# What each value rests on, recorded beside it in release.json.
PARAMETER_BASIS = {
    'foss_rank_max': 'Foss 2024 MCM calls used, by rank (1 = strongest); the cut was chosen '
                     'against Confirmed origins',
    'mcm_half_width_bp': "a Foss call's interval is the call +/- this: the 75th percentile of "
                         "the call's distance from the ACS centre (86 bp), rounded",
    'foss_merge_bp': 'Foss call to Foss call, single linkage among calls that join no '
                     'assay-defined origin: calls within one positive ARS fragment lie '
                     '480-1,039 bp apart, and calls at two distinct Confirmed origins at '
                     'least 1,228 bp apart',
    'foss_fragment_reach_bp': "Foss call to an assay-defined origin: a call joins the nearest "
                              "such origin when it lies within this of the origin's fragment "
                              '(0 inside), by its own distance, never through another call; '
                              'beyond about 750 bp calls lie no closer to fragments than '
                              'chance places them',
    'okseq_reach_bp': 'Ok-seq peak to origin: a peak joins the nearest origin whose interval '
                      'lies within this of it; about the 95th percentile of the peak-to-ACS '
                      'distance (822-977 bp). Also the Ok-seq support window and v2-link '
                      'window',
    'okseq_half_width_bp': "an Ok-seq-only origin's interval is its peak +/- this: the 75th "
                           'percentile of the peak-to-ACS distance (452-463 bp), rounded. Ok-seq '
                           'peaks are never merged with each other',
}
# Parameters still under review (none since 3.0.0-trial.3.2).
UNDER_REVIEW: tuple[str, ...] = ()


def release_date() -> str:
    """The committed release date, or an ORIDB_RELEASE_DATE override."""
    stamp = os.environ.get('ORIDB_RELEASE_DATE', RELEASE_DATE)
    try:
        datetime.date.fromisoformat(stamp)
    except ValueError:
        sys.exit(f'ORIDB_RELEASE_DATE: not a YYYY-MM-DD date: {stamp}')
    return stamp



# The released tables. A build that does not produce every one of them, or produces
# anything else, has gone wrong: the build directory starts empty, so a step that
# was skipped shows up here as a missing file rather than as last build's copy.
TABLES = ('origins.tsv', 'evidence.tsv', 'studies.tsv', 'ars_negative_fragments.tsv', 'retired.tsv',
          'v2_sources.tsv', 'elements.tsv', 'evidence_matrix.tsv', 'calls.tsv',
          'v2_associations.tsv')
# Inputs: every committed file the build reads. Documentation is not an input.
INPUT_DIRS = ('reference',)
INPUT_FILES = ('requirements.txt',)
# reference/genomes/ is verified per sequence against reference/genomes.tsv; the code
# that derives a call set is not read by the build; a pending call set is not used by
# this release.
INPUT_SKIP = ('reference/genomes/', 'reference/calls/derive/', 'reference/calls/pending/')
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
             'sc_confirmed_ACS': 'experimentally defined A elements'}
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
                    ('assay_citations.tsv', 'citations for v2 assay records stored without one'),
                    ('retired_v2_sites.tsv', 'v2 origins withdrawn, and merged into'),
                    ('origin_accessions.tsv', 'accessions of origins with no v2 record'),
                    ('retirement_releases.tsv', 'the release that first withdrew each '
                                                'accession the build retires by rule'),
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


def write_release(release: dict, build: Path = BUILD) -> None:
    """Complete the release metadata from the tables the build wrote, and write
    release.json beside them. The build directory must hold exactly the released
    tables: it starts empty, so a table a stage did not write is missing here rather
    than last build's copy."""
    present = sorted(p.name for p in build.iterdir())
    missing = [t for t in TABLES if t not in present]
    extra = [p for p in present if p not in TABLES]
    if missing or extra:
        sys.exit(f'write_release: build/data should hold exactly the released tables; '
                 f'missing {missing}, unexpected {extra}')
    release['files'] = {name: {'md5': hashlib.md5((build / name).read_bytes()).hexdigest(),
                               **digest(build / name), 'rows': rows(build / name)}
                        for name in TABLES}
    # The data dictionary travels with the data: the website checks every row it serves
    # against it, renders it on Downloads and types the API's values from it
    # (public/app/Store.php, downloads.php, api/v1/). Copied from schema/released_tables.json,
    # which bin/validate_schema.py then checks this build against (bin/build_all.sh).
    schema = json.loads((ROOT / 'schema' / 'released_tables.json').read_text(encoding='utf-8'))
    release['schema'] = {'source': 'schema/released_tables.json', 'description': schema['description'],
                         'types': schema['types'], 'tables': schema['tables']}
    release['data_sources'] = data_sources(release)
    release['inputs'] = inputs()
    release['site_files'] = site_files(build.parent / 'assets')
    release['build'] = build_block()
    release['digests'] = ('files carry md5, which the hub and the pages compare, and '
                          'sha256; inputs and site_files carry sha256. Rows exclude the '
                          'header line.')
    (build / 'release.json').write_text(dump(release), encoding='utf-8')
    print(f'release.json: {release["release"]}, {len(release["files"])} tables, '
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

"""The registries under reference/ (datasets, species) and the call sets.

A registered dataset (reference/datasets.tsv) is a set of calls (BED) on the current
assembly of one species, with the rules for using them: which rows count
(calls_filter, rank_max), the point a call is measured from (anchor), how far that point
may be from a site and still detect it (support_window_bp), what it measures (role,
measures), what it may do (tier_use), whether it is independent of the OriDB origin
list (independent_of_oridb), and how a page names and cites it. Every column is
described in reference/README.md. Pages read the registry through release.json, never
from literals (code review C3, A9).

tier_use says what a dataset's calls may do:

  counts        count towards the tier, and may create a site
  corroborates  shown beside a site; never counted, never create or promote a site
  context       recorded in the evidence matrix and excluded from the tier

status `pending` registers a dataset whose call file is committed and verified but which
is kept out of every released file until a later release; the build reads only `active`
rows, and the per-call accounting preview (next/calls.tsv) shows both.

The species table (reference/species.tsv) carries each species' assembly, the assembly
OriDB v2 published it on, its accession prefix and its genome-browser link.

The call sets live in reference/calls/, with a manifest (reference/calls/manifest.json)
verified on every build, as the v2 extract is.
"""
from __future__ import annotations

import collections
from pathlib import Path

import hashlib
import json
import sys

from .coords import bed_anchor
from .paths import REFERENCE, ROOT
from .tsv import read_tsv

REGISTRY = REFERENCE / 'datasets.tsv'
SPECIES = REFERENCE / 'species.tsv'
CALLS = REFERENCE / 'calls'
CALLS_MANIFEST = CALLS / 'manifest.json'
DATASET_COLUMNS = ['dataset_id', 'status', 'species', 'role', 'measures', 'tier_use',
                   'independent_of_oridb', 'label', 'study_pmid', 'citation', 'calls_file',
                   'calls_filter', 'anchor', 'support_window_bp', 'rank_max', 'value_key',
                   'title', 'doi', 'archive', 'hub_dataset', 'hub_track', 'call_definition',
                   'coverage_note', 'note']
ALLOWED = {'status': ('active', 'pending'),
           'role': ('licensing', 'firing', 'timing', 'negative'),
           'tier_use': ('counts', 'corroborates', 'context'),
           'independent_of_oridb': ('yes', 'no'),
           'anchor': ('thickStart', 'midpoint'),
           'value_key': ('', 'okseq', 'replication_time')}
SPECIES_COLUMNS = ['species', 'code', 'short_name', 'assembly', 'v2_assembly',
                   'accession_prefix', 'sequence_naming', 'ucsc_db', 'browser_label',
                   'browser_url', 'browser_when']
# BED columns, for a call set without a '#' header line.
BED_COLUMNS = ['chrom', 'start', 'end', 'name', 'score', 'strand', 'thickStart', 'thickEnd']


def load_datasets(path: Path = REGISTRY, include_pending: bool = False) -> list[dict[str, str]]:
    """The registry rows, in file order, checked. `counts_towards_tier` (the evidence
    matrix's column) is derived from tier_use, so the two cannot disagree."""
    header, rows = read_tsv(path, hash_header=True)
    if header != DATASET_COLUMNS:
        sys.exit(f'{path.name}: columns {header}, expected {DATASET_COLUMNS}')
    seen = set()
    for r in rows:
        for col, allowed in ALLOWED.items():
            if r[col] not in allowed:
                sys.exit(f"{path.name} {r['dataset_id']}: {col} {r[col]!r} is not one of {allowed}")
        if r['dataset_id'] in seen:
            sys.exit(f"{path.name}: duplicate dataset_id {r['dataset_id']}")
        seen.add(r['dataset_id'])
        if not r['calls_file'].startswith('reference/calls/'):
            sys.exit(f"{path.name} {r['dataset_id']}: call files live in reference/calls/")
        if r['status'] == 'pending' and not r['calls_file'].startswith('reference/calls/pending/'):
            sys.exit(f"{path.name} {r['dataset_id']}: a pending dataset's calls live in "
                     'reference/calls/pending/, outside the release inputs')
        r['counts_towards_tier'] = 'yes' if r['tier_use'] == 'counts' else 'no'
    return [r for r in rows if include_pending or r['status'] == 'active']


def load_species(path: Path = SPECIES) -> list[dict[str, str]]:
    header, rows = read_tsv(path)
    if header != SPECIES_COLUMNS:
        sys.exit(f'{path.name}: columns {header}, expected {SPECIES_COLUMNS}')
    return rows


def call_file_facts(path: Path) -> dict[str, object]:
    """What the calls manifest records about a file: sha256, bytes and data rows (a
    table's header line, and a BED's '#', track and browser lines, are not rows)."""
    data = path.read_bytes()
    rows = sum(1 for ln in data.decode('utf-8').split('\n')
               if ln.strip() and not ln.startswith(('#', 'track', 'browser')))
    if path.suffix in ('.csv', '.tsv'):
        rows -= 1
    return {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data), 'rows': rows}


def verify_calls() -> dict:
    """reference/calls/ against its manifest: every call file listed, none modified.
    A call set edited in place stops the build; bin/update_calls_manifest.py records a
    deliberate replacement."""
    if not CALLS_MANIFEST.exists():
        sys.exit(f'missing {CALLS_MANIFEST.relative_to(ROOT)}')
    manifest = json.loads(CALLS_MANIFEST.read_text(encoding='utf-8'))
    on_disk = sorted(p.relative_to(CALLS).as_posix() for p in CALLS.rglob('*')
                     if p.is_file() and p.suffix in ('.bed', '.csv', '.tsv'))
    listed = sorted(manifest['files'])
    if on_disk != listed:
        sys.exit(f'reference/calls/: files {on_disk} but the manifest lists {listed}')
    for name, entry in manifest['files'].items():
        facts = call_file_facts(CALLS / name)
        bad = [k for k, v in facts.items() if entry.get(k) != v]
        if bad:
            sys.exit(f'reference/calls/{name} differs from the manifest ({", ".join(bad)}). '
                     'The call sets are verified inputs: if the change is deliberate, run '
                     'bin/update_calls_manifest.py and review the diff.')
    return manifest


def call_rows(spec: dict[str, str]) -> list[dict[str, str]]:
    """Every row of a dataset's call file, before its filter and rank cut."""
    path = ROOT / spec['calls_file']
    lines = [ln for ln in path.read_text().rstrip('\n').split('\n')
             if ln.strip() and not ln.startswith('track')]
    if lines[0].startswith('#'):
        header = lines[0].lstrip('#').split('\t')
        body = lines[1:]
    else:
        header, body = BED_COLUMNS, lines
    return [dict(zip(header, ln.split('\t'))) for ln in body]


def selected(spec: dict[str, str], row: dict[str, str]) -> bool:
    """Whether a call file row belongs to the dataset: its filter and its rank cut."""
    key, _, value = spec['calls_filter'].partition('=')
    if key and row.get(key) != value:
        return False
    if spec['rank_max'] and int(row['rank']) > int(spec['rank_max']):
        return False
    return True


def load_calls(spec: dict[str, str]) -> dict[str, list[tuple[int, str]]]:
    """Anchor position and call name per chromosome, sorted, after filtering."""
    out: dict[str, list[tuple[int, str]]] = collections.defaultdict(list)
    for r in call_rows(spec):
        if not selected(spec, r):
            continue
        anchor = bed_anchor(int(r['start']), int(r['end']), r.get('thickStart'), spec['anchor'])
        out[r['chrom']].append((anchor, r['name']))
    for c in out:
        out[c].sort()
    return out


def read_bed(path: Path) -> list[dict[str, object]]:
    """A BED8+ call set for the value layer: name, thickStart and column 9. Track lines
    and a '#' header row are ignored."""
    calls = []
    for line in path.read_text(encoding='utf-8').split('\n'):
        if not line.strip() or line.startswith(('#', 'track', 'browser')):
            continue
        f = line.split('\t')
        calls.append({'chrom': f[0], 'start': int(f[1]), 'end': int(f[2]),
                      'name': f[3], 'thick': int(f[6]), 'value': f[8]})
    return calls

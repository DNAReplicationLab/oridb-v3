"""The dataset registry, reference/datasets.tsv, and the call sets it names.

A registered dataset is a set of calls (BED) on the current assembly of one species,
with the rules for using them: which rows count (calls_filter, rank_max), the point a
call is measured from (anchor), how far that point may be from a site and still detect
it (support_window_bp), and what the dataset measures.
"""
from __future__ import annotations

import collections
from pathlib import Path

from .coords import bed_anchor
from .paths import REFERENCE, ROOT
from .tsv import read_tsv

REGISTRY = REFERENCE / 'datasets.tsv'
# BED columns, for a call set without a '#' header line.
BED_COLUMNS = ['chrom', 'start', 'end', 'name', 'score', 'strand', 'thickStart', 'thickEnd']


def load_datasets(path: Path = REGISTRY) -> list[dict[str, str]]:
    """The registry rows, in file order."""
    return read_tsv(path, hash_header=True)[1]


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

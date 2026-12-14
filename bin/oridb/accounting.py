"""Per-call accounting (code review L5; Phase 10 brief 1.7): calls.tsv.

One row per registered call, in the registry's order and then genome order, saying
where the call went:

  created       the call created the origin named: the best-ranked Foss call of an MCM
                origin, or the Ok-seq peak that positions an Ok-seq-only origin
  joined        the call joined the origin named: every call at an assay-defined origin
                (its assays made it), another Foss call of an MCM origin, or an Ok-seq
                peak assigned to an origin (or merged into an Ok-seq-only origin)
  corroborates  a corroborating dataset's call (Reuter) within the support limit of
                the site named, its nearest such site; shown, never counted
  context       a context dataset's call (timing, ORC without MCM) assigned to the
                site named, the nearest site whose limit holds it
  unassigned    a corroborating or context call that reaches no site; `site` is the
                nearest row and `distance_bp` how far

Every call of a dataset that builds sites is `created` or `joined`: there is no
unassigned outcome for them, and the build stops if one appears. A call pending
registration would be listed with dataset_status `pending`; none is pending now.
Distances run from the site's position to the call's anchor.
"""
from __future__ import annotations

import bisect
import sys

from .coords import chrom_number
from .registry import load_calls
from .support import tolerance

COLUMNS = ['dataset_id', 'dataset_status', 'tier_use', 'call', 'chromosome', 'anchor',
           'assignment', 'origin', 'distance_bp']
ASSIGNMENTS = ('created', 'joined', 'corroborates', 'context', 'unassigned')


def position(s: dict) -> int:
    return int(s.get('position') or (int(s['start']) + int(s['end'])) // 2)


def site_index(rows):
    """Per (species, chromosome): sorted positions, with the row at each."""
    idx: dict[tuple[str, str], list[tuple[int, dict]]] = {}
    for s in rows:
        idx.setdefault((s['species'], s['chromosome']), []).append((position(s), s))
    for v in idx.values():
        v.sort(key=lambda t: (t[0], t[1]['accession']))
    return idx


def nearest_row(idx, species: str, chrom: str, anchor: int):
    xs = idx.get((species, chrom), [])
    if not xs:
        return None, None
    i = bisect.bisect_left([m for m, _ in xs], anchor)
    best = None
    for j in (i - 1, i, i + 1):
        if 0 <= j < len(xs):
            d = abs(xs[j][0] - anchor)
            if best is None or (d, xs[j][1]['accession']) < (best[0], best[1]['accession']):
                best = (d, xs[j][1])
    return best[1], best[0]


def build(ctx) -> list[dict[str, str]]:
    sites = [s for s in ctx.sites if s.get('site_key')]
    every = ctx.sites
    idx_sites, idx_all = site_index(sites), site_index(every)
    book = ctx.notes['origin_construction']
    made: dict[tuple[str, str], tuple[str, dict]] = {}
    for s in sites:
        # An assay-defined origin is made by its assays: every call there has joined it.
        by_calls = not s['site_key'].startswith('A:')
        best = (min(s['mcm_calls'], key=lambda c: (c['rank'], c['anchor']))
                if s['mcm_calls'] and by_calls else None)
        for c in s['mcm_calls']:
            made[(book['licensing']['dataset_id'], c['name'])] = (
                'created' if c is best else 'joined', s)
        lead = (s['okseq_value_call'] if s['origin_basis'] == 'okseq_only' and by_calls else None)
        for c in s['okseq_calls']:
            made[(book['firing']['dataset_id'], c['name'])] = (
                'created' if c is lead else 'joined', s)
    context = {(m['dataset_id'], m['call']): m['accession'] for m in ctx.matrix
               if m['supported'] == 'yes'}
    by_acc = {s['accession']: s for s in every}
    out = []
    for d in ctx.inputs.datasets_all:
        calls = load_calls(d)
        n = 0
        for chrom in sorted(calls, key=chrom_number):
            for anchor, name in calls[chrom]:
                n += 1
                row = dict(dataset_id=d['dataset_id'], dataset_status=d['status'],
                           tier_use=d['tier_use'], call=name, chromosome=chrom,
                           anchor=str(anchor))
                key = (d['dataset_id'], name)
                if d['tier_use'] == 'counts':
                    if key not in made:
                        sys.exit(f"calls.tsv: {d['dataset_id']} call {name} relates to no "
                                 'site; every call of a dataset that builds sites must')
                    how, s = made[key]
                    row.update(assignment=how, origin=s['accession'],
                               distance_bp=str(abs(anchor - position(s))))
                elif d['tier_use'] == 'corroborates':
                    reach = [(abs(anchor - position(s)), s['accession'])
                             for _, s in idx_sites.get((d['species'], chrom), [])
                             if abs(anchor - position(s)) <= tolerance(
                                 int(d['support_window_bp']), int(s['start']), int(s['end']))]
                    if reach:
                        dist, acc = min(reach)
                        row.update(assignment='corroborates', origin=acc, distance_bp=str(dist))
                elif key in context and by_acc[context[key]].get('site_key'):
                    s = by_acc[context[key]]
                    row.update(assignment='context', origin=s['accession'],
                               distance_bp=str(abs(anchor - position(s))))
                if 'assignment' not in row:
                    s, dist = nearest_row(idx_all, d['species'], chrom, anchor)
                    row.update(assignment='unassigned', origin=s['accession'] if s else '',
                               distance_bp=str(dist) if s else '')
                out.append(row)
        if n != sum(len(v) for v in calls.values()):
            sys.exit(f"calls.tsv: {d['dataset_id']} has {n} rows for "
                     f'{sum(len(v) for v in calls.values())} registered calls')
    return out

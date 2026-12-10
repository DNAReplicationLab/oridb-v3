"""Per-call accounting (code review L5): where every registered call went.

One row per call per registered dataset, active or pending, in the registry's order and
then the call file's genome order:

  supports       the call supports a site (the evidence matrix assigns it there)
  within-limit   the call supports no site but lies within the support limit of one
                 (the nearest such site is named): a site there already has a nearer
                 call of the same dataset, or holds this one for a neighbour
  unassigned     the call reaches no site; the nearest site and its distance are given

Against today's v2-backbone sites the unassigned rows are the curation queue. In the
v3-first build (Phase 10) this table is the input to site construction: every call
relates to a site. The row count of each dataset equals its registered call count, and
the build checks it.
"""
from __future__ import annotations

import bisect
import sys

from .coords import chrom_number
from .registry import load_calls
from .support import assess, resolve_shared_calls, tolerance

COLUMNS = ['dataset_id', 'dataset_status', 'tier_use', 'call', 'chromosome', 'anchor',
           'assignment', 'site', 'distance_bp']


def site_index(sites):
    """Per (species, chromosome): sorted midpoints, with the site at each."""
    idx: dict[tuple[str, str], list[tuple[int, dict]]] = {}
    for s in sites:
        mid = (int(s['start']) + int(s['end'])) // 2
        idx.setdefault((s['species'], s['chromosome']), []).append((mid, s))
    for v in idx.values():
        v.sort(key=lambda t: (t[0], t[1]['accession']))
    return idx


def nearest_site(idx, species: str, chrom: str, anchor: int):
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


def supported_by(ctx, d: dict[str, str], calls) -> dict[str, str]:
    """call name -> the site it supports. Active datasets: from the release's matrix.
    A pending dataset is assessed here the same way, against the same sites."""
    if d['status'] == 'active':
        rows = [m for m in ctx.matrix if m['dataset_id'] == d['dataset_id']]
    else:
        rows = []
        for site in ctx.sites:
            for ds_id, (ok, n) in assess(site, [d], {d['dataset_id']: calls}).items():
                rows.append(dict(accession=site['accession'], dataset_id=ds_id,
                                 supported='yes' if ok else 'no', call=n[2] if n else '',
                                 distance_bp=str(n[0]) if n else '', held_by=''))
        resolve_shared_calls(rows)
    return {m['call']: m['accession'] for m in rows if m['supported'] == 'yes'}


def build(ctx) -> list[dict[str, str]]:
    idx = site_index(ctx.sites)
    out = []
    for d in ctx.inputs.datasets_all:
        calls = load_calls(d)
        support = supported_by(ctx, d, calls)
        n = 0
        for chrom in sorted(calls, key=chrom_number):
            same = [s for _, s in idx.get((d['species'], chrom), [])]
            for anchor, name in calls[chrom]:
                n += 1
                row = dict(dataset_id=d['dataset_id'], dataset_status=d['status'],
                           tier_use=d['tier_use'], call=name, chromosome=chrom,
                           anchor=str(anchor))
                if name in support:
                    site = next(s for s in same if s['accession'] == support[name])
                    row.update(assignment='supports', site=site['accession'],
                               distance_bp=str(abs(anchor - (int(site['start']) + int(site['end'])) // 2)))
                else:
                    reach = [(abs(anchor - (int(s['start']) + int(s['end'])) // 2), s['accession'])
                             for s in same
                             if abs(anchor - (int(s['start']) + int(s['end'])) // 2)
                             <= tolerance(int(d['support_window_bp']), int(s['start']), int(s['end']))]
                    if reach:
                        dist, acc = min(reach)
                        row.update(assignment='within-limit', site=acc, distance_bp=str(dist))
                    else:
                        site, dist = nearest_site(idx, d['species'], chrom, anchor)
                        row.update(assignment='unassigned',
                                   site=site['accession'] if site else '',
                                   distance_bp=str(dist) if site else '')
                out.append(row)
        if n != sum(len(v) for v in calls.values()):
            sys.exit(f"calls.tsv: {d['dataset_id']} has {n} rows for "
                     f'{sum(len(v) for v in calls.values())} registered calls')
    return out

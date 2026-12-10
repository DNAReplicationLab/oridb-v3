"""The support rule: when a dataset's call detects a site.

For each site and each dataset the nearest call is found, and the distance is measured
from the site's MIDPOINT to the call's anchor. The call detects the site if that
distance is within tolerance(): the dataset's window plus half the site's width, the
half-width counting for at most SITE_IMPRECISION_CAP_BP. One call supports one site,
the nearest (resolve_shared_calls). public/app/explain.php carries the same cap, and the
smoke test checks the two agree.
"""
from __future__ import annotations

import bisect
import collections

# How much positional doubt a site carried from v2 is granted on top of the assay's
# own error, in bp, when deciding whether a call supports it. v2 published intervals
# from 57 bp to 15 kb; the width is the only evidence of how precisely it located the
# origin, so half the width is the natural allowance - but only up to here. Measured
# against a chance expectation, support for a site decays to the rate a random
# interval of the same width would achieve at about 1-2 kb, so granting the full
# half-width of a wide record makes "supported" mean nothing. See
# docs/history/site-definition-and-support.md.
SITE_IMPRECISION_CAP_BP = 500


def tolerance(window_bp: int, start: int, end: int,
              cap_bp: int = SITE_IMPRECISION_CAP_BP) -> int:
    """How far from a site's midpoint a call may be and still support it.

    Two separate allowances, kept separate because they are measured from different
    things. `window_bp` is the assay's own positional error, from
    reference/calls/study_resolution.csv. The second is how imprecisely v2 located the
    site, for which its own width is the only evidence available - capped, because
    beyond SITE_IMPRECISION_CAP_BP a record is not a located site and widening the test
    further only buys support by chance. A site may carry its own cap
    (`imprecision_cap_bp`): the v3-first build positions a site from an Ok-seq peak
    alone with a wider positional uncertainty than one placed by an MCM call.
    """
    return window_bp + min((end - start) // 2, cap_bp)


def nearest(calls: dict[str, list[tuple[int, str]]], chrom: str, point: int):
    """Nearest call to a point, as (distance, anchor, name).

    Distance is measured from the site MIDPOINT, not from the interval edge. The
    edge was the obvious choice and it is wrong: "within W bp of the edge" is the
    same test as "within W + half the site's width of the midpoint", so it silently
    granted every site its full half-width on top of the assay window. The allowance a
    site gets for its own imprecision is explicit and capped: see tolerance().
    """
    xs = calls.get(chrom)
    if not xs:
        return None
    pos = [x[0] for x in xs]
    i = bisect.bisect_left(pos, point)
    best = None
    for j in (i - 1, i, i + 1):
        if 0 <= j < len(xs):
            a, name = xs[j]
            d = abs(a - point)
            if best is None or d < best[0]:
                best = (d, a, name)
    return best


def assess(site: dict[str, str], datasets: list[dict[str, str]],
           calls: dict[str, dict[str, list[tuple[int, str]]]]) -> dict[str, tuple[bool, object]]:
    """Per dataset of the site's species: (supported, nearest call)."""
    out = {}
    for d in datasets:
        if d['species'] != site['species']:
            continue
        start, end = int(site['start']), int(site['end'])
        n = nearest(calls[d['dataset_id']], site['chromosome'], (start + end) // 2)
        cap = int(site.get('imprecision_cap_bp') or SITE_IMPRECISION_CAP_BP)
        ok = n is not None and n[0] <= tolerance(int(d['support_window_bp']), start, end, cap)
        out[d['dataset_id']] = (ok, n)
    return out


def resolve_shared_calls(matrix: list[dict[str, str]]) -> dict[str, int]:
    """One call supports ONE site: the nearest.

    A call within tolerance of two neighbouring sites used to support both, which
    counts one observation twice. The others record that the call exists and which
    site holds it, a different statement from "this dataset resolved nothing here" and
    shown as such on an origin page. Runs over the COMPLETE matrix, after every site
    exists, so no site is exempt.
    """
    held: dict[str, int] = collections.Counter()
    for ds_id in {m['dataset_id'] for m in matrix}:
        owner: dict[str, tuple[int, str]] = {}
        for m in matrix:
            if m['dataset_id'] != ds_id or m['supported'] != 'yes':
                continue
            bid = (int(m['distance_bp']), m['accession'])
            if m['call'] not in owner or bid < owner[m['call']]:
                owner[m['call']] = bid
        for m in matrix:
            if m['dataset_id'] != ds_id or m['supported'] != 'yes':
                continue
            if owner[m['call']][1] != m['accession']:
                m['supported'], m['held_by'] = 'no', owner[m['call']][1]
                held[ds_id] += 1
    return held

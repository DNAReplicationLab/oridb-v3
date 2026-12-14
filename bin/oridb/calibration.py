"""Calibration of the tier rule, computed at build time (code review L4; site review R071;
Phase 10 brief 1.7). Published in release.json under `calibration`.

  sensitivity      Of the Confirmed S. cerevisiae sites, how many meet the Likely rule
                   (an MCM call and an assigned Ok-seq peak), overall and by how the
                   site was built; and how many would with the corroborating licensing
                   datasets (Reuter) counted, which the curator ruled out. A rule that
                   misses many known origins cannot make Dubious mean "probably not an
                   origin".
  random           The rate at which an interval of the same width as an OriDB v2 record
                   that v2 did not call Confirmed, placed at random on the same
                   chromosome, meets the rule against the counting calls, with the calls
                   held by Confirmed sites set aside: the rule's chance rate, beside the
                   number of those v2 records that meet it. The method is the code
                   review's (30 Nov 2026), so the rate can be compared with its 0.31%.
                   Fixed seed, so the build is reproducible.
  sweep            The licensing rank cut, for creation and support at once, at other
                   values: the sites, sites, associate_v2, attach_evidence and tier
                   stages re-run with only that cut changed.

The rule is the tier stage's own (tier.meets_likely); the sweep runs the stages
themselves, so nothing here is a second copy of the rule.
"""
from __future__ import annotations

import collections
import copy
import random

from .support import assess

SEED = 20261210
PLACEMENTS = 1000         # random placements per v2 record
RANK_CUTS = (250, 500, 750, 1000, 1600, 3000)
SWEEP_STAGES = ('calls', 'sites', 'associate_v2', 'attach_evidence', 'tier')


def _own(ctx) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for m in ctx.matrix:
        if m['supported'] == 'yes' and m['counts_towards_tier'] == 'yes':
            out.setdefault(m['accession'], []).append(m['measures'])
    return out


def sensitivity(ctx, meets_likely) -> dict:
    sc = [s for s in ctx.sites if s.get('site_key') and s['status'] == 'Confirmed']
    own = _own(ctx)
    corro = {d['dataset_id'] for d in ctx.inputs.datasets
             if d['tier_use'] == 'corroborates' and d['role'] == 'licensing'}
    extra = collections.defaultdict(list)
    for m in ctx.matrix:
        if m['dataset_id'] in corro and m['supported'] == 'yes':
            extra[m['accession']].append('licensing')
    met = [s for s in sc if meets_likely(own.get(s['accession'], []))]
    met_c = [s for s in sc if meets_likely(own.get(s['accession'], []) + extra[s['accession']])]
    by_basis = collections.Counter(s['origin_basis'] for s in sc)
    by_basis_met = collections.Counter(s['origin_basis'] for s in met)
    n = len(sc)
    return {
        'species': 'Saccharomyces cerevisiae',
        'n_confirmed_origins': n,
        'meet_likely': len(met), 'pct': round(100 * len(met) / n, 1) if n else None,
        'by_origin_basis': {b: {'confirmed': by_basis[b], 'meet_likely': by_basis_met[b]}
                          for b in sorted(by_basis)},
        'with_corroborating_licensing_counted': {
            'datasets': sorted(corro), 'meet_likely': len(met_c),
            'pct': round(100 * len(met_c) / n, 1) if n else None,
            'note': 'not the rule: the curator ruled that Reuter data corroborate only'},
        'note': 'The licensing rank cut was tuned on Confirmed origins, so this recovery is '
                'partly circular. An assay-defined origin with no MCM call or Ok-seq '
                'peak never meets the rule.',
    }


def random_rate(ctx, meets_likely) -> dict:
    """The chance rate, by the code review's method: intervals of the same widths as the
    v2 records v2 did not call Confirmed, placed at random on the same chromosomes,
    scored against the counting datasets (the dataset's window plus the capped
    half-width, from the midpoint) with the calls held by Confirmed sites removed."""
    counting = [d for d in ctx.inputs.datasets if d['tier_use'] == 'counts'
                and d['species'] == 'Saccharomyces cerevisiae']
    confirmed = {s['accession'] for s in ctx.sites if s['status'] == 'Confirmed'}
    taken = set()
    for s in ctx.sites:
        if s['accession'] in confirmed and s.get('site_key'):
            taken |= {c['name'] for c in s.get('mcm_calls') or []}
            taken |= {c['name'] for c in s.get('okseq_calls') or []}
    calls = {d['dataset_id']: {c: [x for x in xs if x[1] not in taken]
                               for c, xs in ctx.calls[d['dataset_id']].by_chrom.items()}
             for d in counting}
    records = [r for r in ctx.v2_records if r['v2_status'] != 'Confirmed']
    rng = random.Random(SEED)
    observed = 0
    for r in records:
        kinds = [d['measures'] for d in counting if assess(r, [d], calls)[d['dataset_id']][0]]
        observed += meets_likely(kinds)
    by_acc = {s['accession']: s for s in ctx.sites}
    on_likely = sum(1 for r in records if by_acc.get(r['accession'], {}).get('status') == 'Likely')
    hits = n = 0
    for r in records:
        length = ctx.inputs.chrom_length.get(r['chromosome'])
        width = int(r['end']) - int(r['start'])
        if not length or width >= length:
            continue
        for _ in range(PLACEMENTS):
            start = rng.randint(1, length - width)
            probe = dict(species=r['species'], chromosome=r['chromosome'],
                         start=str(start), end=str(start + width))
            n += 1
            kinds = [d['measures'] for d in counting
                     if assess(probe, [d], calls)[d['dataset_id']][0]]
            hits += meets_likely(kinds)
    return {
        'population': 'OriDB v2 records that v2 did not call Confirmed',
        'n_records': len(records), 'placements': n, 'per_record': PLACEMENTS, 'seed': SEED,
        'datasets': [d['dataset_id'] for d in counting],
        'calls_excluded': 'calls held by a Confirmed origin',
        'rate_pct': round(100 * hits / n, 2) if n else None,
        'expected_by_chance': round(hits / n * len(records), 1) if n else None,
        'observed_meeting_the_rule': observed,
        'observed_on_a_likely_origin': on_likely,
        'method': 'as the code review of 30 Nov 2026 (0.31%) and the Phase 5 calibration '
                  '(0.36%); see CHANGELOG 3.0.0-trial.3 for why those two differ',
    }


def _summary(ctx) -> dict:
    sc = [s for s in ctx.sites if s['species'] == 'Saccharomyces cerevisiae']
    cross = ctx.notes['crosswalk']
    tiers = collections.Counter(s['status'] for s in sc)
    made = collections.Counter(s['site_key'][0] for s in sc if s.get('site_key'))
    return {'assay_defined_origins': made['A'], 'mcm_origins': made['M'],
            'okseq_only_origins': made['K'],
            'confirmed': tiers['Confirmed'], 'likely': tiers['Likely'],
            'dubious': tiers['Dubious'],
            'new_origins_without_a_v2_record': sum(1 for s in sc if s.get('site_key')
                                                 and not s['legacy_id']),
            'v2_records_not_supported': len(cross['unmatched']),
            'v2_records_merged': sum(1 for r in cross['retired'] if r['merged_into']
                                     and r['accession'] in {v['accession'] for v in ctx.v2_records})}


def sweep(ctx) -> dict:
    """Re-run the stages that build and tier sites with the licensing rank cut changed."""
    from .stages import Context, run_stages
    lic = ctx.notes['origin_construction']['licensing']
    rows = []
    for cut in RANK_CUTS:
        variant = copy.copy(ctx.inputs)
        variant.datasets = [dict(d, rank_max=str(cut)) if d['dataset_id'] == lic['dataset_id']
                            else d for d in ctx.inputs.datasets]
        sub = Context(sacCer1=ctx.sacCer1, sacCer3=ctx.sacCer3)
        sub.inputs = variant
        run_stages(sub, SWEEP_STAGES, quiet=True)
        rows.append({'rank_max': cut, **_summary(sub)})
    return {'dataset': lic['dataset_id'], 'shipped_rank_max': int(lic['rank_max']),
            'applies_to': 'origin creation and support (one cut)', 'cuts': rows}


def calibrate(ctx, release_id: str, meets_likely) -> dict:
    return {'release': release_id,
            'rule': 'Likely: an MCM call (Foss 2024, rank within the cut) and an assigned '
                    'Ok-seq peak at an origin with no attached assay (release.json tiers.steps).',
            'sensitivity_on_confirmed': sensitivity(ctx, meets_likely),
            'random_placement': random_rate(ctx, meets_likely),
            'threshold_sweep': sweep(ctx),
            'as_built': _summary(ctx)}

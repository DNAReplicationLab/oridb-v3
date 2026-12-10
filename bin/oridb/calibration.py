"""Calibration of the tier rule, computed at build time (code review L4; site review R071).

Three measurements, written to next/calibration.json (published with 3.0.0-trial.3):

  sensitivity      Applied to the Confirmed origins of each species with counting
                   datasets, how many meet the Likely rule: with every counting dataset,
                   and with only those independent of the OriDB origin list. A rule that
                   misses many known origins cannot make Unsupported mean "probably not an
                   origin".
  random           The rate at which an interval of the same width as a non-Confirmed v2
                   site, placed at random on the same chromosome, meets the Likely rule,
                   with the calls that support Confirmed origins set aside: the rule's
                   chance rate, beside the number observed. Fixed seed, so the build is
                   reproducible.
  sweep            For each dataset with a rank cut, the tiers and the number of novel
                   sites at a range of cuts, re-running the sites and tier stages; and the
                   projection of the 10 December 2026 ruling that datasets not independent
                   of OriDB corroborate only (takes effect with 3.0.0-trial.3).

The rule is the tier stage's own (tier.meets_likely); the sweep runs the sites stage's
own novel_sites(), so nothing here is a second copy of the rule.
"""
from __future__ import annotations

import random
from types import SimpleNamespace

from .registry import load_calls
from .support import assess, resolve_shared_calls

SEED = 20261210
PLACEMENTS = 1000         # random placements per site
RANK_CUTS = (250, 500, 750, 1000, 1600, 3000)


def _support(matrix, use: set[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for m in matrix:
        if m['supported'] == 'yes' and m['dataset_id'] in use:
            out.setdefault(m['accession'], []).append(m['measures'])
    return out


def sensitivity(ctx, meets_likely) -> dict:
    counting = [d for d in ctx.inputs.datasets if d['tier_use'] == 'counts']
    out = {}
    for species in sorted({d['species'] for d in counting}):
        confirmed = [s for s in ctx.sites if s['species'] == species and s['status'] == 'Confirmed']
        block = {'n_confirmed': len(confirmed)}
        for label, use in (('all_counting', {d['dataset_id'] for d in counting if d['species'] == species}),
                           ('independent_only', {d['dataset_id'] for d in counting if d['species'] == species
                                                 and d['independent_of_oridb'] == 'yes'})):
            sup = _support(ctx.matrix, use)
            met = sum(1 for s in confirmed if meets_likely(sup.get(s['accession'], [])))
            none = sum(1 for s in confirmed if not sup.get(s['accession']))
            block[label] = {'datasets': sorted(use), 'meet_likely': met,
                            'pct': round(100 * met / len(confirmed), 1) if confirmed else None,
                            'supported_by_none': none}
        out[species] = block
    return out


def random_rate(ctx, meets_likely) -> dict:
    """The chance rate, as the code review measured it: intervals of the same widths as
    the non-Confirmed v2 sites, placed at random on the same chromosomes, scored against
    the counting datasets with the calls that support a Confirmed site removed (those
    calls are spoken for). Expected Likely among those sites by chance = rate x sites."""
    counting = [d for d in ctx.inputs.datasets if d['tier_use'] == 'counts']
    confirmed = {s['accession'] for s in ctx.sites if s['status'] == 'Confirmed'}
    taken = {(m['dataset_id'], m['call']) for m in ctx.matrix
             if m['supported'] == 'yes' and m['accession'] in confirmed}
    calls = {k: {c: [x for x in xs if (k, x[1]) not in taken] for c, xs in v.by_chrom.items()}
             for k, v in ctx.calls.items()}
    rng = random.Random(SEED)
    out = {}
    for species in sorted({d['species'] for d in counting}):
        sets = {'all_counting': [d for d in counting if d['species'] == species],
                'independent_only': [d for d in counting if d['species'] == species
                                     and d['independent_of_oridb'] == 'yes']}
        sites = [s for s in ctx.sites if s['species'] == species and s['legacy_id']
                 and s['status'] != 'Confirmed']
        observed = {k: 0 for k in sets}
        for s in sites:
            for k, ds in sets.items():
                kinds = [d['measures'] for d in ds if assess(s, [d], calls)[d['dataset_id']][0]]
                observed[k] += meets_likely(kinds)
        hits = {k: 0 for k in sets}
        n = 0
        for s in sites:
            length = ctx.inputs.chrom_length.get(s['chromosome'])
            width = int(s['end']) - int(s['start'])
            if not length or width >= length:
                continue
            for _ in range(PLACEMENTS):
                start = rng.randint(1, length - width)
                probe = dict(species=species, chromosome=s['chromosome'],
                             start=str(start), end=str(start + width))
                n += 1
                for k, ds in sets.items():
                    kinds = [d['measures'] for d in ds
                             if assess(probe, [d], calls)[d['dataset_id']][0]]
                    hits[k] += meets_likely(kinds)
        out[species] = {
            'population': 'non-Confirmed sites with a v2 record', 'n_sites': len(sites),
            'placements': n, 'per_site': PLACEMENTS, 'seed': SEED,
            'calls_excluded': 'calls that support a Confirmed site',
            **{k: {'rate_pct': round(100 * v / n, 2) if n else None,
                   'expected_likely_by_chance': round(v / n * len(sites), 1) if n else None,
                   'observed_likely': observed[k]}
               for k, v in hits.items()}}
    return out


def _tiers(ctx, datasets, novel_sites, meets_likely) -> dict:
    """Re-run the sites and tier stages over the v2 sites with another registry."""
    calls = {d['dataset_id']: SimpleNamespace(by_chrom=load_calls(d)) for d in datasets}
    fake = SimpleNamespace(inputs=SimpleNamespace(
        datasets=datasets, origin_accessions=ctx.inputs.origin_accessions,
        chrom_length=ctx.inputs.chrom_length, species=ctx.inputs.species), calls=calls)
    v2 = [dict(s) for s in ctx.sites if s['legacy_id']]
    novel = novel_sites(fake, v2)
    sites = v2 + novel
    matrix = []
    for site in sites:
        for ds_id, (ok, n) in assess(site, datasets, {k: v.by_chrom for k, v in calls.items()}).items():
            matrix.append(dict(accession=site['accession'], dataset_id=ds_id,
                               supported='yes' if ok else 'no', call=n[2] if n else '',
                               distance_bp=str(n[0]) if n else '', held_by=''))
    resolve_shared_calls(matrix)
    measures = {d['dataset_id']: d['measures'] for d in datasets}
    for m in matrix:
        m['measures'] = measures[m['dataset_id']]
    sup = _support(matrix, {d['dataset_id'] for d in datasets if d['tier_use'] == 'counts'})
    tiers: dict[str, int] = {}
    for s in sites:
        if s['species'] not in {d['species'] for d in datasets if d['tier_use'] == 'counts'}:
            continue
        tier = 'Confirmed' if s['status'] == 'Confirmed' and s['legacy_id'] else (
            'Likely' if meets_likely(sup.get(s['accession'], [])) else 'Unsupported')
        key = ('novel ' if not s['legacy_id'] else '') + tier
        tiers[key] = tiers.get(key, 0) + 1
    return {'n_novel_sites': len(novel), 'tiers': dict(sorted(tiers.items()))}


def sweep(ctx, novel_sites, meets_likely) -> dict:
    out = {}
    base = ctx.inputs.datasets
    for d in [d for d in base if d['rank_max']]:
        rows = []
        for cut in RANK_CUTS:
            variant = [dict(x, rank_max=str(cut)) if x['dataset_id'] == d['dataset_id'] else x
                       for x in base]
            rows.append({'rank_max': cut, **_tiers(ctx, variant, novel_sites, meets_likely)})
        out[d['dataset_id']] = {'shipped_rank_max': int(d['rank_max']), 'cuts': rows}
    ruled = [dict(x, tier_use='corroborates') if x['independent_of_oridb'] == 'no'
             and x['tier_use'] == 'counts' else x for x in base]
    out['ruling_10_dec_2026'] = {
        'description': 'Datasets not independent of the OriDB origin list corroborate only '
                       '(reuter2024_mcm); every other setting as shipped. Takes effect with '
                       '3.0.0-trial.3.',
        'as_shipped': _tiers(ctx, base, novel_sites, meets_likely),
        'as_ruled': _tiers(ctx, ruled, novel_sites, meets_likely)}
    return out


def calibrate(ctx, release_id: str, novel_sites, meets_likely) -> dict:
    return {'release': release_id,
            'published_from': '3.0.0-trial.3',
            'rule': 'Likely: at least two counting datasets support the site and at least one '
                    'measures licensing (release.json tiers.steps).',
            'sensitivity_on_confirmed': sensitivity(ctx, meets_likely),
            'random_placement': random_rate(ctx, meets_likely),
            'threshold_sweep': sweep(ctx, novel_sites, meets_likely)}

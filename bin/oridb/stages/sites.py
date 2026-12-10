"""Stage 3: the site list. THIS is the stage the v3-first catalogue replaces (Phase 10).

Today's rule, the v2 backbone:

  1. Every OriDB v2 origin is a site, at its v2 interval, lifted to the current
     assembly, unless reference/retired_v2_sites.tsv withdraws it. Accessions are
     minted over the FULL v2 origin set in genome order, so withdrawing a record or
     adding a tier renumbers nothing.
  2. A cluster of modern calls that lies outside the support limit of every v2 site
     mints a new site: calls from at least two counting datasets, one of them
     licensing, spanning at most CLUSTER_BP from the first call. A site published
     once keeps its accession through reference/origin_accessions.tsv and is
     re-created at its frozen locus even if its evidence no longer meets the rule,
     unless the map retires it.
  3. Withdrawn accessions are listed in retired.tsv, with the site each was merged
     into, so every accession ever published still resolves.

What the later stages need from a site, and so what a replacement must provide: the
origins.tsv identity columns (accession, species, assembly, chromosome, start, end,
name, systematic, other_names, v2_status, legacy_id and the five lift columns), a
`status` of 'Unassigned' (attach_evidence and tier set it), and `v2_interval`: the
(chromosome number, start, end) of the v2 record behind the site on the assembly v2
published, or None for a site with no v2 record. v2 records are compared with each
other on their own assembly, so a v2 record is matched to a v2-backbone site exactly as
OriDB v2 matched it. A v3-first site has no v2 interval: associate_v2 then links v2
records to it on the current assembly, which is the Phase 10 job.

Phase 10 replaces this module, and the registry columns its rule reads, with sites
built from calls (CD1): the merge distance, the creation threshold and the
cannot-link constraints become registry or site-rule configuration, read here.
"""
from __future__ import annotations

import sys

from ..coords import seqname, systematic
from ..release import RELEASE
from ..support import tolerance
from ..tsv import write_tsv
from ..v2 import no_null, unescape
from .inputs import ORIGIN_ACCESSIONS, RETIRED_V2

ASSEMBLY = {'sc': ('Saccharomyces cerevisiae', 'sacCer1'),
            'sp': ('Schizosaccharomyces pombe', 'ASM294v2')}
# Two calls belong to the same novel site if their anchors are within this far of the
# cluster's first call. It is the largest support window in the registry: a cluster
# must be tight enough that every member could be supporting one origin.
CLUSTER_BP = 1160
# A novel site is published with an interval of at least this width, centred on its
# licensing calls, so that a single-base MCM call becomes a searchable interval.
MIN_NOVEL_WIDTH = 501
MAP_COLUMNS = ['accession', 'species', 'chromosome', 'start', 'end', 'first_release',
               'retired_in', 'retired_because', 'merged_into']
PREFIX = {'Saccharomyces cerevisiae': 'ODB-SC', 'Schizosaccharomyces pombe': 'ODB-SP'}


def v2_accessions(tables) -> dict[tuple[str, str], str]:
    """(species, ori_id) -> accession, minted over the full v2 origin set."""
    accession = {}
    for sp, key in (('sc', 'sc_ori'), ('sp', 'sp_ori')):
        ordered = sorted(tables[key], key=lambda r: (int(r['chr']), int(r['start']), int(r['end'])))
        for i, row in enumerate(ordered, start=1):
            accession[(sp, row['ori_id'])] = f'ODB-{sp.upper()}-{i:04d}'
    return accession


def withdrawn_v2(inputs, accession) -> dict[tuple[str, str], dict[str, str]]:
    """The v2 origins reference/retired_v2_sites.tsv withdraws, checked."""
    by_acc = {acc: key for key, acc in accession.items()}
    retired = {}
    for r in inputs.retired_v2:
        key = by_acc.get(r['accession'])
        if key is None:
            sys.exit(f"{RETIRED_V2.name}: {r['accession']} is not a v2 accession")
        sp, ori_id = key
        if r['legacy_id'] != f'{sp}_ori:{ori_id}':
            sys.exit(f"{RETIRED_V2.name}: {r['accession']} is {sp}_ori:{ori_id}, not "
                     f"{r['legacy_id']}")
        if not (r['retired_in'] and r['reason'] and r['merged_into']):
            sys.exit(f"{RETIRED_V2.name}: {r['accession']} needs retired_in, reason and "
                     'merged_into')
        retired[key] = r
    return retired


def v2_sites(inputs, accession, retired) -> list[dict]:
    """One site per v2 origin not withdrawn, in v2 order, lifted."""
    sites = []
    for sp, ori_key in (('sc', 'sc_ori'), ('sp', 'sp_ori')):
        for o in sorted(inputs.v2[ori_key], key=lambda r: (int(r['chr']), int(r['start']))):
            if (sp, o['ori_id']) in retired:
                continue
            chrom, start, end = int(o['chr']), int(o['start']), int(o['end'])
            site = dict(
                accession=accession[(sp, o['ori_id'])], species=ASSEMBLY[sp][0],
                assembly=ASSEMBLY[sp][1], chromosome=seqname(sp, chrom),
                start=str(start), end=str(end), name=unescape(o['name']),
                systematic=systematic(chrom, start, end),
                other_names=no_null(unescape(o['othernames'])),
                status='Unassigned', v2_status=o['status'], ars_negative='no',
                ars_negative_fragments='', evidence='', legacy_id=f"{ori_key}:{o['ori_id']}")
            inputs.lifter.lift_row(site)
            site['v2_interval'] = (chrom, start, end)
            site['v2_key'] = (sp, ori_key, o)
            sites.append(site)
    return sites


def novel_sites(ctx, sites: list[dict]) -> list[dict]:
    """Sites minted from modern calls that lie outside every existing site's limit,
    and published novel sites re-created at their frozen loci."""
    inputs, datasets = ctx.inputs, ctx.inputs.datasets
    calls = {k: v.by_chrom for k, v in ctx.calls.items()}
    frozen = inputs.origin_accessions
    species_with_data = {d['species'] for d in datasets if d['counts_towards_tier'] == 'yes'}
    # A call is free to mint a novel site only if it lies outside the tolerance of
    # EVERY site already in the table (code review L2, step 1): ODB-SC-0831 was minted
    # 161 bp from ARS405 from an MCM call inside ARS405's own tolerance. A call that
    # supports a site lies within that site's tolerance, so this also covers it.
    claimed: dict[str, set[str]] = {d['dataset_id']: set() for d in datasets}
    for d in datasets:
        for chrom, xs in calls[d['dataset_id']].items():
            spans = [(int(o['start']), int(o['end'])) for o in sites
                     if o['species'] == d['species'] and o['chromosome'] == chrom]
            for anchor, name in xs:
                if any(abs(anchor - (s + e) // 2) <= tolerance(int(d['support_window_bp']), s, e)
                       for s, e in spans):
                    claimed[d['dataset_id']].add(name)

    clusters: list[dict] = []
    for species in sorted(species_with_data):
        pool = []
        for d in datasets:
            if d['species'] != species or d['counts_towards_tier'] != 'yes':
                continue
            for chrom, xs in calls[d['dataset_id']].items():
                for anchor, name in xs:
                    if name not in claimed[d['dataset_id']]:
                        pool.append((chrom, anchor, d['dataset_id'], d['measures'], name))
        pool.sort(key=lambda t: (t[0], t[1]))

        def flush(cl):
            if not cl:
                return
            kinds = {c[3] for c in cl}
            if len({c[2] for c in cl}) >= 2 and 'licensing' in kinds:
                lic = [c[1] for c in cl if c[3] == 'licensing']
                lo, hi = min(lic), max(lic)
                if hi - lo + 1 < MIN_NOVEL_WIDTH:
                    mid = (lo + hi) // 2
                    lo, hi = mid - MIN_NOVEL_WIDTH // 2, mid + MIN_NOVEL_WIDTH // 2
                # The padded interval stays on the chromosome (code review P14).
                lo = max(1, lo)
                hi = min(inputs.chrom_length.get(cl[0][0], hi), hi)
                clusters.append(dict(species=species, chromosome=cl[0][0],
                                     start=lo, end=hi, members=cl))
        cluster: list[tuple] = []
        for item in pool:
            # Measured from the cluster's FIRST anchor (code review P14).
            if cluster and item[0] == cluster[0][0] and item[1] - cluster[0][1] <= CLUSTER_BP:
                cluster.append(item)
            else:
                flush(cluster)
                cluster = [item]
        flush(cluster)

    # Numbers are issued above everything ever issued, not above what is in the
    # current table, so a retired accession is never handed to a second site.
    all_accessions = [o['accession'] for o in sites] + [f['accession'] for f in frozen]
    next_num = {pfx: max([int(a.split('-')[-1]) for a in all_accessions
                          if a.startswith(pfx)], default=0) + 1
                for pfx in PREFIX.values()}

    def claim(cl: dict) -> str | None:
        # The frozen, current accession whose locus this cluster overlaps. A RETIRED
        # accession is not available: a cluster that forms at its locus again is a new
        # determination and takes a new number.
        for f in frozen:
            if (not f.get('retired_in') and f['species'] == cl['species']
                    and f['chromosome'] == cl['chromosome']
                    and int(f['start']) <= cl['end'] and cl['start'] <= int(f['end'])):
                return f['accession']
        return None

    def blank(species: str) -> dict:
        return dict(name='', systematic='', other_names='', v2_status='', ars_negative='no',
                    ars_negative_fragments='', evidence='', legacy_id='',
                    source_assembly='', source_chromosome='', source_start='', source_end='',
                    lift_status='not-required', v2_interval=None, v2_key=None,
                    assembly=next((o['assembly'] for o in sites if o['species'] == species), ''))

    out, used_frozen = [], set()
    for cl in sorted(clusters, key=lambda c: (c['species'], c['chromosome'], c['start'])):
        p = PREFIX[cl['species']]
        acc = claim(cl)
        if acc is not None:
            used_frozen.add(acc)
        else:
            acc = f'{p}-{next_num[p]:04d}'
            next_num[p] += 1
        out.append(dict(blank(cl['species']), accession=acc, species=cl['species'],
                        chromosome=cl['chromosome'], start=str(cl['start']),
                        end=str(cl['end']), status='Unassigned'))
    # A published site whose evidence no longer meets the creation rule does not
    # disappear: it is re-created at its frozen locus and tiered like anything else.
    # A RETIRED accession is the exception: it is not re-created at all.
    for f in frozen:
        if f['accession'] in used_frozen or f.get('retired_in'):
            continue
        out.append(dict(blank(f['species']), accession=f['accession'], species=f['species'],
                        chromosome=f['chromosome'], start=f['start'], end=f['end'],
                        status='Unassigned'))
    return out


def retired_accessions(inputs, sites: list[dict]) -> list[dict[str, str]]:
    """Every accession published and withdrawn: minted sites retired in
    reference/origin_accessions.tsv, and v2 sites in reference/retired_v2_sites.tsv."""
    retired = [dict(accession=f['accession'], retired_in=f['retired_in'],
                    reason=f['retired_because'], merged_into=f.get('merged_into', ''))
               for f in inputs.origin_accessions if f.get('retired_in')]
    retired += [dict(accession=r['accession'], retired_in=r['retired_in'],
                     reason=r['reason'], merged_into=r['merged_into'])
                for r in inputs.retired_v2]
    retired.sort(key=lambda r: r['accession'])
    current = {o['accession'] for o in sites}
    clash = [r['accession'] for r in retired if r['accession'] in current]
    if clash:
        sys.exit(f'retired accession(s) still in the release: {clash}')
    dangling = [r['accession'] for r in retired
                if r['merged_into'] and r['merged_into'] not in current]
    if dangling:
        sys.exit(f'retired accession(s) merged into a site not in the release: {dangling}')
    if any(not r['reason'] for r in retired):
        sys.exit('every retired accession needs a reason')
    return retired


def freeze_minted(inputs, sites: list[dict]) -> None:
    """Every site with no v2 record keeps its accession: new ones are added to the map.
    Existing rows are never rewritten."""
    frozen = list(inputs.origin_accessions)
    known = {f['accession'] for f in frozen}
    for o in sites:
        if o['legacy_id'] == '' and o['accession'] not in known:
            frozen.append(dict(accession=o['accession'], species=o['species'],
                               chromosome=o['chromosome'], start=o['start'],
                               end=o['end'], first_release=RELEASE))
    frozen.sort(key=lambda f: f['accession'])
    write_tsv(ORIGIN_ACCESSIONS, MAP_COLUMNS, frozen)


def run(ctx) -> None:
    inputs = ctx.inputs
    accession = v2_accessions(inputs.v2)
    retired = withdrawn_v2(inputs, accession)
    sites = v2_sites(inputs, accession, retired)
    novel = novel_sites(ctx, sites)
    ctx.sites = sites + novel
    ctx.retired = retired_accessions(inputs, ctx.sites)
    freeze_minted(inputs, ctx.sites)
    ctx.notes['v2_accession'] = accession
    ctx.notes['retired_v2'] = retired
    ctx.release['retired_v2_sites'] = [
        {k: r[k] for k in ('accession', 'legacy_id', 'retired_in', 'reason', 'merged_into')}
        for _, r in sorted(retired.items())]
    ctx.release['retired'] = {
        'file': 'retired.tsv',
        'n': len(ctx.retired),
        'description': 'Accessions published and since withdrawn. An accession is never '
                       'reused; its page answers 410 Gone with the reason, and links to '
                       'the site it was merged into where there is one.',
    }
    print(f'  {len(ctx.sites)} sites, {len(novel)} with no v2 record; '
          f'{len(ctx.retired)} accession(s) retired')

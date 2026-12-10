"""Stage 3: the site list, built from genome-wide calls (v3-first; plan Phase 10).

S. cerevisiae (Phase 10 brief, 1.2; curator decisions of 9-10 December 2026):

  1. Every call of a dataset that may create sites relates to a site. Those datasets
     are the registry rows with tier_use `counts`: the licensing one (Foss 2024 MCM
     ChEC, rank <= its rank_max) and the firing one (McGuffee 2013 Ok-seq peaks).
  2. MCM loci. The licensing calls are merged by single linkage at MERGE_BP, with
     cannot-link constraints from separate positive assays: two calls are never joined,
     even through a chain, when each lies in a positive assay fragment and the
     fragments name different v2 origins (bin/oridb/assays.py says which origin a
     record names). A locus's POSITION is its best-ranked call; its INTERVAL runs from
     its first to its last call.
  3. Ok-seq peaks. Each peak goes to its nearest MCM locus only, and only when the
     peak's interval (peak +/- the firing dataset's window) overlaps that locus's
     interval. A peak that reaches no locus makes an Ok-seq-only site, interval peak
     +/- window; Ok-seq-only sites whose intervals overlap are one site.
  4. Assay-only sites, the v2 links and the accessions follow in associate_v2 and
     attach_evidence, because which site an assay names depends on the v2 links.

S. pombe is not rebuilt (Phase 11): every v2 origin not withdrawn is a site, at its v2
interval, as before.

A call-built site carries `site_key` (stable within a build) until associate_v2 and
attach_evidence give it an accession. `v2_interval` is None for a call-built site.
"""
from __future__ import annotations

import collections
import sys

from .. import assays
from ..coords import CHR_NUM, bed_anchor, chrom_number, seqname, systematic
from ..registry import call_rows, selected
from ..release import RELEASE
from ..v2 import no_null, unescape
from .inputs import RETIRED_V2

MAP_COLUMNS = ['accession', 'species', 'chromosome', 'start', 'end', 'first_release',
               'retired_in', 'retired_because', 'merged_into']
SITE_BASES = ('mcm_locus', 'okseq_only', 'assay_only', 'v2_record')


def v2_accessions(tables) -> dict[tuple[str, str], str]:
    """(species, ori_id) -> accession, minted over the full v2 origin set in genome
    order, so withdrawing a record renumbers nothing."""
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


def v2_rows(inputs, accession, retired, sp: str) -> list[dict]:
    """One row per v2 origin of a species not withdrawn, in v2 order, lifted: for S.
    pombe these are the sites; for S. cerevisiae they are the v2 records that
    associate_v2 links to the call-built sites."""
    species = {s['code']: s for s in inputs.species}
    ori_key = f'{sp}_ori'
    rows = []
    for o in sorted(inputs.v2[ori_key], key=lambda r: (int(r['chr']), int(r['start']))):
        if (sp, o['ori_id']) in retired:
            continue
        chrom, start, end = int(o['chr']), int(o['start']), int(o['end'])
        row = dict(
            accession=accession[(sp, o['ori_id'])], species=species[sp]['species'],
            assembly=species[sp]['v2_assembly'], chromosome=seqname(sp, chrom),
            start=str(start), end=str(end), name=unescape(o['name']),
            systematic=systematic(chrom, start, end),
            other_names=no_null(unescape(o['othernames'])),
            status='Unassigned', v2_status=o['status'], ars_negative='no',
            ars_negative_fragments='', evidence='', legacy_id=f"{ori_key}:{o['ori_id']}")
        inputs.lifter.lift_row(row)
        row['position'] = str((int(row['start']) + int(row['end'])) // 2)
        row['site_basis'] = 'v2_record'
        row['v2_interval'] = (chrom, start, end)
        row['v2_key'] = (sp, ori_key, o)
        rows.append(row)
    return rows


def roles(datasets: list[dict[str, str]], species: str) -> tuple[dict, dict]:
    """The licensing and the firing dataset that create sites for a species: the
    registry rows with tier_use `counts` and role licensing / firing, one of each."""
    lic = [d for d in datasets if d['species'] == species and d['tier_use'] == 'counts'
           and d['role'] == 'licensing']
    fir = [d for d in datasets if d['species'] == species and d['tier_use'] == 'counts'
           and d['role'] == 'firing']
    if len(lic) != 1 or len(fir) != 1:
        sys.exit(f'sites: {species} needs exactly one counting licensing dataset and one '
                 f'counting firing dataset in reference/datasets.tsv; found '
                 f'{[d["dataset_id"] for d in lic]} and {[d["dataset_id"] for d in fir]}')
    return lic[0], fir[0]


def ranked_calls(spec: dict[str, str]) -> list[dict]:
    """The dataset's selected calls with what site construction needs: anchor, name,
    and the rank (licensing) or value (firing) from the call file."""
    out = []
    for r in call_rows(spec):
        if not selected(spec, r):
            continue
        anchor = bed_anchor(int(r['start']), int(r['end']), r.get('thickStart'), spec['anchor'])
        rank = int(r['rank']) if r.get('rank') else None
        value = None
        if r.get('efficiency_OEM'):
            value = float(r['efficiency_OEM'])
        out.append(dict(chromosome=r['chrom'], anchor=anchor, name=r['name'], rank=rank,
                        value=value, raw=r))
    out.sort(key=lambda c: (chrom_number(c['chromosome']), c['anchor'], c['name']))
    return out


def cannot_link(a: frozenset, b: frozenset) -> bool:
    """Two calls may not share a locus when each lies in a positive assay fragment and
    the origins those fragments name have nothing in common. A fragment containing both
    calls puts its origin in both sets, so calls in one shared fragment may link."""
    return bool(a) and bool(b) and not (a & b)


def mcm_loci(calls: list[dict], labels: dict[str, frozenset], merge_bp: int) -> list[list[dict]]:
    """Single linkage at merge_bp along each chromosome, with cannot-link constraints.

    Calls are taken in genome order. A call joins the current locus when it lies within
    merge_bp of the previous call and no call already in the locus cannot link with
    it; otherwise it starts a new locus. So a chain is split at the first call that
    would bring two incompatible calls together, and the constraint holds through any
    chain (a call never joins a locus holding a call it cannot link with)."""
    loci: list[list[dict]] = []
    cur: list[dict] = []
    for c in calls:
        lab = labels.get(c['name'], frozenset())
        if (cur and c['chromosome'] == cur[-1]['chromosome']
                and c['anchor'] - cur[-1]['anchor'] <= merge_bp
                and not any(cannot_link(lab, labels.get(m['name'], frozenset())) for m in cur)):
            cur.append(c)
            continue
        if cur:
            loci.append(cur)
        cur = [c]
    if cur:
        loci.append(cur)
    return loci


def gap(point: int, start: int, end: int) -> int:
    """Distance from a point to a closed interval, 0 inside."""
    return max(0, start - point, point - end)


def assign_peaks(peaks: list[dict], loci: list[dict], window: int) -> dict[str, dict]:
    """peak name -> the MCM locus it joins. A peak joins its NEAREST locus only, and
    only when the peak's interval (peak +/- window) overlaps the locus interval, i.e.
    the peak lies within `window` of it. Nearest is by distance to the locus interval,
    then to the locus position, then the locus key."""
    by_chrom = collections.defaultdict(list)
    for L in loci:
        by_chrom[L['chromosome']].append(L)
    out = {}
    for p in peaks:
        best = None
        for L in by_chrom.get(p['chromosome'], ()):
            g = gap(p['anchor'], L['start'], L['end'])
            if g > window:
                continue
            key = (g, abs(p['anchor'] - L['position']), L['site_key'])
            if best is None or key < best[0]:
                best = (key, L)
        if best is not None:
            out[p['name']] = best[1]
    return out


def okseq_only(peaks: list[dict], window: int, chrom_length: dict[str, int]) -> list[list[dict]]:
    """Peaks that reach no MCM locus, grouped into sites: each peak's interval is
    peak +/- window (kept on the chromosome), and peaks whose intervals overlap are one
    site."""
    groups: list[list[dict]] = []
    for p in sorted(peaks, key=lambda p: (chrom_number(p['chromosome']), p['anchor'])):
        lo = max(1, p['anchor'] - window)
        hi = min(chrom_length.get(p['chromosome'], p['anchor'] + window), p['anchor'] + window)
        p['interval'] = (lo, hi)
        if (groups and groups[-1][-1]['chromosome'] == p['chromosome']
                and lo <= max(q['interval'][1] for q in groups[-1])):
            groups[-1].append(p)
        else:
            groups.append([p])
    return groups


def blank_site(species: str, assembly: str) -> dict:
    return dict(name='', systematic='', other_names='', status='Unassigned', v2_status='',
                ars_negative='no', ars_negative_fragments='', evidence='', legacy_id='',
                source_assembly='', source_chromosome='', source_start='', source_end='',
                lift_status='not-required', v2_interval=None, v2_key=None,
                species=species, assembly=assembly, accession='')


def call_built(ctx, species: dict[str, str], positives: list) -> tuple[list[dict], dict]:
    """The MCM loci and the Ok-seq-only sites of one species, and the bookkeeping of
    where every creating call went."""
    lic, fir = roles(ctx.inputs.datasets, species['species'])
    merge_bp = window = int(fir['support_window_bp'])
    mcm = ranked_calls(lic)
    peaks = ranked_calls(fir)
    # Cannot-link labels: the v2 origins named by the positive fragments holding a call.
    frag = collections.defaultdict(list)
    for r in positives:
        if r.mapped and not r.held and r.named:
            frag[r.chromosome].append(r)
    labels = {}
    for c in mcm:
        named = frozenset(r.named for r in frag.get(c['chromosome'], ())
                          if r.start <= c['anchor'] <= r.end)
        if named:
            labels[c['name']] = named
    sites, split = [], []
    for members in mcm_loci(mcm, labels, merge_bp):
        best = min(members, key=lambda c: (c['rank'], c['anchor']))
        chrom = members[0]['chromosome']
        s = dict(blank_site(species['species'], species['assembly']),
                 site_key=f"M:{chrom}:{best['anchor']}", site_basis='mcm_locus',
                 chromosome=chrom, start=str(members[0]['anchor']),
                 end=str(members[-1]['anchor']), position=str(best['anchor']),
                 best_rank=best['rank'], mcm_calls=members, okseq_calls=[])
        sites.append(s)
    # Where the merge distance would have joined two loci but a constraint split them.
    for a, b in zip(sites, sites[1:]):
        if (a['chromosome'] == b['chromosome']
                and int(b['start']) - int(a['end']) <= merge_bp):
            split.append((a, b))
    loci = [dict(site_key=s['site_key'], chromosome=s['chromosome'], start=int(s['start']),
                 end=int(s['end']), position=int(s['position']), site=s) for s in sites]
    joined = assign_peaks(peaks, loci, window)
    for p in peaks:
        L = joined.get(p['name'])
        if L is not None:
            L['site']['okseq_calls'].append(p)
    free = [p for p in peaks if p['name'] not in joined]
    for group in okseq_only(free, window, ctx.inputs.chrom_length):
        best = max(group, key=lambda p: (p['value'] or 0, -p['anchor']))
        chrom = group[0]['chromosome']
        sites.append(dict(blank_site(species['species'], species['assembly']),
                          site_key=f"K:{chrom}:{best['anchor']}", site_basis='okseq_only',
                          chromosome=chrom, start=str(min(p['interval'][0] for p in group)),
                          end=str(max(p['interval'][1] for p in group)),
                          position=str(best['anchor']), best_rank=None, mcm_calls=[],
                          okseq_calls=group))
    for s in sites:
        c = CHR_NUM[s['chromosome']]
        s['systematic'] = systematic(c, int(s['position']), int(s['position']))
        # The call whose value the site carries: the Ok-seq peak nearest its position.
        s['okseq_value_call'] = (min(s['okseq_calls'], key=lambda p: (abs(p['anchor'] - int(s['position'])),
                                                                      -(p['value'] or 0)))
                                 if s['okseq_calls'] else None)
    sites.sort(key=lambda s: (chrom_number(s['chromosome']), int(s['position']), s['site_key']))
    book = dict(licensing=lic, firing=fir, merge_bp=merge_bp, window=window,
                n_mcm_calls=len(mcm), n_peaks=len(peaks), labels=labels,
                constrained_splits=[(a['site_key'], b['site_key']) for a, b in split])
    return sites, book


def retired_accessions(inputs) -> list[dict[str, str]]:
    """Every accession withdrawn before this build: minted sites retired in
    reference/origin_accessions.tsv, and v2 sites in reference/retired_v2_sites.tsv.
    associate_v2 adds the accessions this build retires."""
    retired = [dict(accession=f['accession'], retired_in=f['retired_in'],
                    reason=f['retired_because'], merged_into=f.get('merged_into', ''))
               for f in inputs.origin_accessions if f.get('retired_in')]
    retired += [dict(accession=r['accession'], retired_in=r['retired_in'],
                     reason=r['reason'], merged_into=r['merged_into'])
                for r in inputs.retired_v2]
    return retired


def check_retired(retired: list[dict[str, str]], sites: list[dict]) -> None:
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
    if len({r['accession'] for r in retired}) != len(retired):
        sys.exit('an accession is retired twice')


def unfrozen(inputs, sites: list[dict]) -> list[dict[str, str]]:
    """Sites with no v2 record whose accession reference/origin_accessions.tsv does not
    yet hold. The build does not write reference/ (code review P8): it reports them,
    and bin/freeze_accessions.py adds them to the map for a curator to review."""
    known = {f['accession'] for f in inputs.origin_accessions}
    return [dict(accession=o['accession'], species=o['species'], chromosome=o['chromosome'],
                 start=o['start'], end=o['end'], first_release=RELEASE)
            for o in sites if o['legacy_id'] == '' and o['accession'] not in known]


def run(ctx) -> None:
    inputs = ctx.inputs
    accession = v2_accessions(inputs.v2)
    retired = withdrawn_v2(inputs, accession)
    positives, negatives, oversized = assays.load(inputs, accession, retired)
    ctx.notes['assays'] = dict(positives=positives, negatives=negatives, oversized=oversized)
    ctx.notes['v2_accession'] = accession
    ctx.notes['retired_v2'] = retired
    ctx.v2_records = v2_rows(inputs, accession, retired, 'sc')
    pombe = v2_rows(inputs, accession, retired, 'sp')
    sc = next(s for s in inputs.species if s['code'] == 'sc')
    built, book = call_built(ctx, sc, positives)
    ctx.notes['site_construction'] = book
    ctx.sites = built + pombe
    ctx.retired = retired_accessions(inputs)
    ctx.release['retired_v2_sites'] = [
        {k: r[k] for k in ('accession', 'legacy_id', 'retired_in', 'reason', 'merged_into')}
        for _, r in sorted(retired.items())]
    n = collections.Counter(s['site_basis'] for s in built)
    print(f"  {n['mcm_locus']} MCM loci from {book['n_mcm_calls']} licensing calls; "
          f"{sum(len(s['okseq_calls']) for s in built if s['site_basis'] == 'mcm_locus')} of "
          f"{book['n_peaks']} Ok-seq peaks join a locus; {n['okseq_only']} Ok-seq-only sites; "
          f"{len(book['constrained_splits'])} cannot-link split(s); "
          f"{len(ctx.v2_records)} cerevisiae v2 records to associate")

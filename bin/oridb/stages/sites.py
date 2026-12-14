"""Stage 3: the origin list: assay-defined origins first, then the genome-wide calls.

S. cerevisiae (3.0.0-trial.3.1 brief, section 1; curator decisions of 9-11 December
2026, and of 14 December 2026 for the distances). The parameters are
bin/oridb/release.py's SITE_PARAMETERS: one distance for each pairing of datasets.

  1. Assay-defined origins. Positive plasmid ARS assays and positive 2D gels define
     origins (high-throughput ARS-seq never does). Records that name the same OriDB v2
     record are one origin (bin/oridb/assays.py says which record a record names; one
     with no name names the v2 record it overlaps most, rule A1). The INTERVAL is the
     smallest positive ARS fragment, or the smallest 2D-gel fragment where the origin
     has no ARS record (interval_basis ars_fragment / 2d_gel_fragment).
  2. Foss 2024 MCM calls (rank <= foss_rank_max). A call joins the NEAREST
     assay-defined origin when it lies within foss_fragment_reach_bp of the origin's
     fragment (0 inside), by its own distance only: never through another call (no
     chaining, since 3.0.0-trial.3.2). A joined call never widens the fragment, and where
     it lies outside, the fragment still wins. The other calls are merged by single
     linkage at foss_merge_bp into MCM origins, positioned at their best-ranked call, with
     interval first call - mcm_half_width_bp to last call + mcm_half_width_bp
     (mcm_call_pm). The cannot-link constraint of trial.3 still holds: a call never joins
     two assay-defined origins.
  3. The position of an assay-defined origin is its best-ranked Foss call if that call
     lies inside the interval, otherwise the interval's midpoint (position_basis
     mcm_call / interval_midpoint).
  4. Ok-seq peaks. Each peak joins the NEAREST origin whose interval lies within
     okseq_reach_bp of it. A peak that reaches no origin makes an Ok-seq-only origin of
     its own, interval peak +/- okseq_half_width_bp (okseq_peak_pm). Peaks are never
     merged with each other: the build stops if two such intervals would overlap.
  5. Every Foss call within the rank cut and every Ok-seq peak relates to exactly one
     origin. The v2 links and the accessions follow in associate_v2 and attach_evidence.

`origin_basis` says what the genome-wide data show at an origin: mcm_locus (a Foss call
relates to it), okseq_only (an Ok-seq peak but no Foss call), assay_only (assays alone),
v2_record (an OriDB v2 record no origin matches, at its v2 interval).

S. pombe is not rebuilt (Phase 11): every v2 origin not withdrawn is a site, at its v2
interval, as before.

A built origin carries `site_key` (stable within a build) until associate_v2 and
attach_evidence give it an accession. `v2_interval` is None for a built origin.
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
INTERVAL_BASES = ('ars_fragment', '2d_gel_fragment', 'mcm_call_pm', 'okseq_peak_pm', 'v2_interval')
POSITION_BASES = ('mcm_call', 'okseq_peak', 'interval_midpoint', 'v2_interval_midpoint')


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
        row['origin_basis'] = 'v2_record'
        row['interval_basis'] = 'v2_interval'
        row['position_basis'] = 'v2_interval_midpoint'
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


def assign_peaks(peaks: list[dict], loci: list[dict], reach_bp: int) -> dict[str, dict]:
    """peak name -> the origin it joins. A peak joins its NEAREST origin only, and only
    when the peak lies within reach_bp (okseq_reach_bp) of the origin's interval. Nearest
    is by distance to the interval, then to the origin's position, then its key."""
    by_chrom = collections.defaultdict(list)
    for L in loci:
        by_chrom[L['chromosome']].append(L)
    out = {}
    for p in peaks:
        best = None
        for L in by_chrom.get(p['chromosome'], ()):
            g = gap(p['anchor'], L['start'], L['end'])
            if g > reach_bp:
                continue
            key = (g, abs(p['anchor'] - L['position']), L['site_key'])
            if best is None or key < best[0]:
                best = (key, L)
        if best is not None:
            out[p['name']] = best[1]
    return out


def okseq_only(peaks: list[dict], half_width: int, chrom_length: dict[str, int]) -> list[list[dict]]:
    """Peaks that reach no origin: each is an Ok-seq-only origin of its own, interval
    peak +/- half_width (okseq_half_width_bp, kept on the chromosome). Ok-seq peaks are
    never merged with each other (3.0.0-trial.3.2): the build stops if two of these
    intervals would overlap, since the rule would then be silently choosing between
    them (the McGuffee 2013 peaks lie at least 5 kb apart)."""
    groups: list[list[dict]] = []
    for p in sorted(peaks, key=lambda p: (chrom_number(p['chromosome']), p['anchor'])):
        lo = max(1, p['anchor'] - half_width)
        hi = min(chrom_length.get(p['chromosome'], p['anchor'] + half_width), p['anchor'] + half_width)
        p['interval'] = (lo, hi)
        if groups and groups[-1][-1]['chromosome'] == p['chromosome'] and lo <= groups[-1][-1]['interval'][1]:
            sys.exit(f"sites: Ok-seq peaks {groups[-1][-1]['name']} and {p['name']} lie "
                     f"{p['anchor'] - groups[-1][-1]['anchor']} bp apart, so their "
                     f"+/- {half_width} bp intervals overlap; Ok-seq peaks are never merged "
                     '(okseq_half_width_bp in bin/oridb/release.py)')
        groups.append([p])
    return groups


def blank_site(species: str, assembly: str) -> dict:
    return dict(name='', systematic='', other_names='', status='Unassigned', v2_status='',
                ars_negative='no', ars_negative_fragments='', evidence='', legacy_id='',
                source_assembly='', source_chromosome='', source_start='', source_end='',
                lift_status='not-required', v2_interval=None, v2_key=None,
                species=species, assembly=assembly, accession='')


def defining_fragment(records: list):
    """The fragment that is an assay-defined origin's interval (brief 1.1.3): the
    smallest positive plasmid ARS fragment among its records or, where it has none, the
    smallest positive 2D-gel fragment. Ties: the leftmost, then the record label."""
    ars = [r for r in records if r.method == assays.POSITIVE]
    pool = ars or [r for r in records if r.method == assays.GEL]
    return min(pool, key=lambda r: (r.end - r.start, r.start, r.label))


def assay_groups(positives: list) -> list[dict]:
    """The assay-defined origins (brief 1.1.1-1.1.3). Every positive record that maps
    and is not held is a defining record. Records that name the same OriDB v2 record
    (bin/oridb/assays.py: by name, curated site, or the v2 record a record with no name
    overlaps most, rule A1) are one origin. A record that names nothing joins the origin
    whose interval fragment it overlaps most (then the nearest midpoint), or is one of
    its own. Returns one group per origin: named, records, fragment."""
    groups: list[dict] = []
    named = collections.defaultdict(list)
    loose = []
    for r in positives:
        if r.held or not r.mapped:
            continue
        (named[r.named] if r.named else loose).append(r)
    for acc, rs in sorted(named.items()):
        groups.append(dict(named=acc, records=list(rs), fragment=defining_fragment(rs)))
    for r in sorted(loose, key=lambda r: (chrom_number(r.chromosome), r.start, r.label)):
        hits = [g for g in groups if g['fragment'].chromosome == r.chromosome
                and min(r.end, g['fragment'].end) >= max(r.start, g['fragment'].start)]
        if hits:
            def cover(g):
                f = g['fragment']
                ov = min(r.end, f.end) - max(r.start, f.start) + 1
                return (-ov / (f.end - f.start + 1), abs(f.mid - r.mid), f.label)
            g = min(hits, key=cover)
            g['records'].append(r)
            g['fragment'] = defining_fragment(g['records'])
        else:
            groups.append(dict(named='', records=[r], fragment=defining_fragment([r])))
    for g in groups:
        off = sorted({r.label for r in g['records'] if r.chromosome != g['fragment'].chromosome})
        if off:
            sys.exit(f"sites: assay records {off} name {g['named']} but lie on another "
                     'chromosome than its interval fragment')
    return groups


def join_assay_origins(mcm: list[dict], origins: list[dict], reach_bp: int) -> dict[str, dict]:
    """Foss calls that join an assay-defined origin (brief 1.2.3; 3.0.0-trial.3.2 rule):
    a call joins when it lies within reach_bp (foss_fragment_reach_bp) of the origin's
    fragment (0 inside), by its OWN distance: never through another call that has joined
    (no chaining). It goes to the NEAREST origin in reach only (distance to the fragment,
    then distance to the fragment's midpoint, then the origin key), so the outcome does
    not depend on the order of the calls, and a call never joins two origins: two
    assay-defined origins are never merged through calls (the cannot-link constraint
    between separate assays). Returns call name -> origin."""
    by_chrom = collections.defaultdict(list)
    for o in origins:
        by_chrom[o['chromosome']].append(o)
    joined: dict[str, dict] = {}
    for c in mcm:
        best = None
        for o in by_chrom.get(c['chromosome'], ()):
            d = gap(c['anchor'], int(o['start']), int(o['end']))
            if d > reach_bp:
                continue
            mid = (int(o['start']) + int(o['end'])) // 2
            key = (d, abs(c['anchor'] - mid), o['site_key'])
            if best is None or key < best[0]:
                best = (key, o)
        if best is not None:
            joined[c['name']] = best[1]
    return joined


def clamp(chrom: str, lo: int, hi: int, chrom_length: dict[str, int]) -> tuple[int, int]:
    return max(1, lo), min(chrom_length.get(chrom, hi), hi)


def call_built(ctx, species: dict[str, str], positives: list) -> tuple[list[dict], dict]:
    """The S. cerevisiae origins: assay-defined origins first, then MCM origins and
    Ok-seq-only origins from the genome-wide calls (brief 3.0.0-trial.3.1, section 1),
    and the bookkeeping of where every creating call went."""
    from ..release import SITE_PARAMETERS as P
    lic, fir = roles(ctx.inputs.datasets, species['species'])
    merge_bp, reach_bp, half_mcm = P['foss_merge_bp'], P['foss_fragment_reach_bp'], P['mcm_half_width_bp']
    okseq_reach = int(fir['support_window_bp'])     # == okseq_reach_bp (inputs stage)
    okseq_half = P['okseq_half_width_bp']
    length = ctx.inputs.chrom_length
    mcm = ranked_calls(lic)
    peaks = ranked_calls(fir)
    # 1. Assay-defined origins: the interval is the defining fragment.
    sites = []
    for g in assay_groups(positives):
        f = g['fragment']
        sites.append(dict(blank_site(species['species'], species['assembly']),
                          site_key=f'A:{f.chromosome}:{f.start}:{f.label}', origin_basis='',
                          chromosome=f.chromosome, start=str(f.start), end=str(f.end),
                          interval_basis='ars_fragment' if f.method == assays.POSITIVE
                          else '2d_gel_fragment', positives=list(g['records']),
                          named_by_assay=g['named'], fragment=f.label, mcm_calls=[],
                          okseq_calls=[]))
    # 2. Foss calls: to the nearest assay-defined origin in reach; the rest by single
    # linkage among themselves, with the cannot-link labels of trial.3 (a call inside a
    # positive fragment has joined that fragment's origin, so none is left to split).
    joined = join_assay_origins(mcm, sites, reach_bp)
    for c in mcm:
        if c['name'] in joined:
            joined[c['name']]['mcm_calls'].append(c)
    frag = collections.defaultdict(list)
    for r in positives:
        if r.mapped and not r.held and r.named:
            frag[r.chromosome].append(r)
    free = [c for c in mcm if c['name'] not in joined]
    labels = {}
    for c in free:
        named = frozenset(r.named for r in frag.get(c['chromosome'], ())
                          if r.start <= c['anchor'] <= r.end)
        if named:
            labels[c['name']] = named
    split = []
    n_assay = len(sites)
    for members in mcm_loci(free, labels, merge_bp):
        best = min(members, key=lambda c: (c['rank'], c['anchor']))
        chrom = members[0]['chromosome']
        lo, hi = clamp(chrom, members[0]['anchor'] - half_mcm, members[-1]['anchor'] + half_mcm,
                       length)
        sites.append(dict(blank_site(species['species'], species['assembly']),
                          site_key=f"M:{chrom}:{best['anchor']}", origin_basis='mcm_locus',
                          chromosome=chrom, start=str(lo), end=str(hi),
                          position=str(best['anchor']), interval_basis='mcm_call_pm',
                          position_basis='mcm_call', mcm_calls=members, okseq_calls=[],
                          positives=[], named_by_assay=''))
    mcm_sites = sites[n_assay:]
    for a, b in zip(mcm_sites, mcm_sites[1:]):
        if (a['chromosome'] == b['chromosome'] and int(b['mcm_calls'][0]['anchor'])
                - int(a['mcm_calls'][-1]['anchor']) <= merge_bp):
            split.append((a, b))
    # 3. The position of an assay-defined origin: its best-ranked Foss call when that
    # call lies inside the fragment, otherwise the fragment's midpoint (brief 1.1.5).
    for s in sites[:n_assay]:
        s['mcm_calls'].sort(key=lambda c: (c['anchor'], c['name']))
        best = min(s['mcm_calls'], key=lambda c: (c['rank'], c['anchor'])) if s['mcm_calls'] else None
        if best is not None and int(s['start']) <= best['anchor'] <= int(s['end']):
            s.update(position=str(best['anchor']), position_basis='mcm_call')
        else:
            s.update(position=str((int(s['start']) + int(s['end'])) // 2),
                     position_basis='interval_midpoint')
        s['best_call_outside'] = best if (best is not None and s['position_basis'] != 'mcm_call') else None
    # 4. Ok-seq peaks: each to the nearest origin whose interval lies within okseq_reach.
    loci = [dict(site_key=s['site_key'], chromosome=s['chromosome'], start=int(s['start']),
                 end=int(s['end']), position=int(s['position']), site=s) for s in sites]
    joined_p = assign_peaks(peaks, loci, okseq_reach)
    for p in peaks:
        L = joined_p.get(p['name'])
        if L is not None:
            L['site']['okseq_calls'].append(p)
    rest = [p for p in peaks if p['name'] not in joined_p]
    for group in okseq_only(rest, okseq_half, length):
        best = max(group, key=lambda p: (p['value'] or 0, -p['anchor']))
        chrom = group[0]['chromosome']
        sites.append(dict(blank_site(species['species'], species['assembly']),
                          site_key=f"K:{chrom}:{best['anchor']}", origin_basis='okseq_only',
                          chromosome=chrom, start=str(min(p['interval'][0] for p in group)),
                          end=str(max(p['interval'][1] for p in group)),
                          position=str(best['anchor']), interval_basis='okseq_peak_pm',
                          position_basis='okseq_peak', mcm_calls=[], okseq_calls=group,
                          positives=[], named_by_assay=''))
    for s in sites:
        c = CHR_NUM[s['chromosome']]
        if s['site_key'].startswith('A:'):
            # What the genome-wide data show at an assay-defined origin.
            s['origin_basis'] = ('mcm_locus' if s['mcm_calls'] else
                               'okseq_only' if s['okseq_calls'] else 'assay_only')
            s['systematic'] = systematic(c, int(s['start']), int(s['end']))
        else:
            s['systematic'] = systematic(c, int(s['position']), int(s['position']))
        s['best_rank'] = min((m['rank'] for m in s['mcm_calls']), default=None)
        # The call whose value the site carries: the Ok-seq peak nearest its position.
        s['okseq_value_call'] = (min(s['okseq_calls'], key=lambda p: (abs(p['anchor'] - int(s['position'])),
                                                                      -(p['value'] or 0)))
                                 if s['okseq_calls'] else None)
        if int(s['start']) >= int(s['end']):
            sys.exit(f"sites: {s['site_key']} has start {s['start']} >= end {s['end']}")
    sites.sort(key=lambda s: (chrom_number(s['chromosome']), int(s['position']), s['site_key']))
    book = dict(licensing=lic, firing=fir, merge_bp=merge_bp, fragment_reach_bp=reach_bp,
                window=okseq_reach, okseq_half_width_bp=okseq_half,
                mcm_half_width_bp=half_mcm, parameters=dict(P),
                n_mcm_calls=len(mcm), n_peaks=len(peaks), labels=labels,
                n_assay_defined=n_assay, n_calls_joined_to_assays=len(joined),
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
    ctx.notes['origin_construction'] = book
    ctx.sites = built + pombe
    ctx.retired = retired_accessions(inputs)
    ctx.release['retired_v2_origins'] = [
        {k: r[k] for k in ('accession', 'legacy_id', 'retired_in', 'reason', 'merged_into')}
        for _, r in sorted(retired.items())]
    made = collections.Counter(s['site_key'][0] for s in built)
    print(f"  {made['A']} assay-defined origins, which {book['n_calls_joined_to_assays']} of "
          f"{book['n_mcm_calls']} licensing calls join; {made['M']} MCM origins; "
          f"{sum(len(s['okseq_calls']) for s in built if s['site_key'][0] != 'K')} of "
          f"{book['n_peaks']} Ok-seq peaks join an origin; {made['K']} Ok-seq-only origins; "
          f"{len(book['constrained_splits'])} cannot-link split(s); "
          f"{len(ctx.v2_records)} cerevisiae v2 records to associate")

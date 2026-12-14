"""Stage 4: link OriDB v2's records to the v3 origins (plan Phase 10, CD2; brief 1.3;
3.0.0-trial.3.1).

S. cerevisiae. A v2 record links to a v3 origin when the origin's POSITION lies inside
the v2 interval (on the current assembly) or within tolerance of the v2 midpoint: the
dataset's window plus min(half the v2 width, 500 bp), as the support rule has always
measured it (bin/oridb/support.py). The window is the firing dataset's (support_window_bp,
which is okseq_reach_bp: 1,000 bp since 3.0.0-trial.3.2) for an
origin positioned by an Ok-seq peak, and the licensing dataset's (500 bp) otherwise. A
v2 record that positive assays name also links to the origin those assays define,
wherever that origin's position lies.

This stage makes the links; attach_evidence calls assign_accessions() once every
origin exists:

  * A v2 record keeps its accession on the origin it maps to: first the origin its own
    assays define, then the best-ranked origin.
  * One-to-many (a record linked to several origins): that origin takes the accession
    (an MCM-positioned origin by its best Foss rank, then Ok-seq-only origins by OEM,
    then the rest); the others get new accessions and carry the link.
  * Many-to-one (several records linked to one origin): the origin keeps ONE accession,
    chosen in this order: the record a positive assay at the origin names; the record
    whose interval contains the origin's position; the v2 status (Confirmed, Likely,
    Dubious); the nearest v2 midpoint; the lower accession. A record that is not
    chosen tries its next-best linked origin (a stable assignment); a record left with
    no origin is retired with `merged_into` the best-ranked origin it links to, so its
    accession still resolves.
  * One-to-many and many-to-one cases carry the `needs-curation` flag.
  * An origin with no v2 record gets a new accession, frozen by
    bin/freeze_accessions.py at the freeze gate, unless an unretired accession in
    reference/origin_accessions.tsv already holds its locus. Accessions are never
    reissued: new numbers start above every number ever issued. A frozen accession that
    no origin claims any more is merged into the origin that now holds its call, or
    withdrawn when none does.
  * An unmatched v2 record keeps its accession, as a row of the class
    "v2 record: not supported by v3 data" (a class, not a tier), at its v2 interval,
    with its v2 tier kept as history (`v2_status`).

The genome-wide studies v2 registered (sc_ori_studies / sp_ori_studies) are linked to
the v2 record behind each accession by overlap in the coordinates v2 published
(study_links(), v2_sources.tsv), as before.

S. pombe sites are their own v2 records (Phase 11 rebuilds them).
"""
from __future__ import annotations

import collections
import sys

from ..coords import chrom_number, seqname
from ..registry import CALLS
from ..release import RELEASE
from ..support import SITE_IMPRECISION_CAP_BP
from ..tsv import read_csv
from ..v2 import unescape
from .inputs import ASSAY_TABLES

STUDY_RESOLUTION = CALLS / 'study_resolution.csv'
V2_CLASS = 'v2 record: not supported by v3 data'
NEEDS_CURATION = 'needs-curation'
STATUS_ORDER = {'Confirmed': 0, 'Likely': 1, 'Dubious': 2}


def window_of(site: dict, windows: dict[str, int]) -> int:
    """The firing dataset's window for an origin positioned by an Ok-seq peak, the
    licensing dataset's otherwise (a Foss call, or an assay fragment's midpoint)."""
    if site.get('position_basis', 'okseq_peak' if site['origin_basis'] == 'okseq_only' else '') == 'okseq_peak':
        return windows['okseq_only']
    return windows['mcm_locus']


def link(site: dict, rec: dict, windows: dict[str, int]) -> dict | None:
    """The link between a site and a v2 record, or None. Both on the current assembly."""
    if site['chromosome'] != rec['chromosome']:
        return None
    pos, s, e = int(site['position']), int(rec['start']), int(rec['end'])
    inside = s <= pos <= e
    mid = (s + e) // 2
    tol = window_of(site, windows) + min((e - s) // 2, SITE_IMPRECISION_CAP_BP)
    if not inside and abs(pos - mid) > tol:
        return None
    return dict(accession=rec['accession'], site_key=site['site_key'], inside=inside,
                distance_bp=abs(pos - mid), tolerance_bp=tol,
                how='position inside the v2 interval' if inside else 'within tolerance')


def link_sites(ctx, sites: list[dict]) -> None:
    """Add the links of these sites to ctx.notes['v2_links'] (v2 accession -> links)."""
    windows = ctx.notes['v2_windows']
    by_chrom = collections.defaultdict(list)
    for r in ctx.v2_records:
        by_chrom[r['chromosome']].append(r)
    links = ctx.notes.setdefault('v2_links', collections.defaultdict(list))
    for site in sites:
        for rec in by_chrom.get(site['chromosome'], ()):
            ln = link(site, rec, windows)
            if ln is not None:
                links[rec['accession']].append(ln)


def rank_key(site: dict) -> tuple:
    """Best-ranked first: MCM loci by best Foss rank, then Ok-seq-only sites by OEM
    (highest first), then assay-only sites; position breaks ties."""
    order = {'mcm_locus': 0, 'okseq_only': 1, 'assay_only': 2}[site['origin_basis']]
    if site['origin_basis'] == 'mcm_locus':
        r = site['best_rank']
    elif site['origin_basis'] == 'okseq_only':
        r = -max(p['value'] or 0 for p in site['okseq_calls'])
    else:
        r = 0
    return (order, r, chrom_number(site['chromosome']), int(site['position']))


def choose(site: dict, candidates: list[dict], records: dict, links: dict) -> dict:
    """Many-to-one: the record that keeps its accession on this site."""
    named = {r.named for r in site.get('positives', ()) if r.named}

    def key(rec):
        ln = next(x for x in links[rec['accession']] if x['site_key'] == site['site_key'])
        return (0 if rec['accession'] in named else 1, 0 if ln['inside'] else 1,
                STATUS_ORDER.get(rec['v2_status'], 9), ln['distance_bp'], rec['accession'])
    return min(candidates, key=key)


def assign_accessions(ctx) -> dict:
    """Give every S. cerevisiae site its accession, add the v2-record class rows and
    retire what this build retires (see the module docstring). Returns the crosswalk
    bookkeeping the review tables and release.json need."""
    inputs = ctx.inputs
    sites = [s for s in ctx.sites if s.get('site_key')]
    by_key = {s['site_key']: s for s in sites}
    records = {r['accession']: r for r in ctx.v2_records}
    links = ctx.notes['v2_links']
    # A record goes first to the origin its own assays define (brief 1.1.2), then to the
    # best-ranked origin.
    for acc in links:
        links[acc].sort(key=lambda ln: (0 if by_key[ln['site_key']].get('named_by_assay') == acc
                                        else 1, rank_key(by_key[ln['site_key']]),
                                        ln['distance_bp']))
    # Stable assignment: each record proposes to its linked sites, best-ranked first;
    # a site holds the record choose() prefers among those that proposed to it.
    holder: dict[str, str] = {}            # site_key -> v2 accession
    nxt = {acc: 0 for acc in links}
    free = sorted(links)
    while free:
        acc = free.pop(0)
        while nxt[acc] < len(links[acc]):
            key = links[acc][nxt[acc]]['site_key']
            nxt[acc] += 1
            site = by_key[key]
            if key not in holder:
                holder[key] = acc
                break
            keep = choose(site, [records[holder[key]], records[acc]], records, links)
            if keep['accession'] == acc:
                free.append(holder[key])
                free.sort()
                holder[key] = acc
                break
    placed = {acc: key for key, acc in holder.items()}
    # Flags and the crosswalk.
    site_links = collections.defaultdict(list)
    for acc, lns in links.items():
        for ln in lns:
            site_links[ln['site_key']].append(acc)
    curation = []
    for acc, lns in sorted(links.items()):
        if len(lns) > 1:
            for ln in lns:
                by_key[ln['site_key']].setdefault('flag_list', set()).add(NEEDS_CURATION)
            curation.append(dict(case='one-to-many', v2_accession=acc,
                                 sites=[ln['site_key'] for ln in lns]))
    for key, accs in sorted(site_links.items()):
        if len(accs) > 1:
            by_key[key].setdefault('flag_list', set()).add(NEEDS_CURATION)
            curation.append(dict(case='many-to-one', site_key=key, v2_accessions=sorted(accs)))
    # Accessions: v2 records first, then frozen loci, then new numbers.
    frozen = inputs.origin_accessions
    issued = [int(a.split('-')[-1]) for a in
              [a for a in ctx.notes['v2_accession'].values() if a.startswith('ODB-SC-')]
              + [f['accession'] for f in frozen if f['accession'].startswith('ODB-SC-')]]
    next_num = max(issued) + 1
    used_frozen = set()
    for s in sorted(sites, key=lambda s: (chrom_number(s['chromosome']), int(s['position']),
                                          s['site_key'])):
        acc = holder.get(s['site_key'])
        if acc is not None:
            rec = records[acc]
            s.update(accession=acc, name=rec['name'], other_names=rec['other_names'],
                     systematic=rec['systematic'],
                     v2_status=rec['v2_status'], legacy_id=rec['legacy_id'],
                     v2_record=rec)
            continue
        claim = next((f['accession'] for f in frozen
                      if not f.get('retired_in') and f['accession'] not in used_frozen
                      and f['species'] == s['species'] and f['chromosome'] == s['chromosome']
                      and int(f['start']) <= int(s['end']) and int(s['start']) <= int(f['end'])),
                     None)
        if claim is not None:
            used_frozen.add(claim)
            s['accession'] = claim
        else:
            s['accession'] = f'ODB-SC-{next_num:04d}'
            next_num += 1
        s['v2_record'] = None
    # Records that lost every site they link to are retired into their best site.
    retired = []
    for acc, lns in sorted(links.items()):
        if acc in placed:
            continue
        target = by_key[lns[0]['site_key']]
        retired.append(dict(accession=acc, retired_in=RELEASE,
                            reason=f"same v3 site as {target['accession']}"
                                   + (f" ({target['name']})" if target['name'] else '')
                                   + ': the v3-first catalogue keeps one accession per site, '
                                     'and this OriDB v2 record lies at the same site',
                            merged_into=target['accession']))
        records[acc]['retired_into'] = target['accession']
    # Frozen accessions of sites with no v2 record that no site claims any more. Where
    # a call that lay in the frozen interval now belongs to another origin (it joined an
    # assay-defined origin, or its Ok-seq interval now reaches an origin), the accession
    # is merged into that origin, with a redirect; otherwise it is withdrawn.
    held_at = collections.defaultdict(list)
    for s in sites:
        for c in (s.get('mcm_calls') or []) + (s.get('okseq_calls') or []):
            held_at[s['chromosome']].append((c['anchor'], c['name'], s))
    for f in frozen:
        if f.get('retired_in') or f['accession'] in used_frozen:
            continue
        if f['species'] != 'Saccharomyces cerevisiae':
            continue
        lo, hi = int(f['start']), int(f['end'])
        mid = (lo + hi) // 2
        inside = sorted(((abs(a - mid), name, s['accession']), s)
                        for a, name, s in held_at.get(f['chromosome'], ()) if lo <= a <= hi)
        if inside:
            (_, call, _), target = inside[0]
            retired.append(dict(
                accession=f['accession'], retired_in=RELEASE,
                reason=f"same origin as {target['accession']}"
                       + (f" ({target['name']})" if target['name'] else '')
                       + f': the call that made this origin ({call}) now belongs to it, '
                         'because origins are defined by their assays first and a call '
                         'joins the nearest origin within reach',
                merged_into=target['accession']))
        else:
            retired.append(dict(accession=f['accession'], retired_in=RELEASE,
                                reason='the v3-first rule creates no site at this locus',
                                merged_into=''))
    # Unmatched v2 records: the backward-compatibility class.
    unmatched = []
    for r in ctx.v2_records:
        if r['accession'] in links:
            continue
        row = {k: v for k, v in r.items()}
        row.update(status=V2_CLASS, site_key='', origin_basis='v2_record', v2_record=r)
        unmatched.append(row)
    for key, s in by_key.items():
        s['flags_set'] = s.pop('flag_list', set())
    for c in curation:
        if 'sites' in c:
            c['sites'] = [by_key[k]['accession'] for k in c['sites']]
        else:
            c['site'] = by_key[c.pop('site_key')]['accession']
    return dict(holder={by_key[k]['accession']: a for k, a in holder.items()},
                links=links, unmatched=unmatched, retired=retired, curation=curation,
                by_key=by_key)


def v2_studies(inputs) -> list[tuple[str, dict, dict[int, list[tuple[int, int]]]]]:
    out = []
    for registry, species in (('sc_ori_studies', 'Saccharomyces cerevisiae'),
                              ('sp_ori_studies', 'Schizosaccharomyces pombe')):
        for st in inputs.v2[registry]:
            if st['ori_table'] in ASSAY_TABLES:
                continue
            by_chr: dict[int, list[tuple[int, int]]] = {}
            for r in inputs.v2[st['ori_table']]:
                by_chr.setdefault(int(r['chr']), []).append((int(r['start']), int(r['end'])))
            for c in by_chr:
                by_chr[c].sort()
            out.append((species, st, by_chr))
    return out


def study_links(ctx) -> None:
    """v2_sources.tsv: the genome-wide studies v2 registered, matched by overlap with
    the v2 record behind each accession, in the coordinates v2 published. A site with
    no v2 record is not compared, because the study tables are on the v2 assembly."""
    measured = {r['study']: ('' if 'not measurable' in r.get('note', '') else r['err_p75_bp'])
                for r in read_csv(STUDY_RESOLUTION)}
    studies = v2_studies(ctx.inputs)
    rows = []
    for o in ctx.sites:
        rec = o.get('v2_record') if o.get('site_key') is not None else o
        if rec is None or rec.get('v2_interval') is None:
            continue
        chrom, start, end = rec['v2_interval']
        for species, st, by_chr in studies:
            if species != o['species']:
                continue
            hits = [(a, b) for a, b in by_chr.get(chrom, ()) if a <= end and start <= b]
            if not hits:
                continue
            rows.append(dict(
                accession=o['accession'], study=st['ori_table'],
                pmid='' if str(st['pubmed_id']).strip() in ('NULL', '') else st['pubmed_id'],
                description=unescape(st['study_description']),
                n_calls=str(len(hits)),
                v2_declared_resolution_bp=st['resolution'],
                measured_resolution_bp=measured.get(st['ori_table'], '')))
    rows.sort(key=lambda r: (r['accession'], [st['ori_table'] for _, st, _ in studies].index(r['study'])))
    ctx.v2_sources = rows
    ctx.release['v2_sources'] = {
        'description': 'The genome-wide studies OriDB v2 registered, matched to the '
                       'v2 records they called. v2 recorded the origin but not, per '
                       'origin, which study called it; the link is recomputed by overlap '
                       'in the coordinates v2 published, against the v2 record behind '
                       'each accession. Assay records are not here - they are in '
                       'evidence.tsv, per record.',
        'n_pairs': len(rows),
        'n_origins': len({v['accession'] for v in rows}),
        'n_studies': len({v['study'] for v in rows}),
        'resolution': 'v2_declared_resolution_bp is what v2 stated and is unreliable '
                      '(2 bp for Xu 2006, 7,500 bp for Alvino 2007). '
                      'measured_resolution_bp is the p75 displacement re-measured '
                      'against curated confirmed origins in reference/calls/study_resolution.csv.'}


def run(ctx) -> None:
    book = ctx.notes['origin_construction']
    ctx.notes['v2_windows'] = {'mcm_locus': int(book['licensing']['support_window_bp']),
                               'okseq_only': int(book['firing']['support_window_bp'])}
    ctx.notes['v2_windows']['assay_only'] = ctx.notes['v2_windows']['mcm_locus']
    ctx.notes['v2_links'] = collections.defaultdict(list)
    built = [s for s in ctx.sites if s.get('site_key')]
    link_sites(ctx, built)
    links = ctx.notes['v2_links']
    # A v2 record that positive assays name links to the origin those assays define,
    # wherever the origin's position lies.
    for s in built:
        acc = s.get('named_by_assay')
        if acc and not any(ln['site_key'] == s['site_key'] for ln in links.get(acc, ())):
            rec = next((r for r in ctx.v2_records if r['accession'] == acc), None)
            if rec is None:
                sys.exit(f"associate_v2: assays name {acc}, which is not a current "
                         'S. cerevisiae v2 record')
            mid = (int(rec['start']) + int(rec['end'])) // 2
            links[acc].append(dict(accession=acc, site_key=s['site_key'], inside=False,
                                   distance_bp=abs(int(s['position']) - mid), tolerance_bp=0,
                                   how='named by the assays that define the origin'))
    n_sites = len({ln['site_key'] for lns in links.values() for ln in lns})
    if not ctx.v2_records:
        sys.exit('associate_v2: no cerevisiae v2 records')
    print(f'  {len(links)} of {len(ctx.v2_records)} v2 records link to {n_sites} origin(s)')


ASSOCIATION_COLUMNS = ['v2_accession', 'species', 'legacy_id', 'name', 'v2_status',
                       'chromosome', 'start', 'end', 'outcome', 'accession', 'linked_origins',
                       'relation', 'needs_curation', 'link', 'distance_bp']
OUTCOMES = ('on a v3 origin', 'merged into a v3 origin', V2_CLASS, 'withdrawn', 'not rebuilt')


def association_table(ctx) -> list[dict[str, str]]:
    """v2_associations.tsv: every OriDB v2 origin record exactly once, with what became
    of it in this release (the v2-to-v3 crosswalk)."""
    cross = ctx.notes['crosswalk']
    links = cross['links']
    by_key = cross['by_key']
    holder = {v: k for k, v in cross['holder'].items()}      # v2 accession -> site accession
    merged = {r['accession']: r['merged_into'] for r in cross['retired'] if r['merged_into']}
    site_records = collections.Counter(ln['site_key'] for lns in links.values() for ln in lns)
    rows = []
    for r in ctx.v2_records:
        acc = r['accession']
        lns = links.get(acc, [])
        sites = sorted({by_key[ln['site_key']]['accession'] for ln in lns})
        if acc in holder:
            outcome, target = 'on a v3 origin', holder[acc]
        elif acc in merged:
            outcome, target = 'merged into a v3 origin', merged[acc]
        else:
            outcome, target = V2_CLASS, acc
        ln = next((x for x in lns if by_key[x['site_key']]['accession'] == target), None)
        rel = []
        if len(lns) > 1:
            rel.append('one-to-many')
        if any(site_records[x['site_key']] > 1 for x in lns):
            rel.append('many-to-one')
        if lns and not rel:
            rel.append('one-to-one')
        site = by_key.get(ln['site_key']) if ln else None
        rows.append(dict(
            v2_accession=acc, species=r['species'], legacy_id=r['legacy_id'], name=r['name'],
            v2_status=r['v2_status'], chromosome=r['chromosome'], start=r['start'],
            end=r['end'], outcome=outcome, accession=target, linked_origins=';'.join(sites),
            relation=';'.join(rel),
            needs_curation='yes' if (site is not None and NEEDS_CURATION in site.get('flags_set', ()))
            or len(lns) > 1 else 'no',
            link=ln['how'] if ln else '', distance_bp=str(ln['distance_bp']) if ln else ''))
    for (sp, ori_id), r in sorted(ctx.notes['retired_v2'].items()):
        rows.append(dict(
            v2_accession=r['accession'], species='Saccharomyces cerevisiae' if sp == 'sc'
            else 'Schizosaccharomyces pombe', legacy_id=r['legacy_id'], name='',
            v2_status='', chromosome='', start='', end='', outcome='withdrawn',
            accession=r['merged_into'], linked_origins='', relation='', needs_curation='no',
            link='', distance_bp=''))
    for s in ctx.sites:
        if s.get('site_key') is None and s['species'] != 'Saccharomyces cerevisiae':
            rows.append(dict(
                v2_accession=s['accession'], species=s['species'], legacy_id=s['legacy_id'],
                name=s['name'], v2_status=s['v2_status'], chromosome=s['chromosome'],
                start=s['start'], end=s['end'], outcome='not rebuilt', accession=s['accession'],
                linked_origins='', relation='', needs_curation='no', link='', distance_bp=''))
    # Withdrawn rows take their name and interval from the v2 extract.
    v2 = {(sp, o['ori_id']): o for sp in ('sc', 'sp') for o in ctx.inputs.v2[f'{sp}_ori']}
    for row in rows:
        if row['outcome'] == 'withdrawn':
            sp, ori_id = row['legacy_id'].split('_ori:')
            o = v2[(sp, ori_id)]
            tmp = dict(accession=row['v2_accession'], chromosome=seqname(sp, int(o['chr'])),
                       start=o['start'], end=o['end'])
            ctx.inputs.lifter.lift_row(tmp)
            row.update(name=unescape(o['name']), v2_status=o['status'],
                       chromosome=tmp['chromosome'], start=tmp['start'], end=tmp['end'])
    rows.sort(key=lambda r: r['v2_accession'])
    return rows

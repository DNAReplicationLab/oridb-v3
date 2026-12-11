"""Stage 5: attach the assay evidence, create the assay-only sites, give every site its
accession (plan Phase 10, CD5 and CD6; brief 1.3 to 1.5).

Positive records (v2 ARS assays and 2D gels, and the ARS assays curated since; every v2
2D-gel record is a positive result). ONE RECORD, ONE SITE:

  * the origin the record names (bin/oridb/assays.py), where it names one: the v3 site
    that the named v2 record links to (associate_v2), and when it links to several, the
    one the fragment covers most;
  * otherwise the call-built site it covers most: the largest fraction of the site's
    interval inside the fragment, then the site whose position is nearest the
    fragment's midpoint, then the site key;
  * a record that reaches no call-built site this way makes an ASSAY-ONLY site. Records
    naming the same v2 record make one site; a record naming nothing joins an
    assay-only site whose fragment it overlaps, or makes its own. The site's interval is
    its narrowest fragment and its position that fragment's midpoint; its page says so.

The v2 records are then linked to the assay-only sites (a record named by an assay
links to the site that assay made), and associate_v2.assign_accessions() gives every
site its accession.

Negative records (ARS-negative). Every negative fragment is recorded against every site
and every v2-record row it overlaps. The `ars_negative` FLAG is raised only when the
row's interval is spanned by one negative fragment or by several combined
(union_covers): the call span of an MCM locus, the peak +/- window of an Ok-seq-only
site, the fragment of an assay-only site, the v2 interval of a v2-record row. A
fragment that covers only part of the interval is recorded and worded "a fragment
overlapping part of this site failed", without the flag.

Every evidence row is lifted to the current assembly (bin/oridb/lift.py), and the lift is
checked over the three released tables it touches. S. pombe sites keep the v2 rule:
a 2D gel attaches to every site it overlaps, compared in v2 coordinates.
"""
from __future__ import annotations

import collections
import sys

from .. import assays, lift
from ..assays import GEL, POSITIVE, STRENGTHS
from ..coords import CHR_NUM, chrom_number, seqname, systematic
from ..v2 import no_null, unescape
from . import associate_v2
from .inputs import ASSAY_STRENGTH, CURATED_ASSAYS

PARTIAL = 'a fragment overlapping part of this site failed'
WHOLE = 'no autonomous replication'


def union_covers(start: int, end: int, fragments: list[tuple[int, int]]) -> bool:
    """Whether the fragments together cover every base of [start, end], all 1-based
    closed: one negative fragment or several combined span the interval (user decision
    of 10 Dec 2026)."""
    reach = start - 1
    for a, b in sorted(fragments):
        if a > reach + 1:
            break
        reach = max(reach, b)
        if reach >= end:
            return True
    return reach >= end


def overlap(a0: int, a1: int, b0: int, b1: int) -> int:
    return max(0, min(a1, b1) - max(a0, b0) + 1)


def coverage(rec, site: dict) -> tuple:
    """How much of the site the fragment covers, as a sort key (best first)."""
    s, e = int(site['start']), int(site['end'])
    frac = overlap(rec.start, rec.end, s, e) / (e - s + 1)
    return (-frac, abs(int(site['position']) - rec.mid), site['site_key'])


def place(positives: list, sites: list[dict], links: dict) -> tuple[dict, list, list]:
    """Each positive record to one call-built site (by its named origin, else the site it
    covers most), or to no site. Returns (record label -> site key, records placed
    nowhere, shared-fragment cases)."""
    by_key = {s['site_key']: s for s in sites}
    by_chrom = collections.defaultdict(list)
    for s in sites:
        by_chrom[s['chromosome']].append(s)
    placed, nowhere, shared = {}, [], []
    for r in positives:
        if r.held or not r.mapped:
            continue
        covered = [s for s in by_chrom.get(r.chromosome, ())
                   if overlap(r.start, r.end, int(s['start']), int(s['end']))]
        target, how = None, ''
        if r.named and links.get(r.named):
            cands = [by_key[ln['site_key']] for ln in links[r.named]]
            target, how = min(cands, key=lambda s: coverage(r, s)), 'named origin'
        elif not r.named and covered:
            target, how = min(covered, key=lambda s: coverage(r, s)), 'covers most'
        if target is None:
            nowhere.append(r)
        else:
            placed[r.label] = (target['site_key'], how)
    return placed, nowhere, shared


def shared_fragments(positives: list, rows: list[dict]) -> list[dict]:
    """Positive fragments that contain the position of more than one row (a site, or a
    v2 record that is not a site): the fragment does not resolve which origin it
    tested. The record supports one site (the rule above); every row it holds is
    flagged needs-curation, and the review table says where the record went."""
    by_chrom = collections.defaultdict(list)
    for s in rows:
        by_chrom[s['chromosome']].append(s)
    out = []
    for r in positives:
        if r.held or not r.mapped:
            continue
        holding = [s for s in by_chrom.get(r.chromosome, ())
                   if r.start <= int(s['position']) <= r.end]
        if len(holding) > 1:
            home = next((s for s in holding if r in s.get('positives', ())), None)
            out.append(dict(record=r, rows=holding, attached=home))
    return out


def assay_only_sites(records: list, species: str, assembly: str) -> list[dict]:
    """The assay-only sites: records naming the same v2 record make one; a record naming
    nothing joins an assay-only site whose fragment it overlaps, or makes its own."""
    groups: list[dict] = []
    named = collections.defaultdict(list)
    for r in records:
        if r.named:
            named[r.named].append(r)
    for acc, rs in sorted(named.items()):
        groups.append(dict(named=acc, records=list(rs)))
    for r in sorted((r for r in records if not r.named),
                    key=lambda r: (chrom_number(r.chromosome), r.start, r.label)):
        def rep(g):
            return min(g['records'], key=lambda x: (x.end - x.start, x.start, x.label))
        hits = [g for g in groups if rep(g).chromosome == r.chromosome
                and overlap(r.start, r.end, rep(g).start, rep(g).end)]
        if hits:
            g = min(hits, key=lambda g: (-overlap(r.start, r.end, rep(g).start, rep(g).end)
                                         / (rep(g).end - rep(g).start + 1),
                                         abs(rep(g).mid - r.mid)))
            g['records'].append(r)
        else:
            groups.append(dict(named='', records=[r]))
    sites = []
    for g in groups:
        frag = min(g['records'], key=lambda x: (x.end - x.start, x.start, x.label))
        s = dict(name='', systematic=systematic(CHR_NUM[frag.chromosome], frag.start, frag.end),
                 other_names='', status='Unassigned', v2_status='', ars_negative='no',
                 ars_negative_fragments='', evidence='', legacy_id='', source_assembly='',
                 source_chromosome='', source_start='', source_end='',
                 lift_status='not-required', v2_interval=None, v2_key=None,
                 species=species, assembly=assembly, accession='',
                 site_key=f'A:{frag.chromosome}:{frag.mid}:{frag.label}',
                 site_basis='assay_only', chromosome=frag.chromosome, start=str(frag.start),
                 end=str(frag.end), position=str(frag.mid), best_rank=None, mcm_calls=[],
                 okseq_calls=[], okseq_value_call=None, positives=list(g['records']),
                 named_by_assay=g['named'], fragment=frag.label)
        sites.append(s)
    sites.sort(key=lambda s: (chrom_number(s['chromosome']), int(s['position']), s['site_key']))
    return sites


def restore_named(ctx, cross: dict, species: dict) -> list[dict]:
    """A v2 record that lost a many-to-one choice, but that positive assays name, keeps
    its accession on an assay-only site made from those assays.

    Separate positive assays that name different v2 origins show two origins (the
    reasoning behind the cannot-link constraint), even where the genome-wide data have
    one call between them (ARS601 and ARS602, ARS1012 and ARS1013). Without this the
    accession of a Confirmed origin would merge into its neighbour's. A record no assay
    names (ODB-SC-0109, Confirmed in trial.2 only through 2D gels that name ARS315)
    stays merged."""
    out = []
    keep = []
    by_acc = {s['accession']: s for s in cross['by_key'].values()}
    for ret in cross['retired']:
        if not ret['merged_into']:
            keep.append(ret)
            continue
        target = by_acc.get(ret['merged_into'])
        mine = [r for r in (target or {}).get('positives', []) if r.named == ret['accession']]
        if not mine:
            keep.append(ret)
            continue
        target['positives'] = [r for r in target['positives'] if r.named != ret['accession']]
        site = assay_only_sites(mine, species['species'], species['assembly'])[0]
        rec = next(r for r in ctx.v2_records if r['accession'] == ret['accession'])
        rec.pop('retired_into', None)
        site.update(accession=ret['accession'], name=rec['name'], other_names=rec['other_names'],
                    systematic=rec['systematic'], v2_status=rec['v2_status'],
                    legacy_id=rec['legacy_id'], v2_record=rec,
                    flags_set={associate_v2.NEEDS_CURATION}, restored_from=target['accession'])
        target['flags_set'].add(associate_v2.NEEDS_CURATION)
        for r in mine:
            r.extra['how'] = 'named origin (its own assay-only site; see needs-curation)'
        cross['holder'][site['accession']] = rec['accession']
        cross['by_key'][site['site_key']] = site
        cross['curation'].append(dict(case='many-to-one, kept apart', v2_accession=rec['accession'],
                                      site=target['accession'],
                                      note='its own positive assays name it, so it keeps its '
                                           'accession on an assay-only site'))
        out.append(site)
    cross['retired'] = keep
    return out


def evidence_row(lifter, acc: str, r) -> dict:
    """An evidence.tsv row for a record, lifted the same way as every released row."""
    row = dict(accession=acc, method=r.method, result=r.result,
               chromosome=seqname('sc', r.v2_chr), start=str(r.v2_start), end=str(r.v2_end),
               detail=r.detail, strength=r.strength, pmid=r.pmid,
               source_table=r.source_table, source_id=r.source_id)
    lifter.lift_row(row)
    return row


def pombe_evidence(ctx) -> list[dict]:
    """S. pombe: every 2D gel record attaches to every site it overlaps, in v2
    coordinates, as in OriDB v2 (Phase 11 revisits it)."""
    rows = []
    gels = ctx.inputs.v2['sp_2D_gel']
    for site in ctx.sites:
        if site.get('site_key') is not None or not site['species'].startswith('Schizo'):
            continue
        c, s, e = site['v2_interval']
        hits = [r for r in gels if int(r['chr']) == c and int(r['start']) <= e and int(r['end']) >= s]
        for r in hits:
            rows.append(dict(
                accession=site['accession'], method=GEL, result='positive',
                chromosome=seqname('sp', int(r['chr'])), start=r['start'], end=r['end'],
                detail=no_null(unescape(str(r.get('enzyme', '') or ''))), strength='',
                pmid=assays.pmid_of(r), source_table='sp_2D_gel', source_id=r['id']))
        site['status'] = 'Confirmed' if hits else 'Unassigned'
        site['evidence'] = GEL if hits else ''
        site['positives'] = hits
    return rows


def run(ctx) -> None:
    inputs = ctx.inputs
    lifter = inputs.lifter
    A = ctx.notes['assays']
    positives, negatives, oversized = A['positives'], A['negatives'], A['oversized']
    species = next(s for s in inputs.species if s['code'] == 'sc')
    built = [s for s in ctx.sites if s.get('site_key')]
    links = ctx.notes['v2_links']
    placed, nowhere, shared = place(positives, built, links)
    by_key = {s['site_key']: s for s in built}
    for s in built:
        s['positives'] = []
    for r in positives:
        if r.label in placed:
            key, how = placed[r.label]
            by_key[key]['positives'].append(r)
            r.extra['how'] = how
    aonly = assay_only_sites(nowhere, species['species'], species['assembly'])
    for s in aonly:
        for r in s['positives']:
            r.extra['how'] = 'made an assay-only site'
    associate_v2.link_sites(ctx, aonly)
    # A record named by an assay links to the site that assay made.
    for s in aonly:
        acc = s['named_by_assay']
        if acc and not any(ln['site_key'] == s['site_key'] for ln in links.get(acc, ())):
            rec = next(r for r in ctx.v2_records if r['accession'] == acc)
            mid = (int(rec['start']) + int(rec['end'])) // 2
            links[acc].append(dict(accession=acc, site_key=s['site_key'], inside=False,
                                   distance_bp=abs(int(s['position']) - mid), tolerance_bp=0,
                                   how='named by the assay that made the site'))
    pombe = [s for s in ctx.sites if s.get('site_key') is None]
    ctx.sites = built + aonly + pombe
    cross = associate_v2.assign_accessions(ctx)
    aonly += restore_named(ctx, cross, species)
    # A retirement this build computes keeps the release that first made it
    # (reference/retirement_releases.tsv); a new one is listed for the freeze gate.
    first = {r['accession']: r['retired_in'] for r in inputs.retirement_releases}
    for r in cross['retired']:
        r['retired_in'] = first.get(r['accession'], r['retired_in'])
    ctx.pending_accessions['retirement_releases.tsv'] = [
        dict(accession=r['accession'], retired_in=r['retired_in'])
        for r in cross['retired'] if r['accession'] not in first]
    ctx.notes['crosswalk'] = cross
    sc_rows = built + aonly + cross['unmatched']
    sc_rows.sort(key=lambda s: (chrom_number(s['chromosome']), int(s['start']), s['accession']))
    ctx.sites = sc_rows + pombe
    shared = shared_fragments(positives, sc_rows)
    ctx.notes['shared_fragments'] = shared
    for case in shared:
        for row in case['rows']:
            row.setdefault('flags_set', set()).add(associate_v2.NEEDS_CURATION)

    # ---- evidence rows -------------------------------------------------------
    evidence = []
    neg_by_chrom = collections.defaultdict(list)
    for r in negatives:
        if r.mapped and not r.held:
            neg_by_chrom[r.chromosome].append(r)
    flags_from_v2_intervals = 0
    for site in sc_rows:
        acc = site['accession']
        pos = sorted(site.get('positives', []), key=lambda r: (r.method != POSITIVE, r.label))
        methods = []
        for r in pos:
            evidence.append(evidence_row(lifter, acc, r))
            if r.method not in methods:
                methods.append(r.method)
        s, e = int(site['start']), int(site['end'])
        hits = [r for r in neg_by_chrom.get(site['chromosome'], ()) if overlap(r.start, r.end, s, e)]
        whole = union_covers(s, e, [(r.start, r.end) for r in hits])
        for r in sorted(hits, key=lambda r: (r.start, r.label)):
            row = evidence_row(lifter, acc, r)
            if not whole:
                row['detail'] = PARTIAL
            evidence.append(row)
        site['ars_negative'] = 'yes' if whole else 'no'
        site['ars_negative_fragments'] = ';'.join(r.label for r in sorted(hits, key=lambda r: (r.start, r.label))) if whole else ''
        site['negatives'] = hits
        site['evidence'] = ';'.join(methods)
        site['status'] = 'Confirmed' if methods else site['status']
        rec = site.get('v2_record')
        if rec is not None:
            rs, re_ = int(rec['start']), int(rec['end'])
            vh = [(r.start, r.end) for r in neg_by_chrom.get(rec['chromosome'], ())
                  if overlap(r.start, r.end, rs, re_)]
            flags_from_v2_intervals += union_covers(rs, re_, vh)
    evidence += pombe_evidence(ctx)
    for r in evidence:
        if r['accession'].startswith('ODB-SP-'):
            lifter.lift_row(r)

    # Every fragment that was cloned and failed to support replication, whether or not
    # it lies at a site: assay results about an interval, published as such.
    refuted = []
    for r in sorted(negatives, key=lambda r: (r.v2_chr, r.v2_start)):
        if r.held:
            continue
        refuted.append(dict(fragment_id=r.label, assembly='sacCer1',
                            chromosome=seqname('sc', r.v2_chr), start=str(r.v2_start),
                            end=str(r.v2_end), name=r.name if r.source_table == 'sc_cloned_no_ori' else '',
                            other_names=r.extra.get('other_names', ''),
                            result='no autonomous replication', pmid=r.pmid))
    for row in refuted:
        lifter.lift_row(row)
    # A record the chain cannot map reaches no site, so it is not in `evidence`: it is
    # checked here all the same, and stops the build unless reference/lift_exceptions.tsv
    # lists it with a reason.
    unplaceable = [dict(source_table=r.source_table, source_id=r.source_id,
                        lift_status='unmapped', source_chromosome='chr%d' % r.v2_chr,
                        source_start=str(r.v2_start), source_end=str(r.v2_end))
                   for r in positives if not r.mapped and not r.held]
    lift.check([('origins.tsv', [s for s in ctx.sites if s.get('lift_status') != 'not-required'
                                  or s.get('site_key') is None]),
                ('evidence.tsv', evidence + unplaceable), ('refuted_fragments.tsv', refuted)])
    ctx.evidence, ctx.refuted = evidence, refuted
    ctx.retired = sorted(ctx.retired + cross['retired'], key=lambda r: r['accession'])
    ctx.release['retired'] = {
        'file': 'retired.tsv',
        'n': len(ctx.retired),
        'n_this_release': len(cross['retired']),
        'description': 'Accessions published and since withdrawn. An accession is never '
                       'reused; its page answers 410 Gone with the reason, and links to '
                       'the site it was merged into where there is one.',
    }
    from .sites import check_retired, unfrozen
    check_retired(ctx.retired, ctx.sites)
    ctx.pending_accessions['origin_accessions.tsv'] = unfrozen(inputs, ctx.sites)
    associate_v2.study_links(ctx)

    curated = [r for r in positives + negatives if r.source_table not in
               ('sc_cloned_ori', 'sc_2D_gel', 'sc_cloned_no_ori')]
    attached = {e['source_table'] + ':' + e['source_id'] for e in evidence}
    curated_confirmed = sorted({s['accession'] for s in sc_rows
                                if s.get('positives') and all(
                                    r.source_table not in ('sc_cloned_ori', 'sc_2D_gel')
                                    for r in s['positives'])})
    held = [r for r in curated if r.held]
    stray = [r.label for r in positives if not r.held and r.mapped and r.label not in attached]
    if stray:
        sys.exit(f'positive assay record(s) attached to no site: {stray}')
    promoted = sorted(f"{s['legacy_id']} {s['accession']} ({s['v2_status']})" for s in sc_rows
                      if s.get('v2_record') is not None and s['v2_status'] != 'Confirmed'
                      and s['status'] == 'Confirmed')
    ctx.notes['flags_from_v2_intervals'] = flags_from_v2_intervals
    ctx.release['curated_assays'] = {
        'file': 'reference/' + CURATED_ASSAYS.name,
        'n': len(curated),
        'n_positive': sum(1 for c in curated if c.result == 'positive'),
        'n_negative': sum(1 for c in curated if c.result == 'negative'),
        'n_attached_to_a_site': sum(1 for c in curated if c.label in attached),
        'n_negative_without_a_site': sum(1 for c in curated if c.result == 'negative'
                                         and not c.held and c.label not in attached),
        'held': [c.label for c in held],
        'sites_confirmed': curated_confirmed,
        'strength': {'file': 'reference/' + ASSAY_STRENGTH.name,
                     'values': list(STRENGTHS),
                     'n_v2_records_annotated': len(inputs.assay_strength),
                     'n_records_with_a_strength': sum(1 for e in evidence if e['strength'])},
    }
    ctx.issues['v2'] = [
        {'text': ', '.join(f"sc_cloned_no_ori:{r['id']} ({r['chr']}:{r['start']}-{r['end']}, "
                           f"{int(r['end']) - int(r['start']) + 1} bp)" for r in oversized)
                 + ' is too wide to be a cloned fragment - the other 224 records have a '
                   'median width of 4,685 bp - so it is excluded from the refuted layer. '
                   'Left in, it would mark every origin on that chromosome as '
                   'ARS-negative. It needs correction or withdrawal at source.',
         'accessions': []},
        {'text': 'Sites that carry the accession of an OriDB v2 record that was not '
                 'Confirmed in v2, and that a positive assay record now confirms: '
                 + ', '.join(promoted) + '. Each needs curator review against the source '
                 'publication.',
         'accessions': []},
        {'text': str(sum(1 for e in evidence if not e['pmid']))
                 + ' evidence records carry no PubMed ID in v2 and need a citation '
                   'assigned. The origins they belong to are:',
         'accessions': sorted({e['accession'] for e in evidence if not e['pmid']})},
        *([{'text': 'Held back from ' + CURATED_ASSAYS.name + ': '
                    + '; '.join(f"{c.label} ({c.chromosome}:{c.v2_start}-{c.v2_end} on "
                                f"sacCer1, {c.result}"
                                + (f", {c.strength}" if c.strength else '')
                                + f") - {c.note}" for c in held),
            'accessions': []}] if held else []),
    ]
    n = collections.Counter(s['site_basis'] for s in sc_rows)
    print(f"  {len(evidence)} evidence records; {n['assay_only']} assay-only site(s); "
          f"{len(cross['unmatched'])} v2 record(s) unmatched; {len(cross['retired'])} "
          f"accession(s) retired by this build; {len(shared)} shared positive fragment(s)")

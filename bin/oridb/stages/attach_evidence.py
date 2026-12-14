"""Stage 5: attach the assay evidence and give every origin its accession (plan Phase 10,
CD5 and CD6; 3.0.0-trial.3.1 brief, section 1).

Positive records (v2 ARS assays and 2D gels, and the ARS assays curated since; every v2
2D-gel record is a positive result) DEFINE origins: the sites stage has already made one
assay-defined origin per OriDB v2 record the records name, at its smallest positive
fragment, and put every record on the origin it defines. ONE RECORD, ONE ORIGIN. This
stage gives every origin its accession (associate_v2.assign_accessions()).

Negative records (ARS-negative). Every negative fragment is recorded against every
origin and every v2-record row it overlaps. The `ars_negative` FLAG is raised only when
the row's interval is spanned by one negative fragment or by several combined
(union_covers): the fragment of an assay-defined origin, the calls +/- 90 bp of an MCM
origin, the peak +/- window of an Ok-seq-only origin, the v2 interval of a v2-record
row. A fragment that covers only part of the interval is recorded and worded "a
fragment overlapping part of this site failed", without the flag.

Every evidence row is lifted to the current assembly (bin/oridb/lift.py), and the lift is
checked over the three released tables it touches. S. pombe sites keep the v2 rule:
a 2D gel attaches to every site it overlaps, compared in v2 coordinates.
"""
from __future__ import annotations

import collections
import sys

from .. import assays, lift
from ..assays import GEL, POSITIVE, STRENGTHS
from ..coords import chrom_number, seqname
from ..v2 import no_null, unescape
from . import associate_v2
from .inputs import ASSAY_STRENGTH, CURATED_ASSAYS

PARTIAL = 'a fragment overlapping part of this origin failed'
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
    built = [s for s in ctx.sites if s.get('site_key')]
    # The positive records are already on the origins they define (sites stage).
    for site in built:
        for r in site['positives']:
            r.extra['how'] = 'defines the origin'
    pombe = [s for s in ctx.sites if s.get('site_key') is None]
    ctx.sites = built + pombe
    cross = associate_v2.assign_accessions(ctx)
    # A retirement this build computes keeps the release that first made it
    # (reference/retirement_releases.tsv); a new one is listed for the freeze gate.
    first = {r['accession']: r['retired_in'] for r in inputs.retirement_releases}
    for r in cross['retired']:
        r['retired_in'] = first.get(r['accession'], r['retired_in'])
    ctx.pending_accessions['retirement_releases.tsv'] = [
        dict(accession=r['accession'], retired_in=r['retired_in'])
        for r in cross['retired'] if r['accession'] not in first]
    ctx.notes['crosswalk'] = cross
    sc_rows = built + cross['unmatched']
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
    negative_fragments = []
    for r in sorted(negatives, key=lambda r: (r.v2_chr, r.v2_start)):
        if r.held:
            continue
        negative_fragments.append(dict(fragment_id=r.label, assembly='sacCer1',
                            chromosome=seqname('sc', r.v2_chr), start=str(r.v2_start),
                            end=str(r.v2_end), name=r.name if r.source_table == 'sc_cloned_no_ori' else '',
                            other_names=r.extra.get('other_names', ''),
                            result='no autonomous replication', pmid=r.pmid))
    for row in negative_fragments:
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
                ('evidence.tsv', evidence + unplaceable), ('ars_negative_fragments.tsv', negative_fragments)])
    ctx.evidence, ctx.ars_negative_fragments = evidence, negative_fragments
    ctx.retired = sorted(ctx.retired + cross['retired'], key=lambda r: r['accession'])
    ctx.release['retired'] = {
        'file': 'retired.tsv',
        'n': len(ctx.retired),
        'n_this_release': len(cross['retired']),
        'description': 'Accessions published and since withdrawn. An accession is never '
                       'reused; its page answers 410 Gone with the reason, and links to '
                       'the origin it was merged into where there is one.',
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
        'n_attached_to_an_origin': sum(1 for c in curated if c.label in attached),
        'n_negative_without_an_origin': sum(1 for c in curated if c.result == 'negative'
                                         and not c.held and c.label not in attached),
        'held': [c.label for c in held],
        'origins_confirmed': curated_confirmed,
        'strength': {'file': 'reference/' + ASSAY_STRENGTH.name,
                     'values': list(STRENGTHS),
                     'n_v2_records_annotated': len(inputs.assay_strength),
                     'n_records_with_a_strength': sum(1 for e in evidence if e['strength'])},
    }
    ctx.issues['v2'] = [
        {'text': ', '.join(f"sc_cloned_no_ori:{r['id']} ({r['chr']}:{r['start']}-{r['end']}, "
                           f"{int(r['end']) - int(r['start']) + 1} bp)" for r in oversized)
                 + ' is too wide to be a cloned fragment - the other 224 records have a '
                   'median width of 4,685 bp - so it is excluded from the ARS-negative fragments. '
                   'Left in, it would mark every origin on that chromosome as '
                   'ARS-negative. It needs correction or withdrawal at source.',
         'accessions': []},
        {'text': 'Origins that carry the accession of an OriDB v2 record that was not '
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
    n = collections.Counter(s['origin_basis'] for s in sc_rows)
    n_assay = sum(1 for s in sc_rows if (s.get('site_key') or '').startswith('A:'))
    print(f"  {len(evidence)} evidence records; {n_assay} assay-defined origin(s), "
          f"{n['assay_only']} with no call; "
          f"{len(cross['unmatched'])} v2 record(s) unmatched; {len(cross['retired'])} "
          f"accession(s) retired by this build; {len(shared)} shared positive fragment(s)")

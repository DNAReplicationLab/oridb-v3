"""Stage 5: attach the assay evidence to the sites.

The evidence is every positive ARS (plasmid) assay and 2D gel record in OriDB v2, the
ARS assays published since and curated in reference/curated_ars_assays.tsv, and the
negative ARS assays from both. A positive makes its site Confirmed; a negative is
recorded and raises the site's ars_negative flag, and never sets a tier.

Today's attachment rule (CD5 will revise it in Phase 10):

  * a record attaches to every site its interval overlaps, unless a curated row names
    its site (`site`) or is held back (`hold`);
  * a v2 negative flags a site on any overlap; a curated negative flags it only when
    the fragment covers the WHOLE site interval;
  * a positive curated assay that reaches no site stops the build.

A record and a site are compared on a common assembly: the v2 assembly when the site
has a v2 interval (v2 records against v2 records, as OriDB v2 compared them), and the
current assembly otherwise. Every row is then lifted to the current assembly
(bin/oridb/lift.py), and the lift is checked over the three released tables it touches.

Assay strength: where a study reports how well the plasmid replicated, the grade is
kept in `strength` (strong, weak, very weak). Curated assays carry their own;
reference/ars_assay_strength.tsv supplies it for v2 records whose publication reported
one. Blank means the study reported no grade, not that the assay was weak.
"""
from __future__ import annotations

import sys

from .. import lift
from ..coords import CHR_NUM, seqname
from ..v2 import no_null, unescape
from .inputs import ASSAY_STRENGTH, CURATED_ASSAYS, RETIRED_V2

STRENGTHS = ('strong', 'weak', 'very weak')
POSITIVE, NEGATIVE = 'plasmid (ARS assay)', 'plasmid (ARS assay, negative)'
# One sc_cloned_no_ori record (chrXII 778-1,006,599) is 1,005,821 bp wide and cannot be
# a cloned fragment; the other 224 have a median width of 4,685 bp. Left in, it would
# mark every origin on chrXII as ARS-negative. It is dropped and reported as a known
# issue rather than silently corrected.
MAX_FRAGMENT_BP = 50_000
SOURCES = {'sc': [(POSITIVE, 'sc_cloned_ori', 'result'),
                  ('2D gel electrophoresis', 'sc_2D_gel', 'enzyme')],
           'sp': [('2D gel electrophoresis', 'sp_2D_gel', 'enzyme')]}


def pmid_of(r: dict) -> str:
    pmid = str(r.get('pubmed_id', '')).strip()
    return '' if pmid in ('0', 'NULL', '') else pmid


class Matcher:
    """Which records overlap a site, on a common assembly (see the module docstring)."""

    def __init__(self, lifter) -> None:
        self.lifter = lifter

    def on_current(self, sp: str, chrom: int, start: int, end: int):
        """A v2-coordinate record on the current assembly, or None if unmapped."""
        if sp == 'sp':
            return seqname('sp', chrom), start, end
        name, s, e, status = self.lifter.lift(seqname('sc', chrom), start, end)
        return None if status == 'unmapped' else (name, s, e)

    def overlaps(self, site: dict, sp: str, chrom: int, start: int, end: int) -> bool:
        if site['v2_interval'] is not None:
            c, s, e = site['v2_interval']
            return chrom == c and start <= e and end >= s
        cur = self.on_current(sp, chrom, start, end)
        return (cur is not None and cur[0] == site['chromosome']
                and cur[1] <= int(site['end']) and cur[2] >= int(site['start']))

    def covers(self, site: dict, sp: str, chrom: int, start: int, end: int) -> bool:
        """The record's interval contains the whole site."""
        if site['v2_interval'] is not None:
            c, s, e = site['v2_interval']
            return chrom == c and start <= s and end >= e
        cur = self.on_current(sp, chrom, start, end)
        return (cur is not None and cur[0] == site['chromosome']
                and cur[1] <= int(site['start']) and cur[2] >= int(site['end']))


def union_covers(start: int, end: int, fragments: list[tuple[int, int]]) -> bool:
    """Whether the fragments together cover every base of [start, end], all 1-based
    closed. The v3-first rule (Phase 10, user decision of 10 Dec 2026) flags a site
    ARS-negative only when its interval is spanned by one negative fragment or by several
    combined; a partial negative is shown as evidence without the flag. Today's rule is
    in run() below and does not use this yet."""
    reach = start - 1
    for a, b in sorted(fragments):
        if a > reach + 1:
            break
        reach = max(reach, b)
        if reach >= end:
            return True
    return reach >= end


def curated_records(inputs, accessions: set[str]) -> list[dict]:
    """reference/curated_ars_assays.tsv, checked."""
    curated = []
    for c in inputs.curated_assays:
        label = f"{c['source']}:{c['source_id']}"
        if c['assembly'] != 'sacCer1':
            sys.exit(f"{CURATED_ASSAYS.name} {label}: assembly {c['assembly']!r}, expected "
                     'sacCer1 - curated assays are lifted with the v2 records')
        if (c['result'] not in ('positive', 'negative')
                or c['strength'] not in ('',) + STRENGTHS
                or (c['result'] == 'negative' and c['strength'])):
            sys.exit(f"{CURATED_ASSAYS.name} {label}: bad result/strength "
                     f"{c['result']!r}/{c['strength']!r}")
        sites = [a for a in c['site'].split(';') if a]
        unknown = [a for a in sites if a not in accessions]
        if unknown:
            sys.exit(f"{CURATED_ASSAYS.name} {label}: no such site {unknown}")
        curated.append(dict(c, label=label, chr=CHR_NUM[c['chromosome']],
                            start=int(c['start']), end=int(c['end']), sites=sites,
                            held=c['hold'] == 'yes', attached=[]))
    if len({c['label'] for c in curated}) != len(curated):
        sys.exit(f'{CURATED_ASSAYS.name}: duplicate source/source_id')
    return curated


def run(ctx) -> None:
    inputs, tables = ctx.inputs, ctx.inputs.v2
    match = Matcher(inputs.lifter)
    oversized = [r for r in tables['sc_cloned_no_ori']
                 if int(r['end']) - int(r['start']) + 1 > MAX_FRAGMENT_BP]
    negatives_v2 = [r for r in tables['sc_cloned_no_ori'] if r not in oversized]
    sc_accessions = {acc for (sp, _), acc in ctx.notes['v2_accession'].items() if sp == 'sc'}
    curated = curated_records(inputs, sc_accessions)

    def curated_hits(site: dict, result: str) -> list[dict]:
        """Curated assays that belong to this site: named for it, or overlapping it."""
        out = []
        for c in curated:
            if c['result'] != result or c['held']:
                continue
            if (site['accession'] in c['sites'] if c['sites'] else
                    match.overlaps(site, 'sc', c['chr'], c['start'], c['end'])):
                out.append(c)
        return out

    strength_of = {}
    for g in inputs.assay_strength:
        if g['strength'] not in STRENGTHS:
            sys.exit(f"{ASSAY_STRENGTH.name}: bad strength {g['strength']!r}")
        strength_of[(g['source_table'], g['source_id'])] = g
    strength_used = set()

    evidence, exceptions = [], []
    curated_confirmed, retested_negative = [], []
    for site in ctx.sites:
        sp = 'sc' if site['species'].startswith('Saccharomyces') else 'sp'
        acc = site['accession']
        methods, records = [], []
        for method, table, detail_col in SOURCES[sp]:
            hits = [r for r in tables[table]
                    if match.overlaps(site, sp, int(r['chr']), int(r['start']), int(r['end']))]
            if hits:
                methods.append(method)
            for r in hits:
                pmid = pmid_of(r)
                # The grade the publication reported for this very record. The
                # annotation repeats the record's position and citation so that a
                # renumbered or re-cited v2 row cannot pick up another's grade.
                grade = strength_of.get((table, str(r['id'])))
                if grade is not None:
                    if (grade['chromosome'], grade['start'], grade['end'], grade['pmid']) != (
                            seqname(sp, int(r['chr'])), str(r['start']), str(r['end']), pmid):
                        sys.exit(f"{ASSAY_STRENGTH.name}: {table}:{r['id']} does not match "
                                 'the v2 record it annotates')
                    strength_used.add((table, str(r['id'])))
                # Every record in these tables is a positive result: the v2 2D gel table
                # holds only loci that showed chromosomal origin activity (curator
                # ruling, 9 Dec 2026), and sc_cloned_ori only fragments that replicated
                # a plasmid. No efficiency is recorded.
                records.append(dict(
                    accession=acc, method=method, result='positive',
                    chromosome=seqname(sp, int(r['chr'])), start=r['start'], end=r['end'],
                    detail=no_null(unescape(str(r.get(detail_col, '') or ''))),
                    strength=grade['strength'] if grade else '', pmid=pmid,
                    source_table=table, source_id=r['id']))
        from_v2 = bool(methods)
        for c in (curated_hits(site, 'positive') if sp == 'sc' else []):
            if POSITIVE not in methods:
                methods.insert(0, POSITIVE)
            records.append(dict(
                accession=acc, method=POSITIVE, result='positive', chromosome=c['chromosome'],
                start=str(c['start']), end=str(c['end']), detail='+',
                strength=c['strength'], pmid=c['pmid'],
                source_table=c['source'], source_id=c['source_id']))
            c['attached'].append(acc)
        if methods and not from_v2:
            curated_confirmed.append(acc)
        # A fragment that was cloned and did NOT support replication is a result, not
        # an absence of one: recorded as evidence and raised as a flag on the site,
        # never a tier, because a site can carry a positive and a negative ARS assay.
        negatives = [r for r in negatives_v2
                     if match.overlaps(site, sp, int(r['chr']), int(r['start']), int(r['end']))
                     ] if sp == 'sc' else []
        for r in negatives:
            records.append(dict(
                accession=acc, method=NEGATIVE, result='negative',
                chromosome=seqname(sp, int(r['chr'])), start=r['start'], end=r['end'],
                detail='no autonomous replication', strength='', pmid=pmid_of(r),
                source_table='sc_cloned_no_ori', source_id=r['id']))
        # A curated negative is recorded against every site it belongs to, but it only
        # speaks for the site if the fragment tested covers all of it.
        flagging = []
        for c in (curated_hits(site, 'negative') if sp == 'sc' else []):
            whole = match.covers(site, 'sc', c['chr'], c['start'], c['end'])
            records.append(dict(
                accession=acc, method=NEGATIVE, result='negative', chromosome=c['chromosome'],
                start=str(c['start']), end=str(c['end']),
                detail='no autonomous replication' if whole else
                       'no autonomous replication; the fragment covers only part of this site',
                strength='', pmid=c['pmid'], source_table=c['source'], source_id=c['source_id']))
            c['attached'].append(acc)
            if whole:
                flagging.append(c['label'])
        if flagging and methods:
            retested_negative.append(acc)
        if site['v2_key'] is not None and site['v2_status'] != 'Confirmed' and from_v2:
            _, ori_key, o = site['v2_key']
            exceptions.append(f"{ori_key} {o['ori_id']} ({o['status']})")
        evidence.extend(records)
        site['status'] = 'Confirmed' if methods else 'Unassigned'
        site['ars_negative'] = 'yes' if negatives or flagging else 'no'
        site['ars_negative_fragments'] = ';'.join(
            [f"sc_cloned_no_ori:{r['id']}" for r in negatives] + flagging)
        site['evidence'] = ';'.join(methods)

    # A withdrawn v2 site's records must not be lost with it. Every record that
    # overlapped it and names the site it was merged into is attached to that site.
    retirement_moves = []
    by_accession = {o['accession']: o for o in ctx.sites}
    attached = {(e['source_table'], str(e['source_id']), e['accession']) for e in evidence}
    for (sp, ori_id), r in sorted(ctx.notes['retired_v2'].items()):
        o = next(x for x in tables[f'{sp}_ori'] if x['ori_id'] == ori_id)
        chrom, start, end = int(o['chr']), int(o['start']), int(o['end'])
        target = by_accession.get(r['merged_into'])
        if target is None:
            sys.exit(f"{RETIRED_V2.name}: {r['accession']} merged into {r['merged_into']}, "
                     'which is not in this release')
        for method, table, detail_col in SOURCES[sp]:
            for rec in tables[table]:
                if not (int(rec['chr']) == chrom and int(rec['start']) <= end
                        and int(rec['end']) >= start):
                    continue
                if unescape(str(rec['name'] or '')) != target['name']:
                    continue
                key = (table, str(rec['id']), target['accession'])
                moved = key not in attached
                if moved:
                    evidence.append(dict(
                        accession=target['accession'], method=method, result='positive',
                        chromosome=seqname(sp, int(rec['chr'])), start=rec['start'],
                        end=rec['end'],
                        detail=no_null(unescape(str(rec.get(detail_col, '') or ''))),
                        strength=strength_of.get((table, str(rec['id'])), {}).get('strength', ''),
                        pmid=pmid_of(rec), source_table=table, source_id=rec['id']))
                    attached.add(key)
                retirement_moves.append(f"{table}:{rec['id']} ({target['name']}) -> "
                                        f"{target['accession']}"
                                        + (' (attached here)' if moved else ' (already attached)'))
    if retirement_moves:
        print('records of withdrawn v2 sites: ' + '; '.join(retirement_moves))

    # Nothing curated may fall through.
    stray = [c['label'] for c in curated
             if c['result'] == 'positive' and not c['held'] and not c['attached']]
    if stray:
        sys.exit(f'{CURATED_ASSAYS.name}: positive assay(s) attached to no site: {stray} - '
                 'set `site` or `hold`')
    stale = sorted(f'{t}:{i}' for t, i in set(strength_of) - strength_used)
    if stale:
        sys.exit(f'{ASSAY_STRENGTH.name}: no v2 evidence record for {stale}')
    held = [c for c in curated if c['held']]

    # Every fragment that was cloned and failed to support replication, whether or not
    # it contains a known origin: assay results about an interval, published as such.
    refuted = [dict(fragment_id=f"sc_cloned_no_ori:{r['id']}", assembly='sacCer1',
                    chromosome=seqname('sc', int(r['chr'])), start=r['start'], end=r['end'],
                    name=no_null(unescape(str(r['name'] or ''))),
                    other_names=no_null(unescape(str(r['othernames'] or ''))),
                    result='no autonomous replication', pmid=pmid_of(r))
               for r in sorted(negatives_v2, key=lambda r: (int(r['chr']), int(r['start'])))]
    refuted += [dict(fragment_id=c['label'], assembly=c['assembly'],
                     chromosome=c['chromosome'], start=str(c['start']), end=str(c['end']),
                     name='', other_names='', result='no autonomous replication',
                     pmid=c['pmid'])
                for c in curated if c['result'] == 'negative' and not c['held']]
    # Stable, so v2 fragments keep the order they have always been published in.
    refuted.sort(key=lambda f: (CHR_NUM[f['chromosome']], int(f['start'])))

    for rows in (evidence, refuted):
        for r in rows:
            inputs.lifter.lift_row(r)
    lift.check([('origins.tsv', ctx.sites), ('evidence.tsv', evidence),
                ('refuted_fragments.tsv', refuted)])
    ctx.evidence, ctx.refuted = evidence, refuted

    ctx.release['curated_assays'] = {
        'file': 'reference/' + CURATED_ASSAYS.name,
        'n': len(curated),
        'n_positive': sum(1 for c in curated if c['result'] == 'positive'),
        'n_negative': sum(1 for c in curated if c['result'] == 'negative'),
        'n_attached_to_a_site': sum(1 for c in curated if c['attached']),
        'n_negative_without_a_site': sum(1 for c in curated if c['result'] == 'negative'
                                         and not c['attached']),
        'held': [c['label'] for c in held],
        'sites_confirmed': sorted(curated_confirmed),
        'sites_retested_negative': sorted(retested_negative),
        'strength': {'file': 'reference/' + ASSAY_STRENGTH.name,
                     'values': list(STRENGTHS),
                     'n_v2_records_annotated': len(strength_used),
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
        {'text': 'v2 origins that overlap direct experimental evidence yet were not '
                 'Confirmed in v2, so v3 now promotes them: ' + ', '.join(exceptions)
                 + '. Each needs curator review against the source publication.',
         'accessions': []},
        {'text': str(sum(1 for e in evidence if not e['pmid']))
                 + ' evidence records carry no PubMed ID in v2 and need a citation '
                   'assigned. The origins they support are:',
         'accessions': sorted({e['accession'] for e in evidence if not e['pmid']})},
        {'text': str(len(retested_negative)) + ' Confirmed origins were re-tested on a fragment '
                 'covering the whole site and did not support plasmid replication. The '
                 'earlier positive and the later negative are both recorded, the site '
                 'carries the ARS-negative flag, and the tier is unchanged: whether such '
                 'a site should remain Confirmed has not been decided. The assays differ '
                 '(vector, host strain), and several of the earlier positives were '
                 'themselves graded weak or very weak. The origins are:',
         'accessions': sorted(retested_negative)},
        *([{'text': 'Held back from ' + CURATED_ASSAYS.name + ': '
                    + '; '.join(f"{c['label']} ({c['chromosome']}:{c['start']}-{c['end']} on "
                                f"{c['assembly']}, {c['result']}"
                                + (f", {c['strength']}" if c['strength'] else '')
                                + f") - {c['note']}" for c in held),
            'accessions': []}] if held else []),
    ]
    print(f'  {len(evidence)} evidence records; curation exceptions: {exceptions}')

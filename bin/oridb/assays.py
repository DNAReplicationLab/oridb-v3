"""The assay records, positive and negative, as the v3-first build uses them.

An assay record is one cloned fragment or one 2D-gel restriction fragment, from OriDB
v2 (sc_cloned_ori, sc_2D_gel, sc_cloned_no_ori) or curated since
(reference/curated_ars_assays.tsv). Each is kept on both assemblies: the coordinates v2
published (sacCer1), and the current assembly, lifted with the committed chain.

Which origin a record names (Phase 10 brief, 1.4). A v2 assay record carries the name
of the origin it tested (`name`, for example ARS313). It names a v2 record when that
name is the `name` of exactly one current v2 origin on the same chromosome; a withdrawn
v2 origin answers for the site it was merged into (ARS302 is the name of ODB-SC-0088
and ODB-SC-0089, and 0088 is merged into 0089). A curated record names the site in its
`site` column when it gives exactly one. A record that carries no name at all (most
curated records) names the current v2 record its fragment overlaps most, in v2
coordinates: the largest fraction of the v2 interval covered, then the nearest midpoint
(`named_via` `overlap`). Without this an unnamed 80 bp fragment lying 1 bp beside an MCM
call (Liachko2013_S3:120 at ODB-SC-0506) made a second site beside it in trial.3; with
it, the curated assays go where trial.2 put them and no Confirmed origin beyond the three
the curator accepted loses Confirmed. A record whose name names
two origins (sc_2D_gel:3, "ARS601/602") names nothing, and is placed by geometry.

The sites stage makes one assay-defined origin per v2 record the positive records name
(3.0.0-trial.3.1), at the smallest positive fragment, and puts each positive record on
the one origin it defines. These are manual assays of single fragments: the plasmid ARS
assays of v2 and of Liachko et al. 2013 Table S3 (source Liachko2013_S3, which is not
high-throughput ARS-seq) and the 2D gels. High-throughput ARS-seq never defines an
origin.
"""
from __future__ import annotations

import collections
import sys
from dataclasses import dataclass, field

from .coords import CHR_NUM, seqname
from .v2 import no_null, unescape

STRENGTHS = ('strong', 'weak', 'very weak')
POSITIVE, NEGATIVE = 'plasmid (ARS assay)', 'plasmid (ARS assay, negative)'
GEL = '2D gel electrophoresis'
# One sc_cloned_no_ori record (chrXII 778-1,006,599) is 1,005,821 bp wide and cannot be
# a cloned fragment; the other 224 have a median width of 4,685 bp. Left in, it would
# mark every origin on chrXII as ARS-negative. It is dropped and reported as a known
# issue rather than silently corrected.
MAX_FRAGMENT_BP = 50_000


@dataclass
class Record:
    """One assay record. `start`/`end` are on the current assembly (sacCer3);
    `v2_chr`/`v2_start`/`v2_end` are the published sacCer1 coordinates."""
    source_table: str
    source_id: str
    method: str
    result: str                       # positive | negative
    v2_chr: int
    v2_start: int
    v2_end: int
    chromosome: str                   # sacCer3, chrIV
    start: int
    end: int
    lift_status: str
    name: str = ''
    pmid: str = ''
    detail: str = ''
    strength: str = ''
    named: str = ''                   # the v2 accession the record names, or ''
    named_via: str = ''               # 'name' | 'curated site' | ''
    held: bool = False
    note: str = ''
    extra: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f'{self.source_table}:{self.source_id}'

    @property
    def mid(self) -> int:
        return (self.start + self.end) // 2

    @property
    def mapped(self) -> bool:
        return self.lift_status != 'unmapped'


def pmid_of(r: dict) -> str:
    pmid = str(r.get('pubmed_id', '')).strip()
    return '' if pmid in ('0', 'NULL', '') else pmid


def name_index(v2_ori: list[dict[str, str]], accession: dict, retired: dict) -> dict:
    """(chromosome number, name) -> the current v2 accessions with that name. A
    withdrawn v2 origin stands for the site it was merged into."""
    idx: dict[tuple[int, str], set[str]] = collections.defaultdict(set)
    for o in v2_ori:
        name = unescape(o['name'] or '')
        if not name or name == 'NULL':
            continue
        acc = accession[('sc', o['ori_id'])]
        gone = retired.get(('sc', o['ori_id']))
        if gone is not None:
            acc = gone['merged_into']
        idx[(int(o['chr']), name)].add(acc)
    return idx


def load(inputs, accession: dict, retired: dict) -> tuple[list[Record], list[Record], list[dict]]:
    """(positive records, negative records, oversized v2 negatives). Every record is
    lifted; held curated records are returned with held=True and attach nowhere."""
    tables, lifter = inputs.v2, inputs.lifter
    names = name_index(tables['sc_ori'], accession, retired)
    sc_accessions = {acc for (sp, _), acc in accession.items() if sp == 'sc'}
    strength_of = {}
    for g in inputs.assay_strength:
        if g['strength'] not in STRENGTHS:
            sys.exit(f"ars_assay_strength.tsv: bad strength {g['strength']!r}")
        strength_of[(g['source_table'], g['source_id'])] = g
    used = set()
    # reference/assay_citations.tsv: a PubMed ID for a v2 record that has none. It may
    # only fill an empty citation, and it must repeat the record's position.
    citation_of = {}
    for c in inputs.assay_citations:
        key = (c['source_table'], c['source_id'])
        if key in citation_of or not c['pmid'].isdigit():
            sys.exit(f'assay_citations.tsv: duplicate or bad row {key}')
        citation_of[key] = c
    cited_used = set()

    def cited(table: str, r: dict) -> str:
        pmid = pmid_of(r)
        c = citation_of.get((table, str(r['id'])))
        if c is None:
            return pmid
        if pmid:
            sys.exit(f"assay_citations.tsv: {table}:{r['id']} already cites {pmid} in v2")
        if (c['chromosome'], c['start'], c['end']) != (
                seqname('sc', int(r['chr'])), str(r['start']), str(r['end'])):
            sys.exit(f"assay_citations.tsv: {table}:{r['id']} does not match the v2 record")
        cited_used.add((table, str(r['id'])))
        return c['pmid']

    def lifted(chrom: int, start: int, end: int):
        c, s, e, status = lifter.lift(seqname('sc', chrom), start, end)
        if status == 'unmapped':
            return seqname('sc', chrom), start, end, status
        return c, s, e, status

    positives, negatives = [], []
    for method, table, detail_col in ((POSITIVE, 'sc_cloned_ori', 'result'),
                                      (GEL, 'sc_2D_gel', 'enzyme')):
        for r in tables[table]:
            chrom, start, end = int(r['chr']), int(r['start']), int(r['end'])
            pmid = cited(table, r)
            grade = strength_of.get((table, str(r['id'])))
            if grade is not None:
                if (grade['chromosome'], grade['start'], grade['end'], grade['pmid']) != (
                        seqname('sc', chrom), str(start), str(end), pmid):
                    sys.exit(f"ars_assay_strength.tsv: {table}:{r['id']} does not match "
                             'the v2 record it annotates')
                used.add((table, str(r['id'])))
            name = unescape(str(r['name'] or ''))
            hit = names.get((chrom, name), set())
            c, s, e, status = lifted(chrom, start, end)
            # Every record in these tables is a positive result: the v2 2D gel table
            # holds only loci that showed chromosomal origin activity (curator ruling,
            # 9 Dec 2026), and sc_cloned_ori only fragments that replicated a plasmid.
            positives.append(Record(
                source_table=table, source_id=str(r['id']), method=method, result='positive',
                v2_chr=chrom, v2_start=start, v2_end=end, chromosome=c, start=s, end=e,
                lift_status=status, name=no_null(name), pmid=pmid,
                detail=no_null(unescape(str(r.get(detail_col, '') or ''))),
                strength=grade['strength'] if grade else '',
                named=next(iter(hit)) if len(hit) == 1 else '',
                named_via='name' if len(hit) == 1 else ''))
    stale = sorted(f'{t}:{i}' for t, i in set(strength_of) - used)
    if stale:
        sys.exit(f'ars_assay_strength.tsv: no v2 evidence record for {stale}')

    oversized = [r for r in tables['sc_cloned_no_ori']
                 if int(r['end']) - int(r['start']) + 1 > MAX_FRAGMENT_BP]
    for r in tables['sc_cloned_no_ori']:
        if r in oversized:
            continue
        chrom, start, end = int(r['chr']), int(r['start']), int(r['end'])
        c, s, e, status = lifted(chrom, start, end)
        negatives.append(Record(
            source_table='sc_cloned_no_ori', source_id=str(r['id']), method=NEGATIVE,
            result='negative', v2_chr=chrom, v2_start=start, v2_end=end, chromosome=c,
            start=s, end=e, lift_status=status, name=no_null(unescape(str(r['name'] or ''))),
            pmid=cited('sc_cloned_no_ori', r), detail='no autonomous replication',
            extra={'other_names': no_null(unescape(str(r['othernames'] or '')))}))

    stale_cite = sorted(f'{t}:{i}' for t, i in set(citation_of) - cited_used)
    if stale_cite:
        sys.exit(f'assay_citations.tsv: no uncited v2 evidence record for {stale_cite}')

    labels = set()
    for cr in inputs.curated_assays:
        label = f"{cr['source']}:{cr['source_id']}"
        if label in labels:
            sys.exit('curated_ars_assays.tsv: duplicate source/source_id')
        labels.add(label)
        if cr['assembly'] != 'sacCer1':
            sys.exit(f"curated_ars_assays.tsv {label}: assembly {cr['assembly']!r}, expected "
                     'sacCer1 - curated assays are lifted with the v2 records')
        if (cr['result'] not in ('positive', 'negative')
                or cr['strength'] not in ('',) + STRENGTHS
                or (cr['result'] == 'negative' and cr['strength'])):
            sys.exit(f"curated_ars_assays.tsv {label}: bad result/strength "
                     f"{cr['result']!r}/{cr['strength']!r}")
        sites = [a for a in cr['site'].split(';') if a]
        unknown = [a for a in sites if a not in sc_accessions]
        if unknown:
            sys.exit(f'curated_ars_assays.tsv {label}: no such site {unknown}')
        chrom, start, end = CHR_NUM[cr['chromosome']], int(cr['start']), int(cr['end'])
        c, s, e, status = lifted(chrom, start, end)
        named = sites[0] if len(sites) == 1 else ''
        for (sp, ori_id), gone in retired.items():
            if gone['accession'] == named:
                named = gone['merged_into']
        rec = Record(
            source_table=cr['source'], source_id=cr['source_id'],
            method=POSITIVE if cr['result'] == 'positive' else NEGATIVE, result=cr['result'],
            v2_chr=chrom, v2_start=start, v2_end=end, chromosome=c, start=s, end=e,
            lift_status=status, pmid=cr['pmid'],
            detail='+' if cr['result'] == 'positive' else 'no autonomous replication',
            strength=cr['strength'], named=named, named_via='curated site' if named else '',
            held=cr['hold'] == 'yes', note=cr['note'])
        (positives if cr['result'] == 'positive' else negatives).append(rec)
    # A positive record with no name names the v2 record it overlaps most.
    current = [o for o in tables['sc_ori'] if ('sc', o['ori_id']) not in retired]
    for r in positives:
        if r.named or r.held or r.name:
            continue
        best = None
        for o in current:
            if int(o['chr']) != r.v2_chr:
                continue
            s, e = int(o['start']), int(o['end'])
            ov = max(0, min(e, r.v2_end) - max(s, r.v2_start) + 1)
            if ov == 0:
                continue
            acc = accession[('sc', o['ori_id'])]
            key = (-ov / (e - s + 1), abs((s + e) // 2 - (r.v2_start + r.v2_end) // 2), acc)
            if best is None or key < best[0]:
                best = (key, acc)
        if best is not None:
            r.named, r.named_via = best[1], 'overlap'
    return positives, negatives, oversized

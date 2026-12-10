"""Stage 4: link OriDB v2's records to the sites.

Two kinds of v2 record are linked here.

  The v2 origin list. In the v2 backbone every site carries its own v2 record
  (legacy_id), so the link is the identity and is already on the site. In the
  v3-first build (Phase 10, CD2) this stage makes it: a v2 record is linked to the v3
  site lying inside its interval or within tolerance, one-to-many and many-to-one
  cases are flagged needs-curation, and an unmatched v2 record keeps its accession,
  labelled "v2 record: not supported by v3 data".

  The genome-wide studies v2 registered (sc_ori_studies / sp_ori_studies). v2 recorded
  the origin it called but not, per origin, which study called it. The link is
  recomputed by overlap, in the coordinates v2 published, so a page can cite the work
  a site rests on (v2_sources.tsv). The assay tables in those registries are skipped:
  their records are published per record in evidence.tsv. A site with no v2 interval
  (a novel site) is not compared, because the study tables are on the v2 assembly.
"""
from __future__ import annotations

from ..registry import CALLS
from ..tsv import read_csv
from ..v2 import unescape
from .inputs import ASSAY_TABLES

STUDY_RESOLUTION = CALLS / 'study_resolution.csv'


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


def run(ctx) -> None:
    # A study whose resolution the method note says cannot be measured publishes no
    # measured resolution: Crabbe 2010's calls were curated onto the OriDB list, so
    # their distance to it measures the curation, not the assay (code review P12).
    measured = {r['study']: ('' if 'not measurable' in r.get('note', '') else r['err_p75_bp'])
                for r in read_csv(STUDY_RESOLUTION)}
    studies = v2_studies(ctx.inputs)
    rows = []
    for o in ctx.sites:
        if o['v2_interval'] is None:
            continue
        chrom, start, end = o['v2_interval']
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
    ctx.v2_sources = rows
    ctx.release['v2_sources'] = {
        'description': 'The genome-wide studies OriDB v2 registered, matched to the '
                       'sites they called. v2 recorded the origin but not, per origin, '
                       'which study called it; the link is recomputed by overlap in the '
                       'coordinates v2 published. Assay records are not here - they are '
                       'in evidence.tsv, per record.',
        'n_pairs': len(rows),
        'n_sites': len({v['accession'] for v in rows}),
        'n_studies': len({v['study'] for v in rows}),
        'resolution': 'v2_declared_resolution_bp is what v2 stated and is unreliable '
                      '(2 bp for Xu 2006, 7,500 bp for Alvino 2007). '
                      'measured_resolution_bp is the p75 displacement re-measured '
                      'against curated confirmed origins in reference/calls/study_resolution.csv.'}

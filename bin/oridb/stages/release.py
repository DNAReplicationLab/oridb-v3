"""Stage 9: the release. The only stage that writes a released file.

It builds studies.tsv (one citation record for every study the release cites), the
per-call accounting (calls.tsv, bin/oridb/accounting.py), the v2-to-v3 crosswalk
(v2_associations.tsv) and the calibration of the tier rule (bin/oridb/calibration.py),
orders the release metadata the stages contributed, writes the ten tables into the
build directory, and writes release.json (bin/oridb/release.py).
"""
from __future__ import annotations

import json
import sys

from .. import accounting, calibration, lift, release as rel_writer
from ..paths import BUILD
from ..tsv import write_tsv
from ..v2 import LOADED, normalise_author, unescape
from .inputs import ASSAY_STRENGTH, CURATED_ASSAYS, RETIRED_V2
from .associate_v2 import ASSOCIATION_COLUMNS, association_table
from .tier import MATRIX_COLUMNS, meets_likely

# The published column order of origins.tsv. A column not listed here keeps its place
# after the listed ones, so adding one needs no change until it is given a home.
ORIGIN_COLUMNS = (
    'accession', 'species', 'assembly', 'chromosome', 'start', 'end', 'position',
    'interval_basis', 'position_basis', 'origin_basis', 'name', 'systematic', 'other_names', 'status', 'confirmed_qualifier',
    'flags', 'v2_status', 'ars_negative',
    'ars_negative_fragments', 'evidence', 'legacy_id', 'source_assembly',
    'source_chromosome', 'source_start', 'source_end', 'lift_status',
    'okseq_activity_oem', 'okseq_call', 'okseq_distance_bp',
    'median_replication_time_composite_min', 'replication_time_call',
    'replication_time_distance_bp', 'n_support', 'support_kinds',
    'okseq_activity_rank', 'okseq_activity_rank_of', 'okseq_activity_percentile',
    'replication_time_rank', 'replication_time_rank_of', 'replication_time_percentile')
RETIRED_COLUMNS = ['accession', 'retired_in', 'reason', 'merged_into']
STUDY_COLUMNS = ['pmid', 'doi', 'year', 'journal', 'first_author', 'n_authors', 'title']
# The two per-origin value datasets are cited on every origin page that carries a
# value, so they need citation records even though no record points at them.
OKSEQ_PMID = '23562327'  # McGuffee, Smith & Whitehouse 2013
TREP_PMID = '24089142'   # Muller et al. 2014
# The published order of release.json's top-level keys, and of the known issues by the
# stage that raised them. Stages contribute in stage order; the file keeps one order.
KEY_ORDER = ('release', 'generated', 'description', 'inclusion_rule', 'curated_assays',
             'assemblies', 'species', 'coordinate_convention', 'files', 'v2_sources', 'provenance',
             'retired_v2_origins', 'known_issues', 'lift', 'acs_motif', 'b2_motif', 'elements',
             'carried_from_v2', 'v2_associations', 'tiers', 'support_rule',
             'ars_negative_definition', 'per_origin_values', 'retired', 'calls', 'calibration',
             'sgd_comparison')
ISSUE_ORDER = ('v2', 'lift', 'elements', 'sgd')
PENDING = 'pending_accessions.json'


def citations(ctx) -> list[dict[str, str]]:
    """A studies.tsv row for every PMID the release cites: assay records, v2 studies,
    elements, the value datasets and every registered dataset.

    v2's cached PubMed table stops in 2012, so a later study comes from the committed
    cache (reference/pubmed_cache.tsv) outright. The cache also SUPPLEMENTS a v2 record
    (v2 carries no DOI for the pre-2002 literature): only an empty field is ever
    filled, and the cache never overwrites v2. A cited PMID in neither stops the build;
    bin/refresh_pubmed_cache.py adds to the cache, and the build never goes to the
    network (code review P7)."""
    cited = ({e['pmid'] for e in ctx.evidence if e['pmid']}
             | {v['pmid'] for v in ctx.v2_sources if v['pmid']}
             | ctx.notes.get('element_pmids', set()) | {OKSEQ_PMID, TREP_PMID}
             | {d['study_pmid'].strip() for d in ctx.inputs.datasets if d.get('study_pmid')})
    by_pmid = {str(r['pubmed_id']): r for r in ctx.inputs.v2['local_pubmed']}
    cache = {r['pmid']: r for r in ctx.inputs.pubmed_cache}
    unresolved = sorted(p for p in cited if p not in by_pmid and p not in cache)
    if unresolved:
        sys.exit(f'release: no citation record for PMID(s) {", ".join(unresolved)}: '
                 "neither v2's cached PubMed table nor reference/pubmed_cache.tsv holds "
                 f'them. Run bin/refresh_pubmed_cache.py {" ".join(unresolved)}, check the '
                 'new rows, commit the cache and rebuild.')
    studies = []
    for pmid in sorted(cited):
        if pmid not in by_pmid:
            studies.append({k: cache[pmid].get(k, '') for k in STUDY_COLUMNS})
            continue
        r = by_pmid[pmid]
        authors = [a.strip() for a in unescape(str(r['author_list'])).split(';') if a.strip()]
        study = dict(pmid=pmid, doi=unescape(str(r['doi'])),
                     year=unescape(str(r['date']))[:4], journal=unescape(str(r['journal'])),
                     first_author=authors[0] if authors else '', n_authors=str(len(authors)),
                     title=unescape(str(r['article_title'])))
        for field in STUDY_COLUMNS:
            if study[field] == '' and cache.get(pmid, {}).get(field, '') != '':
                study[field] = cache[pmid][field]
        studies.append(study)
    for study in studies:
        study['first_author'] = normalise_author(study['first_author'])
    return studies


def metadata(ctx) -> dict:
    """The release.json body, in the published key order."""
    m = ctx.inputs.manifest
    rel = dict(ctx.release)
    rel.update({
        'release': rel_writer.RELEASE,
        'generated': rel_writer.release_date(),
        'description': 'OriDB v3.0: S. cerevisiae origins defined first by their assays '
                       '(positive plasmid ARS assays and 2D gels), then by genome-wide calls '
                       '(MCM ChEC and Ok-seq), each with a functional interval, and every '
                       'OriDB v2 record linked to the origin it matches or kept with its '
                       'accession; S. pombe origins carried from OriDB v2.',
        'inclusion_rule': 'A S. cerevisiae origin is defined first by its positive assays: '
                          'the positive plasmid ARS assays and 2D gels that name one OriDB v2 '
                          'record are one origin, whose interval is its smallest positive '
                          'fragment. An MCM call (Foss 2024, rank <= %(foss_rank_max)s) joins '
                          'the nearest such origin within %(foss_fragment_reach_bp)s bp of its '
                          'fragment; the other calls make MCM origins (calls merged by single '
                          'linkage at %(foss_merge_bp)s bp, interval the calls +/- '
                          '%(mcm_half_width_bp)s bp); an Ok-seq peak joins the nearest origin '
                          'within %(okseq_reach_bp)s bp, or makes an Ok-seq-only origin (peak '
                          '+/- %(okseq_half_width_bp)s bp). An origin is Confirmed if a positive assay '
                          'record defines it (one record supports one origin). See '
                          'release.json tiers and docs/tier-rebuild.md.'
                          % {k: f'{v:,}' for k, v in rel_writer.SITE_PARAMETERS.items()},
        'assemblies': {
            'ASM294v2': {'species': 'Schizosaccharomyces pombe', 'ucsc_db': 'GCA_000002945.3',
                         'sequence_naming': 'PomBase roman (I, II, III)',
                         'note': 'Current assembly; no lift-over required.'},
            'sacCer3': {
                'species': 'Saccharomyces cerevisiae', 'ucsc_db': 'sacCer3',
                'sequence_naming': 'UCSC roman (chrI..chrXVI)',
                'note': ('Lifted from sacCer1 with the UCSC chain file. Each record keeps its '
                         'original sacCer1 position in source_chromosome/source_start/'
                         'source_end and the outcome of a base-for-base sequence check in '
                         'lift_status.')}},
        # The species table (reference/species.tsv): assembly, accession prefix and
        # genome-browser link, so that no page names an assembly or a browser itself.
        'species': ctx.inputs.species,
        'coordinate_convention': '1-based, fully closed intervals',
        'files': {},
        'provenance': {'source': 'reference/v2/, a frozen extract of the OriDB v2 tables '
                                 'this pipeline reads (OriDB v2.1.0 cerevisiae / '
                                 'v1.0.0 pombe)',
                       'source_tables': sorted(LOADED),
                       'archival_source': {
                           'description': 'The v2 MySQL dump the extract was taken from, '
                                          'held offline and not part of this repository. '
                                          'Needed only to recreate the extract, with '
                                          'bin/extract_v2.py.',
                           **m['source_dump'],
                           'extracted': m['extracted']},
                       'curated_files': ['reference/' + CURATED_ASSAYS.name,
                                         'reference/' + ASSAY_STRENGTH.name,
                                         'reference/' + RETIRED_V2.name]},
        'known_issues': [i for slot in ISSUE_ORDER for i in ctx.issues.get(slot, [])],
    })
    unknown = sorted(set(rel) - set(KEY_ORDER))
    if unknown:
        sys.exit(f'release: no place in release.json for {unknown}; add it to KEY_ORDER')
    return {k: rel[k] for k in KEY_ORDER if k in rel}


def run(ctx) -> None:
    ctx.studies = citations(ctx)
    lifted = [('origins.tsv', ctx.sites), ('evidence.tsv', ctx.evidence),
              ('ars_negative_fragments.tsv', ctx.ars_negative_fragments)]
    block, issue = lift.summary(lifted, ctx.inputs.lifter.verify)
    ctx.release['lift'] = block
    ctx.issues['lift'] = [issue]
    ctx.calls_table = accounting.build(ctx)
    ctx.v2_associations = association_table(ctx)
    tally = {}
    for r in ctx.calls_table:
        tally.setdefault(r['dataset_id'], {}).setdefault(r['assignment'], 0)
        tally[r['dataset_id']][r['assignment']] += 1
    ctx.release['calls'] = {
        'file': 'calls.tsv',
        'description': 'One row per registered call: the origin it created or joined, the '
                       'origin it corroborates or is context for, or, for datasets that do '
                       'not build origins, unassigned with the nearest row. Every call of a '
                       'dataset that builds origins relates to an origin. (The column that '
                       'names the origin is called site.)',
        'assignments': list(accounting.ASSIGNMENTS),
        'counts': tally}
    ctx.release['v2_associations'] = {
        'file': 'v2_associations.tsv',
        'description': 'Every OriDB v2 origin record once: the v3 origin that carries its '
                       'accession, the origin it was merged into, or the class "v2 record: '
                       'not supported by v3 data"; S. pombe records are not rebuilt yet.',
        'outcomes': {o: sum(1 for r in ctx.v2_associations if r['outcome'] == o)
                     for o in ('on a v3 origin', 'merged into a v3 origin',
                               'v2 record: not supported by v3 data', 'withdrawn',
                               'not rebuilt')},
        'needs_curation': sum(1 for r in ctx.v2_associations if r['needs_curation'] == 'yes')}
    print('  calibrating (threshold sweep re-runs the site stages)')
    ctx.release['calibration'] = calibration.calibrate(ctx, rel_writer.RELEASE, meets_likely)
    release = metadata(ctx)

    origins = sorted(ctx.sites, key=lambda o: (o['species'], o['chromosome'], int(o['start']),
                                               o['accession']))
    matrix = sorted(ctx.matrix, key=lambda m: (m['accession'], m['dataset_id']))
    BUILD.mkdir(parents=True, exist_ok=True)
    write_tsv(BUILD / 'origins.tsv', list(ORIGIN_COLUMNS), origins)
    write_tsv(BUILD / 'evidence.tsv', list(ctx.evidence[0]), ctx.evidence)
    write_tsv(BUILD / 'studies.tsv', list(ctx.studies[0]), ctx.studies)
    write_tsv(BUILD / 'ars_negative_fragments.tsv', list(ctx.ars_negative_fragments[0]), ctx.ars_negative_fragments)
    write_tsv(BUILD / 'retired.tsv', RETIRED_COLUMNS, ctx.retired)
    write_tsv(BUILD / 'v2_sources.tsv', list(ctx.v2_sources[0]), ctx.v2_sources)
    write_tsv(BUILD / 'elements.tsv', ctx.notes['element_header'], ctx.elements)
    write_tsv(BUILD / 'evidence_matrix.tsv', MATRIX_COLUMNS, matrix)
    write_tsv(BUILD / 'calls.tsv', accounting.COLUMNS, ctx.calls_table)
    write_tsv(BUILD / 'v2_associations.tsv', ASSOCIATION_COLUMNS, ctx.v2_associations)
    rel_writer.write_release(release)
    # Accessions this build issued that reference/ does not hold yet. bin/build_all.sh
    # refuses to publish while any is listed; bin/freeze_accessions.py adds them.
    (BUILD.parent / PENDING).write_text(
        json.dumps(ctx.pending_accessions, indent=2) + '\n', encoding='utf-8')

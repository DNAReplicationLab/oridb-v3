"""Stage 1: load every committed input, verified, and nothing else.

The v2 extract is checked against its manifest table by table (bin/oridb/v2.py). The
overlay tables under reference/ are read as committed. No derivation happens here: a
later stage can rely on every input being present and unmodified, and Phase 10 can add
an input without touching any other stage.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .. import v2
from ..lift import Lifter
from ..paths import REFERENCE
from ..release import SITE_PARAMETERS
from ..registry import load_datasets, load_species, verify_calls
from ..tsv import read_reference, read_tsv

CURATED_ASSAYS = REFERENCE / 'curated_ars_assays.tsv'
ASSAY_STRENGTH = REFERENCE / 'ars_assay_strength.tsv'
PUBMED_CACHE = REFERENCE / 'pubmed_cache.tsv'
# Citations curated for v2 assay records that v2 stored without a PubMed ID (Phase 9,
# finding R032). Keyed by the v2 table and row; position repeated as a guard.
ASSAY_CITATIONS = REFERENCE / 'assay_citations.tsv'
# v2 origins withdrawn since they were first published, each with the release that
# withdrew it, the reason and the site it was merged into. The v2 extract itself is
# frozen; this overlay is how a v2 record is withdrawn (see reference/README.md).
RETIRED_V2 = REFERENCE / 'retired_v2_sites.tsv'
ORIGIN_ACCESSIONS = REFERENCE / 'origin_accessions.tsv'
# The release that first withdrew each accession the build retires by rule (a v2 record
# merged by the many-to-one rule, or a frozen accession that no origin claims any more),
# so that a later build does not restamp it with its own release. Written by
# bin/freeze_accessions.py, like the accession maps.
RETIREMENT_RELEASES = REFERENCE / 'retirement_releases.tsv'
GENOMES_TSV = REFERENCE / 'genomes.tsv'
# The v2 tables the build reads besides the genome-wide study tables, which the
# registries sc_ori_studies / sp_ori_studies name.
V2_TABLES = ('sc_ori', 'sp_ori', 'sc_cloned_ori', 'sc_cloned_no_ori', 'sc_2D_gel',
             'sp_2D_gel', 'local_pubmed', 'sc_ori_studies', 'sp_ori_studies')
# Registry rows of v2's genome-wide study tables that are assay tables: their records
# are published per record in evidence.tsv, so they are not linked again as studies.
ASSAY_TABLES = ('sc_cloned_ori', 'sc_2D_gel', 'sp_cloned_ori', 'sp_2D_gel')
ELEMENT_TABLES = ('sc_confirmed_ACS', 'Nieduszynski2006_ACS', 'Eaton2010_ACS', 'Xu2006_ACS')


@dataclass
class Inputs:
    manifest: dict
    v2: dict[str, list[dict[str, str]]]
    curated_assays: list[dict[str, str]]
    assay_strength: list[dict[str, str]]
    assay_citations: list[dict[str, str]]
    retired_v2: list[dict[str, str]]
    pubmed_cache: list[dict[str, str]]
    origin_accessions: list[dict[str, str]]
    retirement_releases: list[dict[str, str]]
    datasets: list[dict[str, str]]          # active rows: what the release uses
    datasets_all: list[dict[str, str]]      # with pending rows, for calls.tsv
    species: list[dict[str, str]]
    calls_manifest: dict
    chrom_length: dict[str, int]
    lifter: Any


def check_parameters(datasets: list[dict[str, str]]) -> None:
    """The registry repeats two of the site-construction parameters, which are set in
    bin/oridb/release.py (SITE_PARAMETERS): the licensing dataset's rank cut
    (foss_rank_max) and the firing dataset's window, which is the Ok-seq reach
    (okseq_reach_bp). Stop if they disagree, so that there is one value."""
    P = SITE_PARAMETERS
    for d in datasets:
        if d['species'] != 'Saccharomyces cerevisiae' or d['tier_use'] != 'counts':
            continue
        if d['role'] == 'licensing' and int(d['rank_max'] or 0) != P['foss_rank_max']:
            raise SystemExit(f"reference/datasets.tsv: {d['dataset_id']} rank_max "
                             f"{d['rank_max']}, but SITE_PARAMETERS foss_rank_max is "
                             f"{P['foss_rank_max']} (bin/oridb/release.py)")
        if d['role'] == 'firing' and int(d['support_window_bp']) != P['okseq_reach_bp']:
            raise SystemExit(f"reference/datasets.tsv: {d['dataset_id']} support_window_bp "
                             f"{d['support_window_bp']}, but SITE_PARAMETERS "
                             f"okseq_reach_bp is {P['okseq_reach_bp']} "
                             '(bin/oridb/release.py)')


def run(ctx) -> None:
    manifest = v2.v2_manifest()
    tables = {name: v2.load_table(name, manifest) for name in V2_TABLES}
    for registry in ('sc_ori_studies', 'sp_ori_studies'):
        for st in tables[registry]:
            if st['ori_table'] not in ASSAY_TABLES and st['ori_table'] not in tables:
                tables[st['ori_table']] = v2.load_table(st['ori_table'], manifest)
    for name in ELEMENT_TABLES:
        tables[name] = v2.load_table(name, manifest)
    frozen = read_tsv(ORIGIN_ACCESSIONS, hash_header=True)[1] if ORIGIN_ACCESSIONS.exists() else []
    chrom_length = {}
    if GENOMES_TSV.exists():
        chrom_length = {g['sequence']: int(g['length'])
                        for g in read_tsv(GENOMES_TSV, hash_header=True)[1]
                        if g['assembly'] in ('sacCer3', 'ASM294v2')}
    ctx.inputs = Inputs(
        manifest=manifest, v2=tables,
        curated_assays=read_reference(CURATED_ASSAYS),
        assay_strength=read_reference(ASSAY_STRENGTH),
        assay_citations=read_reference(ASSAY_CITATIONS) if ASSAY_CITATIONS.exists() else [],
        retired_v2=read_reference(RETIRED_V2),
        pubmed_cache=read_reference(PUBMED_CACHE),
        origin_accessions=frozen,
        retirement_releases=read_reference(RETIREMENT_RELEASES),
        datasets=load_datasets(),
        datasets_all=load_datasets(include_pending=True),
        species=load_species(),
        calls_manifest=verify_calls(),
        chrom_length=chrom_length,
        lifter=Lifter(ctx.sacCer1, ctx.sacCer3))
    check_parameters(ctx.inputs.datasets)

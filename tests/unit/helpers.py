"""Shared fixtures for the unit tests: small synthetic sites, calls and registry rows."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'bin'))

SC = 'Saccharomyces cerevisiae'


def dataset(dataset_id: str, measures: str = 'licensing', window: int = 500,
            tier_use: str = 'counts', independent: str = 'yes', **kw) -> dict:
    d = dict(dataset_id=dataset_id, status='active', species=SC, role=measures,
             measures=measures, tier_use=tier_use, independent_of_oridb=independent,
             label=dataset_id, study_pmid='1', citation='', calls_file='', calls_filter='',
             anchor='thickStart', support_window_bp=str(window), rank_max='', value_key='',
             title='', doi='', archive='', hub_dataset='', hub_track='', call_definition='',
             coverage_note='', note='')
    d.update(kw)
    d['counts_towards_tier'] = 'yes' if d['tier_use'] == 'counts' else 'no'
    return d


def site(acc: str, start: int, end: int, chrom: str = 'chrI', legacy: bool = True,
         status: str = 'Unassigned') -> dict:
    return dict(accession=acc, species=SC, assembly='sacCer3', chromosome=chrom,
                start=str(start), end=str(end), status=status,
                legacy_id='sc_ori:1' if legacy else '', v2_interval=None, v2_key=None)


def ctx_for(sites, datasets, calls, chrom_length=None, frozen=()):
    species = [dict(species=SC, code='sc', assembly='sacCer3', v2_assembly='sacCer1',
                    accession_prefix='ODB-SC')]
    return SimpleNamespace(
        sites=sites, matrix=[], calls={k: SimpleNamespace(by_chrom=v) for k, v in calls.items()},
        inputs=SimpleNamespace(datasets=datasets, datasets_all=datasets, species=species,
                               origin_accessions=list(frozen),
                               chrom_length=chrom_length or {'chrI': 230218}))

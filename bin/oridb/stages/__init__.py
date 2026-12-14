"""The build, as stages that pass tables to each other.

    inputs -> calls -> sites -> associate_v2 -> attach_evidence -> tier -> values
           -> elements -> release

Each stage is a module with a run(ctx) function. It reads what earlier stages put on
the Context and adds its own tables to it; no stage reads a file another stage wrote,
and only the release stage writes the released tables (code review C4). Before this
package, three steps rewrote origins.tsv in place and six rewrote release.json, so each
step's correctness depended on which steps had run before it.

Since 3.0.0-trial.3 the sites are built from genome-wide calls (v3-first, plan Phase
10): `sites` makes the MCM loci and Ok-seq-only sites, `associate_v2` links the OriDB v2
records to them, `attach_evidence` places the assays (making assay-only sites) and gives
every site its accession, and `tier` derives the tier, labels and flags. Every later
stage takes ctx.sites as given. A row of ctx.sites is a site (it carries `site_key` and
`position`), an OriDB v2 record that no site matches (origin_basis `v2_record`), or an S.
pombe v2 site, which Phase 11 rebuilds.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any

STAGES = ('inputs', 'calls', 'sites', 'associate_v2', 'attach_evidence', 'tier',
          'values', 'elements', 'release')


@dataclass
class Context:
    """Everything the stages pass along. Tables are lists of dicts of strings, in the
    order they will be written; columns not in a table's header are private to the
    build and are never written."""
    sacCer1: str | None = None          # FASTA directories, for the lift's sequence check
    sacCer3: str | None = None
    inputs: Any = None                  # stages.inputs.Inputs
    calls: dict[str, Any] = field(default_factory=dict)        # dataset_id -> CallSet
    sites: list[dict[str, Any]] = field(default_factory=list)  # the origins table
    v2_records: list[dict[str, Any]] = field(default_factory=list)
    v2_sources: list[dict[str, str]] = field(default_factory=list)
    evidence: list[dict[str, str]] = field(default_factory=list)
    ars_negative_fragments: list[dict[str, str]] = field(default_factory=list)
    retired: list[dict[str, str]] = field(default_factory=list)
    matrix: list[dict[str, str]] = field(default_factory=list)
    calls_table: list[dict[str, str]] = field(default_factory=list)
    v2_associations: list[dict[str, str]] = field(default_factory=list)
    elements: list[dict[str, str]] = field(default_factory=list)
    studies: list[dict[str, str]] = field(default_factory=list)
    # Accessions issued by this build that reference/ does not yet hold. The build
    # never writes reference/: bin/freeze_accessions.py does, for a curator to review.
    pending_accessions: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    # release.json, contributed to by the stages; ordered by the release stage.
    release: dict[str, Any] = field(default_factory=dict)
    issues: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    # Anything a stage wants to tell a later one that is not a table.
    notes: dict[str, Any] = field(default_factory=dict)


def run(ctx: Context, until: str | None = None) -> Context:
    """Run the stages in order, stopping after `until` if given."""
    if until is not None and until not in STAGES:
        raise SystemExit(f'unknown stage {until!r}; stages are {", ".join(STAGES)}')
    for name in STAGES:
        importlib.import_module(f'{__name__}.{name}').run(ctx)
        if name == until:
            break
    return ctx


def run_stages(ctx: Context, names: tuple[str, ...], quiet: bool = False) -> Context:
    """Run the named stages in order on a Context whose earlier stages are done (the
    calibration's threshold sweep re-runs sites to tier on a variant registry)."""
    import contextlib
    import io
    for name in names:
        if name not in STAGES:
            raise SystemExit(f'unknown stage {name!r}')
        if quiet:
            with contextlib.redirect_stdout(io.StringIO()):
                importlib.import_module(f'{__name__}.{name}').run(ctx)
        else:
            importlib.import_module(f'{__name__}.{name}').run(ctx)
    return ctx

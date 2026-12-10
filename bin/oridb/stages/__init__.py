"""The build, as stages that pass tables to each other.

    inputs -> calls -> sites -> associate_v2 -> attach_evidence -> tier -> values
           -> elements -> release (-> preview: next/, published with trial.3)

Each stage is a module with a run(ctx) function. It reads what earlier stages put on
the Context and adds its own tables to it; no stage reads a file another stage wrote,
and only the release stage writes the released tables (code review C4). Before this
package, three steps rewrote origins.tsv in place and six rewrote release.json, so each
step's correctness depended on which steps had run before it.

The seam for the v3-first catalogue (plan Phase 10) is the `sites` stage. Today it
wraps the v2-backbone rule: every v2 origin not withdrawn is a site, at its v2 interval,
and a cluster of free modern calls mints a new one. Phase 10 replaces that one module
(and its registry columns) with sites built from calls. Every later stage takes
ctx.sites as given: it does not care how a site was made, only that each site has an
accession, a species, an interval on the current assembly and, where a v2 record lies
behind it, that record's own interval (`v2_interval`), which associate_v2 and
attach_evidence use to compare v2 records with each other on the assembly they were
published on.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any

STAGES = ('inputs', 'calls', 'sites', 'associate_v2', 'attach_evidence', 'tier',
          'values', 'elements', 'release', 'preview')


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
    refuted: list[dict[str, str]] = field(default_factory=list)
    retired: list[dict[str, str]] = field(default_factory=list)
    matrix: list[dict[str, str]] = field(default_factory=list)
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

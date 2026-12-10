"""Stage 2: the registered call sets, one CallSet per dataset in reference/datasets.tsv.

A CallSet holds the calls a dataset contributes after its filter and rank cut, as
(anchor, name) per chromosome, sorted: the form every later stage measures against.
In the v2-backbone build the calls only vote on sites. In the v3-first build (Phase 10)
they are what the `sites` stage builds sites from, and the per-call accounting table
(next/calls.tsv) is the record of where each one went.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..registry import load_calls


@dataclass
class CallSet:
    spec: dict[str, str]
    by_chrom: dict[str, list[tuple[int, str]]]

    @property
    def n(self) -> int:
        return sum(len(v) for v in self.by_chrom.values())


def run(ctx) -> None:
    for d in ctx.inputs.datasets:
        ctx.calls[d['dataset_id']] = CallSet(d, load_calls(d))
    for d in ctx.inputs.datasets:
        print(f"  {d['dataset_id']:26s} {ctx.calls[d['dataset_id']].n:6d} calls"
              f"  ({d['measures']}, window {d['support_window_bp']} bp"
              f"{', rank <= ' + d['rank_max'] if d['rank_max'] else ''})")

# The data build, stage by stage

> **Status.** Current: describes the build of the release in `public/data/release.json`.
> Maintained with the code; the counts it needs are read from the release, not written here.

Run the whole build with `bin/build_all.sh` (see the README, *Rebuilding the data*). It
fetches and verifies the two assemblies, runs `bin/build.py`, checks the result in
`build/data` and only then replaces `public/data` with it, in one move.

`bin/build.py` runs the stages in `bin/oridb/stages/`, in this order. The stages pass
tables to each other in memory: no stage reads a file another stage wrote, and only the
last one writes the released tables (code review C1, C4). `bin/build.py --until STAGE`
stops after a stage and writes nothing, which is how a test runs the build as far as the
step it is about.

```
inputs -> calls -> sites -> associate_v2 -> attach_evidence -> tier -> values -> elements -> release -> preview
```

1. **inputs** loads every committed input and nothing else: the frozen v2 extract,
   verified table by table against its manifest; the overlay tables under `reference/`;
   the dataset registry; the chain file. No derivation happens here.
2. **calls** reads each registered call set (`reference/datasets.tsv`), applies its filter
   and rank cut, and takes each call's anchor in the release's 1-based coordinates.
3. **sites** makes the site list. Today this is the *v2 backbone*: every OriDB v2 origin
   not withdrawn in `reference/retired_v2_sites.tsv`, at its v2 interval, lifted to the
   current assembly; plus a site minted from any cluster of modern calls lying outside
   the support limit of every v2 site; plus every published novel site, re-created at its
   frozen locus. Accessions are minted over the full v2 set, so withdrawing a record
   renumbers nothing. It also lists every withdrawn accession (`retired.tsv`). **This is
   the stage the v3-first catalogue replaces** (plan Phase 10): see *How Phase 10 plugs
   in*, below.
4. **associate_v2** links OriDB v2's records to the sites. In the v2 backbone each site
   carries its own v2 record (`legacy_id`), and the genome-wide studies v2 registered are
   linked by overlap in the coordinates v2 published (`v2_sources.tsv`).
5. **attach_evidence** attaches the assay records: v2's positive ARS assays and 2D gels,
   the assays curated since (`reference/curated_ars_assays.tsv`) and the negative ARS
   assays from both. A positive makes a site Confirmed; a negative raises the
   `ars_negative` flag. A record and a site are compared on the assembly v2 published
   when the site has a v2 interval, and on the current assembly otherwise. Every row is
   then lifted to sacCer3 with the committed UCSC chain, checked base for base against
   both assemblies (`lift_status`). A record the chain cannot map stops the build unless
   it is listed, with a reason, in `reference/lift_exceptions.tsv`.
6. **tier** evaluates every registered dataset against every site (the evidence matrix),
   lets each call support only the nearest site it reaches, and derives the tier. It also
   compares the Confirmed cerevisiae intervals with SGD's ARS features
   (`reference/sgd_saccer3_ars_features.bed`).
7. **values** gives each site the Ok-seq activity and the replication time of the call the
   matrix assigned it, and ranks each origin against the others carrying the same
   measurement (`bin/oridb/ranks.py`; `bin/build_origin_ranks.py --check` reports stale
   ranks in a committed table without writing).
8. **elements** locates every element by its stored sequence, derives the two motifs,
   scores each record, draws the two logos and links each element to the sites by
   position, after every site exists.
9. **release** builds `studies.tsv` (one citation record per cited PMID, from v2 and
   `reference/pubmed_cache.tsv` only: the build never goes to the network, and a cited
   PMID with no record stops it; add one with `bin/refresh_pubmed_cache.py PMID`), writes
   the eight tables and writes `release.json` (`bin/oridb/release.py`).

10. **preview** writes the outputs the plan publishes with 3.0.0-trial.3 into `next/`
    (in the repository, outside the web root and outside `release.json`, so that
    `public/data` stays byte-identical while CI's rebuild-diff checks them):
    `next/calls.tsv`, one row per call per registered dataset, active or pending (the site
    it supports, the site whose limit holds it, or unassigned with the nearest site), and
    `next/calibration.json` (the rule's sensitivity on Confirmed origins with and without
    datasets that are not independent of OriDB, its chance rate, and a threshold sweep that
    re-runs the `sites` and `tier` stages at other rank cuts).

`release.json` is written once, at the end. It records the md5, sha256, size and row count
of every released table, the sha256 of every input the build read (`inputs`) and of the
files served beside the release (`site_files`: the logos, `datahub.json`, `jbrowse.json`,
the data licence), and the Python and pyliftover versions used (`build`). A deposited copy
can therefore be proved identical to the served one. `php bin/refresh_release_checksums.php
--check` verifies all of it and writes nothing. After regenerating `datahub.json` or
`jbrowse.json`, refresh that one block with `python3 bin/write_release.py --site-files`.

## The shared library

`bin/oridb/` holds the one copy of everything more than one stage needs: the TSV reader
and writer (`tsv.py`), chromosome names and intervals (`coords.py`), FASTA reading
(`genome.py`), the v2 extract (`v2.py`), the lift (`lift.py`), the registry and call sets
(`registry.py`), the support rule (`support.py`), ranks (`ranks.py`) and the release
identity and writer (`release.py`). `tests/golden_values.py` keeps its own reader on
purpose: it is the independent check of what the build wrote.

## How Phase 10 plugs in

The v3-first catalogue replaces the **sites** stage and nothing else. A replacement
`sites.run(ctx)` must put on `ctx.sites` one dict per site with the `origins.tsv` identity
columns, `status` `Unassigned`, and `v2_interval` (the v2 record's own interval, or
`None`; a call-built site has none), and must list withdrawn accessions on `ctx.retired`.
Everything downstream already takes the site list as given:

- **associate_v2** grows the v2 record link (CD2): a v2 record links to the v3 site inside
  its interval or within tolerance; one-to-many and many-to-one links are flagged
  `needs-curation`; an unmatched v2 record keeps its accession, labelled "v2 record: not
  supported by v3 data".
- **attach_evidence** applies CD5's rule (one assay supports one site: the origin it names,
  otherwise the site it covers most) in place of "every site it overlaps", comparing on
  the current assembly because a call-built site has no v2 interval.
- **tier** already reads which datasets count from the registry. The per-call accounting
  table becomes the input to site construction rather than a report.
- **values** and **elements** need no change: they attach after the sites exist.

The user's decisions for Phase 10 (10 December 2026), and where each lands:

| decision | where |
|---|---|
| Every call relates to a site: each Foss call (rank 500 or better, merged at 1,160 bp, cannot-link across separate Confirmed assays) and each Ok-seq peak not assigned to an MCM locus creates one | `sites`, reading the registry's `tier_use` and `rank_max`; `next/calls.tsv` is its input |
| A site positioned by an Ok-seq peak alone carries a wider positional uncertainty | a site's own `imprecision_cap_bp`, honoured by `support.tolerance()` |
| Tiers Confirmed, Likely (MCM + Ok-seq), Dubious (one dataset), the v2 record class and Not assessed | `tier.meets_likely()` and `tier.TIERS`; `Dubious` and `v2 record: not supported by v3 data` are reserved in `tier.RESERVED_TIERS` and in the schema |
| Each Ok-seq peak goes to its nearest locus only | `support.resolve_shared_calls()` already does this for every dataset |
| Each assay record supports one site: the one it names, otherwise the one it covers most | `attach_evidence` |
| ARS-negative only when one or several negative fragments together span the site; partial negatives are shown, unflagged | `attach_evidence.union_covers()` |
| Reuter MCM data corroborate only; Foss plus Reuter never creates or promotes a site | registry `tier_use` `corroborates` (the projection is in `next/calibration.json`) |
| The filtered Reuter ChExMix set, corroboration only | registered `pending` in `reference/datasets.tsv`; its rows are already in `next/calls.tsv` |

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
inputs -> calls -> sites -> associate_v2 -> attach_evidence -> tier -> values -> elements -> release
```

1. **inputs** loads every committed input and nothing else: the frozen v2 extract,
   verified table by table against its manifest; the overlay tables under `reference/`;
   the dataset registry; the chain file. No derivation happens here.
2. **calls** reads each registered call set (`reference/datasets.tsv`), applies its filter
   and rank cut, and takes each call's anchor in the release's 1-based coordinates.
3. **sites** builds the *S. cerevisiae* sites from calls (v3-first, since 3.0.0-trial.3).
   The counting licensing dataset (Foss 2024 MCM ChEC, rank <= 500) is merged into MCM
   loci by single linkage at 1,160 bp, with cannot-link constraints from positive assays
   that name different OriDB v2 origins; each counting firing call (McGuffee 2013 Ok-seq
   peak) joins its nearest MCM locus when peak +/- 1,160 bp overlaps it, and otherwise makes
   an Ok-seq-only site. It also reads the assay records (`bin/oridb/assays.py`), lifts the
   v2 records to the current assembly, and carries the *S. pombe* v2 sites unchanged.
4. **associate_v2** links each OriDB v2 record to the call-built sites whose position lies
   inside the v2 interval or within tolerance of it. `assign_accessions()` (called by
   attach_evidence once every site exists) gives each site its accession: the v2 record's,
   a frozen one, or a new one; one-to-many and many-to-one cases are flagged
   `needs-curation`, a v2 record that loses a many-to-one choice is merged with a redirect,
   and an unmatched record stays as a row of the class "v2 record: not supported by v3
   data". The genome-wide studies v2 registered are linked by overlap in the coordinates
   v2 published (`v2_sources.tsv`).
5. **attach_evidence** places each positive assay record on one site (the origin it
   names, otherwise the site it covers most), makes an assay-only site for a record that
   reaches no call-built site, assigns the accessions, records every negative fragment
   against every row it overlaps and raises the `ars_negative` flag only where one or
   several fragments span the row. Every row is then lifted to sacCer3 with the committed
   UCSC chain and checked base for base (`lift_status`). A record the chain cannot map
   stops the build unless it is listed, with a reason, in `reference/lift_exceptions.tsv`.
6. **tier** builds the evidence matrix (a counting call supports the site it built; a
   corroborating call is shown at every row within its limit; a context call supports the
   nearest site), derives the tier, the Confirmed qualifier and the flags, and compares
   the Confirmed cerevisiae intervals with SGD's ARS features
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
   PMID with no record stops it; add one with `bin/refresh_pubmed_cache.py PMID`),
   `calls.tsv` (one row per registered call: the site it created or joined, corroborates
   or is context for, or unassigned), `v2_associations.tsv` (every OriDB v2 record once,
   the v2-to-v3 crosswalk) and the calibration (`bin/oridb/calibration.py`: the rule's
   sensitivity on Confirmed sites, its chance rate, and a sweep of the MCM rank cut that
   re-runs the sites to tier stages), writes the ten tables and writes `release.json`
   (`bin/oridb/release.py`).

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

## The v3-first rules and where each lands

The curator's decisions of 9 and 10 December 2026 (the Phase 10 brief), as built in
3.0.0-trial.3:

| decision | where |
|---|---|
| Every MCM call (rank <= 500) and every Ok-seq peak creates or joins a site; MCM calls merge at 1,160 bp with cannot-link constraints from positive assays naming different v2 origins | `sites` (`mcm_loci`, `cannot_link`), reading the registry's `tier_use`, `role`, `rank_max` and windows |
| Each Ok-seq peak goes to its nearest MCM locus only, when peak +/- 1,160 bp overlaps it; otherwise an Ok-seq-only site | `sites.assign_peaks`, `sites.okseq_only` |
| v2 records link inside the interval or within tolerance; one-to-many and many-to-one flagged | `associate_v2.link`, `assign_accessions` |
| One assay record supports one site: the origin it names, otherwise the site it covers most; an unplaced positive makes an assay-only site | `attach_evidence.place`, `assay_only_sites` |
| ARS-negative only when one or several negative fragments span the site | `attach_evidence.union_covers` |
| Confirmed, Likely (MCM + Ok-seq), Dubious (one dataset), the v2-record class | `tier.tier_of`, `tier.meets_likely` |
| Confirmed qualifiers and flags; never demoted | `tier.label` |
| Reuter MCM data, both sets, corroborate only | registry `tier_use` `corroborates` |
| Every call accounted for | `calls.tsv` (`bin/oridb/accounting.py`) |

Each rule has a unit test in `tests/unit/test_v3first.py`.

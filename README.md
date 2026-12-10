# OriDB v3.0 — trial release

`github.com/DNAReplicationLab/oridb-v3`

A rebuild of [oridb.org](http://oridb.org). This repository is the whole of it: the released
data files, the code that generates them from the OriDB v2 dump, and the small
dependency-free PHP application that serves them. Trial site:
[v3.oridb.org](https://v3.oridb.org/).

| | |
|---|---|
| Release | `3.0.0-trial.1` |
| Counts | read them from `public/data/release.json` or the [home page](https://v3.oridb.org/) |
| Runtime | PHP 8.1+ — no database, no Composer; JavaScript only in the optional browser panel |

This README deliberately quotes no record counts: they change with every rebuild, and
copies of them here went stale twice. The pages read every count from
`public/data/release.json`, and a page that hard-codes one fails the test suite.

## What v3 changes

**Every v2 origin is here**, with its accession, its identifiers and its evidence records.
Nothing was dropped and nothing was renumbered.

**The tiers are recomputed, not carried across.** The 2012 tiers were a judgement about the
literature of the time. v3 derives a tier at build time from `evidence_matrix.tsv` — one row
per site per dataset, supporting or not — using genome-wide datasets re-analysed on the
current assemblies. *Confirmed* means an individual experiment is recorded at the site, a positive ARS
assay or a 2D gel. *Likely* means two or more registered datasets detect the site and at
least one of them measures MCM loading (licensing). *Unsupported* means the site does not
meet that test: fewer than two datasets detect it, or those that do include no MCM dataset.
That describes the evidence, not the site. *Not assessed* means no registered dataset covers
the species. A negative ARS assay is a flag, never a tier — it describes the fragment that was
cloned, and a site can hold a positive and a negative result at once. The single statement of
these definitions, for readers, is the site's Guide page; the rule in full is on Methods.

**A few sites are new**: clusters of calls that two or more datasets support, one of them
licensing, matching no site carried from v2. They are listed in `release.json` under
`tiers.novel_sites`. Accessions minted for sites that a later rule no longer creates are
retired, never reused, and recorded in `reference/origin_accessions.tsv`.

**Coordinates are the current assemblies.** *S. cerevisiae* records are lifted from sacCer1
to sacCer3 and checked base for base; *S. pombe* is ASM294v2 already. Every lifted record
keeps its original position and the outcome of that check.

**There is an element layer.** A, B2 and B3 elements, each located in the assembly by its own
stored sequence rather than by the coordinates v2 recorded, and drawn on the origin page. A
elements are scored against a matrix built from the confirmed A elements, and B2 elements
against one built from the B2 calls of Reuter et al. 2024; B3 elements have no matrix.

**Two per-origin values** are published for *S. cerevisiae* origins, a firing efficiency
from Ok-seq and a median replication time from sync-seq. An origin takes the value of the
call that the tier rule assigned to it, and has no value when it was assigned none: one
pairing decides both the tier and the value (`release.json`,
`per_origin_values.assignment_rule`).

**The data are browsable.** `oridb-data-hub` is a UCSC track hub of the genome-wide profiles
behind the calls, with OriDB's own origins, elements and ARS-negative fragments rendered into
it as bigBed, and an origin page can draw that window inline.

## Layout

```
public/           web root — one PHP file per page, plus assets/ and api/
  app/            application code: bootstrap, Data accessor, page templates (HTTP-denied)
  data/           released flat files: the TSVs and release.json (HTTP-denied)
bin/              build and test scripts
reference/        the UCSC liftOver chain, the dataset registry, and curated source tables (see reference/README.md)
docs/             method notes, design notes and deployment notes
build/            generated; not committed
```

## Method notes

How each derived layer was produced, and what it does and does not claim. The site's
Methods page summarises them; where a count in a note differs from the release, the release
is current.

- [`docs/tier-rebuild.md`](docs/tier-rebuild.md) — how every site is placed in a tier:
  the dataset registry, where the Foss rank cut came from, why refutation is a flag, and
  what changing a decision later would cost.
- [`docs/site-definition-and-support.md`](docs/site-definition-and-support.md) — when a
  dataset supports a site: the tolerance and the one-call-one-site rule.
- [`docs/origin_activity_timing.md`](docs/origin_activity_timing.md) — per-origin Ok-seq
  activity and median replication time, and why an empty value is not a zero.
- [`docs/acs-motif.md`](docs/acs-motif.md) and [`docs/b2-motif.md`](docs/b2-motif.md) —
  the ACS and B2 matrices: training sets, windows, scoring.
- [`docs/liachko2013-review.md`](docs/liachko2013-review.md) — Liachko et al. 2013 reviewed
  as a source of evidence: what was incorporated (manual ARS assays, assay strength) and
  what is still to come (ARS-seq, miniARS-seq cores, mutARS-seq).

Design history, kept for the record and not describing the current release:
[`docs/tier-evidence-proposal.md`](docs/tier-evidence-proposal.md) (the superseded tier
proposal), [`docs/origin_page_changes.md`](docs/origin_page_changes.md),
[`docs/origin-page-viewer.md`](docs/origin-page-viewer.md),
[`docs/page-structure.md`](docs/page-structure.md) and the dated reviews.

The pages read the data through `public/app/Data.php`, the one accessor for the flat files.

`app/` and `data/` sit *inside* the web root, each with a deny-all `.htaccess`. That is
deliberate: shared hosts commonly jail PHP to the document root, where files above it do
not merely fail a permission check but do not exist at all. Keeping everything inside the
web root and blocking HTTP access to it works on every host.

## Running it locally

```bash
php -S localhost:8080 -t public
php bin/smoke_test.php      # renders every page, fails on any PHP diagnostic
php bin/build_static.php    # renders the whole site to build/static/ as flat HTML
```

## Tests

CI (`.github/workflows/test.yml`) runs, on every push:

- PHP lint, the smoke test and `php bin/refresh_release_checksums.php --check` on PHP 8.1,
  8.3 and 8.4;
- `pyflakes`, `bin/build_origin_ranks.py --check` and `tests/golden_values.py --pages`;
- `bin/build_all.sh`, then `git diff --exit-code` over `public/data`, `reference` and the
  logos: the committed release must be what the committed inputs build;
- `tests/phase2_regressions.sh`, the scratch-copy cases for the Phase 2 defects.

`tests/golden_values.py` holds values checked by hand in two layers:
`tests/golden/release_stable.json` (assay records, element sequences, every accession ever
published, and invariants such as "one call supports one site") and
`tests/golden/release_pinned.json` (tier counts and twenty origins in full for one named
release, changed only by a reviewed diff; `--write-pinned` rewrites it for review).
`tests/seeded_regressions.py` seeds 35 regressions into scratch copies and reports which
check catches each. The GitHub Pages preview deploys only after the test workflow passes
on `main`.

## Deployment

Putting this repository on GitHub, from a machine with nothing set up yet:
[`docs/github-setup.md`](docs/github-setup.md).

Serving it from the hosting account:
[`docs/deployment-ukhost4u.md`](docs/deployment-ukhost4u.md). In short: a `v3` subdomain
whose document root points at this repository's `public/` directory, kept up to date by
cPanel's Git Version Control. HTTP access to `app/` and `data/` is denied by their own
`.htaccess`, so nothing has to live above the web root.

`build/static/` is a complete no-PHP mirror of the site, suitable for GitHub Pages
while the PHP version is under review. It is produced by the same templates, so the
preview cannot drift from the live site.

## Rebuilding the data

Five steps, in order, then one writer of `release.json`. They take no arguments: every
input is in this repository, so a clean clone rebuilds the release. Each step silently
produces a complete-looking set of files from the wrong input, so run the script rather
than the individual commands:

```bash
pip install -r requirements.txt    # pyliftover, pinned; Python 3.13
bin/build_all.sh
```

The steps write into `build/data`, which starts empty. `bin/write_release.py` then writes
`release.json`, the data checks run against `build/data`, and only then does the release
replace `public/data`, in one move; if the smoke test fails after the move, the previous
release is put back.

The two inputs that used to be paths on the maintainer's laptop are now part of the
repository:

- the OriDB v2 records are [`reference/v2/`](reference/v2/), a frozen 4,049-row extract
  of the eleven v2 tables this pipeline reads, verified against its manifest on every
  run. The 48 MB MySQL dump it came from is held offline and is not part of this
  repository; it is needed only to recreate the extract, with `bin/extract_v2.py`.
- the sacCer1 and sacCer3 chromosome FASTA are fetched from UCSC into
  `reference/genomes/` on first use by `bin/fetch_genomes.py` and checked against
  `reference/genomes.tsv`, which holds the length and sequence md5 of every chromosome.
  They are git-ignored: 24 MB of third-party sequence UCSC already archives.

A rebuild that changes nothing produces files byte-identical to the committed ones, so
`git diff --exit-code public/data` is a real check that the pipeline still reproduces
what is published. That is also why `release.json` carries the committed `RELEASE_DATE`
rather than today's date.

1. `build_from_v2.py` reads the v2 records from the extract, which are sacCer1.
2. `lift_to_saccer3.py` rewrites the cerevisiae coordinates onto sacCer3 using the committed
   UCSC chain and checks every lifted interval base for base against both assemblies,
   recording the outcome per record in `lift_status`. *S. pombe* is
   ASM294v2 already and is passed through untouched. A record the chain cannot map stops
   the build unless it is listed, with a reason, in `reference/lift_exceptions.tsv`.
3. `build_elements.py` locates every element by its stored sequence, derives the motifs
   and scores each record. It reads `origins.tsv` to link elements by position and does
   not write it. A new element's accession is appended to
   `reference/element_accessions.tsv`; commit it with the build. Citations come from v2
   and `reference/pubmed_cache.tsv` only: the build never goes to the network, and a cited
   PMID with no record stops it. Add one with `bin/refresh_pubmed_cache.py PMID`.
4. `build_tiers.py` evaluates every registered dataset against every site, derives the
   tier, and mints the novel sites — those no v2 record covers. It then assigns the
   per-origin activity and replication time and calls `build_origin_ranks.py`, which
   ranks each origin against the others carrying the same measurement; that script also
   runs on its own (`--check` reports stale ranks without writing). The values are
   assigned **here rather than in step 3** because step 3 runs first and would therefore
   annotate only the sites that v2 already held, leaving every minted site with no
   activity and no replication time.
5. `compare_sgd.py` compares the Confirmed cerevisiae intervals with SGD's ARS features
   (`reference/sgd_saccer3_ars_features.bed`, a committed snapshot of UCSC's `sgdOther`) and
   rewrites that known issue with the numbers it measures. It runs last because the
   comparison is over the Confirmed tier, which step 4 decides.

`release.json` is written once, by `bin/write_release.py` at the end of the build. It
records the md5, sha256, size and row count of every released table, the sha256 of every
input the build read (`inputs`) and of the files served beside the release (`site_files`:
the logos, `datahub.json`, `jbrowse.json`, the data licence), and the Python and
pyliftover versions used (`build`). A deposited copy can therefore be proved identical to
the served one. `php bin/refresh_release_checksums.php --check` verifies all of it and
writes nothing. After regenerating `datahub.json` or `jbrowse.json`, refresh that one block
with `python3 bin/write_release.py --site-files`.

The **Data hub** page is built separately, because the hub is a different repository with
its own release cycle:

```bash
php bin/build_datahub.php --hub-root /path/to/oridb-data-hub      # a checkout on disk
php bin/build_datahub.php --hub-url https://dnareplicationlab.github.io/oridb-data-hub/hub.txt
```

That reads the hub's own `hub.txt`, trackDb chain and per-dataset `dataset.json` and
writes `public/data/datahub.json`. The page states nothing about the hub that this file
does not carry, so a track added to the hub appears on the page at the next build and
nothing on the page can contradict what the hub serves.

Two more steps hang off the hub, both of which must be rerun when it changes:

```bash
php bin/build_jbrowse.php --hub-root /path/to/oridb-data-hub   # after build_datahub.php
python3 bin/build_oridb_tracks.py --assembly sacCer3 \
    --chrom-sizes /path/to/oridb-data-hub/sacCer3.chrom.sizes \
    --out /path/to/oridb-data-hub/sacCer3/oridb_v3                # needs bedToBigBed
```

`build_jbrowse.php` turns the hub description into `public/assets/jbrowse.json`, which the
browser panel on an origin page reads: the assemblies, their sequence files, every track,
and which handful to draw by default — the last taken from the hub's own *overview*
section rather than chosen here. How a profile is drawn is also the hub's decision, not
this repository's: `negateValues` turns the y-axis over so an early replication time reads
as a peak, the lower bound of `viewLimits` becomes the floor of that axis so a profile that
never approaches zero is not drawn from zero, and `graphTypeDefault points` turns the fill
off, leaving a trace rather than a block of colour. The upper bound is deliberately left to
autoscale, so a window still fills the panel. The fill is turned off on the XY plot rather
than by selecting JBrowse's `line` rendering, which in 4.3.0 ignores `inverted` and so
draws an upside-down profile against a correctly labelled axis. `build_oridb_tracks.py` goes the other way, rendering
this database's origins, elements and ARS-negative fragments as bigBed **into the hub**,
so the records can be drawn beside the data they were called from. Run it once per
assembly, then regenerate the hub's trackDb with the hub's own `bin/make_trackhub.py`.

The second form reads the **published** hub over HTTPS and needs no second checkout, so it
can run in CI as a staleness check — the same shape of check the hub repository runs on its
own `trackDb.txt`:

```bash
php bin/build_datahub.php --hub-url https://dnareplicationlab.github.io/oridb-data-hub/hub.txt \
  && git diff --exit-code -- public/data/datahub.json
```

Both forms produce the same file: it records no generation time and no source, so a
regenerated copy can be compared byte for byte. The network is
never the default, and a hub that cannot be read fails the build with a message and writes
nothing, so the page can never be served a half-described hub.

## Coordinates

Coordinates are 1-based and fully closed. *S. cerevisiae* records are **sacCer3**, lifted
from the sacCer1 coordinates OriDB v2 stored; *S. pombe* records are **ASM294v2** and need no
lift. Every lifted record keeps its original position in `source_chromosome` /
`source_start` / `source_end` and the result of a sequence check in `lift_status`; the counts
of each outcome are in `release.json` under `lift.record_counts`. Where an interval's length
changed it is the 2003 assembly sequence that was revised rather than the mapping, and those
records are worth a curator review; they are published as a known issue.

Systematic names (`I-1`, `X-212`) are **not** recomputed. They are coordinate-derived labels
from the v2 build that appear in the literature, so they stay fixed, and a name need not match
the lifted midpoint.

## Comments and corrections

The point of a trial release is to be argued with, so the footer of every page points at
[Discussions](https://github.com/DNAReplicationLab/oridb-v3/discussions): a correction to a
record, an argument about a tier, or anything on the site that reads wrongly. A reviewer
needs a free GitHub account and nothing else — no clone, no checkout. Quote the accession
where there is one; the accession is permanent, the URL is not. A thread that turns out to
be a real correction converts to an issue from its own menu. Turning Discussions on is step
11 of [`docs/github-setup.md`](docs/github-setup.md), with the categories the footer assumes.

The questions a curator still has to answer are published as *known issues* on the
site's Release notes page, generated from `release.json`, so they can be checked rather than
taken on trust.

## What is deliberately not here yet

- **Genome-wide data for *S. pombe*.** Every registered dataset covers budding yeast, so
  every fission yeast site that is not Confirmed is *Not assessed*. Adding one fission yeast
  dataset is the change that would move the largest number of records.
- **Any database.** The trial is flat files on purpose: it keeps the release reproducible and
  checksummed while the schema is still moving.
- **Stable URLs.** Accessions are permanent; the paths that serve them are not settled.

## Licence

Code: MIT. Data: CC BY 4.0, with the original publications cited per record.

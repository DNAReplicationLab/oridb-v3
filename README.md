# OriDB v3.0 — trial release

`github.com/DNAReplicationLab/oridb-v3`

A rebuild of [oridb.org](http://oridb.org): the released data files, the code that
generates them from the OriDB v2 records, and the small dependency-free PHP application
that serves them. Trial site: [v3.oridb.org](https://v3.oridb.org/). Runtime: PHP 8.1 or
later, no database, no Composer.

<!-- BEGIN generated:counts -->
Release `3.0.0-trial.3.2`, generated 2026-12-14: 1,682 rows in `origins.tsv` (origins, OriDB v2 records that no origin matches, and *S. pombe* origins), 795 assay records, 1,667 elements and 66 cited publications. 115 origin(s) have no OriDB v2 record; 13 accession(s) have been withdrawn (`retired.tsv`).

| | *Saccharomyces cerevisiae* | *Schizosaccharomyces pombe* |
|---|---:|---:|
| Rows of origins.tsv | 941 | 741 |
| Confirmed | 420 | 48 |
| Likely | 13 | 0 |
| Dubious | 187 | 0 |
| v2 record: not supported by v3 data | 321 | 0 |
| Not assessed | 0 | 693 |

| *S. cerevisiae* row | Confirmed | Likely | Dubious | v2 record: not supported by v3 data |
|---|---:|---:|---:|---:|
| mcm_locus | 360 | 13 | 83 | 0 |
| okseq_only | 7 | 0 | 104 | 0 |
| assay_only | 53 | 0 | 0 | 0 |
| v2_record | 0 | 0 | 0 | 321 |
<!-- END generated:counts -->

The block above, and every other block between `generated` markers in this README and in
`docs/`, is written by `bin/render_docs.py` from `public/data/release.json`; CI fails if
one differs from the release. What changed in each release is in
[`CHANGELOG.md`](CHANGELOG.md).

## What the tiers mean

For readers, the definitions are on the site's [Guide](https://v3.oridb.org/guide.php) and
the rule in full on [Methods](https://v3.oridb.org/methods.php). They are the same text as
here, because both are printed from the release.

<!-- BEGIN generated:tier-definitions -->
- **Confirmed.** An individual experiment is recorded for this origin: a cloned fragment let a plasmid replicate in yeast (an [ARS assay](https://v3.oridb.org/guide.php#g-ars)), or a [2D gel](https://v3.oridb.org/guide.php#g-2d-gel) examined replication intermediates at the chromosomal locus. Each assay record supports one origin.
- **Likely.** No such experiment, but both genome-wide datasets that build origins detect it: [MCM loading (licensing)](https://v3.oridb.org/guide.php#g-licensing) and Ok-seq initiation (firing).
- **Dubious.** No such experiment, and only one of the two genome-wide datasets detects this origin: MCM loading without firing, or firing without an MCM call. This describes the evidence, not the origin: a dormant origin is licensed and rarely fires.
- **v2 record: not supported by v3 data.** An OriDB v2 record that no v3 origin matches. It keeps its accession so that links and citations still resolve; its v2 tier is shown as history. This is not a tier and not a claim that no origin is there: 161 of the 420 Confirmed S. cerevisiae origins (38%) would not meet the test for Likely either.
- **Not assessed.** No genome-wide dataset has yet been scored against origins of this species, so the tiers cannot be applied.

A negative ARS assay is a flag, not a tier: Cloned fragments spanning this whole origin failed to replicate a plasmid (negative ARS assays, one fragment or several together). The flag describes the fragments that were tested and is separate from the tier, so an origin can be Confirmed and flagged at once. A fragment that covers only part of an origin is shown without the flag.
<!-- END generated:tier-definitions -->

## Layout

```
public/           web root: one PHP file per page, plus assets/ and api/
  app/            application code: bootstrap, Data accessor, templates (HTTP-denied)
  data/           released flat files: the TSVs and release.json (HTTP-denied)
bin/              build, release and test scripts
  oridb/          the build: shared library and stages (bin/build.py runs it)
schema/           the schema of every released table (released_tables.json)
reference/        committed inputs: the v2 extract, the chain, the dataset registry and the
                  curated tables (see reference/README.md)
docs/             method and operations notes; docs/history/ holds superseded notes
tests/            golden values and regression cases
build/            generated; not committed
```

`app/` and `data/` sit inside the web root, each with a deny-all `.htaccess`, because shared
hosts commonly jail PHP to the document root.

## Running it locally

```bash
php -S localhost:8080 -t public bin/dev_router.php   # the router keeps app/ and data/ unserved
php bin/smoke_test.php      # renders every page, fails on any PHP diagnostic
```

## Rebuilding the data

```bash
pip install -r requirements.txt    # pinned; Python 3.13
bin/build_all.sh
```

It takes no arguments and needs no network beyond fetching the two assemblies from UCSC on
first use. A rebuild from unchanged inputs is byte-identical to the committed release, which
is what CI checks. What each stage does: [`docs/pipeline.md`](docs/pipeline.md).

## Cutting a release

```bash
bin/release.sh
```

It runs the data build, rebuilds OriDB's tracks in the hub checkout beside this one, prints
the commands that commit the hub, then regenerates `datahub.json` and `jbrowse.json` and
checks that the hub's tracks were built from this release. Before it: change `RELEASE` and
`RELEASE_DATE` in `bin/oridb/release.py` whenever a released table changes (CI enforces
this), set `version` and `date-released` in `CITATION.cff` to match (CI checks it), and add the release to `CHANGELOG.md` with `python3 bin/release_diff.py --git <previous
commit> --markdown`. Details of the hub steps: [`docs/data-hub-build.md`](docs/data-hub-build.md).

## Tests

CI (`.github/workflows/test.yml`) runs on every push: PHP lint, the smoke test and the
checksum verifier on PHP 8.1, 8.3 and 8.4; `pyflakes`; the stored-rank check; golden values;
the documentation check (`bin/render_docs.py --check`); the release-identity rule; a full
rebuild compared with the committed release; every released table against the schema
(`bin/validate_schema.py`, `schema/released_tables.json`, described column by column in
[`docs/data-dictionary.md`](docs/data-dictionary.md)); the licence, source and citation
records (`tests/licences.py`); and the Phase 2 regression cases. The GitHub
Pages preview deploys only after the test workflow passes on `main`.

`tests/golden_values.py` checks values recorded by hand, in two layers:
`tests/golden/release_stable.json` (assay records, element sequences, every accession ever
published, and invariants such as "one call supports one site") and
`tests/golden/release_pinned.json` (tier counts and twenty origins in full, for one named
release, changed only by a reviewed diff). `tests/seeded_regressions.py` seeds 43 regressions
into scratch copies and reports which check catches each.

## Method notes

<!-- BEGIN generated:method-notes -->
- [`docs/acs-motif.md`](docs/acs-motif.md): The OriDB ACS motif.
- [`docs/b2-motif.md`](docs/b2-motif.md): The OriDB B2 motif.
- [`docs/data-dictionary.md`](docs/data-dictionary.md): Data dictionary: the released tables.
- [`docs/data-hub-build.md`](docs/data-hub-build.md): The Data hub page, the browser panel and OriDB's own tracks in the hub.
- [`docs/deployment-ukhost4u.md`](docs/deployment-ukhost4u.md): Deploying the trial to the existing UKhost4U account.
- [`docs/github-setup.md`](docs/github-setup.md): Getting the trial repository onto GitHub.
- [`docs/pipeline.md`](docs/pipeline.md): The data build, stage by stage.
- [`docs/tier-rebuild.md`](docs/tier-rebuild.md): Rebuilding the origin tiers.
- [`docs/history/`](docs/history/): superseded proposals, reviews and decision logs, kept as a record and not maintained.
<!-- END generated:method-notes -->

## Data sources

<!-- BEGIN generated:data-sources -->
| source | contributes | records | PMID |
|---|---|---:|---|
| `OriDB v2: Alvino2007_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 275 | 17636020 |
| `OriDB v2: Crabbe2010_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 494 | 20972444 |
| `OriDB v2: Eaton2010_ACS` | predicted A elements | 253 | 20351051 |
| `OriDB v2: Feng2006_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 353 | 16429127 |
| `OriDB v2: Feng2006_sp_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 366 | 16429127 |
| `OriDB v2: Hayashi2007_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 459 | 17304213 |
| `OriDB v2: Heichinger2006_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 401 | 17053780 |
| `OriDB v2: Muller2010_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 398 | 20595233 |
| `OriDB v2: Nieduszynski2006_ACS` | predicted A elements | 196 | 16847347 |
| `OriDB v2: Raghu2001_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 332 | 11588253 |
| `OriDB v2: Segurado2003_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 387 | 14566325 |
| `OriDB v2: Shor2009_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 541 | 19997491 |
| `OriDB v2: Szilard2010_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 434 | 20139982 |
| `OriDB v2: Wyrick2001_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 416 | 11743203 |
| `OriDB v2: Xu2006_ACS` | predicted A elements | 505 | 17067396 |
| `OriDB v2: Xu2006_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 529 | 17067396 |
| `OriDB v2: Yabuki2002_ori` | origin calls of a genome-wide study (linked by overlap, v2_sources.tsv) | 276 | 12167157 |
| `OriDB v2: local_pubmed` | citation records | 714 | - |
| `OriDB v2: sc_2D_gel` | 2D gel records (S. cerevisiae) | 49 | - |
| `OriDB v2: sc_cloned_no_ori` | negative ARS (plasmid) assays | 225 | - |
| `OriDB v2: sc_cloned_ori` | positive ARS (plasmid) assays | 421 | - |
| `OriDB v2: sc_confirmed_ACS` | experimentally defined A elements | 68 | - |
| `OriDB v2: sc_ori` | S. cerevisiae origin list | 829 | - |
| `OriDB v2: sc_ori_studies` | registry of genome-wide studies | 12 | - |
| `OriDB v2: sp_2D_gel` | 2D gel records (S. pombe) | 48 | - |
| `OriDB v2: sp_ori` | S. pombe origin list | 741 | - |
| `OriDB v2: sp_ori_studies` | registry of genome-wide studies | 6 | - |
| `curated_ars_assays.tsv` | ARS assays published since OriDB v2 | 160 | 23241746 |
| `ars_assay_strength.tsv` | assay strength for v2 records | 42 | 17067396 |
| `assay_citations.tsv` | citations for v2 assay records stored without one | 10 | - |
| `retired_v2_sites.tsv` | v2 origins withdrawn, and merged into | 1 | - |
| `origin_accessions.tsv` | accessions of origins with no v2 record | 125 | - |
| `retirement_releases.tsv` | the release that first withdrew each accession the build retires by rule | 6 | - |
| `reuter2024_A_elements.tsv` | predicted A elements | 332 | 39181881 |
| `reuter2024_B2_elements.tsv` | predicted B2 elements | 303 | 39181881 |
| `literature_B_elements.tsv` | B elements defined by mutation | 10 | - |
| `pubmed_cache.tsv` | citation records not held by v2 | 34 | - |
| `sgd_saccer3_ars_features.bed` | SGD ARS features, for comparison only | 389 | - |
| `dataset foss2024_mcm` | licensing calls, counted towards the tier | 500 | 38315095 |
| `dataset mcguffee2013_okseq` | firing calls, counted towards the tier | 383 | 23562327 |
| `dataset reuter2024_mcm` | licensing calls, recorded but not counted towards the tier | 308 | 39181881 |
| `dataset reuter2024_orc_nonorigin` | orc-without-mcm calls, recorded but not counted towards the tier | 242 | 39181881 |
| `dataset muller2014_trep` | timing calls, recorded but not counted towards the tier | 212 | 24089142 |
| `dataset reuter2024_chexmix_mcm4` | licensing calls, recorded but not counted towards the tier | 350 | 39181881 |
| `UCSC chain sacCer1 to sacCer3` | lift of S. cerevisiae coordinates | - | - |
<!-- END generated:data-sources -->

## Deployment

Putting the repository on GitHub: [`docs/github-setup.md`](docs/github-setup.md). Serving it
from the hosting account: [`docs/deployment-ukhost4u.md`](docs/deployment-ukhost4u.md).
`php bin/build_static.php` renders a no-PHP mirror into `build/static/` for GitHub Pages.

## Comments and corrections

Post corrections and arguments about tiers in
[Discussions](https://github.com/DNAReplicationLab/oridb-v3/discussions), quoting the
accession: the accession is permanent, the URL is not. A withdrawn accession is never
reused; its page answers 410 Gone with the reason. The questions a curator still has to
answer are the *known issues* on the site's Release notes page.

## Licence

- **Code:** MIT.
- **OriDB's own curation** (the released tables as compiled by OriDB, accessions, tiers,
  flags, the OriDB reference tables and the documentation): CC BY 4.0.
- **Third-party material keeps its source's terms.** Every file in `reference/` has a row
  in [`reference/LICENCES.md`](reference/LICENCES.md) with its source, the source's licence
  (or "not stated") and a URL; CI fails on a file without one. The UCSC liftOver chain is
  free for non-commercial use only, and its README travels with it. The vendored JBrowse
  bundle is MIT, with its notices and source record in `public/assets/vendor/`. Records
  derived from third-party publications (for example the ARS assay results transcribed
  from Liachko et al. 2013, CC BY-NC 3.0) remain subject to their source's terms; each
  record cites its source.

The full statement is [`LICENSE`](LICENSE). To cite OriDB, see
[`CITATION.cff`](CITATION.cff) or the site's How to cite page (`public/cite.php`): both
OriDB papers, the release identifier, and the studies behind the records you use.

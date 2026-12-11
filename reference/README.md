# Reference files

Everything under `reference/` is a committed input of the build, apart from the Markdown
documentation, and every file is described below. The build reads these files and **never writes any of them** (code review
P8): the only commands that change a file here are `bin/freeze_accessions.py` (the two
accession maps), `bin/update_calls_manifest.py` (the call-set checksums),
`bin/refresh_pubmed_cache.py` (the citation cache) and `bin/extract_v2.py` (the v2
extract), and each change is a diff a curator reviews. `reference/genomes/` is the one
exception, and it is not committed: a download cache, verified on every build. The sha256
of every input file is recorded in `release.json` (`inputs`).

`sacCer1ToSacCer3.over.chain.gz`
: UCSC liftOver chain, sacCer1 (SGD Oct 2003) to sacCer3 (SGD R64, Apr 2011).
  Source: <https://hgdownload.soe.ucsc.edu/goldenPath/sacCer1/liftOver/sacCer1ToSacCer3.over.chain.gz>
  MD5 `c3aa03bde2422b6c083f478ac42d4cdc`. Committed so that the lift (`bin/oridb/lift.py`) is reproducible offline.

`sacCer1ToSacCer3.over.chain.README.md`
: UCSC's README for its chain files, unmodified. The chain file is free for non-commercial
  use only, and UCSC requires this README to be redistributed in the same directory. Saved
  with a `.md` name so that it is documentation, not a build input.

The chain declares sacCer1 chromosomes as `chr1`..`chr16` and sacCer3 as `chrI`..`chrXVI`.
Both naming schemes are UCSC's own for those assemblies; the change of convention between
the two builds is why the released data records `source_chromosome` separately.

`v2/`
: A frozen extract of the eleven OriDB v2 tables the pipeline reads — 4,049 rows, about
  300 KB — with a manifest the build verifies on every run. This is what makes the
  repository self-contained: the 48 MB v2 MySQL dump is held offline and is not part of
  this repository; it is needed only to recreate the extract, with `bin/extract_v2.py`.
  Immutable; a correction to a v2 record belongs in an overlay table such as
  `curated_ars_assays.tsv`, not in these files. See `v2/README.md`.

`genomes.tsv`
: The length and the md5 of the UPPERCASED, newline-stripped sequence of every chromosome
  of sacCer1 and sacCer3 — that is, of exactly the string the build reads. The assemblies
  themselves are not committed: `bin/fetch_genomes.py` downloads them from UCSC bigZips
  into `genomes/` (git-ignored) on first use and checks them against this file, and
  `--check` verifies what is already on disk without downloading. Verifying the sequence
  rather than the archive is deliberate — it is indifferent to how UCSC packs the files
  and to soft-masking, and it still catches a truncated download, a wrong assembly or a
  chromosome silently swapped. The sacCer1 md5s were taken from the copy shipped in the
  OriDB v2 archive (`cerevisiae/fasta/chr*.fa`), which matches the chain's declared source
  lengths on all 16 nuclear chromosomes.

`curated_ars_assays.tsv`
: Individual ARS assays published after the OriDB v2 dump closed, one row per fragment
  tested, on the assembly they were published on (sacCer1). Read by the build's `attach_evidence` stage
  and attached to sites as the v2 records are. Columns: `source` and `source_id` (the study
  table and its row, which together name the record), `pmid`, `assembly`, `chromosome`,
  `start`, `end`, `result` (positive or negative), `strength` (strong, weak, very weak, or
  blank), `reported_as` (the study's own wording), `site` (optional accession the row is
  assigned to, overriding overlap), `hold` (`yes` keeps the row out of the release) and
  `note` (the reason for either). First source: `Liachko2013_S3`, the 160 manual assays in
  Supplemental Table 3 of Liachko et al. 2013 (PMID 23241746), in table order. See
  `docs/history/liachko2013-review.md`.

`ars_assay_strength.tsv`
: The grade a publication reported for an ARS assay that OriDB v2 stored only as "+".
  Keyed by the v2 table and row id; the position and PMID are repeated so the build can
  refuse an annotation that no longer matches its record. Current content: 42 records from
  Additional file 10 of Xu et al. 2006 (PMID 17067396), where "+" is stored as `strong`.

`assay_citations.tsv`
: A PubMed ID for an OriDB v2 assay record that v2 stored without one (Phase 9, site
  review R032). Keyed by the v2 table and row id (`source_table`, `source_id`), with `pmid`,
  the record's `assembly`, `chromosome`, `start` and `end` repeated so the build can refuse
  a row that no longer matches its record, the `citation` in words, the `basis` for it and
  when it was `checked`. It may only fill an empty citation: a row for a record that v2
  already cites, or that matches no uncited record, stops the build. Current content: 10
  `sc_cloned_ori` records (ARS301, ARS302, ARS303, ARS320, ARS416/ARS1, ARS502, ARS503,
  ARS519, ARS521, ARS523).

`pubmed_cache.tsv`
: Citation records keyed by PMID, read by the build's `release` stage, doing two jobs. A row with
  every field **stands in** for a study v2 never held, because v2's cached PubMed table stops
  in 2012. A row carrying only a `doi` **supplements** the v2 record, filling that one field
  and leaving the rest alone — v2 stored no DOI for the pre-2002 literature, where the
  journals have since registered one. The build only ever fills an empty field; the cache
  never overwrites v2. The `source` column says where each row came from and how it was
  checked, so an added citation can be audited rather than trusted. Current content: 7 full
  records and 27 DOI-only rows. The build never writes
  this file and never goes to the network: a cited PMID that neither v2 nor this cache holds
  stops the build with a message naming it. Add it with `bin/refresh_pubmed_cache.py PMID`,
  which fetches only PMIDs not already here, keeps every column including `source`, and
  leaves existing rows alone; check the new row and commit it.

`lift_exceptions.tsv`
: Records allowed to come out of the lift (`bin/oridb/lift.py`) with `lift_status` `unmapped`,
  that is, with an endpoint the sacCer1-to-sacCer3 chain cannot map. Such a record keeps its
  sacCer1 coordinates, and `evidence.tsv` has no assembly column to show it, so an unlisted
  unmapped record stops the lift before anything is written. Columns: `file` (`origins.tsv`,
  `evidence.tsv` or `refuted_fragments.tsv`), `record` (the accession; for `evidence.tsv`,
  `source_table:source_id`; for `refuted_fragments.tsv`, the `fragment_id`) and `reason`
  (required). A listed record that maps is also an error, so the table cannot go stale.
  Current content: none (header only); no v2 or curated record is unmapped.

`origin_accessions.tsv`
: The frozen accession of every site that has no v2 record, read by the build's `sites`
  stage. When the build mints a site it stops before publishing and lists the new
  accession; `bin/freeze_accessions.py` adds the row (stamped with the release identifier)
  for review. A row is never rewritten; a withdrawn site is marked in
  `retired_in` and `retired_because`, and `merged_into` names the site it was merged into
  where there is one, so its number is never issued again.

`retirement_releases.tsv`
: The release that first withdrew each accession that the build retires by rule: a v2
  record merged into another origin by the many-to-one rule, and a frozen accession of a
  site with no v2 record that no origin claims any more (merged into the origin that now
  holds its call, or withdrawn). Columns `accession` and `retired_in`. The build computes
  these retirements afresh each time and takes `retired_in` from here, so a later release
  does not restamp them; a new one stops the build until `bin/freeze_accessions.py` adds
  its row (stamped with the release identifier) for review. A row is never removed: an
  accession that is no longer retired (ODB-SC-0347, withdrawn in 3.0.0-trial.3 and a
  v2-record row again since 3.0.0-trial.3.1) keeps its row as the record of when it was
  first withdrawn.

`retired_v2_sites.tsv`
: OriDB v2 origins withdrawn since publication: `accession`, `legacy_id` (checked against
  the extract), `retired_in`, `reason` and `merged_into` (required). The overlay through
  which a v2 site is withdrawn without editing the frozen extract. the build's `sites` stage
  drops the site after accessions are minted, so nothing is renumbered, and checks that
  every record naming the merged-into site is attached to it. Withdrawn accessions of both
  kinds are published in `public/data/retired.tsv`. Current content: ODB-SC-0088, merged
  into ODB-SC-0089 (ARS302).

`element_accessions.tsv`
: The frozen `ODB-EL` accession of every element, keyed by `source_table` and `source_id`.
  The `elements` stage issues a new element the next number above the highest here, so
  adding a source never renumbers a published element; the build then stops before
  publishing, and `bin/freeze_accessions.py` appends the row (CRLF line endings, as the
  file has always had). Commit the new rows with the build that issued them.

`sgd_saccer3_ars_features.bed`
: The SGD replication-origin annotation OriDB's intervals are compared against, extracted
  from UCSC's `sgdOther` table for sacCer3 by taking every feature whose name begins with
  `ARS` (389 of them, retrieved 2026-11-22). Committed so that the `tier` stage's SGD comparison is
  reproducible offline; refresh it from UCSC when SGD's annotation changes. BED, so 0-based
  half-open, where the released tables are 1-based and fully closed.

`datasets.tsv`
: The dataset registry: one row per genome-wide call set scored against the sites. Read by
  the build (`bin/oridb/registry.py`, which checks the columns and their values) and carried
  into `release.json` (`tiers.datasets`), from which every page names and cites a dataset.
  Columns:
  - `dataset_id`: the identifier used in `evidence_matrix.tsv`.
  - `status`: `active` (used by this release) or `pending` (committed and verified, kept out
    of every released file until a later release; its calls live in `calls/pending/`).
  - `species`; `role` (`licensing`, `firing`, `timing` or `negative`); `measures` (the value
    the evidence matrix publishes in its `measures` column).
  - `tier_use`: `counts` (counts towards the tier and may create a site), `corroborates`
    (shown, never counted, never creates or promotes a site) or `context` (recorded in the
    matrix, excluded from the tier). The matrix's `counts_towards_tier` is derived from it.
  - `independent_of_oridb`: `no` where the call set was made at, or indexed on, the OriDB
    origin list, so that it cannot be independent evidence for it (the Reuter 2024 tables).
  - `label` (what a page calls the dataset), `study_pmid`, `citation`, `doi`, `archive`
    (GEO series, `;`-separated).
  - `calls_file` (under `calls/`), `calls_filter` (`column=value`), `anchor` (`thickStart`
    or `midpoint`), `support_window_bp`, `rank_max` (blank for none): how the calls are
    selected and measured. See `docs/tier-rebuild.md`.
  - `value_key` (`okseq` or `replication_time` for the two datasets that supply
    per-origin values), `title`, `hub_dataset`, `hub_track`, `call_definition`: what the
    release says about a value dataset.
  - `coverage_note`: what absence of a call means for this dataset; `note`: why it is
    registered as it is, including curator rulings and when they take effect.

`species.tsv`
: One row per species: `species`, `code` (as in v2's table names), `short_name`,
  `assembly` (the current assembly of every released interval), `v2_assembly` (the assembly
  OriDB v2 published), `accession_prefix`, `sequence_naming`, `ucsc_db`, and the species'
  own genome-browser link (`browser_label`, `browser_url` with `{assembly}` and `{position}`
  placeholders, and `browser_when`: `always`, or `no-hub` for a species the OriDB hub
  covers). Carried into `release.json` (`species`), from which pages build browser links.

`calls/`
: The call sets the registry names, and `study_resolution.csv`, the measured positional
  error of each origin-mapping study from which the support windows are taken. Verified on
  every build against `calls/manifest.json`, which records each file's sha256, size, row
  count, source and derivation; `calls/derive/` holds the code that derives a call set from
  its public deposit where it is committed here. See `calls/README.md`.

`reuter2024_A_elements.tsv`
: Predicted A elements of Reuter et al. 2024 (PMID 39181881), one row per element at the
  origins the paper analysed, sacCer3, with the authors' sequence and motif call. Read by
  the `elements` stage, which locates each element by its sequence and rescores it against
  OriDB's own ACS matrix.

`reuter2024_B2_elements.tsv`
: Predicted B2 elements of Reuter et al. 2024: the published 1-based inclusive interval
  (`published_start`, `published_end`), read by the `elements` stage as 32 bp anchored on
  `published_end` (see `docs/b2-motif.md`).

`literature_B_elements.tsv`
: B elements defined by mutation in the primary literature, one row per element with its
  study (`study_pmid`), a stable `source_id`, and the published sacCer3 interval and
  sequence. Read by the `elements` stage; a functionally defined element takes no motif
  window.

`LICENCES.md`
: The source and licence of every file in this directory and below (H1). A file added here
  needs a row there, or CI (`tests/licences.py`) fails.

`genomes/` (not committed)
: The two assemblies, downloaded by `bin/fetch_genomes.py` from UCSC on first use and
  verified against `genomes.tsv`. Git-ignored.

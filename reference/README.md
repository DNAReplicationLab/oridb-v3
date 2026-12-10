# Reference files

`sacCer1ToSacCer3.over.chain.gz`
: UCSC liftOver chain, sacCer1 (SGD Oct 2003) to sacCer3 (SGD R64, Apr 2011).
  Source: <https://hgdownload.soe.ucsc.edu/goldenPath/sacCer1/liftOver/sacCer1ToSacCer3.over.chain.gz>
  MD5 `c3aa03bde2422b6c083f478ac42d4cdc`. Committed so that the lift (`bin/oridb/lift.py`) is reproducible offline.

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

`pubmed_cache.tsv`
: Citation records keyed by PMID, read by the build's `release` stage, doing two jobs. A row with
  every field **stands in** for a study v2 never held, because v2's cached PubMed table stops
  in 2012. A row carrying only a `doi` **supplements** the v2 record, filling that one field
  and leaving the rest alone — v2 stored no DOI for the pre-2002 literature, where the
  journals have since registered one. The build only ever fills an empty field; the cache
  never overwrites v2. The `source` column says where each row came from and how it was
  checked, so an added citation can be audited rather than trusted. Current content: 6 full
  records and 26 DOI-only rows. The build never writes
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
: The frozen accession of every site that has no v2 record, read by the build's `sites` stage
  when it first mints one. A row is never rewritten; a withdrawn site is marked in
  `retired_in` and `retired_because`, and `merged_into` names the site it was merged into
  where there is one, so its number is never issued again.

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
  The `elements` stage issues a new element the next number above the highest here and
  appends the row (CRLF line endings, as the file has always had), so adding a source never
  renumbers a published element. Commit the new rows with the build that issued them.

`sgd_saccer3_ars_features.bed`
: The SGD replication-origin annotation OriDB's intervals are compared against, extracted
  from UCSC's `sgdOther` table for sacCer3 by taking every feature whose name begins with
  `ARS` (389 of them, retrieved 2026-11-22). Committed so that the `tier` stage's SGD comparison is
  reproducible offline; refresh it from UCSC when SGD's annotation changes. BED, so 0-based
  half-open, where the released tables are 1-based and fully closed.

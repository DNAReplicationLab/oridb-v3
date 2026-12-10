# Changelog

Every change to released data gets a new release identifier (CI enforces this:
`tests/release_identity.py`), and every release is listed here with the size of each change.
Table counts are produced by `python3 bin/release_diff.py --git <previous> --markdown`, which
compares rows by key; "changed" means the key is in both releases and a value differs.

## Unreleased

- **Licence caveat (interim).** The footer, the Downloads page and the README now say that
  records derived from third-party publications (for example the ARS assay results
  transcribed from Liachko et al. 2013) remain subject to their source's terms, and that
  each record cites its source. `public/data/LICENSE` gains the same caveat with the next
  release, 3.0.0-trial.3: it is a released file, and this change is not worth an
  identifier of its own. The question of the Liachko rows' licence (CD8) is still open.

## 3.0.0-trial.2.1 (2026-12-10)

No released table changed: all eight tables are byte-identical to 3.0.0-trial.2, and so
are every tier, accession, coordinate and value. Only `release.json` changed, because it
records where the build's inputs are and what the registry says about each dataset. Under
the identity rule that is a change to a released file, so it takes a new identifier
(implementation plan, Phase 5).

| File | Change |
|---|---|
| eight tables | none (byte-identical) |
| `release.json` | `release` and `generated`; `inputs`: the four call sets and `study_resolution.csv` listed under `reference/calls/` instead of `docs/` (same sha256), plus `reference/calls/manifest.json` and `reference/species.tsv`, and the new sha256 of `reference/datasets.tsv`; `data_sources` and `per_origin_values.datasets.*.calls` give the new paths; `tiers.datasets` gains `role`, `tier_use`, `independent_of_oridb`, `label`, `citation` and `coverage_note`; `per_origin_values.datasets.*` gains `registry_dataset`; new `species` block; three sentences name the new paths or the build stage instead of a deleted script; `site_files` for the regenerated `datahub.json` and `jbrowse.json` |
| `datahub.json`, `jbrowse.json` | the hub's OriDB track titles name 3.0.0-trial.2.1 |

- **Inputs (code review C2, D3, P8; site review R130).** The call sets moved from `docs/`
  to `reference/calls/`, verified on every build against a manifest that records each
  file's source and derivation. The Foss 2024 call set is now derived by committed code
  (`reference/calls/derive/foss2024_mcm.py`) from the GEO deposit, byte for byte. No build
  step writes into `reference/`: `bin/freeze_accessions.py` freezes new accessions for
  review. Every `reference/` file is documented.
- **Registry (C3).** `reference/datasets.tsv` gains a role, a tier use (`counts`,
  `corroborates`, `context`), independence of the OriDB list, a label, a citation and a
  coverage note; `reference/species.tsv` carries each species' assembly, accession prefix
  and browser link. Pages read these from `release.json`, not from literals.
- **Reuter 2024 (curator ruling, 10 December 2026).** Reuter's MCM data are to be
  corroboration only, and Foss plus Reuter must never create or promote a site. Applying
  that changes tiers, so it takes effect with 3.0.0-trial.3; the registry records the
  ruling now. The filtered Reuter ChExMix Mcm4 set (350 loci) is registered as `pending`,
  corroboration only, and kept out of every released file until then.

## 3.0.0-trial.2 (2026-12-09)

Corrections from the November 2026 code and site reviews, and two curator rulings of
9 December 2026. No tier rule and no site rule changed; those wait for the v3-first rebuild
(3.0.0-trial.3).

| Table | Rows before | Rows after | Added | Removed | Changed | Columns changed (rows) |
|---|---:|---:|---:|---:|---:|---|
| `origins.tsv` | 1,572 | 1,570 | 0 | 2 | 298 | okseq_activity_rank_of (290), okseq_activity_percentile (36), okseq_activity_rank (31), lift_status (10) |
| `evidence.tsv` | 822 | 815 | 0 | 7 | 19 | detail (11), lift_status (8); new column `result` (all 815 rows) |
| `studies.tsv` | 63 | 63 | 0 | 0 | 28 | first_author (28) |
| `refuted_fragments.tsv` | 296 | 296 | 0 | 0 | 224 | other_names (224), lift_status (5) |
| `retired.tsv` | (new) | 10 | 10 | 0 | 0 | new file: accession, retired_in, reason, merged_into |
| `v2_sources.tsv` | 3,934 | 3,927 | 0 | 7 | 491 | measured_resolution_bp (491) |
| `elements.tsv` | 1,667 | 1,667 | 0 | 0 | 3 | origin_accession (3), relation (1) |
| `evidence_matrix.tsv` | 4,155 | 4,145 | 0 | 10 | 1,298 | distance_bp (1,298) |

Sizes in bytes: origins.tsv 302,345 to 301,923; evidence.tsv 106,675 to 113,124;
studies.tsv 10,678 to 10,549; refuted_fragments.tsv 39,701 to 38,800; retired.tsv new,
1,534; v2_sources.tsv 530,953 to 529,022; elements.tsv 436,158 to 436,146;
evidence_matrix.tsv 350,509 to 349,647. release.json 32,995 to 51,626 (new format and
blocks, below).

Tier counts: *S. cerevisiae* Confirmed 424 to 423, Likely 17 to 16, Unsupported 390
unchanged; *S. pombe* unchanged (48 Confirmed, 693 Not assessed).

**Withdrawn accessions (code review P4, site review R059).** `retired.tsv` lists every
accession published and withdrawn, and `origin.php` answers 410 Gone for each, with the
reason and a link to the site it was merged into.

- ODB-SC-0831 is retired, merged into ODB-SC-0123 (ARS405), by curator ruling. A call now
  mints a site only if it lies outside the support limit of every existing site (code
  review L2, step 1); on its own that change altered no table, and with 0831 retired no
  site is minted in its place (under the old rule it came back as ODB-SC-0840). Its removal
  takes its Ok-seq value out of the efficiency ranking, so 290 origins' `okseq_activity_rank_of`
  goes from 291 to 290, 31 ranks below it move up by one and 36 percentiles move by one
  point. That is the whole of the origins.tsv rank change. Its 5 matrix rows go.
- ODB-SC-0088 is retired, merged into ODB-SC-0089 (ARS302), by curator ruling: a 3,552 bp
  v2 record containing the 276 bp ARS302 interval. Withdrawn through
  `reference/retired_v2_sites.tsv`; the frozen v2 extract is untouched. Its 7 evidence rows
  go, and none is lost: sc_cloned_ori:53 and :419 (named ARS302), :420 (ARS303) and
  Liachko2013_S3:029 were already attached to ODB-SC-0089; sc_cloned_ori:52 and :418
  (ARS301) remain on ODB-SC-0087; the negative sc_cloned_no_ori:50 overlaps no other site
  and stays in refuted_fragments.tsv, now at no site. Elements ODB-EL-0101 and ODB-EL-1084
  are now linked to ODB-SC-0089 (contained); ODB-EL-0100 (chrIII:13,956-13,988) lies in no
  remaining origin and is unlinked. Its 7 v2_sources rows and 5 matrix rows go; it held no
  call and carried no value, so no other origin's support changed.
- The eight accessions withdrawn in the trial's first build (ODB-SC-0830, 0832 to 0836,
  0838, 0839) are listed with their reasons.

**2D gel records (curator ruling).** `evidence.tsv` gains a `result` column: `positive`
for every ARS-assay positive and every 2D gel record, `negative` for negative ARS assays.
The v2 2D gel table records only loci that showed chromosomal origin activity, so every
gel is a positive result; no efficiency was recorded and none is shown.

**Midpoint anchors are 1-based (P9).** Datasets anchored on the middle of a BED interval
measured from a 0-based midpoint. 1,298 matrix distances move by 1 bp (Reuter 2024 MCM
829, Reuter 2024 ORC-without-MCM 469); no support, call or held-by changed, and no tier or
value moved. The Müller 2014 timing distances are unchanged because every peak's
interval gives the same midpoint either way.

**Lift status read from the chain (rest of P10).** 23 records that had the same length in
both assemblies but contain an insertion and a deletion that cancel out are now
`compensating-indels` rather than `same-length-mismatch`: 10 origins, 8 evidence rows,
5 fragments. The known issue now lists origins and fragment records separately. The stale
md5 of refuted_fragments.tsv is fixed where it arose (Phase 3).

**NULL is empty (P11).** 11 evidence `detail` fields and 224 fragment `other_names` that
read `NULL` are empty (3 more NULL details belonged to ODB-SC-0088's withdrawn rows).

**Provenance (P12).** `measured_resolution_bp` for Crabbe 2010 (491 rows of v2_sources.tsv)
is empty: its calls were curated onto the OriDB list, so its distance to that list cannot
measure resolution (the 64 bp published before was not a measurement).
`provenance.source_tables` lists all 27 v2 tables read, not 7, and release.json gains a
generated `data_sources` table (site review R067), printed on Methods and in the README.

**Author names (R103).** `first_author` takes one form, "Surname, I N", with diacritics
kept: 28 rows change (for example "McGuffee SR" to "McGuffee, S R", "Liachko, Ivan" to
"Liachko, I").

**Ok-seq call widths (curator ruling).** `reference/calls/mcguffee2013_okseq_initiation_sites.bed`,
an input, now gives each initiation zone's width at half the derivative peak's height
rather than at half its prominence: 376 of 383 intervals change, median width 6,250 bp
to 4,750 bp. Peak positions (thickStart), identifiers and values are unchanged, so no
tier, value or distance in the release moved. The hub's copy changed with it.

**release.json.** One writer (`bin/write_release.py`) and one format; sha256, size and rows
for each table; checksums of inputs and served site files; the build environment; the
tier definitions, the tier rule, the support rule and the ARS-negative definition, which
the pages and documents print; `retired` and `retired_v2_sites`; `data_sources`.

**Not data, for the record.** P13 and P14 (dead code, silent skips, cluster span, clipping
to the chromosome) change no released byte. Documents were reorganised: superseded notes
are in `docs/history/`, and every count and rule in the README and the method notes is
generated.

## 3.0.0-trial.1 (2026-11-28)

The first trial release. The identifier also named an earlier build of 21 November 2026
(1,580 origins), which is why identifiers are now checked.

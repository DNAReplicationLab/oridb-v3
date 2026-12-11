# Changelog

Every change to released data gets a new release identifier (CI enforces this:
`tests/release_identity.py`), and every release is listed here with the size of each change.
Table counts are produced by `python3 bin/release_diff.py --git <previous> --markdown`, which
compares rows by key; "changed" means the key is in both releases and a value differs.

## 3.0.0-trial.3.1 (2026-12-11)

**Origins are defined by their assays first, and every point call has a functional
interval** (curator decisions of 11 December 2026). **`start` and `end` in `origins.tsv`
now mean the origin's functional interval**, not the span of its calls: in 3.0.0-trial.3
an origin placed by a single Foss 2024 MCM call had start = end (414 *S. cerevisiae*
origins were 1 bp wide); none does now. Two new columns say how each row was set:
`interval_basis` (`ars_fragment`, `2d_gel_fragment`, `mcm_call_pm`, `okseq_peak_pm`,
`v2_interval`) and `position_basis` (`mcm_call`, `okseq_peak`, `interval_midpoint`,
`v2_interval_midpoint`). *S. pombe* is unchanged apart from the two new columns
(`v2_interval`, `v2_interval_midpoint` on every row).

| File | Rows before | Rows after | Added | Removed | Changed | Columns changed (rows) |
|---|---:|---:|---:|---:|---:|---|
| `origins.tsv` | 1,678 | 1,677 | 2 | 3 | 462 | end (458), start (457), position (47), okseq_distance_bp (39), replication_time_distance_bp (24), n_support (7), support_kinds (7), confirmed_qualifier (5), flags (5), Ok-seq values, calls and ranks (5), ars_negative and ars_negative_fragments (4), site_basis (3), evidence (2), timing values, calls and ranks (2), lift_status and source_* (1), status (1); new columns `interval_basis`, `position_basis` |
| `evidence.tsv` | 796 | 799 | 7 | 4 | 2 | detail (2) |
| `studies.tsv` | 66 | 66 | 0 | 0 | 0 | byte-identical |
| `refuted_fragments.tsv` | 296 | 296 | 0 | 0 | 0 | byte-identical |
| `retired.tsv` | 13 | 15 | 3 | 1 | 0 | - |
| `v2_sources.tsv` | 3,913 | 3,918 | 5 | 0 | 0 | - |
| `elements.tsv` | 1,667 | 1,667 | 0 | 0 | 5 | origin_accessions (5), origin_accession (2), relation (2) |
| `evidence_matrix.tsv` | 5,622 | 5,616 | 12 | 18 | 297 | distance_bp (283), supported (16), held_by (9), call (2) |
| `calls.tsv` | 1,995 | 1,995 | 0 | 0 | | assignment, site and distance follow the new origins |
| `v2_associations.tsv` | 1,570 | 1,570 | 0 | 0 | | outcome, link and relation follow the new origins |
| `release.json` | | | | | | `tiers` (steps, rule text, `site_construction.parameters`, `interval_basis`, `position_basis`, `counts_by_interval_basis`), `calibration` (sweep columns renamed: assay-defined, MCM and Ok-seq-only origins; `v2_records_merged` and `carried_from_v2.n_merged_into_a_v3_site` count v2 records only), counts, `data_sources`, `inputs` |

**The rules** (parameters in `bin/oridb/release.py` `SITE_PARAMETERS`, recorded in
`release.json` `tiers.site_construction.parameters`):

- **Assay-defined origins.** Positive plasmid ARS assays (OriDB v2 `sc_cloned_ori`, and
  the manual assays of Liachko et al. 2013 Table S3, source `Liachko2013_S3`; these are
  individual plasmid assays, not high-throughput ARS-seq) and positive 2D gels define
  origins, at every strength grade. Records naming one v2 record are one origin (a record
  with no name names the v2 record it overlaps most, as in trial.3). The interval is the
  smallest positive ARS fragment (419 origins) or, with no ARS record, the smallest 2D-gel
  fragment (ODB-SC-0108, ARS314.5, 3,659 bp). The fragment wins over the calls: a joined
  call never widens it. The position is the best-ranked Foss call when it lies inside the
  fragment (319), and otherwise the fragment's midpoint (101; for 41 of them the best
  call lies outside the fragment). High-throughput ARS-seq never defines an origin.
- **Foss 2024 MCM calls** (rank <= 500, `foss_rank_max`). Each call counts for call +/-
  90 bp (`mcm_half_width_bp`: the 75th percentile of the call's distance from the ACS
  centre, 86 bp, rounded). A call joins the nearest assay-defined origin within 1,160 bp
  (`merge_distance_bp`) of its fragment, or of a call that has joined it; 392 of the 500
  calls do (320 inside the fragment). The other calls merge by single linkage at 1,160 bp
  into 92 MCM origins, from first call - 90 bp to last call + 90 bp. A call never joins
  two assay-defined origins.
- **McGuffee 2013 Ok-seq peaks**: peak +/- 1,160 bp (`okseq_half_width_bp`, unchanged and
  under review: against the ACS the 75th percentile is about 480 bp and the 90th about
  780-920 bp). A peak joins the nearest origin whose interval its own interval overlaps;
  otherwise it makes an Ok-seq-only origin (102). The merge distance is also under review.
- **BED export and hub track.** The feature is the functional interval and
  `thickStart`/`thickEnd` mark `position`.

**Counts** (*S. cerevisiae*): 420 Confirmed, 13 Likely, 181 Dubious (184 in trial.3) and
322 v2 records not supported by v3 data (320). No origin loses Confirmed. Interval widths:
ARS fragments 33-4,745 bp (median 275); MCM origins 181 bp (single call) to 2,107 bp; Ok-seq-only
origins 2,321 bp; v2 intervals unchanged. 18 origins have an interval under 100 bp, all ARS
fragments as published (14 from Liachko et al. 2013 Table S3, down to 33 bp).

**Changes against trial.3** (the review tables list each with its reason):

- ODB-SC-0849, -0874 and -0907 (Dubious, no v2 record) are merged, with redirects, into
  ARS218 (ODB-SC-0063), ARS714 (-0289) and ARS1205 (-0509): their call now joins the
  assay-defined origin. McGuffee2013_init_026 joins ARS218, as expected.
- ODB-SC-0951 is new: Ok-seq peak McGuffee2013_init_049 no longer reaches ARS405, whose
  interval is now its fragment.
- ODB-SC-0347 is no longer merged into ARS807 (-0346): ARS807 is now positioned at its
  fragment, beyond the v2 record's tolerance, so the record keeps its own accession as
  "v2 record: not supported by v3 data". Its trial.3 tombstone is lifted.
- ODB-SC-0353 (Dubious) becomes "v2 record: not supported by v3 data": the three Foss
  calls of its trial.3 locus now join ARS810 (-0352), the last of them through single
  linkage.
- Labels: ARS218, ARS601 and ARS1205 become "chromosomal activity observed"; ARS405 and
  ARS602 become "plasmid assay only". needs-curation leaves ARS218, ARS807, ARS1012,
  ARS1013 and ARS1205 (24 to 17 rows).
- ARS-negative: raised on ARS212 and ARS223 (their interval is now the fragment that
  Liachko et al. 2013 re-tested negative); cleared on ARS600.3 and ODB-SC-0363 (the
  negatives no longer span the wider interval). 107 rows carry the flag, as before.
- `retired.tsv` keeps the release that first retired an accession
  (`reference/retirement_releases.tsv`, new), so ODB-SC-0109 and -0401 still read
  3.0.0-trial.3.
- Calibration is unchanged: 261 of 420 Confirmed origins meet the test for Likely
  (62.1%); chance rate 0.32%.

**Pages.** The origin page's Position and Interval cards say what set each
(`position_basis`, `interval_basis`), and where an assay-defined origin's best MCM call
lies outside its fragment, by how much; Methods prints the parameters from `release.json`;
the Guide and the MCM and Ok-seq tips describe the functional intervals.

**Site and repository** (implementation plan Phase 8, released with this identifier):

Site and repository only; no released file changes (implementation plan Phase 8).

- **How to cite** is its own page (`cite.php`, site review R072): both OriDB papers in full
  with DOI and PMID, a suggested citation with the served release identifier, BibTeX, the
  licence and its scope. The footer links to it, and the Downloads section points to it.
- **Footer** (R078): a maintainer line and an e-mail contact beside GitHub Discussions.
- **`CITATION.cff`** (code review D5), checked in CI against the release identifier and date.
- **Licences** (H1): `LICENSE` sets out what CC BY 4.0 covers (OriDB's own curation) and
  that third-party material keeps its source's terms; `reference/LICENCES.md` records the
  source and licence of every file under `reference/`. UCSC's chain-file README now sits
  beside the chain file, as UCSC's terms require.
- **Vendored JBrowse bundle** (H2): its licence, third-party notices and a source record
  with checksums in `public/assets/vendor/`.
- **CI**: a `licences` job (`tests/licences.py --pages`).

## 3.0.0-trial.3 (2026-12-10)

**The *S. cerevisiae* catalogue is rebuilt v3-first** (implementation plan Phase 10; the
curator's decisions of 9 and 10 December 2026). Sites are built from genome-wide calls and
from positive assays; every OriDB v2 record is then linked to the site it matches. *S.
pombe* is unchanged apart from four new columns (Phase 11 rebuilds it).

| File | Rows before | Rows after | Added | Removed | Changed | Columns changed (rows) |
|---|---:|---:|---:|---:|---:|---|
| `origins.tsv` | 1,570 | 1,678 | 111 | 3 | 826 | lift_status, source_* (505), end (454), start (453), status (396), n_support (317), Ok-seq and timing values, calls and ranks (13 to 296), ars_negative_fragments (49), ars_negative (43), support_kinds (29), evidence (4), systematic (1); new columns `position`, `site_basis`, `confirmed_qualifier`, `flags` |
| `evidence.tsv` | 815 | 796 | 15 | 34 | 58 | detail (48: the partial-negative wording), pmid (10: Phase 9 citations) |
| `studies.tsv` | 63 | 66 | 3 | 0 | 0 | - |
| `refuted_fragments.tsv` | 296 | 296 | 0 | 0 | 0 | byte-identical |
| `retired.tsv` | 10 | 13 | 3 | 0 | 0 | - |
| `v2_sources.tsv` | 3,927 | 3,913 | 0 | 14 | 0 | - |
| `elements.tsv` | 1,667 | 1,667 | 0 | 0 | 88 | relation (78), origin_accession (70); new column `origin_accessions` |
| `evidence_matrix.tsv` | 4,145 | 5,622 | 1,492 | 15 | 2,638 | distance_bp (2,255), counts_towards_tier (826), supported (45), held_by (27), call (10) |
| `calls.tsv` | - | 1,995 | new | | | one row per registered call |
| `v2_associations.tsv` | - | 1,570 | new | | | the v2-to-v3 crosswalk |
| `release.json` | | | | | | `tiers` (rule, definitions, steps, site construction, labels, counts by basis), `calibration`, `calls`, `v2_associations`, `carried_from_v2`, `retired`, `support_rule`, `ars_negative_definition`, `inputs`, `site_files` |
| `LICENSE` | | | | | | the third-party caveat (moved from Unreleased) |

Counts (rows of `origins.tsv` for *S. cerevisiae*, by how the row was made):

| row | Confirmed | Likely | Dubious | v2 record: not supported by v3 data |
|---|---:|---:|---:|---:|
| MCM locus (453) | 359 | 13 | 81 | |
| Ok-seq-only site (109) | 6 | | 103 | |
| assay-only site (55) | 55 | | | |
| OriDB v2 record matched by no site (320) | | | | 320 |
| total (937) | 420 | 13 | 184 | 320 |

112 sites have no v2 record and take new frozen accessions (ODB-SC-0840 to ODB-SC-0950,
and ODB-SC-0837, which keeps its locus). 107 rows carry the ARS-negative flag under the
spanning rule (103 if it were applied to the trial.2 v2 intervals; 146 under the old
any-overlap rule).

**The v2-to-v3 crosswalk** (`v2_associations.tsv`; *S. cerevisiae*, 829 records):

| OriDB v2 tier | on a v3 site: Confirmed | Likely | Dubious | merged into a site | not supported by v3 data | withdrawn earlier |
|---|---:|---:|---:|---:|---:|---:|
| Confirmed | 409 | 0 | 0 | 0 | 0 | 1 (ODB-SC-0088) |
| Likely | 8 | 9 | 63 | 2 (ODB-SC-0347, -0401) | 134 | 0 |
| Dubious | 3 | 1 | 12 | 1 (ODB-SC-0109) | 186 | 0 |

Every merged accession redirects to its site (`retired.tsv`, 410 with `merged_into`); none
vanishes. ODB-SC-0831 and ODB-SC-0088 stay retired. 18 v2 records need curation (nine
one-to-many links, seven many-to-one sites, six shared positive fragments).

- **Sites from calls.** Foss 2024 MCM calls of rank <= 500 merged at 1,160 bp with
  cannot-link constraints from positive assays that name different v2 origins (none splits
  a locus at this cut); each McGuffee 2013 Ok-seq peak joins its nearest MCM locus when
  peak +/- 1,160 bp overlaps it, otherwise makes an Ok-seq-only site. Every MCM call and
  every Ok-seq peak relates to a site (`calls.tsv`).
- **One assay record, one site.** The origin the record names (its v2 `name`, a curated
  `site`, or, for a record with no name, the v2 record its fragment overlaps most),
  otherwise the site it covers most. A record that reaches no call-built site makes an
  assay-only site at its fragment.
- **Confirmed** needs an attached positive assay; ODB-SC-0104, -0109 and -0651 lose it,
  as accepted (their 2D gels name ARS313, ARS315 and ARS1413). No other origin Confirmed
  in trial.2 loses it. **Likely** is an MCM call plus an Ok-seq peak; **Dubious** is one of
  them; "v2 record: not supported by v3 data" is a class for unmatched v2 records.
  Unsupported is no longer assigned to *S. cerevisiae*.
- **Labels and flags** on Confirmed sites: chromosomal activity observed (275) or plasmid
  assay only (145); contested (26), weak assay only (8), needs-curation.
- **Reuter 2024.** The MCM footprint table and the filtered ChExMix Mcm4 loci (now
  registered, with `reference/calls/derive/reuter2024_chexmix_mcm4.py`, which reproduces
  the call file byte for byte from GEO) corroborate only.
- **ARS-negative** only when one or several negative fragments span the site.
- **Values and ranks** come from each site's own Ok-seq peak and its nearest timing peak;
  the rank denominators change (383 Ok-seq values, 209 timing values).
- **Elements** link to every row whose linkage interval holds them (20 link to more than
  one).
- **Calibration** (`release.json` `calibration`): 261 of 420 Confirmed sites meet the test
  for Likely (62.1%); the chance rate by the code review's method is 0.32% (1.4 expected
  among 419 non-Confirmed v2 records, 12 observed). The Phase 5 figure of 0.36% against
  the review's 0.31% is a difference of method, not of data: Phase 5 placed each random
  interval on its own record's chromosome, and the review's figure is reproduced (0.318%,
  1.29 expected) by placing it on a chromosome drawn by length; the trial.1 and trial.2.1
  data give the same rate (0.376%) under the same-chromosome method, and seeds vary it by
  about 0.005 percentage points.
- **Citations (Phase 9, R032).** `reference/assay_citations.tsv` gives a PubMed ID to 10
  v2 assay records stored without one (ARS301, ARS302, ARS303, ARS320, ARS416, ARS502,
  ARS503, ARS519, ARS521, ARS523); `reference/pubmed_cache.tsv` gains Feldman et al. 1984
  and a DOI for Stinchcomb et al. 1979. 10 evidence rows gain a PMID; studies 63 to 66.
- **Registry.** `reuter2024_mcm` becomes `corroborates`; the ChExMix set is active;
  `hub_dataset` and `hub_track` are filled for Foss 2024 and the Reuter sets (the hub now
  serves them, Phase 7).
- **Pages.** Origin pages give the site's position, how it was made (an assay-only site
  says that its position is its fragment's midpoint), the v2 records behind it, the
  qualifier and flags; Guide, Home, Methods, release notes and the banner describe the
  v3-first tiers; Methods states that the Reuter sets are indexed on OriDB and used only
  as corroboration, and that the rank cut was tuned on Confirmed sites.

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

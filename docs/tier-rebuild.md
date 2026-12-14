# Rebuilding the origin tiers

> **Status.** Current method note. The rules, counts and tables between `generated` markers
> are written from `public/data/release.json` by `bin/render_docs.py` and checked in CI; the
> measurements quoted in the prose name the build they were made on.

How every site in OriDB v3 is placed in a tier, which datasets decide it, where each
threshold came from, and what changing one would cost. Produced by the build's `tier` stage (`bin/oridb/stages/tier.py`).

The 2012 tiers were a judgement about the literature of the time. Since 3.0.0-trial.3 the
*S. cerevisiae* catalogue is built **v3-first**: the sites are made from genome-wide calls
and from positive assays, and every OriDB v2 record is then linked to the site it matches.
Nothing from v2 is discarded: a v2 record keeps its accession on the site it maps to, is
merged into that site with a redirect, or stays as a row of the class "v2 record: not
supported by v3 data", and every record's fate is in `v2_associations.tsv`.

The rules were decided by the curator on 9 and 10 December 2026 (the Phase 10 brief).
Sections further down that give measurements name the build they were made on; where an
older section describes the trial.1/trial.2 rule (Unsupported, sites minted from free
calls, assays attached to every site they overlap), the rule here supersedes it.

## The tiers

<!-- BEGIN generated:tier-steps -->
1. **Origins defined by assays.** Positive plasmid ARS assays and positive 2D gels define origins; high-throughput ARS-seq never does. The records that name one OriDB v2 origin are one origin (a record with no name names the v2 record it overlaps most). Its interval is its smallest positive ARS fragment, or its smallest 2D-gel fragment where it has no ARS record. Every 2D gel record in OriDB v2 is a positive result: the v2 table holds only loci that showed chromosomal origin activity.
2. **MCM calls.** Each MCM call (Foss 2024, rank <= 500) is given the interval call +/- 90 bp. A call joins the nearest assay-defined origin when it lies within 750 bp of the origin's fragment, by its own distance (never through another call); the fragment stays the interval, even where a call lies outside it. The other calls are merged by single linkage at 1160 bp into MCM origins, which run from the first call - 90 bp to the last call + 90 bp. A call never joins two assay-defined origins.
3. **Position.** An MCM origin is positioned at its best-ranked call. An assay-defined origin is positioned at its best-ranked MCM call if that call lies inside its fragment, and otherwise at the fragment's midpoint.
4. **Ok-seq peaks.** Each Ok-seq peak joins the nearest origin whose interval lies within 1000 bp of it. A peak that reaches no origin makes an Ok-seq-only origin of its own, peak +/- 500 bp; Ok-seq peaks are never merged with each other.
5. **Tiers.** **Confirmed** if a positive assay record defines the origin. Otherwise **Likely** if the origin has an MCM call and an Ok-seq peak, and **Dubious** if it has one of them.
6. **OriDB v2 records** link to the origin whose position lies inside the v2 interval or within the support limit of it, and keep their accession there; a v2 record that positive assays name keeps it on the origin those assays define. A v2 record that links to no origin is kept, with its accession, as "v2 record: not supported by v3 data".
7. S. pombe has no registered dataset yet: its origins are **Not assessed** unless Confirmed.
<!-- END generated:tier-steps -->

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

The table of how the 2012 tiers moved is on the site's Release notes page.

## The v3-first catalogue (3.0.0-trial.3, origin intervals since 3.0.0-trial.3.1)

Since 3.0.0-trial.3.1 origins are defined first by their assays and only then by the
genome-wide calls, and every call that gives a single base counts for a functional
interval (curator decisions of 11 December 2026). `start` and `end` in `origins.tsv` are
that functional interval; `interval_basis` and `position_basis` say how each row's
interval and position were set. The parameters are set once, in
`bin/oridb/release.py` (`SITE_PARAMETERS`), and recorded in `release.json`
(`tiers.origin_construction.parameters`, with what each value rests on). Since
3.0.0-trial.3.2 each pairing of datasets has its own distance (curator decisions of 14
December 2026, on the item 7 measurements of positional error and chance joins):

| pairing | parameter | value | basis |
|---|---|---:|---|
| Foss call to Foss call (single linkage, calls that join no assay-defined origin) | `foss_merge_bp` | 1,160 bp | calls within one positive ARS fragment lie 480-1,039 bp apart; calls at two distinct Confirmed origins at least 1,228 bp apart |
| Foss call to an assay-defined origin's fragment | `foss_fragment_reach_bp` | 750 bp | beyond about 750 bp, calls lie no closer to fragments than chance places them; no chaining, nearest origin only |
| Ok-seq peak to an origin's interval | `okseq_reach_bp` | 1,000 bp | about the 95th percentile of the peak-to-ACS distance (822-977 bp); also the Ok-seq `support_window_bp` and v2-link window |
| Ok-seq-only origin interval | `okseq_half_width_bp` | +/- 500 bp | the 75th percentile of the peak-to-ACS distance (452-463 bp) |
| Ok-seq peak to Ok-seq peak | none | - | peaks lie at least 5 kb apart; the build stops if two Ok-seq-only intervals would overlap |
| Foss call interval | `mcm_half_width_bp` | +/- 90 bp | the 75th percentile of the call-to-ACS distance (86 bp) |

| step | rule | where |
|---|---|---|
| assay-defined origins | Positive plasmid ARS assays (v2 `sc_cloned_ori`, and Liachko et al. 2013 Table S3, `Liachko2013_S3`: manual assays of single fragments, not ARS-seq) and positive 2D gels, at every strength grade. The records that name one v2 record are one origin (by the record's `name`, a curated row's `site`, or, for a record with no name, the v2 record it overlaps most). Interval: the smallest positive ARS fragment, or the smallest 2D-gel fragment where there is no ARS record. Position: the best-ranked Foss call if it lies inside the fragment, otherwise the fragment's midpoint. High-throughput ARS-seq never defines an origin. | `sites` (`assay_groups`, `defining_fragment`) |
| MCM calls | Foss 2024 calls of rank <= `foss_rank_max` (500). A call joins the nearest assay-defined origin within `foss_fragment_reach_bp` (750 bp) of its fragment (0 inside), by its own distance only (no chaining through another call); the fragment stays the interval. The other calls merge by single linkage at `foss_merge_bp` (1,160 bp) into MCM origins: interval first call - `mcm_half_width_bp` (90 bp) to last call + 90 bp; position the best-ranked call. A call never joins two assay-defined origins. | `sites` (`join_assay_origins`, `mcm_loci`) |
| Ok-seq | Each McGuffee 2013 peak joins the nearest origin whose interval lies within `okseq_reach_bp` (1,000 bp) of it: 1,090 bp from a lone Foss call, 1,000 bp from a fragment edge. Otherwise it makes an Ok-seq-only origin of its own (peak +/- `okseq_half_width_bp`, 500 bp); peaks are never merged with each other. Exclusive for display as well as tiers. | `sites` (`assign_peaks`, `okseq_only`) |
| v2 records | A v2 record links to an origin whose position lies inside the v2 interval or within tolerance (500 bp, or 1,000 bp, the Ok-seq reach, for an origin positioned by an Ok-seq peak, plus min(half-width, 500 bp)), and to the origin its own positive assays define. | `associate_v2` |
| accessions | A v2 record keeps its accession on the origin its own assays define, else on its best-ranked origin; many-to-one: one record keeps it (the one a positive assay at the origin names; then position inside; then v2 status; then distance) and the others are merged into it. An origin with no v2 record takes a new accession, frozen by `bin/freeze_accessions.py`; a frozen accession that no origin claims any more is merged into the origin that holds its call, or withdrawn. | `associate_v2.assign_accessions` |
| ARS-negative | Only when one negative fragment, or several together, span the row's interval (`union_covers`): the fragment, the calls +/- 90 bp, the peak +/- 500 bp, or the v2 interval; a partial negative is shown without the flag. | `attach_evidence` |
| tiers | Confirmed: a positive assay defines the origin. Likely: an MCM call and an assigned Ok-seq peak. Dubious: one of them. v2 record: not supported by v3 data: a class for unmatched v2 records. | `tier` |
| labels | Confirmed sites: "chromosomal activity observed" (assigned Ok-seq peak or 2D gel) or "plasmid assay only"; flags "contested" (positive ARS fragment re-tested negative on the identical fragment), "weak assay only" (every positive record very weak), "needs-curation". Never demoted. | `tier` |
| Reuter | Both Reuter 2024 sets corroborate only: shown at every row within 500 bp + capped half-width, never counted, never create or promote a site. | registry `tier_use` |

`calls.tsv` records where every registered call went, and `release.json` `calibration`
gives the rule's sensitivity on Confirmed sites, its chance rate and a sweep of the rank
cut. The implementation choices the brief left open are listed in the Phase 10 report
(`rule_choices.md`).

Three of the promotions to Confirmed are v2 records that already overlapped a positive ARS
assay or a 2D gel but were not Confirmed in v2 (`sc_ori` 79, 84 and 741). They are raised
as a known issue for curator review rather than quietly reclassified.

The other eleven were confirmed by ARS assays published after v2 closed; see the next
section.

### ARS assays published since v2

The v2 dump stops in 2012. Individual ARS assays published later are curated in
[`reference/curated_ars_assays.tsv`](../reference/curated_ars_assays.tsv), on the assembly
they were published on, and the `attach_evidence` stage attaches them exactly as it attaches the
v2 records: a positive makes the site Confirmed, a negative is recorded. The first source is
Table S3 of Liachko et al. 2013 (160 manual assays), reviewed in
[`liachko2013-review.md`](liachko2013-review.md). It confirmed eleven sites, five that were
Likely and six that were Unsupported.

Two rules are specific to curated assays:

- A row may name the site it belongs to, or be held back, when overlap alone would attach
  it wrongly. A positive that reaches no site stops the build, so nothing is dropped
  silently. One positive is currently held back, and listed as a known issue.
- A negative raises the ARS-negative flag only when the fragment tested covers the whole
  site interval (see "Refutation is a flag" below).

Any positive grade confirms. The grade itself is kept in the `strength` column of
`evidence.tsv` (strong, weak, very weak; blank where the study reported none), both for
curated assays and, through
[`reference/ars_assay_strength.tsv`](../reference/ars_assay_strength.tsv), for v2 records
whose publication graded them.

### Why *likely* requires a licensing dataset

Assays divide into two kinds, and the division matters more than the count.

- **Firing** assays — Okazaki-fragment sequencing, replication timing, Pu-seq — detect an
  origin only when it actually initiates in enough cells to leave a signal.
- **Licensing** assays — MCM and ORC footprinting — detect the helicase loaded at an
  origin, whether or not it ever fires.

Firing assays share a blind spot: an origin that is licensed but rarely activated is
invisible to all of them at once. Two firing datasets agreeing is therefore weaker
evidence than one firing and one licensing dataset agreeing, because the two firing
assays can fail together for the same biological reason.

Requiring one of each would be worse. It would make *likely* mean *active*, and write
licensed-but-dormant origins out of the tier by definition — exactly the class the firing
blind spot already hides. So the rule constrains the kind without demanding activity: at
least one licensing dataset, plus any second independent dataset.

A stricter version — two independent *footprinting* methods agreeing — is better still
and is not yet possible; see "What is missing" below.

## The dataset registry

`reference/datasets.tsv` is the single place a dataset is declared. Adding one is a row
plus its call file, then a rerun.

<!-- BEGIN generated:datasets -->
| dataset | PMID | measures | tier use | independent of OriDB | window | rank cut |
|---|---|---|---|---|---:|---:|
| `foss2024_mcm` | 38315095 | licensing | counts | yes | 500 bp | 500 |
| `mcguffee2013_okseq` | 23562327 | firing | counts | yes | 1,000 bp | - |
| `reuter2024_mcm` | 39181881 | licensing | corroborates | no | 500 bp | - |
| `reuter2024_orc_nonorigin` | 39181881 | orc-without-mcm | context | no | 500 bp | - |
| `muller2014_trep` | 24089142 | timing | context | yes | 5,520 bp | - |
| `reuter2024_chexmix_mcm4` | 39181881 | licensing | corroborates | no | 500 bp | - |

`counts`: counts towards the tier and may create an origin. `corroborates`: shown beside an origin, never counted, never creates or promotes one. `context`: recorded in the evidence matrix, excluded from the tier.
<!-- END generated:datasets -->

A dataset supports a site when one of its calls lies within

    window + min(site half-width, 500 bp)

of the site's **midpoint**, and when that site is the nearest one to the call. The rule as
the site prints it:

<!-- BEGIN generated:support-rule -->
> Where a dataset does not build origins, or for a row its calls did not build, the build finds the dataset's nearest call and measures the distance from the origin's position to the call's anchor point. The call lies within the limit if that distance is within the dataset's window plus half the width of the origin, the half-width counting for at most 500 bp.
>
> Every MCM call and every Ok-seq peak belongs to exactly one origin, the one it created or joined. Another row that lies within range records the call as held by that origin. Reuter calls corroborate every origin within range and are never counted.
>
> Distances are measured in the release's 1-based coordinates, to the call's anchor: the BED thickStart for datasets anchored on a peak, and the middle of the called interval otherwise.
<!-- END generated:support-rule -->

Both halves of that are deliberate and both changed in Nov 2026; the reasoning and the
measurements are in `history/site-definition-and-support.md`. In short: the test used to measure
from the interval *edge*, which is the same as granting every site its full half-width on
top of the window, so support for a wide v2 record ran at the rate a randomly placed
interval of the same width would achieve. The allowance for a site's own imprecision is
now explicit and capped at 500 bp (`SITE_IMPRECISION_CAP_BP`). Fifteen sites moved from
*Likely* to *Unsupported* as a result, every one of them between 1.5 kb and 15 kb wide and
none of them carrying an ARS name. Separately, a call now supports only the nearest site
rather than every site it falls near, which stops one observation counting twice.

The windows themselves do not all come from the same place, and it matters which:

- `muller2014_trep` (5,520 bp) is the **measured p75 positional error** of that assay
  against the confirmed origins, from `reference/calls/study_resolution.csv`.
  `mcguffee2013_okseq` was too (1,160 bp) until 3.0.0-trial.3.2; it is now the Ok-seq
  reach, `okseq_reach_bp` (1,000 bp, about the 95th percentile of the peak-to-ACS
  distance), so that a peak supports and links at the distance at which it joins.
- `foss2024_mcm` (500 bp) is **not** its measured p75, which is 130 bp. That figure was
  measured against curated confirmed-origin intervals; the sites being tested here include
  v2 records whose coordinates are a good deal less precise — 15 confirmed origins have no
  MCM site within ±250 bp but 14 of them have one within 1,486 bp — so the window is a
  deliberate tolerance rather than a measurement.
- `reuter2024_mcm` (500 bp) has **no measured positional error at all**; the published
  table is already thresholded and carries no score. 500 bp is provisional, matched to the
  other footprint dataset.

The two licensing windows are the ones that gate the *Likely* tier, so the choice is worth
seeing rather than assuming. The table below was measured on the build of 21 November 2026,
before the support rule changed, and is kept as a record of the sensitivity, not regenerated:

| Foss window | Likely | Unsupported | novel sites |
|---|---:|---:|---:|
| 130 bp (its measured p75) | 49 | 377 | 10 |
| 250 bp | 52 | 374 | 10 |
| **500 bp (shipped)** | **58** | **368** | **10** |

Sites supported, per dataset, in this release:

<!-- BEGIN generated:support-counts -->
| dataset | rows supported | calls held by another origin |
|---|---:|---:|
| `foss2024_mcm` | 456 | 1 |
| `mcguffee2013_okseq` | 383 | 9 |
| `reuter2024_mcm` | 308 | 0 |
| `reuter2024_orc_nonorigin` | 48 | 0 |
| `muller2014_trep` | 209 | 91 |
| `reuter2024_chexmix_mcm4` | 351 | 0 |
<!-- END generated:support-counts -->

**Replication timing is recorded but excluded from the tier.** A timing peak locates where
replication happened, not where it initiated, and the p90 of its displacement measures
whether an origin was detected rather than how precisely it was placed. It stays in the
matrix so that the exclusion is visible and auditable rather than silent.

**Licensing means MCM2-7 loading, so only Reuter's MCM table counts.** Reuter reports
MCM2-7 double hexamers, ORC footprints at origins, and 242 ORC footprints at sites the
paper annotates as **non-origin** — ORC bound, no MCM2-7 loaded. An earlier version of this
build used that last set as the licensing axis, on the reasoning that it was the only part
of Reuter's data not drawn from the OriDB origin list. That was wrong twice over: ORC
binding is not licensing, and a site the authors annotate as a non-origin cannot be
evidence that an origin is there. It supported 35 Likely and 30 Unsupported sites before it
was withdrawn. It stays registered with `counts_towards_tier = no`, so the matrix records
that those sites were examined and carry ORC without MCM2-7.

The MCM table that replaces it is honest but weak: it is indexed on the OriDB origin list,
with 295 of its 308 calls at a Confirmed origin, so it can seldom promote anything by
itself. It is kept because where it does fall on a non-Confirmed site, that is real
evidence.

## Where the Foss rank cut came from

Foss ranks 17,618 MCM sites. Taking all of them would make the dataset meaningless; the
question is where the ranking stops carrying information about ARS function. The
`sc_cloned_no_ori` fragments answer it: 224 pieces of DNA that were cloned and did **not**
support autonomous replication. A top-ranked MCM site inside one of those is a
contradiction.

| rank depth | confirmed origins captured | ARS-negative fragments contradicted | expected by chance |
|---:|---:|---:|---:|
| 200 | 45.4% | 0.0% | 7.8% |
| **500** | **85.9%** | **1.8%** | 17.8% |
| 800 | 90.0% | 10.7% | 23.8% |
| 1,600 | 92.4% | 40.2% | 42.2% |
| 2,000 | 92.9% | 53.1% | 50.8% |
| 17,618 | 96.3% | 99.6% | 98.6% |

Chance expectation matters because the negative fragments are wide — median 4,685 bp
against 286 bp for a confirmed origin interval — so they catch sites by luck; the column
is 200 shuffles of the same fragments placed at random on the same chromosome.

Three things fall out.

1. **Past rank ~1,900 the ranking is uninformative.** Observed contradictions reach the
   chance rate there: a Foss site that deep is no more likely to fall in ARS-negative DNA
   than a randomly placed interval. The paper's headline cut of 1,600 sits just inside the
   last informative stretch.
2. **The exchange rate rises steeply.** Up to 500, each extra band of rank costs 0.01
   contradicted fragments per origin captured; 500→800 costs 1.2, 800→1,600 costs about 6,
   and 1,600→2,000 costs 14.5.
3. **Full capture is unreachable.** 15 of the 410 confirmed origins have no MCM site within
   ±250 bp at any rank, so a cut-off cannot be set by demanding completeness. Fourteen of
   those have a site 268–1,486 bp away — the loss is mostly the matching window meeting
   imprecise legacy coordinates — and only ARS200 and ARS1001 are genuine dropouts, both
   within 64 bp of where the assembly ends.

**500 is the cut.** It captures 86% of the confirmed origins while contradicting 1.8% of
the ARS-negative fragments, a ten-fold depletion against chance.

Two independent checks support it. Reuter's footprints, called by ChIP-exo rather than
MNase ChEC-seq, agree with Foss at 96.4% of their MCM calls and 94.4% of their ORC calls,
and essentially every agreement (294 of 297, and 295 of 305) lies in the Foss top 500.
And the ranking reproduces the 2012 tier ordering with no knowledge of OriDB: 85.9% of
Confirmed, 35.2% of Likely and 5.9% of Dubious sites have a top-500 site.

![Where to cut the Foss ranking](figures/foss_rank_threshold.png)

*Left: capture of confirmed origins (blue) and contradiction of ARS-negative fragments
(orange) against rank depth, each with the same intervals placed at random (dotted).
Right: contradictions as a multiple of the chance rate; it reaches 1 at about rank 1,900.*

## Refutation is a flag, not a tier

A fragment that was cloned and failed to replicate is a result about **a tested interval**,
not about an origin. Of the 296 such fragments (224 from v2, 72 from Liachko et al. 2013),
112 are recorded against no site at all, and some contain an origin that a positive assay
confirms. A tier would have to invent sites for the first group and suppress evidence for
the second.

So `ars_negative` is a separate column on the site, and the fragments themselves are
published in full as `public/data/refuted_fragments.tsv`. 147 sites carry the flag. It is
orthogonal to the tier and filterable separately in Browse, so "Unsupported **and** tested
negative" and "Likely **and** not tested negative" are different questions with different
answers.

Thirty Confirmed origins carry the flag. Twenty-six of them were re-tested by Liachko et
al. 2013 on the identical fragment an earlier study scored positive, which is also the
whole site interval, and did not support plasmid replication. The earlier positive
and the later negative are both recorded and the tier is unchanged: **whether such a site
should remain Confirmed has not been decided.** The sites are listed in `release.json`
(`curated_assays.sites_retested_negative`) and discussed in
[`liachko2013-review.md`](liachko2013-review.md).

A negative from v2 flags every site it overlaps. A curated negative flags a site only when
the fragment covers the whole site interval; one that covers part of a site is recorded
against it, marked as partial, and does not flag it. A failed 32 bp sub-fragment is not a
failed origin.

One record is excluded: `sc_cloned_no_ori:161` spans 1,005,821 bp and cannot be a cloned
fragment — left in, it would mark every origin on chromosome XII as ARS-negative. It is
reported as a known issue rather than silently corrected.

## Novel sites and frozen accessions

A cluster of calls spanning at most 1,160 bp, drawn from at least two datasets with at
least one measuring licensing, none of them within the support limit of a site carried from
v2, becomes a new site. The current list is in `release.json` under `tiers.novel_origins` and
on the site's Release notes page. Ten were minted in the trial; nine have since been
**retired** (see below and `public/data/retired.tsv`).

Since release 3.0.0-trial.2 a call is free to found a site only if it lies outside the
support limit of **every** site already in the table, not merely if it is no site's single
nearest call (code review L2). Under the older test, ODB-SC-0831 was minted 161 bp from
ARS405 (ODB-SC-0123) from an MCM call 527 bp from ARS405's midpoint, inside ARS405's own
616 bp limit. With the change, no cluster forms there; the curator ruled 0831 the same
origin as ARS405, and it is retired with `merged_into` ODB-SC-0123. The change alters no
other site and creates none.

Those accessions are frozen in `reference/origin_accessions.tsv` the moment they are first
published, and that is not a formality. When the Reuter ORC-without-MCM calls stopped
counting, 8 of the 10 no longer met the creation rule. Without the map, the 2 that still
qualified would have been renumbered onto those loci — ODB-SC-0830, published at
chrII:5,382, would have come back pointing at chrIV:85,283. Instead each accession keeps
its locus, and new numbers are issued above everything ever issued rather than above
whatever is in the current table.

### Retiring a site the rule no longer creates

A published site whose evidence weakens is re-created and re-tiered rather than deleted,
so the change shows as a change of tier rather than as a site quietly vanishing. That is
right for a site the rule still creates. It is not right for one it does not: such a site
exists only because it once existed, and it still competes — ODB-SC-0834 was holding an
Ok-seq call against ODB-SC-0505, the origin whose interval entirely contains it.

The retired sites carry `retired_in` in the accession map and are not re-created. A v2
origin is withdrawn instead through `reference/retired_v2_sites.tsv` (ODB-SC-0088, merged
into ODB-SC-0089). Every withdrawn accession is published in `retired.tsv`, and its page
answers 410 Gone with the reason. Of the trial's first eight, six are relics
of the rule in which Reuter ORC-without-MCM calls counted; ODB-SC-0833 and ODB-SC-0836 are
created by no rule this release has used. Retirement **marks** the row rather than
deleting it, because the next number is computed from every row the map holds: delete them
and ODB-SC-0830 would be handed to a different locus. A cluster that forms at a retired
locus again takes a new number — it is a new determination, not the old site returning.

They continue the existing accession series. The numbers were minted in the first build
over the complete 2012 origin set in genome order, so publishing the Likely and Dubious
tiers **filled reserved gaps rather than creating identifiers**, and nothing was renumbered.
New sites take the next free number, which means accession order stops following genome
order from 0830 on — sort on chromosome and start, never on the accession.

## Changing a decision later

The costs are deliberately asymmetric.

**Cheap — a rerun.** Thresholds, windows, which datasets count, the tier rule itself. The
tier is stored nowhere: it is derived at build time from `evidence_matrix.tsv`, which
records every dataset tested against every site, supported or not. Changing a number in
`reference/datasets.tsv` and re-running `bin/build_all.sh` takes seconds and rewrites
every derived file.

**Expensive — a migration.** Anything that changes which sites *exist*, because sites carry
accessions and accessions get cited. Loosening a threshold only ever appends new
accessions; tightening one would orphan published identifiers. That asymmetry is why site
creation uses the strict rank-500 cut while a dataset may support an existing site on
looser terms: relaxing is free, retiring is not.

The guarantee that makes the rest safe: **nothing ever disappears.** A threshold change
moves sites between tiers; it does not remove them. Adding Reuter's genome-wide data later
can promote sites and can append new ones, but it cannot renumber or retire anything.

The genuinely expensive decision is none of these. It is the merge rule — when two calls
are one site — because that determines how many sites exist at all, and therefore how many
accessions are minted.

## What is missing

- **A second genome-wide footprinting dataset.** Reuter's analysis was genome-wide but what
  was published outside the origin list is ORC only, with no MCM counterpart. With that
  file, *likely* could require two independent footprinting methods to agree — a stricter
  and better rule than the present one. As published, that rule would promote 24 of 216
  Likely sites, which is not a rebuild.
- **Any modern dataset for *S. pombe*.** All 693 non-confirmed pombe sites are shown as
  *not assessed*, which records missing coverage rather than a negative finding. Pu-seq
  (Daigaku *et al.*, GSE62108) measures firing and is ready to process; a licensing axis
  (Masuda *et al.* 2020, GSE125335) is the one that would let pombe sites reach *likely*.
- **A measured threshold and positional error for `reuter2024_mcm`.** It is used
  present-or-absent because the published table is already thresholded and carries no
  score, so both its cut and its 500 bp window are provisional. A score per call would let
  both be set by measurement, as the Foss rank cut was.

## Reproducing

```bash
bin/build_all.sh
```

from a clean clone, with no arguments (see *Rebuilding the data* in the README; do not
discard its stderr). A rebuild from unchanged inputs reproduces the committed release byte
for byte, which CI checks on every push.

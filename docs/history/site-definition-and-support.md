# What counts as one site, and when a dataset supports it

> **History, not maintained.** Moved to `docs/history/` in release 3.0.0-trial.2.
> It records how a decision was reached and does not describe the current release; its
> counts are from the builds it was written against. The current rules are printed on the
> site's Methods page and in `docs/tier-rebuild.md`, both from `public/data/release.json`.

> **Status.** A design note. Sections 1–6 describe the rule before 29 Nov 2026 and the
> reasoning for changing it; section 7 records the rule that was implemented and is current.
> Counts are from the builds named in each section; the current counts are in
> `public/data/release.json` and on the site.

A design note, written because four questions about the tier test turned out to have
the same answer underneath: **the support test measures the wrong distance, and for a
wide interval it measures almost nothing at all.**

Everything below is measured from the committed release at `ae3eef5` by
`bin/build_tiers.py`'s own loaders, so the numbers can be reproduced.

## 1. How sites are merged today

They are not. There is no merge step.

- **Sites carried from v2** keep the interval OriDB v2 published, unchanged apart from
  the sacCer1 → sacCer3 lift. Two v2 records at the same locus stay two sites.
- **Novel sites** — those no v2 record covers — are the only place clustering happens.
  Calls within `CLUSTER_BP` = 1,160 bp of each other, from at least two datasets with
  at least one measuring licensing, become one site. The width is the span of its
  licensing calls, widened to a minimum of 501 bp.
- **Retired accessions** are never re-created, and their numbers are never reissued.

So "what counts as one site" is answered by provenance, not by geometry: a v2 record is
a site because v2 said so, and a cluster is a site because the clustering rule fired.

**Overlap is rare.** Among 831 cerevisiae sites there are **5 overlapping pairs**,
involving 9 distinct sites, and **1** case of one site lying entirely inside another.
All 9 are Confirmed, so none of them depends on the modern datasets for its tier. Site
overlap is therefore not, today, a tier problem — it is a presentation problem, and a
small one.

## 2. How study resolution is used

Each dataset in `reference/datasets.tsv` carries a `support_window_bp`. A site is
supported if a call's anchor lies within that window of the site. The windows come from
`reference/calls/study_resolution.csv`, which measured each assay's positional error against
curated confirmed-origin intervals:

| dataset | window | basis |
|---|---|---|
| `foss2024_mcm` | 500 bp | **not** the measured p75 of 130 bp — a deliberate tolerance for imprecise v2 coordinates |
| `mcguffee2013_okseq` | 1,160 bp | measured p75 |
| `reuter2024_mcm` | 500 bp | — |
| `muller2014_trep` | 5,520 bp | measured p75 |

The critical detail is **where the distance is measured from**. `nearest()` measures from
the interval **edge**: distance is 0 if the anchor falls anywhere inside the site. The
region in which a call counts as support is therefore `width + 2 × window`, which grows
with the site. The positional error that set the window was measured against *curated,
narrow* intervals, so the window means "this assay localises an origin to ±N bp" — but
applied from the edge of a 10 kb v2 record it no longer means that.

The per-origin **value** layer already does this differently, and correctly: distance
from the site **midpoint**, same p75 as a cap, plus a mutual-nearest test. The two layers
disagree on purpose — a value must be unambiguously one origin's — but only one of them
is robust to interval width.

## 3. What the data shows

For each site I computed the chance that an interval of the same width, placed at random
on the same chromosome, would be supported — the union of the call-anchor neighbourhoods
divided by the available positions. Observed support over chance:

| site width | Ok-seq | Foss MCM | Reuter MCM |
|---|---|---|---|
| < 500 bp | **9.0×** | **17.5×** | **24.3×** |
| 500 bp – 1 kb | 2.5× | 6.8× | 5.1× |
| 1 – 2 kb | 1.0× | 3.0× | 1.3× |
| 2 – 5 kb | 0.7× | 2.9× | 1.1× |
| ≥ 5 kb | 0.5× | 0.3× | 0.3× |

For a site under 500 bp, support is strong evidence — an order of magnitude above chance.
**At 1 kb and beyond it decays to chance**, and past 5 kb it falls below chance, which
only says those regions are call-poor. A wide site that is "supported by two datasets" may
be supported by nothing but its own size.

This matters because of where the wide sites are:

| status | <500 | 500–1k | 1–2k | 2–5k | ≥5k | total |
|---|---|---|---|---|---|---|
| Confirmed | 319 | 64 | 34 | 6 | 1 | 424 |
| Likely | 1 | 4 | 7 | 8 | 12 | 32 |
| Unsupported | 1 | 55 | 185 | 45 | 89 | 375 |

**27 of the 32 Likely sites (84%) are ≥ 1 kb.** Likely is the one tier that rests entirely
on these datasets, and five sixths of it sits in the width range where the test is
uninformative. Confirmed is the mirror image — 319 of 424 are under 500 bp — and does not
depend on the datasets at all.

## 4. Can one call support two sites?

Yes, and it does:

| dataset | distinct calls used | site-rows supported | calls supporting >1 site | worst |
|---|---|---|---|---|
| `foss2024_mcm` | 437 | 450 | 13 | 2 sites |
| `mcguffee2013_okseq` | 296 | 322 | 25 | 3 sites |
| `reuter2024_mcm` | 306 | 322 | 16 | 2 sites |
| `muller2014_trep` | 210 | 310 | 88 | 4 sites |

Two consequences. First, a single initiation zone can push two neighbouring sites towards
Likely independently, which double-counts one observation. Second, this is the mechanism
behind the minting defect: `claimed` records only each site's *nearest* call per dataset,
so a site's other nearby calls stay unclaimed and can form a "novel" cluster next to a
site that is already there. `ODB-SC-0834` was created that way, inside `ODB-SC-0505`, and
both claimed `McGuffee2013_init_223`.

## 5. Recommendations

**(a) Measure support from the site midpoint, not the interval edge.** This is the one
change that matters. It makes the window mean what it was measured to mean, and it stops
width buying support. In a reproduction of the tier rule that returns 28 of the 32
published Likely sites, moving to midpoint distance takes Likely from **28 to 11**, and
from 23 wide sites to 7. Confirmed is untouched — it does not come from these datasets.

**(b) Say that a wide v2 interval is not a located site.** Even from the midpoint, a 10 kb
record does not assert an origin at its midpoint; it asserts one somewhere in 10 kb. The
honest treatment is a width ceiling above which a site is not eligible for Likely at all
and is reported as *unlocalised* rather than *unsupported* — the difference between "no
modern dataset supports this" and "this record is too imprecise to test". The ceiling is a
curation choice; the data suggest 1–2 kb, where the chance ratio reaches 1.

**(c) Give each call one site.** Assign a call to its nearest eligible site and no other,
as the value layer already does. It changes no tier count on top of (a) — 11 either way —
but it removes the double-counting, and it is the root fix for the minting defect that the
eight retirements only treated symptomatically.

**(d) Leave overlap alone for now.** Five pairs, all Confirmed, none tier-affected. Merging
them is a curation decision about what v2 meant, not a code fix, and it can wait. If they
are ever merged, the accession map already has the machinery: retire one, keep the other.

**(e) Do not widen a window to compensate for imprecise coordinates.** The Foss window is
500 bp rather than its measured 130 bp for exactly that reason. Section 3 shows what that
buys: it does not rescue the imprecise sites, it lowers the evidential value of the
precise ones. Imprecision in a site should be handled at the site, by (b), not by
loosening the assay.

## 6. What needs deciding

1. The width ceiling in (b), and whether *unlocalised* becomes a visible fifth state
   alongside Confirmed / Likely / Unsupported / Not assessed.
2. Whether Likely dropping from 32 to roughly 11 is acceptable, or whether the window
   should be re-derived per dataset against midpoint distance first, which would land
   somewhere between.
3. Whether a Confirmed site should be re-tiered at all by these rules. It is not today,
   and nothing above changes that, but (b) would mean some Confirmed sites are also
   formally unlocalised.

## 7. Decided, and what was implemented

Settled 29 Nov 2026. The recommendations above are kept as written, so the reasoning that
led here stays readable; this section records what was actually done.

| § | recommendation | outcome |
|---|---|---|
| (a) | measure from the midpoint | **adopted, with a cap** — see below |
| (b) | an *unlocalised* state | **rejected.** No fifth tier: a site too wide to localise simply fails the support test, and its width is visible on the page |
| (c) | one call, one site | **adopted** |
| (d) | leave overlap alone | **adopted** |
| (e) | do not widen a window for imprecise coordinates | **adopted** — the two allowances are now separate terms |

The rule is

    supported if  |call anchor − site midpoint|  ≤  window + min(site half-width, 500 bp)

and the call must be nearest to this site. The cap, `SITE_IMPRECISION_CAP_BP`, is the one
new number. Setting it to 0 is the pure midpoint rule; removing it reproduces the old
edge-distance behaviour exactly, so the change is a dial rather than a one-way door.

**Why 500 bp and not the measured assay errors.** §3 showed the Foss and Reuter windows
are not assay error at all: against Confirmed origins their calls fall *inside* the
interval at every width (edge p75 = 0 bp), while the midpoint distance grows with the
interval — 74 bp at sites under 300 bp, 525 bp at sites over 1 kb. Those assays are more
precise than the sites used to measure them, so what the 500 bp window was absorbing was
the *site's* imprecision wearing the assay's name. Substituting the measured errors
(74/51/427 bp) and capping at 500 bp gives 9 Likely; keeping the registry windows gives
14 in reproduction. The registry windows were kept because the measured figures assert
more precision in the v2 coordinates than those coordinates have. Ok-seq is the exception
and genuinely is coarse — edge p75 of 308 bp even at narrow sites — which is why its
1,160 bp window is a real measurement.

**Effect.** Likely 32 → 17. All 15 departures are 1.5 kb–15 kb wide and unnamed; the
widest is 15,002 bp. Confirmed is unchanged at 472 across both species
(424 cerevisiae), as it comes from assay records and never from these datasets. 90 calls were reassigned to a nearer site (76 of them timing
calls, which do not count towards the tier).

The reproduction in §5 predicted 11–14 for this cell against an actual 17, because it
modelled neither the minted sites nor the `Unassigned` path through the tier block. The
measured direction and the identity of the departing sites were right; treat the
reproduction's absolute counts as indicative only.

## 8. Still open

- `claimed` marks only each site's nearest call per dataset when deciding which calls are
  free to form a novel site. Call exclusivity above fixes the double-counting in the tier
  but not this: the minting pool is computed before it.
- The `reuter2024_mcm` window of 500 bp is still provisional — that table is pre-thresholded
  and carries no score, so no positional error can be measured from it.

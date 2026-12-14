# Data dictionary: the released tables

> **Status.** Current, and generated: the tables below are written by `bin/render_docs.py`
> from `schema/released_tables.json`, the one schema of every released table. CI checks
> every build against the schema (`bin/validate_schema.py`) and fails if this page differs
> from it. Edit the schema, never this page.

Coordinates are 1-based and fully closed throughout. A blank is never a zero: where a
column may be blank, the last column says what a blank means; "never blank" means a blank
there is an error. The release's own metadata (counts, rules, checksums) is in
`release.json`, described on the site's Methods and Release notes pages.

<!-- BEGIN generated:data-dictionary -->
### `origins.tsv`

One row per S. cerevisiae origin, per OriDB v2 record that no origin matches (the class "v2 record: not supported by v3 data"), and per S. pombe origin: where it is, how it was built, its tier and the evidence behind it, and the per-origin values. Key: `accession`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `accession` | The origin’s stable accession; never reused (withdrawn accessions are in retired.tsv). | accession | - | - | never blank |
| `species` | Species. | enum | - | `Saccharomyces cerevisiae`, `Schizosaccharomyces pombe` | never blank |
| `assembly` | Assembly of the coordinates. | enum | - | `sacCer3`, `ASM294v2` | never blank |
| `chromosome` | Sequence name: UCSC chrI..chrXVI for S. cerevisiae, PomBase I..III for S. pombe. | text | - | - | never blank |
| `start` | First base of the origin's functional interval (since 3.0.0-trial.3.1; interval_basis says how it was set): an assay-defined origin's smallest positive ARS fragment, or its smallest positive 2D-gel fragment where it has no ARS record; an MCM origin's first Foss call minus mcm_half_width_bp; an Ok-seq-only origin's peak minus okseq_half_width_bp; a v2-record row's and an S. pombe origin's v2 interval. The parameters are in release.json tiers.origin_construction.parameters. | integer | bp, 1-based | - | never blank |
| `end` | Last base of the origin's functional interval (since 3.0.0-trial.3.1): the fragment's last base, the last Foss call plus mcm_half_width_bp, the Ok-seq peak plus okseq_half_width_bp, or the v2 interval's end. Before 3.0.0-trial.3.1 an origin built from one MCM call had start = end; none does now. | integer | bp, 1-based, inclusive | - | never blank |
| `position` | The origin's point position (position_basis says which): for an assay-defined origin its best-ranked Foss call if that call lies inside the interval, otherwise the interval's midpoint; for an MCM origin its best-ranked Foss call; for an Ok-seq-only origin the peak with the highest efficiency; for a v2-record row and an S. pombe origin, the midpoint of the interval. Distances in the evidence matrix and calls.tsv are measured from it. | integer | bp, 1-based | - | never blank |
| `interval_basis` | How start and end were set: ars_fragment, the smallest positive plasmid ARS fragment of an assay-defined origin; 2d_gel_fragment, its smallest positive 2D-gel fragment (an origin with 2D gels only); mcm_call_pm, the Foss calls +/- mcm_half_width_bp; okseq_peak_pm, the Ok-seq peak +/- okseq_half_width_bp; v2_interval, the OriDB v2 interval (a v2-record row, an S. pombe origin). | enum | - | `ars_fragment`, `2d_gel_fragment`, `mcm_call_pm`, `okseq_peak_pm`, `v2_interval` | never blank |
| `position_basis` | How position was set: mcm_call, the best-ranked Foss 2024 MCM call; okseq_peak, the Ok-seq peak with the highest efficiency; interval_midpoint, the midpoint of an assay-defined origin's fragment (it has no Foss call, or its best-ranked one lies outside the fragment); v2_interval_midpoint, the midpoint of the v2 interval. | enum | - | `mcm_call`, `okseq_peak`, `interval_midpoint`, `v2_interval_midpoint` | never blank |
| `origin_basis` | What the genome-wide data show at the row: mcm_locus, a Foss 2024 MCM call (rank within the cut) relates to the origin; okseq_only, an Ok-seq peak does but no Foss call; assay_only, the origin rests on its assays alone; v2_record, an OriDB v2 record (a v2 record that no origin matches, and every S. pombe origin, which is carried from v2 until Phase 11). An origin with a positive assay is defined by its assays whatever its origin_basis (interval_basis ars_fragment or 2d_gel_fragment). Called site_basis before 3.0.0-trial.3.2. | enum | - | `mcm_locus`, `okseq_only`, `assay_only`, `v2_record` | never blank |
| `name` | The published name (ARS or ori) of the OriDB v2 record whose accession the row carries. | text | - | - | no published name, or no v2 record |
| `systematic` | OriDB’s systematic name: chromosome numeral and midpoint in kb on the v2 assembly; not recomputed after the lift. | text | - | - | an origin with no v2 record |
| `other_names` | Other names for the origin, from OriDB v2. | text | - | - | none recorded |
| `status` | The tier (or, for an unmatched OriDB v2 record, the class "v2 record: not supported by v3 data", which is not a tier): see release.json tiers.definitions. Unsupported is no longer assigned to S. cerevisiae; it is accepted only for S. pombe and for tombstones of earlier releases. | enum | - | `Confirmed`, `Likely`, `Dubious`, `v2 record: not supported by v3 data`, `Not assessed`, `Unsupported` | never blank |
| `confirmed_qualifier` | For a Confirmed origin: whether its activity was seen in the chromosome (an assigned Ok-seq peak or a 2D gel) or only on a plasmid (ARS assay). | enum | - | `chromosomal activity observed`, `plasmid assay only` | not Confirmed |
| `flags` | contested: a positive ARS assay whose identical fragment was re-tested negative; weak assay only: every positive record is a very weak ARS assay; needs-curation: a one-to-many or many-to-one link to OriDB v2 records, or a positive fragment that holds more than one row. Flags never change the tier. | list | - | `contested`, `weak assay only`, `needs-curation` | no flag |
| `v2_status` | The tier OriDB v2 gave the record whose accession the row carries: history, not the current tier. | enum | - | `Confirmed`, `Likely`, `Dubious` | no OriDB v2 record behind the row |
| `ars_negative` | Whether a negative ARS assay flags the origin: see release.json ars_negative_definition. | enum | - | `yes`, `no` | never blank |
| `ars_negative_fragments` | The negative fragments that raise the flag, as source_table:source_id. | list | - | - | the origin is not flagged |
| `evidence` | Kinds of direct experimental evidence at the origin. | list | - | `plasmid (ARS assay)`, `2D gel electrophoresis` | no direct experimental evidence |
| `legacy_id` | The OriDB v2 record behind the origin, as table:id. | text | - | - | no OriDB v2 record behind the row |
| `source_assembly` | The assembly the origin was published on. | enum | - | `sacCer1`, `ASM294v2` | an origin with no v2 record: it was never on another assembly |
| `source_chromosome` | Sequence name on the source assembly (sacCer1 names chromosomes chr1..chr16). | text | - | - | an origin with no v2 record |
| `source_start` | Start on the source assembly. | integer | bp, 1-based | - | an origin with no v2 record |
| `source_end` | End on the source assembly. | integer | bp, 1-based, inclusive | - | an origin with no v2 record |
| `lift_status` | Outcome of the lift to the current assembly and of the base-for-base sequence check: see docs/pipeline.md. | enum | - | `identical`, `same-length-mismatch`, `compensating-indels`, `length-changed`, `unverified`, `unmapped`, `not-required` | never blank |
| `okseq_activity_oem` | Origin efficiency (OEM) of the Ok-seq initiation zone assigned to the origin: the fraction of cells in which it fires (raw, uncorrected). | decimal | fraction of cells, 0 to 1 | - | no Ok-seq call assigned: not detected firing, which is not a measured zero |
| `okseq_call` | Identifier of that initiation zone. | text | - | - | no Ok-seq call assigned |
| `okseq_distance_bp` | Distance from the origin midpoint to the zone’s derivative peak. | integer | bp | - | no Ok-seq call assigned |
| `median_replication_time_composite_min` | Median replication time at the timing peak assigned to the origin. Not a firing time: a composite of this origin firing and forks from neighbours. | decimal | minutes after release from alpha-factor arrest | - | no timing peak assigned, which is not a time of zero |
| `replication_time_call` | Identifier of that timing peak. | text | - | - | no timing peak assigned |
| `replication_time_distance_bp` | Distance from the origin midpoint to the timing peak’s midpoint. | integer | bp | - | no timing peak assigned |
| `n_support` | How many of the datasets that build origins (MCM ChEC, Ok-seq) support the row with their own call. | integer | datasets | - | never blank |
| `support_kinds` | What those datasets measure. | list | - | `licensing`, `firing` | no dataset that builds origins supports the row |
| `okseq_activity_rank` | Rank by firing efficiency among same-species origins with a value; 1 = most efficient. | integer | - | - | no value, so not ranked |
| `okseq_activity_rank_of` | Size of that population. | integer | origins | - | no value, so not ranked |
| `okseq_activity_percentile` | That rank as a percentage of the population, rounded up. | integer | percent | - | no value, so not ranked |
| `replication_time_rank` | Rank by median replication time among same-species origins with a value; 1 = earliest. | integer | - | - | no value, so not ranked |
| `replication_time_rank_of` | Size of that population. | integer | origins | - | no value, so not ranked |
| `replication_time_percentile` | That rank as a percentage of the population, rounded up. | integer | percent | - | no value, so not ranked |

### `evidence.tsv`

One row per assay record per origin it is attached to: the direct experimental evidence. Key: `accession`, `source_table`, `source_id`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `accession` | The origin the record is attached to. | accession | - | - | never blank |
| `method` | The assay. | enum | - | `plasmid (ARS assay)`, `plasmid (ARS assay, negative)`, `2D gel electrophoresis` | never blank |
| `result` | The assay’s result. Every 2D gel record in OriDB v2 is positive. | enum | - | `positive`, `negative` | never blank |
| `chromosome` | Sequence name of the tested fragment. | text | - | - | never blank |
| `start` | First base of the tested fragment. | integer | bp, 1-based | - | never blank |
| `end` | Last base of the tested fragment. | integer | bp, 1-based, inclusive | - | never blank |
| `detail` | What the source records about the result: the ARS result, the restriction digest of a 2D gel, or a note on partial coverage. | text | - | - | nothing recorded |
| `strength` | The grade the publication reported for the plasmid assay. | enum | - | `strong`, `weak`, `very weak` | the study reported no grade (not that the assay was weak) |
| `pmid` | The publication. | pmid | - | - | no citation in OriDB v2: listed as a known issue |
| `source_table` | Where the record comes from: an OriDB v2 table, or a curated study (reference/curated_ars_assays.tsv). | text | - | - | never blank |
| `source_id` | The record’s identifier in that source. | text | - | - | never blank |
| `source_assembly` | The assembly the record was published on. | enum | - | `sacCer1`, `ASM294v2` | an origin with no v2 record: it was never on another assembly |
| `source_chromosome` | Sequence name on the source assembly (sacCer1 names chromosomes chr1..chr16). | text | - | - | an origin with no v2 record |
| `source_start` | Start on the source assembly. | integer | bp, 1-based | - | an origin with no v2 record |
| `source_end` | End on the source assembly. | integer | bp, 1-based, inclusive | - | an origin with no v2 record |
| `lift_status` | Outcome of the lift to the current assembly and of the base-for-base sequence check: see docs/pipeline.md. | enum | - | `identical`, `same-length-mismatch`, `compensating-indels`, `length-changed`, `unverified`, `unmapped`, `not-required` | never blank |

### `studies.tsv`

One citation record per publication the release cites. Key: `pmid`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `pmid` | PubMed identifier. | pmid | - | - | never blank |
| `doi` | DOI. | text | - | - | no DOI registered |
| `year` | Year of publication. | integer | - | - | never blank |
| `journal` | Journal (NLM abbreviation). | text | - | - | never blank |
| `first_author` | First author, as "Surname, I N". | text | - | - | never blank |
| `n_authors` | Number of authors. | integer | authors | - | never blank |
| `title` | Title. | text | - | - | never blank |

### `ars_negative_fragments.tsv`

Every cloned fragment that did not replicate a plasmid (a negative ARS assay), whether or not it contains an origin. Key: `fragment_id`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `fragment_id` | The record, as source_table:source_id. | text | - | - | never blank |
| `assembly` | Assembly of the coordinates. | enum | - | `sacCer3` | never blank |
| `chromosome` | Sequence name. | text | - | - | never blank |
| `start` | First base of the fragment. | integer | bp, 1-based | - | never blank |
| `end` | Last base of the fragment. | integer | bp, 1-based, inclusive | - | never blank |
| `name` | Name in the source. | text | - | - | none recorded |
| `other_names` | Other names in the source. | text | - | - | none recorded |
| `result` | The result. | enum | - | `no autonomous replication` | never blank |
| `pmid` | The publication. | pmid | - | - | no citation in OriDB v2 |
| `source_assembly` | The assembly the fragment was published on. | enum | - | `sacCer1`, `ASM294v2` | an origin with no v2 record: it was never on another assembly |
| `source_chromosome` | Sequence name on the source assembly (sacCer1 names chromosomes chr1..chr16). | text | - | - | an origin with no v2 record |
| `source_start` | Start on the source assembly. | integer | bp, 1-based | - | an origin with no v2 record |
| `source_end` | End on the source assembly. | integer | bp, 1-based, inclusive | - | an origin with no v2 record |
| `lift_status` | Outcome of the lift to the current assembly and of the base-for-base sequence check: see docs/pipeline.md. | enum | - | `identical`, `same-length-mismatch`, `compensating-indels`, `length-changed`, `unverified`, `unmapped`, `not-required` | never blank |

### `retired.tsv`

Every accession published and since withdrawn. Its page answers 410 Gone. Key: `accession`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `accession` | The withdrawn accession; never reused. | accession | - | - | never blank |
| `retired_in` | The release that withdrew it. | release | - | - | never blank |
| `reason` | Why. | text | - | - | never blank |
| `merged_into` | The origin it was merged into. | accession | - | - | withdrawn, not merged |

### `v2_sources.tsv`

The genome-wide studies OriDB v2 registered, linked to the origins whose v2 interval their calls overlap (recomputed: v2 did not record the link). Key: `accession`, `study`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `accession` | The origin. | accession | - | - | never blank |
| `study` | The study’s v2 table. | text | - | - | never blank |
| `pmid` | The study’s publication. | pmid | - | - | no citation in OriDB v2 |
| `description` | v2’s description of the study. | text | - | - | never blank |
| `n_calls` | How many of the study’s calls overlap the origin. | integer | calls | - | never blank |
| `v2_declared_resolution_bp` | The resolution v2 declared for the study: unreliable. | integer | bp | - | never blank |
| `measured_resolution_bp` | The study’s positional error (p75) re-measured against curated Confirmed origins (reference/calls/study_resolution.csv). | integer | bp | - | not measurable for this study |

### `elements.tsv`

One row per origin element (A, B2, B3), located in sacCer3 by its sequence. Key: `accession`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `accession` | The element’s stable accession. | text | - | - | never blank |
| `species` | Species. | enum | - | `Saccharomyces cerevisiae` | never blank |
| `assembly` | Assembly of the coordinates. | enum | - | `sacCer3` | the element could not be placed (anchor_status ambiguous or unanchored) |
| `chromosome` | Sequence name. | text | - | - | not placed |
| `start` | First base. | integer | bp, 1-based | - | not placed |
| `end` | Last base. | integer | bp, 1-based, inclusive | - | not placed |
| `strand` | Strand of the element’s own (T-rich) sequence. | enum | - | `+`, `-` | not placed |
| `sequence` | The element sequence as published. | text | - | - | never blank |
| `length` | Length of the sequence. | integer | bp | - | never blank |
| `element_class` | What the element is. | enum | - | `A`, `B2`, `B3` | never blank |
| `element_type` | The evidence for it: experimentally_defined (mapped by mutation or footprinting in a published study; called "confirmed" before 3.0.0-trial.3.2) or predicted (a motif match). | enum | - | `experimentally_defined`, `predicted` | never blank |
| `study_pmid` | The study that defined or predicted it. | pmid | - | - | never blank |
| `origin_accession` | The row the element is primarily linked to: one whose linkage interval contains it before one it overlaps, then the nearest position. | accession | - | - | in no origin |
| `origin_accessions` | Every row the element is linked to: an element may link to more than one origin. An origin built from calls links elements within 500 bp of its position, and any row links elements in its own interval and in the interval of the OriDB v2 record whose accession it carries. | list | - | - | not linked |
| `relation` | How it relates to that origin. | enum | - | `contained`, `overlapping`, `unlinked` | never blank |
| `anchor_status` | How its position was found from its sequence. | enum | - | `unique`, `resolved-by-proximity`, `ambiguous`, `unanchored` | never blank |
| `source_table` | Where the record comes from. | text | - | - | never blank |
| `source_id` | The record’s identifier there. | text | - | - | never blank |
| `source_assembly` | Assembly of the stored coordinates. | enum | - | `sacCer1`, `sacCer2`, `sacCer3` | never blank |
| `source_chromosome` | Stored sequence name. | text | - | - | never blank |
| `source_start` | Stored start. | integer | bp | - | never blank |
| `source_end` | Stored end. | integer | bp | - | never blank |
| `source_strand` | Stored strand. | enum | - | `+`, `-` | none stored |
| `source_name` | Stored name. | text | - | - | none stored |
| `score` | The source’s own score. | decimal | - | - | none stored |
| `source_offset` | v2’s undocumented offset column, carried unchanged. | integer | - | - | none stored |
| `acs_offset` | The offset used to place the 11 bp ACS core. | integer | - | - | not an A element in the ACS frame |
| `core_index` | Index of the ACS core in the stored sequence. | integer | - | - | not an A element in the ACS frame |
| `published_start` | First column of the published sequence in motif_window. | integer | column | - | no motif window |
| `published_end` | Last column of the published sequence in motif_window. | integer | column | - | no motif window |
| `core_match` | How many of the 11 core bases match the canonical ACS. | integer | bases of 11 | - | not scored against the ACS |
| `motif_score` | Score against the element class’s position weight matrix. | decimal | bits | - | not scored |
| `motif_window` | The 33 bp window the score is read from, on the element’s strand. | text | - | - | no window |

### `evidence_matrix.tsv`

One row per origin per registered dataset of its species: whether the dataset’s nearest call supports the origin. Key: `accession`, `dataset_id`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `accession` | The origin. | accession | - | - | never blank |
| `dataset_id` | The dataset (reference/datasets.tsv; release.json tiers.datasets). | text | - | - | never blank |
| `measures` | What the dataset measures. | enum | - | `licensing`, `firing`, `timing`, `orc-without-mcm` | never blank |
| `counts_towards_tier` | Whether the dataset counts towards the tier (its tier_use is counts). | enum | - | `yes`, `no` | never blank |
| `supported` | Whether the call supports the origin: within the support limit, and the origin is the nearest one the call reaches. | enum | - | `yes`, `no` | never blank |
| `call` | The dataset’s nearest call. | text | - | - | never blank |
| `distance_bp` | From the origin midpoint to the call’s anchor. | integer | bp | - | never blank |
| `held_by` | The nearer origin the call supports instead. | accession | - | - | the call is not held by another origin |
| `study_pmid` | The dataset’s publication. | pmid | - | - | never blank |

### `calls.tsv`

One row per registered call: the origin it created or joined, the origin it corroborates or is context for, or (for a dataset that does not build origins) unassigned, with the nearest row. Every MCM call and Ok-seq peak relates to an origin. Key: `dataset_id`, `call`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `dataset_id` | The dataset (reference/datasets.tsv). | text | - | - | never blank |
| `dataset_status` | Whether the dataset is used by this release (active) or registered for a later one (pending). | enum | - | `active`, `pending` | never blank |
| `tier_use` | What the dataset’s calls may do: count, corroborate, or be recorded as context. | enum | - | `counts`, `corroborates`, `context` | never blank |
| `call` | The call’s name in its call file. | text | - | - | never blank |
| `chromosome` | Sequence name. | text | - | - | never blank |
| `anchor` | The point the call is measured from (thickStart or midpoint, per the registry). | integer | bp, 1-based | - | never blank |
| `assignment` | created: the call created the origin named (the best-ranked MCM call of a locus; the peak that positions an Ok-seq-only origin); joined: it joined that origin; corroborates: a corroborating dataset’s call within the support limit of that origin, its nearest; context: a context dataset’s call assigned to that origin; unassigned: a corroborating or context call that reaches no origin. | enum | - | `created`, `joined`, `corroborates`, `context`, `unassigned` | never blank |
| `origin` | The origin it created, joined, corroborates or is context for; for an unassigned call, the nearest row of origins.tsv. Called site before 3.0.0-trial.3.2. | accession | - | - | no origin on that chromosome |
| `distance_bp` | From the call’s anchor to that origin’s position. | integer | bp | - | no origin on that chromosome |

### `v2_associations.tsv`

The v2-to-v3 crosswalk: every OriDB v2 origin record exactly once, with what became of it in this release. Key: `v2_accession`.

| column | meaning | type | unit | values | blank means |
|---|---|---|---|---|---|
| `v2_accession` | The accession OriDB v3 gave the v2 record. | accession | - | - | never blank |
| `species` | Species. | enum | - | `Saccharomyces cerevisiae`, `Schizosaccharomyces pombe` | never blank |
| `legacy_id` | The v2 table and row. | text | - | - | never blank |
| `name` | The v2 record’s published name. | text | - | - | no published name |
| `v2_status` | The tier OriDB v2 gave it. | enum | - | `Confirmed`, `Likely`, `Dubious` | never blank |
| `chromosome` | Sequence name, current assembly. | text | - | - | never blank |
| `start` | The v2 interval on the current assembly. | integer | bp, 1-based | - | never blank |
| `end` | The v2 interval on the current assembly. | integer | bp, 1-based | - | never blank |
| `outcome` | on a v3 origin: an origin carries its accession; merged into a v3 origin: its accession is retired and redirects to the origin it lies at; v2 record: not supported by v3 data: it links to no origin and keeps its accession as a row of that class; withdrawn: retired in an earlier release; not rebuilt: S. pombe, carried from v2 until Phase 11. The first two said "site" before 3.0.0-trial.3.2. | enum | - | `on a v3 origin`, `merged into a v3 origin`, `v2 record: not supported by v3 data`, `withdrawn`, `not rebuilt` | never blank |
| `accession` | Where its accession resolves now: the origin that carries it, the origin it was merged into, or itself. | accession | - | - | never blank |
| `linked_origins` | Every v3 origin it links to (position inside the v2 interval, or within the support limit of it). Called linked_sites before 3.0.0-trial.3.2. | list | - | - | links to no origin |
| `relation` | one-to-many: it links to several origins; many-to-one: an origin it links to links several records. | list | - | `one-to-one`, `one-to-many`, `many-to-one` | links to no origin |
| `needs_curation` | Whether a curator should review the link. | enum | - | `yes`, `no` | never blank |
| `link` | Why the record links to the origin in `accession`. | enum | - | `position inside the v2 interval`, `within tolerance`, `named by the assays that define the origin` | no link to that origin |
| `distance_bp` | From that origin’s position to the v2 midpoint. | integer | bp | - | no link to that origin |
<!-- END generated:data-dictionary -->

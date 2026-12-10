# The data build, step by step

> **Status.** Current: describes the build of the release in `public/data/release.json`.
> Maintained with the code; the counts it needs are read from the release, not written here.

Run the whole build with `bin/build_all.sh` (see the README, *Rebuilding the data*). The
steps write into `build/data`, which starts empty; `bin/write_release.py` writes
`release.json`; the data checks run against `build/data`; and only then does the release
replace `public/data`.

1. `build_from_v2.py` reads the v2 records from the extract, which are sacCer1. A v2 origin
   listed in `reference/retired_v2_sites.tsv` is withdrawn here, after accessions are
   minted (so nothing is renumbered); every record that names the site it was merged into
   is checked to be attached to that site.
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
   activity and no replication time. A call mints a site only if it lies outside the
   support limit of every site already in the table. The step also writes `retired.tsv`,
   every withdrawn accession with its reason and the site it was merged into.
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

6. `write_release.py` writes `release.json` from what the steps recorded, refusing a
   checksum that a step left stale, and adds the data-sources table, the input and
   site-file checksums and the build environment.


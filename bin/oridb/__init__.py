"""The OriDB v3 data build, as one package.

Every step of the build used to be a separate script that read the previous step's
output from build/data, rewrote it, and passed release metadata along in a JSON file
that six steps edited in turn (code review C1, C4). Each script carried its own copy of
the TSV reader and writer, the chromosome numerals and the FASTA reader, with small
differences between the copies.

This package holds the one copy of each, and the stages, which pass tables to each
other in memory:

    inputs -> calls -> sites -> associate_v2 -> attach_evidence -> tier -> values
           -> elements -> release

    tsv          the TSV reader and writer
    coords       chromosome numerals, sequence names, interval helpers
    genome       FASTA directories
    v2           the frozen OriDB v2 extract (reference/v2/), verified on every read
    lift         sacCer1 -> sacCer3 lift-over with a sequence check
    registry     the dataset registry (reference/datasets.tsv) and the call sets
    ranks        per-origin ranks (bin/build_origin_ranks.py is its command line)
    release      the release identifier and the one writer of release.json
    stages/      the build itself; bin/build.py runs it

The stages are documented in docs/pipeline.md. bin/build_all.sh is still the one
command that builds, checks and publishes a release.
"""

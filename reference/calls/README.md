# Call sets

The genome-wide call sets the dataset registry (`../datasets.tsv`) names, and the measured
resolution table its support windows come from. Every file here is verified on every build
against `manifest.json` (sha256, bytes, rows), as the v2 extract is: a file edited in place
stops the build. To replace one deliberately, put the new file in place, run
`python3 bin/update_calls_manifest.py`, update its `source` and `derivation` in the
manifest by hand, and commit both; the diff shows the change for review.

| file | dataset(s) | source | derivation |
|---|---|---|---|
| `foss2024_mcm_sites.bed` | `foss2024_mcm` | Foss et al. 2024, GEO GSE242131 (`GSE242131_17618_CMBSs_chr_coord_rank_082923_1.txt.gz`) | `derive/foss2024_mcm.py` reproduces it byte for byte |
| `mcguffee2013_okseq_initiation_sites.bed` | `mcguffee2013_okseq` | McGuffee et al. 2013, GEO GSE40696, re-analysed on sacCer3 | `DNAReplicationLab/oridb-data-hub` at 8b0a6a5, `pipelines/okseq-mcguffee2013/`; byte-identical to the hub's `sacCer3/mcguffee2013/okseq.initiation_sites.bed` |
| `muller2014_trep_peaks.bed` | `muller2014_trep` | Müller et al. 2014, GEO GSE42243 and GSE48212, reprocessed on sacCer3 | byte-identical to the hub's `sacCer3/muller2014/syncseq.trep.peaks.bed` at 8b0a6a5; the peak caller is not committed anywhere yet |
| `reuter2024_footprints.bed` | `reuter2024_mcm`, `reuter2024_orc_nonorigin` | Reuter et al. 2024, the paper's footprint tables, indexed on the OriDB origin list | transcribed; no conversion code committed yet |
| `study_resolution.csv` | (support windows) | OriDB curation: each study's positional error against Confirmed origins | measuring code not committed yet |
| `reuter2024_chexmix_mcm4_g1_filtered.bed` | `reuter2024_chexmix_mcm4` | Reuter et al. 2024, GEO GSE173527, deposited ChExMix events for Mcm4 in G1 (GSM5269283, GSM5269284) | `derive/reuter2024_chexmix_mcm4.py` reproduces it byte for byte: 350 loci, both replicates, best score at least 100 in each, 200 bp single linkage |

`pending/` is where a call set registered for a later release waits, outside every
released file and outside the `release.json` input manifest; it is empty now. The
filtered Reuter ChExMix set was registered by curator ruling on 10 December 2026 as
corroboration only (`tier_use` `corroborates`, `independent_of_oridb` `no`): it was
called only in the windows the authors selected, so absence of a call is not evidence
against a site. It entered the release with 3.0.0-trial.3, as did the ruling that the
Reuter footprint table (`reuter2024_mcm`) corroborates only.

`derive/` holds code that derives a call set from its public deposit. It is not read by
the build and is not a release input.

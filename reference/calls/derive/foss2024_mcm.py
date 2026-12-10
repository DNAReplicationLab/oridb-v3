#!/usr/bin/env python3
"""Derive reference/calls/foss2024_mcm_sites.bed from the Foss et al. 2024 deposit.

    python3 reference/calls/derive/foss2024_mcm.py GSE242131_17618_CMBSs_chr_coord_rank_082923_1.txt.gz > foss2024_mcm_sites.bed

Input: the ranked MCM binding sites (CMBSs) of Foss et al. 2024 (eLife 12:RP88087,
PMID 38315095), GEO GSE242131 supplementary file
GSE242131_17618_CMBSs_chr_coord_rank_082923_1.txt.gz (sha256
6416f51a80e17ad4f6d90a8bff9c567b90ddc2c5bcdf307742cded45bb4a62b0): 17,618 rows of
chr, coord (a single base, 1-based, sacCer3), abundance and rank.

Output: BED6+4 with a '#' header, one row per site in the deposit's order (rank order):
the single base as a 0-based half-open interval, the name Foss2024_MCM_<rank>, a score
of round(1000 x (n - rank + 1) / n), at least 1, thickStart/thickEnd on the same
base, and the rank and abundance (one decimal) as columns 9 and 10.
"""
import gzip
import sys


def main(path: str) -> None:
    with gzip.open(path, 'rt') as fh:
        rows = [ln.rstrip('\n').split('\t') for ln in fh]
    assert rows[0] == ['chr', 'coord', 'abundance', 'rank'], rows[0]
    body = rows[1:]
    n = len(body)
    out = sys.stdout
    out.write('#chrom\tstart\tend\tname\tscore\tstrand\tthickStart\tthickEnd\trank\tabundance\n')
    for chrom, coord, abundance, rank in body:
        pos, r = int(coord), int(rank)
        score = max(1, round(1000 * (n - r + 1) / n))
        out.write(f'{chrom}\t{pos - 1}\t{pos}\tFoss2024_MCM_{r:05d}\t{score}\t.\t'
                  f'{pos - 1}\t{pos}\t{r}\t{float(abundance):.1f}\n')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])

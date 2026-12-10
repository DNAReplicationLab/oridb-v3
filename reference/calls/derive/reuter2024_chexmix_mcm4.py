#!/usr/bin/env python3
"""Derive reference/calls/reuter2024_chexmix_mcm4_g1_filtered.bed from the GEO deposit.

    python3 reference/calls/derive/reuter2024_chexmix_mcm4.py \\
        GSM5269283_Mcm4wt_G1_1.bed.gz GSM5269284_Mcm4wt_G1_2.bed.gz \\
        reference/calls/foss2024_mcm_sites.bed ORIGINS_TSV > reuter2024_chexmix_mcm4_g1_filtered.bed

Inputs:

  * the two ChExMix event files Reuter et al. 2024 (Nat Commun 15:7306, PMID 39181881)
    deposited for Mcm4 in G1, GEO GSE173527: GSM5269283_Mcm4wt_G1_1.bed.gz (sha256
    f9941aaef1ae994cf5c22b4b6acd6a51c11024d276a05553afd6e2a9fbf234d1) and
    GSM5269284_Mcm4wt_G1_2.bed.gz (sha256
    598adb222fdf3108821b1401fc0f6b038ebd09a1d076cc17edc47496d0fce669), from
    https://ftp.ncbi.nlm.nih.gov/geo/samples/GSM5269nnn/GSM526928{3,4}/suppl/.
    Each is a track line and BED5 rows of 1 bp events (chrom, start, end, ChExMix,
    score); the score is int(min(-10 log2 q, 1000)).
  * the Foss 2024 call set (reference/calls/foss2024_mcm_sites.bed), and an OriDB
    origins.tsv holding the v2 records on sacCer3, for the four annotation columns only.
    The committed file was made with the origins.tsv of release 3.0.0-trial.2.1
    (`git show a8494f7:public/data/origins.tsv`); the filter itself reads neither.

The filter (reuter_chexmix_assessment.md, 9 Dec 2026):

  1. An event's position is its BED end (1-based).
  2. Events of both replicates are pooled and merged into loci by single linkage at
     200 bp (MERGE_BP).
  3. A locus is kept if it has events in both replicates and its best score in each
     replicate is at least 100 (MIN_SCORE; about q <= 1e-3).
  4. Its position is the median of its top-scoring events (the lower of two middles).

Output: BED6+9 with a '#' header, sorted by chromosome name as a string (chrI, chrII, chrIII, chrIV, chrIX, chrV, ...)
and then position, named Reuter2024_ChExMix_Mcm4G1_NNN: the locus position as a 1 bp
interval, the lower of the two replicates' best scores, the span and number of events,
each replicate's best score, and the nearest Foss 2024 call's rank (when within 500 bp)
and distance, and the distance to the nearest Confirmed site carried from v2 (the
release's `status`, not `v2_status`) and to any v2 record (0 inside).
"""
import bisect
import gzip
import sys

MERGE_BP = 200
MIN_SCORE = 100
FOSS_RANK_WITHIN_BP = 500
HEADER = ['chrom', 'start', 'end', 'name', 'score', 'strand', 'events_start', 'events_end',
          'n_events', 'score_rep1', 'score_rep2', 'nearest_foss_rank', 'dist_to_foss_bp',
          'dist_to_Confirmed_bp', 'dist_to_any_v2_record_bp']


def events(path, rep):
    with gzip.open(path, 'rt') as fh:
        for line in fh:
            if line.startswith('track') or not line.strip():
                continue
            chrom, _start, end, _name, score = line.rstrip('\n').split('\t')[:5]
            yield chrom, int(end), int(score), rep


def loci(evts):
    by_chrom = {}
    for e in evts:
        by_chrom.setdefault(e[0], []).append(e)
    out = []
    for chrom, xs in by_chrom.items():
        xs.sort(key=lambda e: e[1])
        cur = []
        for e in xs:
            if cur and e[1] - cur[-1][1] > MERGE_BP:
                out.append(cur)
                cur = []
            cur.append(e)
        if cur:
            out.append(cur)
    return out


def main(rep1, rep2, foss_path, origins_path):
    evts = list(events(rep1, 1)) + list(events(rep2, 2))
    foss = {}
    with open(foss_path) as fh:
        for line in fh:
            if line.startswith('#'):
                continue
            f = line.rstrip('\n').split('\t')
            foss.setdefault(f[0], []).append((int(f[6]) + 1, int(f[8])))
    for c in foss:
        foss[c].sort()
    v2, confirmed = {}, {}
    with open(origins_path) as fh:
        head = fh.readline().rstrip('\n').split('\t')
        for line in fh:
            r = dict(zip(head, line.rstrip('\n').split('\t')))
            if r['assembly'] != 'sacCer3' or not r['legacy_id']:
                continue
            iv = (int(r['start']), int(r['end']))
            v2.setdefault(r['chromosome'], []).append(iv)
            if r['status'] == 'Confirmed':
                confirmed.setdefault(r['chromosome'], []).append(iv)

    def to_intervals(table, chrom, p):
        ivs = table.get(chrom)
        if not ivs:
            return ''
        return str(min(max(0, s - p, p - e) for s, e in ivs))

    kept = []
    for cl in loci(evts):
        best = {1: -1, 2: -1}
        for e in cl:
            best[e[3]] = max(best[e[3]], e[2])
        if min(best.values()) < MIN_SCORE:
            continue
        top = max(e[2] for e in cl)
        tops = sorted(e[1] for e in cl if e[2] == top)
        kept.append((cl[0][0], tops[(len(tops) - 1) // 2], cl, best))
    kept.sort(key=lambda k: (k[0], k[1]))
    out = sys.stdout
    out.write('#' + '\t'.join(HEADER) + '\n')
    for i, (chrom, pos, cl, best) in enumerate(kept, start=1):
        fs = foss.get(chrom, [])
        j = bisect.bisect_left(fs, (pos, -1))
        near = min((abs(fs[k][0] - pos), fs[k][1]) for k in (j - 1, j) if 0 <= k < len(fs))
        span = sorted(e[1] for e in cl)
        row = [chrom, pos - 1, pos, f'Reuter2024_ChExMix_Mcm4G1_{i:03d}', min(best.values()), '.',
               span[0], span[-1], len(cl), best[1], best[2],
               near[1] if near[0] <= FOSS_RANK_WITHIN_BP else '', near[0],
               to_intervals(confirmed, chrom, pos), to_intervals(v2, chrom, pos)]
        out.write('\t'.join(str(x) for x in row) + '\n')


if __name__ == '__main__':
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])

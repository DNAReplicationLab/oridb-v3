"""Lift S. cerevisiae coordinates from sacCer1 to sacCer3, with a sequence check.

OriDB v2 records are sacCer1. Every released cerevisiae interval (origins, assay
records and ARS-negative fragments) is lifted with the UCSC chain committed in reference/,
and with both FASTA directories supplied the sacCer1 interval is compared base for base
with the sacCer3 interval it maps to. The outcome is recorded per row in `lift_status`:

  identical            sequence unchanged between assemblies
  same-length-mismatch same length and no indel inside the interval: one or more
                       substitutions - the assembly sequence was revised; the mapping
                       is still correct
  compensating-indels  same length, but the chain has an insertion and a deletion
                       inside the interval that cancel out; read from the chain's own
                       alignment blocks, not from the lengths (code review P10)
  length-changed       an indel inside the interval, so its length changes
  unverified           lifted, but no FASTA was supplied to check it
  unmapped             the chain has no alignment for an endpoint (none in v2 data).
                       FATAL unless the record is listed in
                       reference/lift_exceptions.tsv: an unmapped record keeps its
                       sacCer1 coordinates, and evidence.tsv has no assembly column,
                       so nothing downstream would notice (code review P3).
  not-required         S. pombe (ASM294v2 already), or a site with no v2 record

Chromosome naming: UCSC calls sacCer1 chromosomes chr1..chr16 and sacCer3 chrI..chrXVI.
The released files carry the sacCer3 name in `chromosome` and the sacCer1 name in
`source_chromosome`.
"""
from __future__ import annotations

import gzip
import hashlib
import sys

from .coords import CHR_NUM
from .genome import load_fasta_dir
from .paths import REFERENCE
from .tsv import read_tsv

try:
    from pyliftover import LiftOver
except ImportError:  # pragma: no cover
    sys.exit('pyliftover is required: pip install -r requirements.txt')

CHAIN = REFERENCE / 'sacCer1ToSacCer3.over.chain.gz'
CHAIN_SOURCE = ('https://hgdownload.soe.ucsc.edu/goldenPath/sacCer1/liftOver/'
                'sacCer1ToSacCer3.over.chain.gz')
# Records allowed to come out of the lift `unmapped`, keyed by file and record:
# origins.tsv by accession, evidence.tsv by source_table:source_id and
# ars_negative_fragments.tsv by fragment_id. See reference/README.md.
EXCEPTIONS = REFERENCE / 'lift_exceptions.tsv'
LIFT_COLUMNS = ('source_assembly', 'source_chromosome', 'source_start', 'source_end',
                'lift_status')
CHANGED = ('same-length-mismatch', 'compensating-indels', 'length-changed')


def chain_blocks(path) -> dict[str, list[tuple[int, int]]]:
    """The chain's ungapped alignment blocks, per source sequence, as 0-based
    half-open source intervals. An interval inside one block has no indel."""
    blocks: dict[str, list[tuple[int, int]]] = {}
    name, t = '', 0
    with gzip.open(path, 'rt') as fh:
        for line in fh:
            f = line.split()
            if not f:
                continue
            if f[0] == 'chain':
                name, t = f[2], int(f[5])
                continue
            size = int(f[0])
            blocks.setdefault(name, []).append((t, t + size))
            t += size + (int(f[1]) if len(f) > 1 else 0)
    for v in blocks.values():
        v.sort()
    return blocks


def read_exceptions(path=EXCEPTIONS) -> set[tuple[str, str]]:
    if not path.exists():
        sys.exit(f'missing {path}: it lists the records allowed to stay unmapped '
                 '(header only if there are none)')
    header, rows = read_tsv(path)
    if header[:3] != ['file', 'record', 'reason']:
        sys.exit(f'{path}: expected columns file, record, reason; found {header}')
    rows = [r for r in rows if any(v.strip() for v in r.values())]
    blank = [r['record'] for r in rows if not r.get('reason', '').strip()]
    if blank:
        sys.exit(f'{path}: every exception needs a reason; none given for {blank}')
    return {(r['file'], r['record']) for r in rows}


def record_id(filename: str, r: dict[str, str]) -> str:
    """The key a record is listed under in reference/lift_exceptions.tsv."""
    if filename == 'evidence.tsv':
        return f"{r.get('source_table', '')}:{r.get('source_id', '')}"
    return r.get('accession', r.get('fragment_id', ''))


class Lifter:
    """sacCer1 -> sacCer3 for one build: the chain, its blocks and, when both are
    given, the two assemblies for the sequence check."""

    def __init__(self, sacCer1: str | None, sacCer3: str | None) -> None:
        if not CHAIN.exists():
            sys.exit(f'missing chain file: {CHAIN}')
        self.lo = LiftOver(str(CHAIN))
        self.blocks = chain_blocks(CHAIN)
        self.sc1 = load_fasta_dir(sacCer1)
        self.sc3 = load_fasta_dir(sacCer3)
        self.verify = bool(self.sc1 and self.sc3)
        if not self.verify:
            print('WARNING: no FASTA supplied - lifting without sequence verification',
                  file=sys.stderr)
        self._memo: dict[tuple[str, int, int], tuple[str, int, int, str]] = {}

    def _in_one_block(self, src: str, start: int, end: int) -> bool:
        return any(a <= start - 1 and end <= b for a, b in self.blocks.get(src, ()))

    def lift(self, chrom: str, start: int, end: int) -> tuple[str, int, int, str]:
        """(sacCer3 name, start, end, status) for a 1-based sacCer1 interval named the
        sacCer3 way (chrIV)."""
        key = (chrom, start, end)
        if key not in self._memo:
            self._memo[key] = self._lift(chrom, start, end)
        return self._memo[key]

    def _lift(self, chrom: str, start: int, end: int) -> tuple[str, int, int, str]:
        src = 'chr%d' % CHR_NUM[chrom]
        a = self.lo.convert_coordinate(src, start - 1)
        b = self.lo.convert_coordinate(src, end - 1)
        if not a or not b:
            return '', 0, 0, 'unmapped'
        (ca, pa, sa, _), (cb, pb, sb, _) = a[0], b[0]
        if ca != cb or sa != '+' or sb != '+' or pb < pa:
            return '', 0, 0, 'unmapped'
        ns, ne = pa + 1, pb + 1
        if not self.verify:
            return ca, ns, ne, 'unverified'
        s1, s3 = self.sc1[src][start - 1:end], self.sc3[ca][ns - 1:ne]
        if s1 == s3:
            status = 'identical'
        elif len(s1) != len(s3):
            status = 'length-changed'
        elif self._in_one_block(src, start, end):
            status = 'same-length-mismatch'
        else:
            status = 'compensating-indels'
        return ca, ns, ne, status

    def lift_row(self, r: dict[str, str]) -> None:
        """Lift one released row in place, adding the five lift columns in order.

        A row is cerevisiae if its key names it so (ODB-SC- accessions, sc_ fragments)
        or it declares assembly sacCer1 (a curated fragment, named for its study). An
        unmapped row keeps its sacCer1 coordinates; check() decides whether that is
        allowed."""
        key = r.get('accession', r.get('fragment_id', ''))
        cerevisiae = (key.startswith('ODB-SC-') or key.startswith('sc_')
                      or r.get('assembly') == 'sacCer1')
        if not cerevisiae:
            r['source_assembly'] = 'ASM294v2'
            r['source_chromosome'] = r['chromosome']
            r['source_start'], r['source_end'] = r['start'], r['end']
            r['lift_status'] = 'not-required'
            return
        new_chr, ns, ne, status = self.lift(r['chromosome'], int(r['start']), int(r['end']))
        r['source_assembly'] = 'sacCer1'
        r['source_chromosome'] = 'chr%d' % CHR_NUM[r['chromosome']]
        r['source_start'], r['source_end'] = r['start'], r['end']
        r['lift_status'] = status
        if status == 'unmapped':
            return
        r['chromosome'], r['start'], r['end'] = new_chr, str(ns), str(ne)
        if 'assembly' in r:
            r['assembly'] = 'sacCer3'


def check(tables: list[tuple[str, list[dict[str, str]]]]) -> None:
    """Every unmapped row is listed in reference/lift_exceptions.tsv, and every row
    listed there is unmapped, so the table cannot go stale."""
    excepted = read_exceptions()
    unmapped, excused = [], set()
    for filename, rows in tables:
        for r in rows:
            if r.get('lift_status') != 'unmapped':
                continue
            rid = record_id(filename, r)
            if (filename, rid) in excepted:
                excused.add((filename, rid))
            else:
                unmapped.append(f"{filename} {rid} ({r['source_chromosome']}:"
                                f"{r['source_start']}-{r['source_end']})")
    if unmapped:
        sys.exit(f'{len(unmapped)} sacCer1 record(s) have an endpoint the chain cannot map '
                 'to sacCer3, and are not listed in reference/lift_exceptions.tsv:\n  '
                 + '\n  '.join(unmapped)
                 + '\nCorrect the coordinates at their source, or list the record with a '
                   'reason if it must be published on sacCer1.')
    stale = sorted(excepted - excused)
    if stale:
        sys.exit('reference/lift_exceptions.tsv lists record(s) that are not unmapped: '
                 + ', '.join(f'{f} {r}' for f, r in stale) + ' - remove them')


def summary(tables: list[tuple[str, list[dict[str, str]]]], verified: bool) -> tuple[dict, dict]:
    """The release.json `lift` block and the `lift-sequence` known issue, counted over
    the lifted rows in table order."""
    counts: dict[str, int] = {}
    affected: set[str] = set()
    for _, rows in tables:
        for r in rows:
            if r.get('source_assembly') != 'sacCer1':
                continue
            status = r['lift_status']
            counts[status] = counts.get(status, 0) + 1
            if status != 'identical':
                affected.add(r.get('accession', r.get('fragment_id', '')))
    block = {
        'from': 'sacCer1', 'to': 'sacCer3',
        'chain': 'reference/sacCer1ToSacCer3.over.chain.gz',
        'chain_md5': hashlib.md5(CHAIN.read_bytes()).hexdigest(),
        'chain_source': CHAIN_SOURCE,
        'tool': 'pyliftover',
        'sequence_verified': verified,
        'record_counts': counts,
        'note': ('Systematic names are NOT recomputed. They are coordinate-derived labels '
                 'from the v2 build and are cited as such in the literature, so they stay '
                 'fixed; a name like X-212 therefore need not match the lifted midpoint.'),
    }
    changed = sum(counts.get(s, 0) for s in CHANGED)
    # Origins and ARS-negative fragments are listed apart: the list headed "the
    # origins affected" once held 51 fragment identifiers (code review P10).
    origins_hit = sorted(a for a in affected if a.startswith('ODB-'))
    fragments_hit = sorted(a for a in affected if not a.startswith('ODB-'))
    issue = {
        'id': 'lift-sequence',
        'text': f'{changed} lifted cerevisiae records do not have identical sequence in '
                'sacCer3: substitutions, an insertion and a deletion that cancel out, or an '
                'indel that changes the interval length (lift_status says which). Each '
                'mapping was checked and is correctly placed; it is the 2003 assembly '
                'sequence that was revised. Intervals whose length changed are worth a '
                f'curator review. {len(origins_hit)} origins are affected, through their own '
                f'interval or an assay record, and so are {len(fragments_hit)} records in '
                'ars_negative_fragments.tsv, listed under fragments. The origins are:',
        'accessions': origins_hit,
        'fragments': fragments_hit,
    }
    return block, issue

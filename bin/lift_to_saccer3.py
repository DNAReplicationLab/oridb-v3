#!/usr/bin/env python3
"""Lift the S. cerevisiae coordinates of a release from sacCer1 to sacCer3.

Step 2 of the data pipeline: `bin/build_from_v2.py` extracts the OriDB v2 records,
which are sacCer1; this script rewrites them onto the current assembly. It is
idempotent in the sense that it refuses to run twice - a release whose cerevisiae
rows already say sacCer3 is left alone.

    python3 bin/lift_to_saccer3.py [--sacCer3 DIR] [--sacCer1 DIR]

With both FASTA directories supplied, every lifted interval is additionally checked
by sequence: the sacCer1 interval is compared base for base with the sacCer3 interval
it maps to, and the outcome recorded per record in `lift_status`.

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

S. pombe records are ASM294v2 already and are passed through untouched.

Chromosome naming: UCSC calls sacCer1 chromosomes chr1..chr16 and sacCer3 chrI..chrXVI.
The released files therefore carry the sacCer3 name in `chromosome` and the sacCer1 name
in `source_chromosome`; OriDB v2 itself stored a bare integer.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
from pathlib import Path

try:
    from pyliftover import LiftOver
except ImportError:  # pragma: no cover
    sys.exit("pyliftover is required: pip install pyliftover")

ROOT = Path(__file__).resolve().parent.parent
# The build directory (see bin/build_from_v2.py); release.partial.json carries the
# release metadata to bin/write_release.py, the only writer of release.json.
DATA = Path(os.environ.get('ORIDB_BUILD_DIR', ROOT / 'build' / 'data'))
PARTIAL = 'release.partial.json'
CHAIN = ROOT / 'reference' / 'sacCer1ToSacCer3.over.chain.gz'
# Records allowed to come out of the lift `unmapped`. Keyed by file and record:
# origins.tsv by accession, evidence.tsv by source_table:source_id and
# refuted_fragments.tsv by fragment_id. See reference/README.md.
EXCEPTIONS = ROOT / 'reference' / 'lift_exceptions.tsv'

ROMAN = ['', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X',
         'XI', 'XII', 'XIII', 'XIV', 'XV', 'XVI']
ROMAN_TO_NUM = {'chr' + r: i for i, r in enumerate(ROMAN) if r}


def read_tsv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    lines = path.read_text(encoding='utf-8').rstrip('\n').split('\n')
    header = lines[0].split('\t')
    return header, [dict(zip(header, l.split('\t'))) for l in lines[1:]]


def write_tsv(path: Path, header: list[str], rows: list[dict[str, str]]) -> None:
    with path.open('w', encoding='utf-8') as fh:
        fh.write('\t'.join(header) + '\n')
        for r in rows:
            fh.write('\t'.join(str(r.get(c, '')) for c in header) + '\n')


def record_id(filename: str, r: dict[str, str]) -> str:
    """The key a record is listed under in reference/lift_exceptions.tsv."""
    if filename == 'evidence.tsv':
        return f"{r.get('source_table', '')}:{r.get('source_id', '')}"
    return r.get('accession', r.get('fragment_id', ''))


def read_exceptions(path: Path) -> set[tuple[str, str]]:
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


def chain_blocks(path: Path) -> dict[str, list[tuple[int, int]]]:
    """The chain's ungapped alignment blocks, per source sequence, as 0-based
    half-open source intervals. An interval inside one block has no indel."""
    import gzip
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


def load_fasta_dir(d: str | None) -> dict[str, str]:
    """Read every chr*.fa in a directory, keyed by the name in the FASTA header."""
    if d is None:
        return {}
    seqs = {}
    for p in sorted(glob.glob(os.path.join(d, 'chr*.fa'))):
        text = Path(p).read_text()
        name = text.split('\n', 1)[0][1:].strip().split()[0]
        seqs[name] = ''.join(text.split('\n')[1:]).upper()
    return seqs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sacCer1', help='directory of sacCer1 chr*.fa (OriDB v2 ships these)')
    ap.add_argument('--sacCer3', help='directory of sacCer3 chr*.fa from UCSC bigZips')
    args = ap.parse_args()

    if not CHAIN.exists():
        sys.exit(f'missing chain file: {CHAIN}')
    lo = LiftOver(str(CHAIN))
    blocks = chain_blocks(CHAIN)

    def in_one_block(src: str, start: int, end: int) -> bool:
        return any(a <= start - 1 and end <= b for a, b in blocks.get(src, ()))
    excepted = read_exceptions(EXCEPTIONS)
    sc1 = load_fasta_dir(args.sacCer1)
    sc3 = load_fasta_dir(args.sacCer3)
    verify = bool(sc1 and sc3)
    if not verify:
        print('WARNING: no FASTA supplied - lifting without sequence verification',
              file=sys.stderr)

    def lift(chrom: str, start: int, end: int) -> tuple[str, int, int, str]:
        src = 'chr%d' % ROMAN_TO_NUM[chrom]
        a = lo.convert_coordinate(src, start - 1)
        b = lo.convert_coordinate(src, end - 1)
        if not a or not b:
            return '', 0, 0, 'unmapped'
        (ca, pa, sa, _), (cb, pb, sb, _) = a[0], b[0]
        if ca != cb or sa != '+' or sb != '+' or pb < pa:
            return '', 0, 0, 'unmapped'
        ns, ne = pa + 1, pb + 1
        if not verify:
            return ca, ns, ne, 'unverified'
        s1, s3 = sc1[src][start - 1:end], sc3[ca][ns - 1:ne]
        if s1 == s3:
            status = 'identical'
        elif len(s1) != len(s3):
            status = 'length-changed'
        elif in_one_block(src, start, end):
            status = 'same-length-mismatch'
        else:
            status = 'compensating-indels'
        return ca, ns, ne, status

    counts: dict[str, int] = {}
    affected: set[str] = set()
    unmapped: list[str] = []
    excused: set[tuple[str, str]] = set()
    lifted: list[tuple[Path, list[str], list[dict[str, str]], str]] = []
    # The refuted fragments are cerevisiae intervals like any other and were
    # published on sacCer1 for one release because they were not in this list.
    for filename in ('origins.tsv', 'evidence.tsv', 'refuted_fragments.tsv'):
        path = DATA / filename
        header, rows = read_tsv(path)

        for col in ('source_assembly', 'source_chromosome', 'source_start',
                    'source_end', 'lift_status'):
            if col not in header:
                header.append(col)

        for r in rows:
            # origins and evidence are keyed by accession, the fragments by their
            # source and row id; every fragment is cerevisiae. A curated fragment
            # (reference/curated_ars_assays.tsv) is named for its study, not for a
            # v2 table, so the assembly it declares decides as well.
            key = r.get('accession', r.get('fragment_id', ''))
            cerevisiae = (key.startswith('ODB-SC-') or key.startswith('sc_')
                          or r.get('assembly') == 'sacCer1')
            # origins.tsv carries the assembly; evidence.tsv does not.
            already = r.get('assembly') == 'sacCer3' or r.get('lift_status') not in (None, '')
            if already:
                sys.exit(f'{filename} appears to be lifted already - nothing to do')
            if not cerevisiae:
                r['source_assembly'] = 'ASM294v2'
                r['source_chromosome'] = r['chromosome']
                r['source_start'], r['source_end'] = r['start'], r['end']
                r['lift_status'] = 'not-required'
                continue

            src_chr = 'chr%d' % ROMAN_TO_NUM[r['chromosome']]
            new_chr, ns, ne, status = lift(r['chromosome'], int(r['start']), int(r['end']))
            counts[status] = counts.get(status, 0) + 1
            if status not in ('identical', 'not-required'):
                affected.add(key)
            r['source_assembly'] = 'sacCer1'
            r['source_chromosome'] = src_chr
            r['source_start'], r['source_end'] = r['start'], r['end']
            r['lift_status'] = status
            if status == 'unmapped':
                rid = record_id(filename, r)
                if (filename, rid) in excepted:
                    excused.add((filename, rid))
                else:
                    unmapped.append(f'{filename} {rid} ({src_chr}:{r["start"]}-{r["end"]})')
                continue
            r['chromosome'], r['start'], r['end'] = new_chr, str(ns), str(ne)
            if 'assembly' in r:
                r['assembly'] = 'sacCer3'

        lifted.append((path, header, rows, filename))

    # Checked before anything is written, so a failed lift leaves the extract as it was.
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
    for path, header, rows, filename in lifted:
        write_tsv(path, header, rows)
        print(f'{filename}: {len(rows)} rows written')

    # Release metadata
    rel = json.loads((DATA / PARTIAL).read_text())
    # The release date is set once, by build_from_v2.py, from the committed
    # RELEASE_DATE. Re-stamping it here with today's date would make every
    # rebuild differ from the committed release for no reason.
    rel['assemblies']['sacCer3'] = {
        'species': 'Saccharomyces cerevisiae',
        'ucsc_db': 'sacCer3',
        'sequence_naming': 'UCSC roman (chrI..chrXVI)',
        'note': ('Lifted from sacCer1 with the UCSC chain file. Each record keeps its '
                 'original sacCer1 position in source_chromosome/source_start/source_end '
                 'and the outcome of a base-for-base sequence check in lift_status.'),
    }
    rel['assemblies'].pop('sacCer1', None)
    rel['lift'] = {
        'from': 'sacCer1', 'to': 'sacCer3',
        'chain': 'reference/sacCer1ToSacCer3.over.chain.gz',
        'chain_md5': hashlib.md5(CHAIN.read_bytes()).hexdigest(),
        'chain_source': ('https://hgdownload.soe.ucsc.edu/goldenPath/sacCer1/liftOver/'
                         'sacCer1ToSacCer3.over.chain.gz'),
        'tool': 'pyliftover',
        'sequence_verified': verify,
        'record_counts': counts,
        'note': ('Systematic names are NOT recomputed. They are coordinate-derived labels '
                 'from the v2 build and are cited as such in the literature, so they stay '
                 'fixed; a name like X-212 therefore need not match the lifted midpoint.'),
    }
    changed = (counts.get('same-length-mismatch', 0) + counts.get('compensating-indels', 0)
               + counts.get('length-changed', 0))
    # Origins and ARS-negative fragments are listed apart: the list headed "the
    # origins affected" once held 51 fragment identifiers (code review P10).
    origins_hit = sorted(a for a in affected if a.startswith('ODB-'))
    fragments_hit = sorted(a for a in affected if not a.startswith('ODB-'))
    rel['known_issues'].append({
        'id': 'lift-sequence',
        'text': f'{changed} lifted cerevisiae records do not have identical sequence in '
                'sacCer3: substitutions, an insertion and a deletion that cancel out, or an '
                'indel that changes the interval length (lift_status says which). Each '
                'mapping was checked and is correctly placed; it is the 2003 assembly '
                'sequence that was revised. Intervals whose length changed are worth a '
                f'curator review. {len(origins_hit)} origins are affected, through their own '
                f'interval or an assay record, and so are {len(fragments_hit)} records in '
                'refuted_fragments.tsv, listed under fragments. The origins are:',
        'accessions': origins_hit,
        'fragments': fragments_hit,
    })
    # Every file this step rewrites gets its checksum refreshed here, where it is
    # rewritten. refuted_fragments.tsv was left out, so its md5 was stale at the end
    # of every build and a PHP step existed only to repair it (code review P10, T4).
    # bin/write_release.py now refuses a stale entry rather than repairing it.
    for _, _, _, f in lifted:
        rel['files'][f]['md5'] = hashlib.md5((DATA / f).read_bytes()).hexdigest()
    (DATA / PARTIAL).write_text(json.dumps(rel, indent=2) + '\n')

    print('lift outcomes:', counts)


if __name__ == '__main__':
    main()

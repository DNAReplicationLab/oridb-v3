"""Chromosome names and intervals.

Released coordinates are 1-based and fully closed. OriDB v2 stored chromosomes as
bare integers; the release names them as UCSC does for S. cerevisiae (chrI..chrXVI)
and as PomBase does for S. pombe (I, II, III). The sacCer1 chain file names sacCer1
chromosomes chr1..chr16.
"""
from __future__ import annotations

import decimal

ROMAN = ['', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X',
         'XI', 'XII', 'XIII', 'XIV', 'XV', 'XVI']
# 'chrIV' -> 4. A name map, not the numeral list above.
CHR_NUM = {'chr' + r: i for i, r in enumerate(ROMAN) if r}


def seqname(species: str, chrom: int) -> str:
    """The released sequence name of v2 chromosome `chrom`: UCSC naming for
    cerevisiae ('sc'), PomBase naming for pombe ('sp')."""
    return ('chr' if species == 'sc' else '') + ROMAN[chrom]


def chrom_number(name: str) -> int:
    """chrIV -> 4 and IV -> 4."""
    return CHR_NUM[name] if name.startswith('chr') else ROMAN.index(name)


def sacCer1_name(name: str) -> str:
    """chrIV -> chr4, the chain file's name for the same chromosome in sacCer1."""
    return 'chr%d' % CHR_NUM[name]


def systematic(chrom: int, start: int, end: int) -> str:
    """OriDB's systematic name: numeral + '-' + midpoint in kb, rounded half up."""
    n = int(decimal.Decimal((start + end) / 2000).quantize(0, rounding=decimal.ROUND_HALF_UP))
    return f'{ROMAN[chrom]}-{n}'


def midpoint(start: int, end: int) -> int:
    """The midpoint of a 1-based closed interval, as the release takes it."""
    return (start + end) // 2


def bed_anchor(bed_start: int, bed_end: int, thick_start: int | None, anchor: str) -> int:
    """A call's anchor in the release's 1-based coordinates: the BED thickStart, or the
    midpoint of the called interval [start + 1, end] (code review P9)."""
    if anchor == 'thickStart':
        return int(thick_start) + 1
    return (bed_start + 1 + bed_end) // 2

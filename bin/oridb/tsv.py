"""The one TSV reader and writer (code review C1).

Five scripts each carried a reader and a writer, and the writers differed: one
replaced tabs and newlines inside a value, one replaced tabs only, one neither. The
released tables are written by write_tsv below, which replaces both with a space, so a
value can never break a row. Readers keep every field as a string; the tables are
plain tab-separated text with one header line, no quoting and no comments.
"""
from __future__ import annotations

import csv
from pathlib import Path

Row = dict[str, str]


def read_tsv(path: Path, *, hash_header: bool = False) -> tuple[list[str], list[Row]]:
    """Header and rows of a TSV file. With hash_header, a leading '#' on the header
    line is dropped (the call-set BEDs and some reference tables carry one)."""
    lines = path.read_text(encoding='utf-8').rstrip('\n').split('\n')
    head = lines[0].lstrip('#') if hash_header else lines[0]
    header = head.split('\t')
    return header, [dict(zip(header, ln.split('\t'))) for ln in lines[1:]]


def read_rows(path: Path) -> list[Row]:
    """The rows of a TSV file, without the header."""
    return read_tsv(path)[1]


def read_reference(path: Path) -> list[Row]:
    """A committed reference table: an absent file is an empty table, and a blank
    line (as a hand-edited file may end with) is not a row."""
    if not path.exists():
        return []
    lines = path.read_text(encoding='utf-8').rstrip('\n').split('\n')
    header = lines[0].split('\t')
    return [dict(zip(header, ln.split('\t'))) for ln in lines[1:] if ln.strip()]


def read_csv(path: Path) -> list[Row]:
    """A comma-separated table with a header line."""
    with path.open(newline='', encoding='utf-8') as fh:
        return list(csv.DictReader(fh))


def read_bed_records(path: Path) -> list[Row]:
    """A BED file as rows. A file whose first line starts with '#' names its columns
    there; otherwise the standard column names apply. Track lines are skipped."""
    lines = [ln for ln in path.read_text(encoding='utf-8').rstrip('\n').split('\n')
             if ln and not ln.startswith('track')]
    if path.suffix == '.bed' and not lines[0].startswith('#'):
        header = ['chrom', 'start', 'end', 'name', 'score', 'strand', 'thickStart', 'thickEnd']
        return [dict(zip(header, ln.split('\t'))) for ln in lines]
    header = lines[0].lstrip('#').split('\t')
    return [dict(zip(header, ln.split('\t'))) for ln in lines[1:] if not ln.startswith('#')]


def clean(value: object) -> str:
    """A value as a TSV field: tabs and newlines would break the row."""
    return str(value).replace('\t', ' ').replace('\n', ' ')


def dumps_tsv(header: list[str], rows: list[Row]) -> str:
    """The text write_tsv writes. A column a row lacks is written empty."""
    out = ['\t'.join(header)]
    out += ['\t'.join(clean(r.get(c, '')) for c in header) for r in rows]
    return '\n'.join(out) + '\n'


def write_tsv(path: Path, header: list[str], rows: list[Row]) -> None:
    path.write_text(dumps_tsv(header, rows), encoding='utf-8')

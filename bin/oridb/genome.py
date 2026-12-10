"""Assembly sequence, read from the chr*.fa files bin/fetch_genomes.py downloads and
verifies against reference/genomes.tsv."""
from __future__ import annotations

import glob
import os
from pathlib import Path


def load_fasta_dir(d: str | os.PathLike | None) -> dict[str, str]:
    """Every chr*.fa in a directory, uppercased, keyed by the name in its header."""
    if d is None:
        return {}
    seqs = {}
    for p in sorted(glob.glob(os.path.join(str(d), 'chr*.fa'))):
        text = Path(p).read_text()
        name = text.split('\n', 1)[0][1:].strip().split()[0]
        seqs[name] = ''.join(text.split('\n')[1:]).upper()
    return seqs


def rc(s: str) -> str:
    """Reverse complement of an uppercase ACGT string."""
    return s.translate(str.maketrans('ACGT', 'TGCA'))[::-1]

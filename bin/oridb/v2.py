"""The frozen OriDB v2 extract in reference/v2/, read and verified.

The extract is an immutable snapshot of the v2 tables this pipeline reads, with a
manifest (columns, rows, md5) checked on every read. A v2 record that needs correcting
is corrected in an overlay table under reference/, never by editing these files. The
48 MB dump the extract was taken from is held offline; bin/extract_v2.py recreates the
extract from it. This module also holds the two text conversions every v2 value goes
through (MySQL escapes and mis-decoded UTF-8) and the one form of a first author.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys

from .paths import REFERENCE, ROOT

V2 = REFERENCE / 'v2'
V2_MANIFEST = V2 / 'manifest.json'
# Every v2 table read in this build, for provenance.source_tables (code review P12).
LOADED: set[str] = set()


def v2_manifest() -> dict:
    """The frozen extract's manifest, or a pointer at how to recreate it."""
    if not V2_MANIFEST.exists():
        sys.exit(f'missing {V2_MANIFEST.relative_to(ROOT)}. The v2 extract is part of this '
                 f'repository; if it has been deleted, recreate it with '
                 f'bin/extract_v2.py DUMP.sql.')
    return json.loads(V2_MANIFEST.read_text(encoding='utf-8'))


def load_table(table: str, manifest: dict | None = None) -> list[dict[str, str]]:
    """One table of the frozen v2 extract, verified against the manifest.

    The extract is an immutable snapshot of what OriDB v2 held: the md5 check is
    what makes "v2_status" and the provenance in release.json mean something. A
    v2 record that needs correcting is corrected in an overlay table under
    reference/ - the way curated_ars_assays.tsv and ars_assay_strength.tsv
    already work - and never by editing these files. See reference/v2/README.md.
    """
    manifest = manifest if manifest is not None else v2_manifest()
    entry = manifest['tables'].get(table)
    if entry is None:
        sys.exit(f'{table}: not in the v2 extract manifest')
    path = V2 / entry['file']
    if not path.exists():
        sys.exit(f'missing {path.relative_to(ROOT)}: recreate it with bin/extract_v2.py')
    digest = hashlib.md5(path.read_bytes()).hexdigest()
    if digest != entry['md5']:
        sys.exit(f'{path.relative_to(ROOT)} has been modified (md5 {digest}, manifest says '
                 f"{entry['md5']}). The v2 extract is a frozen snapshot; corrections belong "
                 f'in an overlay table under reference/. See reference/v2/README.md.')
    lines = path.read_text(encoding='utf-8').rstrip('\n').split('\n')
    header = lines[0].split('\t')
    if header != entry['columns']:
        sys.exit(f"{path.relative_to(ROOT)}: columns differ from the manifest")
    rows = [dict(zip(header, ln.split('\t'))) for ln in lines[1:]]
    LOADED.add(table)
    if len(rows) != entry['rows']:
        sys.exit(f"{path.relative_to(ROOT)}: {len(rows)} rows, manifest says {entry['rows']}")
    return rows


def unescape(s: str) -> str:
    s = (s.replace("\\'", "'").replace('\\"', '"')
          .replace('\\\\', '\\').replace('\\n', '\n').replace('\\r', ''))
    for _ in range(3):
        try:
            t = s.encode('latin1').decode('utf8')
        except (UnicodeDecodeError, UnicodeEncodeError):
            break
        if t == s:
            break
        s = t
    return s.strip()


def normalise_author(name: str) -> str:
    """One form for a first author: "Surname, I N" - surname, a comma, then the
    initials, space-separated (code review R103). v2 and PubMed between them gave
    "Liachko, Ivan", "Liachko, I", "McGuffee SR" and "Theis, J F" for the same field,
    and the pages, which split on the comma, printed "McGuffee SR et al.". Diacritics
    are kept. A name that cannot be read as a surname and initials stops the build."""
    name = ' '.join(name.split())
    if not name:
        return ''
    if ',' in name:
        surname, given = (x.strip() for x in name.split(',', 1))
        parts = re.split(r'[\s.]+', given)
        initials = []
        for part in parts:
            if not part:
                continue
            if part.isupper() and len(part) <= 3 and part.isalpha():
                initials.extend(part)              # "JF" -> J F
            else:
                initials.extend(seg[0] for seg in part.split('-') if seg)
        given = ' '.join(initials)
    else:
        m = re.fullmatch(r"(.+?)\s+([A-Z]{1,3})", name)
        if not m:
            sys.exit(f'normalise_author: cannot read {name!r} as "Surname Initials"')
        surname, given = m.group(1), ' '.join(m.group(2))
    if not surname or not given:
        sys.exit(f'normalise_author: cannot read {name!r} as a surname and initials')
    return f'{surname}, {given}'


def no_null(value: str) -> str:
    """SQL NULL is an absent value, published as an empty field, never as the
    string "NULL" (code review P11)."""
    return '' if value == 'NULL' else value



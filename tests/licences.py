#!/usr/bin/env python3
"""Licence, source and citation records (code review H1, H2, D5; site review R072).

    python3 tests/licences.py [--pages]

1. Licence table. Every file under reference/ (the downloaded, uncommitted
   reference/genomes/ excepted) has exactly one row in reference/LICENCES.md, every row
   names a file that exists, and every row gives an origin, a source, a licence (or
   "not stated") and a URL.
2. Vendored files. Every file in public/assets/vendor/ is listed in its SOURCE.json, and
   each listed third-party file has the sha256 and size recorded there, with its licence
   file present.
3. CITATION.cff. Its version and date-released equal the release identifier and date in
   public/data/release.json and bin/oridb/release.py, and it cites both OriDB papers.

--pages also renders public/cite.php and the footer through PHP and checks that the cite
page names both papers in full and the served release, and that the footer links to it
and gives a contact address.

Reads only; writes nothing. Exit status 1 on any failure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REFERENCE = ROOT / 'reference'
TABLE = REFERENCE / 'LICENCES.md'
VENDOR = ROOT / 'public' / 'assets' / 'vendor'
COLUMNS = ['file', 'origin', 'source', 'licence', 'url', 'note']
ORIGINS = {'oridb', 'oridb-v2', 'third-party', 'transcribed', 'reanalysis'}
# The two OriDB papers, as checked against PubMed (PMIDs 17065467 and 22121216).
PAPERS = (
    {'doi': '10.1093/nar/gkl758', 'pmid': '17065467', 'year': '2007', 'pages': 'D40',
     'title': 'OriDB: a DNA replication origin database'},
    {'doi': '10.1093/nar/gkr1091', 'pmid': '22121216', 'year': '2012', 'pages': 'D682',
     'title': 'OriDB, the DNA replication origin database updated and extended'},
)
CONTACT = 'conrad@oridb.org'

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    if not ok:
        failures.append(what)


def licence_table() -> None:
    if not TABLE.exists():
        failures.append('reference/LICENCES.md is missing')
        return
    lines = TABLE.read_text(encoding='utf-8').splitlines()
    header = '| ' + ' | '.join(COLUMNS) + ' |'
    if header not in lines:
        failures.append(f'reference/LICENCES.md: no table with the header {header}')
        return
    start = lines.index(header) + 2          # skip the |---| line
    rows: dict[str, dict[str, str]] = {}
    for n, ln in enumerate(lines[start:], start=start + 1):
        if not ln.startswith('|'):
            break
        cells = [c.strip() for c in ln.strip().strip('|').split('|')]
        if len(cells) != len(COLUMNS):
            failures.append(f'reference/LICENCES.md line {n}: {len(cells)} cells, expected '
                            f'{len(COLUMNS)}')
            continue
        row = dict(zip(COLUMNS, cells))
        f = row['file']
        check(f not in rows, f'reference/LICENCES.md: {f} has more than one row')
        rows[f] = row
        check(row['origin'] in ORIGINS, f'reference/LICENCES.md: {f}: origin '
                                         f'{row["origin"]!r} is not one of {sorted(ORIGINS)}')
        for col in ('source', 'licence'):
            check(row[col] not in ('', '-'), f'reference/LICENCES.md: {f}: no {col}')
        check(row['url'].startswith(('https://', 'http://')),
              f'reference/LICENCES.md: {f}: url is not a URL')
        if row['origin'] == 'oridb':
            check(row['licence'] in ('CC BY 4.0', 'MIT'),
                  f'reference/LICENCES.md: {f}: an oridb file is CC BY 4.0 or MIT, not '
                  f'{row["licence"]!r}')
    on_disk = sorted(p.relative_to(ROOT).as_posix() for p in REFERENCE.rglob('*')
                     if p.is_file() and not p.name.startswith('.')
                     and p.relative_to(REFERENCE).parts[0] != 'genomes')
    missing = [f for f in on_disk if f not in rows]
    extra = [f for f in rows if f not in on_disk]
    check(not missing, f'reference/LICENCES.md has no row for: {", ".join(missing)}')
    check(not extra, f'reference/LICENCES.md lists files that do not exist: {", ".join(extra)}')
    if not missing and not extra:
        print(f'ok    reference/LICENCES.md has one row for each of {len(on_disk)} files')


def vendored() -> None:
    record_path = VENDOR / 'SOURCE.json'
    if not record_path.exists():
        failures.append('public/assets/vendor/SOURCE.json is missing')
        return
    record = json.loads(record_path.read_text(encoding='utf-8'))['files']
    on_disk = sorted(p.name for p in VENDOR.iterdir() if p.is_file() and not p.name.startswith('.'))
    unlisted = [f for f in on_disk if f not in record]
    check(not unlisted, f'public/assets/vendor/: not in SOURCE.json: {", ".join(unlisted)}')
    for name, meta in record.items():
        p = VENDOR / name
        if not p.exists():
            failures.append(f'public/assets/vendor/{name}: in SOURCE.json, not on disk')
            continue
        if 'sha256' not in meta:
            check(meta.get('written_by') == 'OriDB',
                  f'public/assets/vendor/{name}: no sha256 and not written by OriDB')
            continue
        data = p.read_bytes()
        check(hashlib.sha256(data).hexdigest() == meta['sha256'],
              f'public/assets/vendor/{name}: sha256 differs from SOURCE.json')
        check(len(data) == meta.get('bytes'),
              f'public/assets/vendor/{name}: {len(data)} bytes, SOURCE.json says {meta.get("bytes")}')
        for key in ('package', 'version', 'tarball', 'path_in_tarball', 'licence'):
            check(bool(meta.get(key)), f'public/assets/vendor/{name}: SOURCE.json has no {key}')
        for key in ('licence_file', 'notices_file'):
            if key in meta:
                check((VENDOR / meta[key]).exists(),
                      f'public/assets/vendor/{name}: {key} {meta[key]} is missing')
    if not [f for f in failures if 'vendor' in f]:
        print(f'ok    public/assets/vendor: {len(on_disk)} files match SOURCE.json')


def citation_file() -> None:
    cff = ROOT / 'CITATION.cff'
    if not cff.exists():
        failures.append('CITATION.cff is missing')
        return
    text = cff.read_text(encoding='utf-8')
    top = {m.group(1): m.group(2).strip().strip('"\'')
           for m in re.finditer(r'^([a-z-]+):[ \t]*(\S.*)$', text, re.M)}
    release = json.loads((ROOT / 'public' / 'data' / 'release.json').read_text(encoding='utf-8'))
    code = (ROOT / 'bin' / 'oridb' / 'release.py').read_text(encoding='utf-8')
    m_rel = re.search(r"^RELEASE = '([^']+)'", code, re.M)
    m_date = re.search(r"^RELEASE_DATE = '([^']+)'", code, re.M)
    check(top.get('cff-version') == '1.2.0', 'CITATION.cff: cff-version is not 1.2.0')
    check(top.get('version') == release['release'],
          f'CITATION.cff: version {top.get("version")} but release.json is '
          f'{release["release"]}: update CITATION.cff with every release')
    check(top.get('date-released') == release['generated'],
          f'CITATION.cff: date-released {top.get("date-released")} but release.json was '
          f'generated {release["generated"]}')
    check(m_rel is not None and m_rel.group(1) == release['release'],
          'bin/oridb/release.py RELEASE differs from release.json')
    check(m_date is not None and m_date.group(1) == release['generated'],
          'bin/oridb/release.py RELEASE_DATE differs from release.json')
    for paper in PAPERS:
        check(f'doi: {paper["doi"]}' in text, f'CITATION.cff does not cite {paper["doi"]}')
        check(paper['pmid'] in text, f'CITATION.cff has no PubMed link for {paper["pmid"]}')
    check(CONTACT in text, f'CITATION.cff gives no contact {CONTACT}')
    if not [f for f in failures if 'CITATION' in f or 'release.py' in f]:
        print(f'ok    CITATION.cff is release {release["release"]} ({release["generated"]}) '
              'and cites both OriDB papers')


def php_page(script: str) -> tuple[str, int]:
    code = ('$_GET = []; $_SERVER["REQUEST_METHOD"] = "GET"; '
            f'define("ORIDB_CURRENT_PAGE", {json.dumps(script)}); '
            f'require {json.dumps(str(ROOT / "public" / script))};')
    p = subprocess.run(['php', '-r', code], capture_output=True, text=True)
    return p.stdout, p.returncode


def pages() -> None:
    release = json.loads((ROOT / 'public' / 'data' / 'release.json').read_text(encoding='utf-8'))
    html, status = php_page('cite.php')
    check(status == 0, f'pages: cite.php exited {status}')
    for paper in PAPERS:
        for key in ('doi', 'pmid', 'title', 'year', 'pages'):
            check(paper[key] in html, f'pages: cite.php does not give {key} {paper[key]}')
    check(f'OriDB release {release["release"]}' in html,
          f'pages: cite.php does not name the served release {release["release"]}')
    check(f'mailto:{CONTACT}' in html, 'pages: cite.php gives no e-mail contact')
    footer, status = php_page('index.php')
    check(status == 0, f'pages: index.php exited {status}')
    check('href="cite.php"' in footer, 'pages: the footer does not link to cite.php')
    check(f'mailto:{CONTACT}' in footer, 'pages: the footer gives no e-mail contact')
    check('Maintained by' in footer, 'pages: the footer names no maintainer')
    if not [f for f in failures if f.startswith('pages:')]:
        print('ok    cite.php gives both OriDB papers in full and the served release; the '
              'footer links to it and gives a contact')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--pages', action='store_true', help='also render cite.php and the footer')
    a = ap.parse_args()
    licence_table()
    vendored()
    citation_file()
    if a.pages:
        pages()
    for f in failures:
        print('FAIL  ' + f)
    print(f'{len(failures)} failure(s)')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()

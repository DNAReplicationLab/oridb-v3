#!/usr/bin/env python3
"""Add citation records to reference/pubmed_cache.tsv from NCBI PubMed.

The build reads reference/pubmed_cache.tsv and never writes it: a PMID that the
release cites, and that neither v2's cached PubMed table nor the cache holds,
stops bin/build_from_v2.py or bin/build_elements.py with a message naming it.
This script is the one way a record gets into the cache. It is run by hand, its
result is checked and committed, and the next build then reads it offline.

    bin/refresh_pubmed_cache.py PMID [PMID ...]
    bin/refresh_pubmed_cache.py --dry-run 39181881

Only PMIDs not already in the cache are fetched; an existing row is never
rewritten (edit it by hand if it is wrong). Every column of the cache is kept,
including `source`, which says where a row came from and how it was checked; a
new row's source is "PubMed efetch; full record, fetched YYYY-MM-DD" unless
--source gives another. Rows stay in numeric PMID order. The script exits
non-zero if NCBI cannot be reached or does not return a record for every PMID
asked for, and in that case writes nothing.
"""
from __future__ import annotations

import argparse
import datetime
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / 'reference' / 'pubmed_cache.tsv'
EUTILS = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi'
COLUMNS = ['pmid', 'doi', 'year', 'journal', 'first_author', 'n_authors', 'title', 'source']


def read_cache(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    if not path.exists():
        return list(COLUMNS), []
    lines = path.read_text(encoding='utf-8').splitlines()
    header = lines[0].split('\t')
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        sys.exit(f'{path} lacks column(s) {", ".join(missing)}; refusing to rewrite it')
    rows = [dict(zip(header, ln.split('\t'))) for ln in lines[1:] if ln]
    return header, rows


def fetch(pmids: list[str]) -> dict[str, dict[str, str]]:
    """Citation metadata from NCBI E-utilities, in the cache's shape (no source)."""
    query = urllib.parse.urlencode({'db': 'pubmed', 'retmode': 'xml', 'id': ','.join(pmids)})
    try:
        with urllib.request.urlopen(f'{EUTILS}?{query}', timeout=60) as fh:
            root = ET.fromstring(fh.read())
    except Exception as exc:
        sys.exit(f'PubMed lookup failed ({exc}); nothing written')

    out: dict[str, dict[str, str]] = {}
    for art in root.findall('.//PubmedArticle'):
        pmid = art.findtext('.//MedlineCitation/PMID') or ''
        if not pmid:
            continue
        # The article's own DOI only: ArticleIdList under PubmedData. A bare
        # .//ArticleId search also returns every DOI in the reference list.
        doi = ''
        for ident in art.findall('./PubmedData/ArticleIdList/ArticleId'):
            if ident.get('IdType') == 'doi':
                doi = (ident.text or '').strip()
                break
        pub = art.find('.//Journal/JournalIssue/PubDate')
        year = (pub.findtext('Year') if pub is not None else '') or ''
        if not year and pub is not None:
            year = (pub.findtext('MedlineDate') or '')[:4]
        authors = art.findall('.//AuthorList/Author')
        first = ''
        if authors:
            last = authors[0].findtext('LastName') or authors[0].findtext('CollectiveName') or ''
            initials = authors[0].findtext('Initials') or ''
            # v2 stored authors as "Theis, J F" - surname, then spaced initials.
            first = (f'{last}, ' + ' '.join(initials)) if initials else last
        title_el = art.find('.//ArticleTitle')
        out[pmid] = {
            'pmid': pmid,
            'doi': doi,
            'year': year,
            'journal': art.findtext('.//Journal/ISOAbbreviation') or
                       art.findtext('.//MedlineTA') or '',
            'first_author': first,
            'n_authors': str(len(authors)),
            'title': ''.join(title_el.itertext()).strip() if title_el is not None else '',
        }
    return out


def clean(value: str) -> str:
    return value.replace('\t', ' ').replace('\r', ' ').replace('\n', ' ')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('pmids', nargs='+', help='PubMed identifiers to add')
    ap.add_argument('--source', help='text for the source column of the new rows')
    ap.add_argument('--dry-run', action='store_true', help='print the rows; write nothing')
    args = ap.parse_args()

    bad = [p for p in args.pmids if not p.isdigit()]
    if bad:
        sys.exit(f'not a PMID: {", ".join(bad)}')
    header, rows = read_cache(CACHE)
    have = {r['pmid'] for r in rows}
    wanted = sorted({p for p in args.pmids if p not in have}, key=int)
    for p in sorted(set(args.pmids) & have, key=int):
        print(f'{p}: already cached, left as it is')
    if not wanted:
        return

    got = fetch(wanted)
    missing = [p for p in wanted if p not in got]
    if missing:
        sys.exit(f'PubMed returned no record for {", ".join(missing)}; nothing written')

    source = args.source or f'PubMed efetch; full record, fetched {datetime.date.today().isoformat()}'
    new_rows = []
    for p in wanted:
        row = {c: '' for c in header}
        row.update({k: clean(v) for k, v in got[p].items()})
        row['source'] = clean(source)
        new_rows.append(row)
        print('\t'.join(row[c] for c in header))
    if args.dry_run:
        return

    rows = sorted(rows + new_rows, key=lambda r: int(r['pmid']))
    with CACHE.open('w', encoding='utf-8', newline='') as fh:
        fh.write('\t'.join(header) + '\n')
        for r in rows:
            fh.write('\t'.join(r.get(c, '') for c in header) + '\n')
    print(f'{len(new_rows)} row(s) added to {CACHE.relative_to(ROOT)}; '
          'check them against the paper, then commit the cache and rebuild')


if __name__ == '__main__':
    main()

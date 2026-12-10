#!/usr/bin/env python3
"""Step 1 of the build: the release tables from the OriDB v2 records, into build/data.

    python3 bin/build_from_v2.py

The records come from reference/v2/, a frozen extract of the eleven v2 tables this
pipeline reads, committed to this repository and verified against its manifest on
every run. The 48 MB v2 MySQL dump it was taken from is held offline and is not
part of this repository; it is needed only to recreate the extract (bin/extract_v2.py).
That is what makes a clean clone buildable by anyone.

Inclusion rule
--------------
An origin enters the trial release if its interval overlaps at least one record in
sc_cloned_ori (plasmid / ARS assay) or sc_2D_gel / sp_2D_gel (2D gel electrophoresis).
Against OriDB v2 this reproduces the Confirmed tier exactly: 458 of 458, with three
non-Confirmed origins also overlapping evidence (listed in release.json as open
curation questions).

ARS assays published since v2
-----------------------------
The dump stops in 2012. Individual ARS assays published after it are curated in
reference/curated_ars_assays.tsv, on the assembly they were published on, and are
attached here exactly as the v2 records are: a positive makes the site Confirmed, a
negative is recorded and raises the ars_negative flag. Two things differ from v2,
both deliberate:

  * a negative flags a site only when the tested fragment covers the WHOLE site
    interval. A failed sub-fragment is recorded against the site but is not a test
    of the origin. (v2 negatives flag on any overlap, as before.)
  * a row may name the site it belongs to (`site`), or be held back (`hold`), when
    overlap alone would attach it wrongly. A positive that reaches no site stops
    the build: it must be assigned, held, or given a site, never silently dropped.

Assay strength
--------------
Where a study reports how well the plasmid replicated, that grade is kept in the
`strength` column (strong, weak, very weak). Curated assays carry their own;
reference/ars_assay_strength.tsv supplies it for v2 records whose publication
reported one. Blank means the study reported no grade, not that the assay was weak.
"""

from __future__ import annotations

import datetime
import decimal
import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROMAN = ['', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X',
         'XI', 'XII', 'XIII', 'XIV', 'XV', 'XVI']
ASSEMBLY = {'sc': ('Saccharomyces cerevisiae', 'sacCer1'),
            'sp': ('Schizosaccharomyces pombe', 'ASM294v2')}

ROOT = Path(__file__).resolve().parent.parent
# Every step writes into the build directory, never into public/data: bin/build_all.sh
# starts it empty, and only bin/write_release.py's finished release is swapped into
# public/data (code review T6). ORIDB_BUILD_DIR overrides it.
BUILD = Path(os.environ.get('ORIDB_BUILD_DIR', ROOT / 'build' / 'data'))
# The release metadata the steps pass along. Only bin/write_release.py writes
# release.json, once, at the end of the build (code review T4).
PARTIAL = 'release.partial.json'
REFERENCE = ROOT / 'reference'
V2 = REFERENCE / 'v2'
V2_MANIFEST = V2 / 'manifest.json'
CURATED_ASSAYS = REFERENCE / 'curated_ars_assays.tsv'
ASSAY_STRENGTH = REFERENCE / 'ars_assay_strength.tsv'
PUBMED_CACHE = REFERENCE / 'pubmed_cache.tsv'
# v2 origins withdrawn since they were first published, each with the release that
# withdrew it, the reason and the site it was merged into. The v2 extract itself is
# frozen; this overlay is how a v2 record is withdrawn (see reference/README.md).
RETIRED_V2 = REFERENCE / 'retired_v2_sites.tsv'
# Every v2 table this step reads, for provenance.source_tables (code review P12).
LOADED: set[str] = set()
STRENGTHS = ('strong', 'weak', 'very weak')
# The release identity. RELEASE_DATE is the date the RELEASE was cut, not the date
# this script happens to run: a rebuild from unchanged inputs has to produce files
# byte-identical to the committed ones, or `git diff --exit-code public/data` - the
# only check that the pipeline still reproduces what is published - means nothing.
# Bump it when cutting a release. ORIDB_RELEASE_DATE overrides it for a one-off.
RELEASE = '3.0.0-trial.2'
RELEASE_DATE = '2026-12-09'
POSITIVE, NEGATIVE = 'plasmid (ARS assay)', 'plasmid (ARS assay, negative)'

# The published column order of public/data/origins.tsv. Three steps append columns
# to that file - build_elements.py, build_origin_ranks.py and build_tiers.py - and
# each appends a column the first time it sees it, so without a fixed order the
# file's schema depends on which step last ran. That is how the published file came
# to differ from a clean rebuild by column order alone, every value identical.
# A column not listed here keeps its place after the listed ones, in order of
# appearance, so adding one needs no change until it is given a home.
ORIGIN_COLUMNS = (
    'accession', 'species', 'assembly', 'chromosome', 'start', 'end', 'name',
    'systematic', 'other_names', 'status', 'v2_status', 'ars_negative',
    'ars_negative_fragments', 'evidence', 'legacy_id', 'source_assembly',
    'source_chromosome', 'source_start', 'source_end', 'lift_status',
    'okseq_activity_oem', 'okseq_call', 'okseq_distance_bp',
    'median_replication_time_composite_min', 'replication_time_call',
    'replication_time_distance_bp', 'n_support', 'support_kinds',
    'okseq_activity_rank', 'okseq_activity_rank_of', 'okseq_activity_percentile',
    'replication_time_rank', 'replication_time_rank_of', 'replication_time_percentile')


def order_origin_columns(header: list[str]) -> list[str]:
    """The published order, whichever step is writing origins.tsv."""
    return ([c for c in ORIGIN_COLUMNS if c in header]
            + [c for c in header if c not in ORIGIN_COLUMNS])


def read_reference(path: Path) -> list[dict[str, str]]:
    """A committed reference table; an absent file is an empty table."""
    if not path.exists():
        return []
    lines = path.read_text(encoding='utf-8').rstrip('\n').split('\n')
    header = lines[0].split('\t')
    return [dict(zip(header, ln.split('\t'))) for ln in lines[1:] if ln.strip()]


def release_date() -> str:
    """The committed release date, or an ORIDB_RELEASE_DATE override."""
    stamp = os.environ.get('ORIDB_RELEASE_DATE', RELEASE_DATE)
    try:
        datetime.date.fromisoformat(stamp)
    except ValueError:
        sys.exit(f'ORIDB_RELEASE_DATE: not a YYYY-MM-DD date: {stamp}')
    return stamp


def read_csv(path: Path) -> list[dict[str, str]]:
    """docs/study_resolution.csv: a plain comma-separated table, no quoted commas
    in the columns read here."""
    import csv as _csv
    with path.open(newline='', encoding='utf-8') as fh:
        return list(_csv.DictReader(fh))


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


def seqname(species: str, chrom: int) -> str:
    # UCSC naming for cerevisiae, PomBase naming for pombe.
    return ('chr' if species == 'sc' else '') + ROMAN[chrom]


def systematic(chrom: int, start: int, end: int) -> str:
    """Reproduce OriDB's systematic() helper: roman(chr) + '-' + round(mid/1000)."""
    n = int(decimal.Decimal((start + end) / 2000).quantize(0, rounding=decimal.ROUND_HALF_UP))
    return f'{ROMAN[chrom]}-{n}'


def overlaps(rows, chrom: int, start: int, end: int):
    return [r for r in rows
            if int(r['chr']) == chrom and int(r['start']) <= end and int(r['end']) >= start]


def main() -> None:
    manifest = v2_manifest()
    data_dir = BUILD
    data_dir.mkdir(parents=True, exist_ok=True)

    # One sc_cloned_no_ori record (chrXII 778-1,006,599) is 1,005,821 bp wide and
    # cannot be a cloned fragment; the other 224 have a median width of 4,685 bp.
    # Left in, it would mark every origin on chrXII as ARS-negative. It is dropped
    # here and reported as a known issue rather than silently corrected.
    MAX_FRAGMENT_BP = 50_000

    tables = {name: load_table(name, manifest) for name in
              ('sc_ori', 'sp_ori', 'sc_cloned_ori', 'sc_cloned_no_ori', 'sc_2D_gel',
               'sp_2D_gel', 'local_pubmed')}

    oversized = [r for r in tables['sc_cloned_no_ori']
                 if int(r['end']) - int(r['start']) + 1 > MAX_FRAGMENT_BP]
    tables['sc_cloned_no_ori'] = [r for r in tables['sc_cloned_no_ori'] if r not in oversized]

    # Accessions are minted over the FULL v2 origin set in genome order, so that
    # adding the Likely and Dubious tiers later does not renumber anything.
    accession = {}
    for sp, key in (('sc', 'sc_ori'), ('sp', 'sp_ori')):
        ordered = sorted(tables[key], key=lambda r: (int(r['chr']), int(r['start']), int(r['end'])))
        for i, row in enumerate(ordered, start=1):
            accession[(sp, row['ori_id'])] = f'ODB-{sp.upper()}-{i:04d}'

    # ---- v2 origins withdrawn since publication ------------------------------
    # The accession was minted above, over the full v2 set, so withdrawing a record
    # renumbers nothing. The record leaves the site list here, before any evidence
    # is attached, and every record that names the site it was merged into is then
    # checked to be attached to that site, so no evidence is lost with it.
    by_acc = {acc: key for key, acc in accession.items()}
    retired_v2 = {}
    for r in read_reference(RETIRED_V2):
        key = by_acc.get(r['accession'])
        if key is None:
            sys.exit(f"{RETIRED_V2.name}: {r['accession']} is not a v2 accession")
        sp, ori_id = key
        if r['legacy_id'] != f'{sp}_ori:{ori_id}':
            sys.exit(f"{RETIRED_V2.name}: {r['accession']} is {sp}_ori:{ori_id}, not "
                     f"{r['legacy_id']}")
        if not (r['retired_in'] and r['reason'] and r['merged_into']):
            sys.exit(f"{RETIRED_V2.name}: {r['accession']} needs retired_in, reason and "
                     'merged_into')
        retired_v2[key] = r

    # ---- ARS assays published since v2, and assay strength ------------------
    roman_to_num = {'chr' + r: i for i, r in enumerate(ROMAN) if r}
    sc_accessions = {acc for (sp, _), acc in accession.items() if sp == 'sc'}
    curated = []
    for c in read_reference(CURATED_ASSAYS):
        label = f"{c['source']}:{c['source_id']}"
        if c['assembly'] != ASSEMBLY['sc'][1]:
            sys.exit(f"{CURATED_ASSAYS.name} {label}: assembly {c['assembly']!r}, expected "
                     f"{ASSEMBLY['sc'][1]} - curated assays are lifted with the v2 records")
        if (c['result'] not in ('positive', 'negative')
                or c['strength'] not in ('',) + STRENGTHS
                or (c['result'] == 'negative' and c['strength'])):
            sys.exit(f"{CURATED_ASSAYS.name} {label}: bad result/strength "
                     f"{c['result']!r}/{c['strength']!r}")
        sites = [a for a in c['site'].split(';') if a]
        unknown = [a for a in sites if a not in sc_accessions]
        if unknown:
            sys.exit(f"{CURATED_ASSAYS.name} {label}: no such site {unknown}")
        curated.append(dict(c, label=label, chr=roman_to_num[c['chromosome']],
                            start=int(c['start']), end=int(c['end']), sites=sites,
                            held=c['hold'] == 'yes', attached=[]))
    if len({c['label'] for c in curated}) != len(curated):
        sys.exit(f'{CURATED_ASSAYS.name}: duplicate source/source_id')

    def curated_hits(acc: str, chrom: int, start: int, end: int, result: str) -> list[dict]:
        """Curated assays that belong to this site: named for it, or overlapping it."""
        out = []
        for c in curated:
            if c['result'] != result or c['held']:
                continue
            if (acc in c['sites'] if c['sites'] else
                    c['chr'] == chrom and c['start'] <= end and c['end'] >= start):
                out.append(c)
        return out

    strength_of = {}
    for g in read_reference(ASSAY_STRENGTH):
        if g['strength'] not in STRENGTHS:
            sys.exit(f"{ASSAY_STRENGTH.name}: bad strength {g['strength']!r}")
        strength_of[(g['source_table'], g['source_id'])] = g
    strength_used = set()

    origins, evidence = [], []
    exceptions = []
    curated_confirmed, retested_negative = [], []
    for sp, ori_key, sources in (
        ('sc', 'sc_ori', [('plasmid (ARS assay)', 'sc_cloned_ori', 'result'),
                          ('2D gel electrophoresis', 'sc_2D_gel', 'enzyme')]),
        ('sp', 'sp_ori', [('2D gel electrophoresis', 'sp_2D_gel', 'enzyme')]),
    ):
        for o in sorted(tables[ori_key], key=lambda r: (int(r['chr']), int(r['start']))):
            if (sp, o['ori_id']) in retired_v2:
                continue
            chrom, start, end = int(o['chr']), int(o['start']), int(o['end'])
            acc = accession[(sp, o['ori_id'])]
            methods, records = [], []
            for method, table, detail_col in sources:
                hits = overlaps(tables[table], chrom, start, end)
                if hits:
                    methods.append(method)
                for r in hits:
                    pmid = str(r.get('pubmed_id', '')).strip()
                    pmid = '' if pmid in ('0', 'NULL', '') else pmid
                    # The grade the publication reported for this very record. The
                    # annotation repeats the record's position and citation so that
                    # a renumbered or re-cited v2 row cannot pick up another's grade.
                    grade = strength_of.get((table, str(r['id'])))
                    if grade is not None:
                        if (grade['chromosome'], grade['start'], grade['end'], grade['pmid']) != (
                                seqname(sp, int(r['chr'])), str(r['start']), str(r['end']), pmid):
                            sys.exit(f"{ASSAY_STRENGTH.name}: {table}:{r['id']} does not match "
                                     'the v2 record it annotates')
                        strength_used.add((table, str(r['id'])))
                    # Every record in these two tables is a positive result: the v2
                    # 2D gel table holds only loci that showed chromosomal origin
                    # activity (curator ruling, 9 Dec 2026), and sc_cloned_ori only
                    # fragments that replicated a plasmid. No efficiency is recorded.
                    records.append(dict(
                        accession=acc, method=method, result='positive',
                        chromosome=seqname(sp, int(r['chr'])),
                        start=r['start'], end=r['end'],
                        detail=no_null(unescape(str(r.get(detail_col, '') or ''))),
                        strength=grade['strength'] if grade else '',
                        pmid=pmid,
                        source_table=table, source_id=r['id']))
            from_v2 = bool(methods)
            for c in (curated_hits(acc, chrom, start, end, 'positive') if sp == 'sc' else []):
                if POSITIVE not in methods:
                    methods.insert(0, POSITIVE)
                records.append(dict(
                    accession=acc, method=POSITIVE, result='positive', chromosome=c['chromosome'],
                    start=str(c['start']), end=str(c['end']), detail='+',
                    strength=c['strength'], pmid=c['pmid'],
                    source_table=c['source'], source_id=c['source_id']))
                c['attached'].append(acc)
            if methods and not from_v2:
                curated_confirmed.append(acc)
            # A fragment that was cloned and did NOT support replication is a result,
            # not an absence of one. It is recorded as evidence and raised as a flag on
            # the site; it never sets the tier, because a site can carry a positive and
            # a negative ARS assay at once (ARS735 and ARS302 do).
            negatives = overlaps(tables['sc_cloned_no_ori'], chrom, start, end) if sp == 'sc' else []
            for r in negatives:
                pmid = str(r.get('pubmed_id', '')).strip()
                records.append(dict(
                    accession=acc, method=NEGATIVE, result='negative',
                    chromosome=seqname(sp, int(r['chr'])), start=r['start'], end=r['end'],
                    detail='no autonomous replication', strength='',
                    pmid='' if pmid in ('0', 'NULL', '') else pmid,
                    source_table='sc_cloned_no_ori', source_id=r['id']))
            # A curated negative is recorded against every site it belongs to, but
            # it only speaks for the site if the fragment tested covers all of it:
            # a 32 bp ACS-only construct that failed is not a failed origin.
            flagging = []
            for c in (curated_hits(acc, chrom, start, end, 'negative') if sp == 'sc' else []):
                whole = c['chr'] == chrom and c['start'] <= start and c['end'] >= end
                records.append(dict(
                    accession=acc, method=NEGATIVE, result='negative', chromosome=c['chromosome'],
                    start=str(c['start']), end=str(c['end']),
                    detail='no autonomous replication' if whole else
                           'no autonomous replication; the fragment covers only part of this site',
                    strength='', pmid=c['pmid'],
                    source_table=c['source'], source_id=c['source_id']))
                c['attached'].append(acc)
                if whole:
                    flagging.append(c['label'])
            if flagging and methods:
                retested_negative.append(acc)
            if o['status'] != 'Confirmed' and from_v2:
                exceptions.append(f"{ori_key} {o['ori_id']} ({o['status']})")
            evidence.extend(records)
            origins.append(dict(
                accession=acc, species=ASSEMBLY[sp][0], assembly=ASSEMBLY[sp][1],
                chromosome=seqname(sp, chrom), start=str(start), end=str(end),
                name=unescape(o['name']), systematic=systematic(chrom, start, end),
                other_names=no_null(unescape(o['othernames'])),
                # The tier is derived in bin/build_tiers.py from the evidence matrix.
                # Direct experimental evidence is the one tier this step can settle.
                status='Confirmed' if methods else 'Unassigned',
                v2_status=o['status'],
                ars_negative='yes' if negatives or flagging else 'no',
                ars_negative_fragments=';'.join(
                    [f"sc_cloned_no_ori:{r['id']}" for r in negatives] + flagging),
                evidence=';'.join(methods), legacy_id=f"{ori_key}:{o['ori_id']}"))

    # A withdrawn v2 site's records must not be lost with it. Every record that
    # overlapped it and names the site it was merged into is attached to that site:
    # by overlap where it already reaches it, and explicitly here where it does not.
    # Records that name another site stay with the sites they overlap, and a negative
    # that overlaps nothing else is still published in refuted_fragments.tsv.
    retirement_moves = []
    by_accession = {o['accession']: o for o in origins}
    attached = {(e['source_table'], str(e['source_id']), e['accession']) for e in evidence}
    for (sp, ori_id), r in sorted(retired_v2.items()):
        o = next(x for x in tables[f'{sp}_ori'] if x['ori_id'] == ori_id)
        chrom, start, end = int(o['chr']), int(o['start']), int(o['end'])
        target = by_accession.get(r['merged_into'])
        if target is None:
            sys.exit(f"{RETIRED_V2.name}: {r['accession']} merged into {r['merged_into']}, "
                     'which is not in this release')
        sources = [('plasmid (ARS assay)', 'sc_cloned_ori', 'result'),
                   ('2D gel electrophoresis', 'sc_2D_gel', 'enzyme')] if sp == 'sc' else \
                  [('2D gel electrophoresis', 'sp_2D_gel', 'enzyme')]
        for method, table, detail_col in sources:
            for rec in overlaps(tables[table], chrom, start, end):
                if unescape(str(rec['name'] or '')) != target['name']:
                    continue
                key = (table, str(rec['id']), target['accession'])
                moved = key not in attached
                if moved:
                    pmid = str(rec.get('pubmed_id', '')).strip()
                    evidence.append(dict(
                        accession=target['accession'], method=method, result='positive',
                        chromosome=seqname(sp, int(rec['chr'])), start=rec['start'],
                        end=rec['end'],
                        detail=no_null(unescape(str(rec.get(detail_col, '') or ''))),
                        strength=strength_of.get((table, str(rec['id'])), {}).get('strength', ''),
                        pmid='' if pmid in ('0', 'NULL', '') else pmid,
                        source_table=table, source_id=rec['id']))
                    attached.add(key)
                retirement_moves.append(f"{table}:{rec['id']} ({target['name']}) -> "
                                        f"{target['accession']}"
                                        + (' (attached here)' if moved else ' (already attached)'))
    if retirement_moves:
        print('records of withdrawn v2 sites: ' + '; '.join(retirement_moves))

    # Nothing curated may fall through. A positive that reached no site has to be
    # assigned, held or given a site; an annotation that matched no record is stale.
    stray = [c['label'] for c in curated
             if c['result'] == 'positive' and not c['held'] and not c['attached']]
    if stray:
        sys.exit(f'{CURATED_ASSAYS.name}: positive assay(s) attached to no site: {stray} - '
                 'set `site` or `hold`')
    stale = sorted(f'{t}:{i}' for t, i in set(strength_of) - strength_used)
    if stale:
        sys.exit(f'{ASSAY_STRENGTH.name}: no v2 evidence record for {stale}')
    held = [c for c in curated if c['held']]

    cited = sorted({e['pmid'] for e in evidence if e['pmid']})

    # ---- what a site carried from v2 rests on --------------------------------
    # v2 listed most of its origins from genome-wide studies - ORC and MCM binding,
    # replication timing - registered in sc_ori_studies / sp_ori_studies with a
    # PubMed ID, but it recorded the origin it called and not, per origin, which
    # study called it. The link is recomputed here by overlap, in the coordinates
    # v2 published, so a page can cite the work a site actually rests on instead of
    # showing an empty evidence table. The two assay tables in those registries are
    # skipped: they are already published, per record, in evidence.tsv.
    ASSAY_TABLES = ('sc_cloned_ori', 'sc_2D_gel', 'sp_cloned_ori', 'sp_2D_gel')
    # A study whose resolution the method note says cannot be measured publishes no
    # measured resolution: Crabbe 2010's calls were curated onto the OriDB list, so
    # their distance to it measures the curation, not the assay (code review P12).
    measured = {r['study']: ('' if 'not measurable' in r.get('note', '') else r['err_p75_bp'])
                for r in read_csv(ROOT / 'docs' / 'study_resolution.csv')}
    v2_studies = []
    for registry, species in (('sc_ori_studies', ASSEMBLY['sc'][0]),
                              ('sp_ori_studies', ASSEMBLY['sp'][0])):
        for st in load_table(registry, manifest):
            if st['ori_table'] in ASSAY_TABLES:
                continue
            by_chr: dict[int, list[tuple[int, int]]] = {}
            for r in load_table(st['ori_table'], manifest):
                by_chr.setdefault(int(r['chr']), []).append((int(r['start']), int(r['end'])))
            for c in by_chr:
                by_chr[c].sort()
            v2_studies.append((species, st, by_chr))

    v2_sources = []
    for o in origins:
        chrom = roman_to_num[o['chromosome']] if o['chromosome'].startswith('chr') \
            else ROMAN.index(o['chromosome'])
        start, end = int(o['start']), int(o['end'])
        for species, st, by_chr in v2_studies:
            if species != o['species']:
                continue
            hits = [(a, b) for a, b in by_chr.get(chrom, ()) if a <= end and start <= b]
            if not hits:
                continue
            v2_sources.append(dict(
                accession=o['accession'], study=st['ori_table'],
                pmid='' if str(st['pubmed_id']).strip() in ('NULL', '') else st['pubmed_id'],
                description=unescape(st['study_description']),
                n_calls=str(len(hits)),
                v2_declared_resolution_bp=st['resolution'],
                measured_resolution_bp=measured.get(st['ori_table'], '')))
    # Every study a site rests on is a study this release cites.
    cited = sorted(set(cited) | {v['pmid'] for v in v2_sources if v['pmid']})

    by_pmid = {str(r['pubmed_id']): r for r in tables['local_pubmed']}
    # v2's cached PubMed table stops in 2012, so a later study comes from the committed
    # cache outright. The cache also SUPPLEMENTS a v2 record: v2 carries no DOI for the
    # pre-2002 literature, where the journals have since registered one retrospectively,
    # so a cache row with only a DOI fills that field and leaves the rest of the v2
    # record alone. Only an empty field is ever filled - the cache never overwrites v2.
    FIELDS = ('pmid', 'doi', 'year', 'journal', 'first_author', 'n_authors', 'title')
    cache = {r['pmid']: r for r in read_reference(PUBMED_CACHE)}
    # A cited PMID with neither a v2 record nor a cache row would be written as a
    # study with no title, journal or year. Stop instead: the cache is a committed
    # input, and bin/refresh_pubmed_cache.py is how a record is added to it.
    unresolved = [p for p in cited if p not in by_pmid and p not in cache]
    if unresolved:
        sys.exit(f'build_from_v2: no citation record for PMID(s) {", ".join(unresolved)}: '
                 "neither v2's cached PubMed table nor reference/pubmed_cache.tsv holds "
                 f'them. Run bin/refresh_pubmed_cache.py {" ".join(unresolved)}, check the '
                 'new rows, commit the cache and rebuild.')
    studies = []
    for pmid in cited:
        if pmid not in by_pmid and pmid in cache:
            studies.append({k: cache[pmid][k] for k in FIELDS})
            continue
        r = by_pmid.get(pmid)
        authors = [a.strip() for a in unescape(str(r['author_list'])).split(';') if a.strip()] if r else []
        study = dict(
            pmid=pmid,
            doi=unescape(str(r['doi'])) if r else '',
            year=unescape(str(r['date']))[:4] if r else '',
            journal=unescape(str(r['journal'])) if r else '',
            first_author=authors[0] if authors else '',
            n_authors=str(len(authors)),
            title=unescape(str(r['article_title'])) if r else '')
        for field in FIELDS:
            if study[field] == '' and cache.get(pmid, {}).get(field, '') != '':
                study[field] = cache[pmid][field]
        studies.append(study)
    for study in studies:
        study['first_author'] = normalise_author(study['first_author'])

    def write_tsv(name: str, rows: list[dict[str, str]]) -> None:
        path = data_dir / name
        header = list(rows[0])
        with path.open('w', encoding='utf-8') as fh:
            fh.write('\t'.join(header) + '\n')
            for row in rows:
                # Tabs and newlines would break the reader; neither occurs in practice.
                fh.write('\t'.join(str(row[c]).replace('\t', ' ').replace('\n', ' ')
                                   for c in header) + '\n')

    # Every fragment that was cloned and failed to support replication, whether or not
    # it contains a known origin. 76 of them contain none: they are assay results about
    # an interval, so they are published as such rather than invented as origins.
    refuted = [dict(fragment_id=f"sc_cloned_no_ori:{r['id']}",
                    assembly=ASSEMBLY['sc'][1],
                    chromosome=seqname('sc', int(r['chr'])), start=r['start'], end=r['end'],
                    name=no_null(unescape(str(r['name'] or ''))),
                    other_names=no_null(unescape(str(r['othernames'] or ''))),
                    result='no autonomous replication',
                    pmid='' if str(r.get('pubmed_id', '')).strip() in ('0', 'NULL', '') else
                         str(r['pubmed_id']).strip())
               for r in sorted(tables['sc_cloned_no_ori'],
                               key=lambda r: (int(r['chr']), int(r['start'])))]
    # Curated negatives join them, each in full and whether or not a site holds it.
    refuted += [dict(fragment_id=c['label'], assembly=c['assembly'],
                     chromosome=c['chromosome'], start=str(c['start']), end=str(c['end']),
                     name='', other_names='', result='no autonomous replication',
                     pmid=c['pmid'])
                for c in curated if c['result'] == 'negative' and not c['held']]
    # Stable, so v2 fragments keep the order they have always been published in.
    refuted.sort(key=lambda f: (roman_to_num[f['chromosome']], int(f['start'])))

    write_tsv('origins.tsv', origins)
    write_tsv('refuted_fragments.tsv', refuted)
    write_tsv('evidence.tsv', evidence)
    write_tsv('studies.tsv', studies)
    write_tsv('v2_sources.tsv', v2_sources)

    def md5(name: str) -> str:
        return hashlib.md5((data_dir / name).read_bytes()).hexdigest()

    release = {
        'release': RELEASE,
        'generated': release_date(),
        'description': 'OriDB v3.0: every origin OriDB v2 held, carried forward with its '
                       'evidence records, with ARS assays published since added, and '
                       'with the tier recomputed from modern data.',
        'inclusion_rule': 'An origin is Confirmed if its interval overlaps at least one '
                          'plasmid (ARS) assay positive or one 2D gel electrophoresis '
                          'record, whether that record comes from OriDB v2 or from the '
                          'assays curated since. The remaining tiers are set by '
                          'bin/build_tiers.py from the evidence matrix; see '
                          'docs/tier-rebuild.md.',
        # Counted here so that no page or document has to hard-code them.
        'curated_assays': {
            'file': 'reference/' + CURATED_ASSAYS.name,
            'n': len(curated),
            'n_positive': sum(1 for c in curated if c['result'] == 'positive'),
            'n_negative': sum(1 for c in curated if c['result'] == 'negative'),
            'n_attached_to_a_site': sum(1 for c in curated if c['attached']),
            'n_negative_without_a_site': sum(1 for c in curated if c['result'] == 'negative'
                                             and not c['attached']),
            'held': [c['label'] for c in held],
            'sites_confirmed': sorted(curated_confirmed),
            'sites_retested_negative': sorted(retested_negative),
            'strength': {'file': 'reference/' + ASSAY_STRENGTH.name,
                         'values': list(STRENGTHS),
                         'n_v2_records_annotated': len(strength_used),
                         'n_records_with_a_strength': sum(1 for e in evidence if e['strength'])},
        },
        'assemblies': {
            'sacCer1': {'species': 'Saccharomyces cerevisiae', 'ucsc_db': 'sacCer1',
                        'sequence_naming': 'UCSC roman (chrI..chrXVI)',
                        'note': 'Coordinates are as stored in OriDB v2 and verified sacCer1 by '
                                'sequence anchoring. Lift-over to sacCer3 is NOT yet applied.'},
            'ASM294v2': {'species': 'Schizosaccharomyces pombe', 'ucsc_db': 'GCA_000002945.3',
                         'sequence_naming': 'PomBase roman (I, II, III)',
                         'note': 'Current assembly; no lift-over required.'}},
        'coordinate_convention': '1-based, fully closed intervals',
        'files': {'origins.tsv': {'md5': md5('origins.tsv'), 'rows': len(origins)},
                  'evidence.tsv': {'md5': md5('evidence.tsv'), 'rows': len(evidence)},
                  'studies.tsv': {'md5': md5('studies.tsv'), 'rows': len(studies)},
                  'refuted_fragments.tsv': {'md5': md5('refuted_fragments.tsv'),
                                            'rows': len(refuted)},
                  'v2_sources.tsv': {'md5': md5('v2_sources.tsv'),
                                     'rows': len(v2_sources)}},
        'v2_sources': {
            'description': 'The genome-wide studies OriDB v2 registered, matched to the '
                           'sites they called. v2 recorded the origin but not, per origin, '
                           'which study called it; the link is recomputed by overlap in the '
                           'coordinates v2 published. Assay records are not here - they are '
                           'in evidence.tsv, per record.',
            'n_pairs': len(v2_sources),
            'n_sites': len({v['accession'] for v in v2_sources}),
            'n_studies': len({v['study'] for v in v2_sources}),
            'resolution': 'v2_declared_resolution_bp is what v2 stated and is unreliable '
                          '(2 bp for Xu 2006, 7,500 bp for Alvino 2007). '
                          'measured_resolution_bp is the p75 displacement re-measured '
                          'against curated confirmed origins in docs/study_resolution.csv.'},
        'provenance': {'source': 'reference/v2/, a frozen extract of the OriDB v2 tables '
                                 'this pipeline reads (OriDB v2.1.0 cerevisiae / '
                                 'v1.0.0 pombe)',
                       # Every v2 table read, by this step and by build_elements.py,
                       # which adds its own (code review P12).
                       'source_tables': sorted(LOADED),
                       'archival_source': {
                           'description': 'The v2 MySQL dump the extract was taken from, '
                                          'held offline and not part of this repository. '
                                          'Needed only to recreate the extract, with '
                                          'bin/extract_v2.py.',
                           **manifest['source_dump'],
                           'extracted': manifest['extracted']},
                       'curated_files': ['reference/' + CURATED_ASSAYS.name,
                                         'reference/' + ASSAY_STRENGTH.name,
                                         'reference/' + RETIRED_V2.name]},
        'retired_v2_sites': [{k: r[k] for k in ('accession', 'legacy_id', 'retired_in',
                                                 'reason', 'merged_into')}
                             for _, r in sorted(retired_v2.items())],
        'known_issues': [
            {'text': ', '.join(f"sc_cloned_no_ori:{r['id']} ({r['chr']}:{r['start']}-{r['end']}, "
                                f"{int(r['end']) - int(r['start']) + 1} bp)" for r in oversized)
                     + ' is too wide to be a cloned fragment - the other 224 records have a '
                       'median width of 4,685 bp - so it is excluded from the refuted layer. '
                       'Left in, it would mark every origin on that chromosome as '
                       'ARS-negative. It needs correction or withdrawal at source.',
             'accessions': []},
            {'text': 'v2 origins that overlap direct experimental evidence yet were not '
                     'Confirmed in v2, so v3 now promotes them: ' + ', '.join(exceptions)
                     + '. Each needs curator review against the source publication.',
             'accessions': []},
            {'text': str(sum(1 for e in evidence if not e['pmid']))
                     + ' evidence records carry no PubMed ID in v2 and need a citation '
                       'assigned. The origins they support are:',
             'accessions': sorted({e['accession'] for e in evidence if not e['pmid']})},
            {'text': str(len(retested_negative)) + ' Confirmed origins were re-tested on a fragment '
                     'covering the whole site and did not support plasmid replication. The '
                     'earlier positive and the later negative are both recorded, the site '
                     'carries the ARS-negative flag, and the tier is unchanged: whether such '
                     'a site should remain Confirmed has not been decided. The assays differ '
                     '(vector, host strain), and several of the earlier positives were '
                     'themselves graded weak or very weak. The origins are:',
             'accessions': sorted(retested_negative)},
            *([{'text': 'Held back from ' + CURATED_ASSAYS.name + ': '
                        + '; '.join(f"{c['label']} ({c['chromosome']}:{c['start']}-{c['end']} on "
                                    f"{c['assembly']}, {c['result']}"
                                    + (f", {c['strength']}" if c['strength'] else '')
                                    + f") - {c['note']}" for c in held),
                'accessions': []}] if held else []),
            # The OriDB-versus-SGD coordinate comparison used to be written out here as a
            # paragraph of fixed numbers, which went stale the moment the tiers were
            # rebuilt and the Confirmed set changed size. It is now computed by
            # bin/compare_sgd.py, which runs after build_tiers.py - the comparison is over
            # the Confirmed tier, and nothing at this point in the pipeline knows which
            # sites those are - and appends its own entry, keyed 'sgd-coordinates'.
        ],
    }
    (data_dir / PARTIAL).write_text(json.dumps(release, indent=2) + '\n', encoding='utf-8')

    print(f'{len(origins)} origins, {len(evidence)} evidence records, {len(studies)} studies')
    print(f'curation exceptions: {exceptions}')


if __name__ == '__main__':
    if len(sys.argv) != 1:
        sys.exit(__doc__)
    main()

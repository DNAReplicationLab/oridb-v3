"""Stage 8: the origin element layer (A and B2), elements.tsv, and the two motif logos.

OriDB v2 holds four A-element tables, all registered in sc_elements_studies:

    sc_confirmed_ACS       68 rows   experimentally confirmed
    Nieduszynski2006_ACS  196 rows   predicted (published as proACS), PMID 16847347
    Eaton2010_ACS         253 rows   predicted, PMID 20351051
    Xu2006_ACS            505 rows   predicted (published as nimACS), PMID 17067396

They do not share a genome build - the v2 assembly audit calls the first three
sacCer1 and Xu2006_ACS sacCer2 - and the coordinates they do carry are unreliable
(Nieduszynski2006_ACS stores 16 bp intervals for 15 bp sequences and is a base to
the left of the true position in three quarters of rows). Every record does carry
its sequence, so this script ignores the stored coordinates and locates each
element in sacCer3 by its sequence. That sidesteps the mixed builds entirely: no
chain file, no per-table lift, and a position that can be re-derived at any time.

anchor_status per record:

  unique                  the sequence occurs once in the sacCer3 nuclear genome
  resolved-by-proximity   several occurrences; the one nearest the stored
                          coordinate on the stored chromosome was taken
  ambiguous               several occurrences, none near the stored coordinate
  unanchored              the sequence does not occur in sacCer3

Elements are linked to sites by position, not by any v2 identifier, after every site
exists (code review L12): an element is `contained` if it lies wholly inside a site,
`overlapping` if it straddles a boundary, and `unlinked` otherwise. Every study an
element cites is given a citation record by the release stage.
"""

from __future__ import annotations

import collections
import csv
import math
import re
import sys
from pathlib import Path

from .. import v2
from ..coords import CHR_NUM, ROMAN
from ..genome import load_fasta_dir, rc
from ..paths import ASSETS_OUT, ROOT

# element table -> (evidence class, study-level PubMed ID, source assembly per the v2 audit)
# sc_confirmed_ACS is the exception: it cites a study PER RECORD, in its own
# pubmed_id column, across 18 different papers. Those citations are used in
# preference to any table-level one.
TABLES = {
    'sc_confirmed_ACS':     ('confirmed', '',         'sacCer1'),
    'Nieduszynski2006_ACS': ('predicted', '16847347', 'sacCer1'),
    'Eaton2010_ACS':        ('predicted', '20351051', 'sacCer1'),
    'Xu2006_ACS':           ('predicted', '17067396', 'sacCer2'),
}
PROXIMITY_LIMIT = 5000  # bp; builds differ by at most a few hundred bp
# The assembly every element is placed in, and the one the call sets below use.
ELEMENT_ASSEMBLY = 'sacCer3'

# --- ACS motif ------------------------------------------------------------
# v2 records an `offset` per confirmed element and per study in
# sc_elements_studies. It is a coordinate in the alignment frame of Chang,
# Theis & Newlon (2008, PMID 18573888) figure 6, in which every stored element
# begins at position -9. The core therefore starts at index 9 - offset within
# the stored sequence; that reproduces the best match to the canonical ACS for
# 62 of the 68 confirmed elements.
STUDY_OFFSET = {'Nieduszynski2006_ACS': 7, 'Eaton2010_ACS': 6, 'Xu2006_ACS': 6,
                'Reuter2024_A': 6}

# Reuter et al. 2024 (PMID 39181881, GSE240779) contributes two element classes.
# "ACS" names the MOTIF; the element itself is the A element, which is the
# functionally defined, ARS-essential element the motif matches. B2 is a second,
# distinct element with its own motif, lying 3' of the A element.
REUTER_PMID = '39181881'
REUTER_A = 'reuter2024_A_elements.tsv'
REUTER_B2 = 'reuter2024_B2_elements.tsv'
# Curated single elements read from the primary literature, one row per element,
# each with its own study and a stable source_id so that appending a row never
# renumbers an accession. These are functionally defined elements (linker
# substitution, deletion), not motif calls: they carry no motif window, because
# their boundaries are the element itself rather than the fixed-width interval
# the Reuter frame assumes. See LIT_B_NO_WINDOW below.
LIT_B = 'literature_B_elements.tsv'
LIT_B_TABLE = 'LiteratureB'
# Accessions are frozen: adding a source must never renumber an existing element.
ACCESSION_MAP = 'element_accessions.tsv'
# The published B2 intervals are 1-based inclusive and 32 bp wide, the width of
# the motif they were called with. An earlier ingest read them as half-open and
# added one to the start, storing a 31 bp element; dropping the first base of an
# interval removes the 5' flank of a plus-strand element but the 3' base of a
# minus-strand one, which left the two strands one base apart and split the
# conserved T of the motif across two columns. The interval is anchored on
# published_end, which is consistent across the table: eleven records carry a
# published_start that is one base high (ten) or low (one), and all eleven put
# the conserved T at element position 27 once anchored this way.
B2_WIDTH = 32
# One base of genomic context upstream, so the 32 bp element occupies columns
# 2-33 of the 33 bp window and the conserved T falls in column 28.
B2_CORE_INDEX = 2
# Roman chromosome NAME -> number. Deliberately not called ROMAN: that name is
# already the number -> numeral list above, and shadowing it breaks anchoring.
FRAME_ORIGIN = 9

# Stable key for the one known issue this step contributes to release.json.
ISSUE_ID = 'elements-unplaced'

# Curation: four sc_confirmed_ACS records carry offset 8 where their study uses 7.
# All four reproduce their Nieduszynski 2006 (PMID 16847347) table S1 proACS
# sequence and position exactly, and across all 228 table S1 proACS the 11 bp core
# starts at index 2 of the 15-mer - offset 7 - as the best or tied-best consensus
# match in 221 cases. So these are transcription errors, not a different frame.
# The uncorrected value stays in the source_offset column of elements.tsv.
OFFSET_CORRECTIONS = {('sc_confirmed_ACS', '60'): '7',   # ODB-EL-0590, ARS1021
                      ('sc_confirmed_ACS', '63'): '7',   # ODB-EL-0929, ARS1526
                      ('sc_confirmed_ACS', '65'): '7',   # ODB-EL-0938, ARS1529.5
                      ('sc_confirmed_ACS', '66'): '7'}   # ODB-EL-1001, ARS1626.5

# Window taken forward, measured from the first base of the 11 bp core. Chosen
# by information content over the confirmed set rather than assumed: columns -4
# and below sit at background (~0.2 bits), -3 to -1 rise, the core runs +0..+10,
# +11..+13 carry residual signal, +14..+26 are background again, and +27..+29
# form a second peak - the WTW motif that Chang et al. place 17-19 bp from the
# ACS. -3..+29 is 33 columns, and is exactly the span the Eaton and Xu 33-mers
# already occupy under their declared offset of 6.
MOTIF_UP, MOTIF_CORE, MOTIF_DOWN = 3, 11, 19
MOTIF_WIDTH = MOTIF_UP + MOTIF_CORE + MOTIF_DOWN
ACS11 = 'WTTTAYRTTTW'
IUPAC = {'W': 'AT', 'Y': 'CT', 'R': 'AG', 'A': 'A', 'C': 'C', 'G': 'G', 'T': 'T'}
# Every confirmed element that can be placed in the assembly trains the matrix.
# Dropping weak-scoring ones would bias the matrix towards its own consensus.


# A site built from calls links the elements within this distance of its position: the
# licensing dataset's window (an A element lies at the MCM double hexamer it loads).
LINK_BP = 500

def core_score(window: str) -> int:
    """How many of the 11 core bases satisfy the canonical ACS."""
    if len(window) < MOTIF_CORE:
        return -1
    return sum(1 for b, code in zip(window, ACS11) if b in IUPAC[code])


def motif_window(seqs: dict[str, str], chrom: str, start: int, end: int,
                 strand: str, core_i: int) -> str | None:
    """The 33 bp motif window on the element's own (T-rich) strand."""
    chrseq = seqs.get(chrom)
    if chrseq is None:
        return None
    if strand == '+':
        cs = start + core_i
        a, b = cs - MOTIF_UP, cs + MOTIF_CORE - 1 + MOTIF_DOWN
        if a < 1 or b > len(chrseq):
            return None
        w = chrseq[a - 1:b]
    else:
        ce = end - core_i
        a, b = ce - MOTIF_CORE + 1 - MOTIF_DOWN, ce + MOTIF_UP
        if a < 1 or b > len(chrseq):
            return None
        w = rc(chrseq[a - 1:b])
    return w if set(w) <= set('ACGT') and len(w) == MOTIF_WIDTH else None


# Logo geometry, in CSS pixels. Published in release.json so that the element
# alignment on an origin page can put its columns under the logo's columns
# without either side hard-coding the other's numbers.
LOGO_COL_W = 18
LOGO_PAD_L = 62
# Logo y-axis ceiling, in bits relative to the sacCer3 base composition.
LOGO_MAX_BITS = 2.0


def write_logo(path: Path, freqs: list[dict[str, float]], info: list[float],
               bases: str) -> None:
    """A sequence logo as plain SVG: one stacked column per position, letter
    height proportional to its share of that column's information content."""
    colour = {'A': '#1a7f4b', 'C': '#0b5fa5', 'G': '#d08b00', 'T': '#c0392b'}
    cw, h, pad_l, pad_b = LOGO_COL_W, 90, LOGO_PAD_L, 18
    width = pad_l + cw * len(freqs) + 6
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{h + pad_b + 14}" '
           f'viewBox="0 0 {width} {h + pad_b + 14}" role="img" '
           'aria-label="Sequence logo of the OriDB ACS motif">',
           '<style>text{font-family:ui-monospace,Menlo,monospace;font-weight:700}'
           '.ax{font-weight:400;font-size:9px;fill:#5b6671}</style>',
           f'<line x1="{pad_l - 4}" y1="{h}" x2="{width - 4}" y2="{h}" stroke="#d8dee4"/>',
           f'<text class="ax" x="{pad_l - 6}" y="12" text-anchor="end">{LOGO_MAX_BITS:g} bits</text>',
           f'<text class="ax" x="{pad_l - 6}" y="23" text-anchor="end">vs genome</text>',
           f'<text class="ax" x="{pad_l - 6}" y="{h}" text-anchor="end">0</text>']
    for i, (f, ic) in enumerate(zip(freqs, info)):
        x = pad_l + i * cw
        y = h
        for b in sorted(bases, key=lambda b: f[b]):
            bh = (h - 10) * (f[b] * max(ic, 0) / LOGO_MAX_BITS)
            if bh < 0.6:
                continue
            y -= bh
            # Rounded, like the scale: the 14th significant figure of y depends on the
            # order the floating-point sums ran in, and the rebuild check compares bytes.
            out.append(f'<g transform="translate({x},{round(y + bh, 6)}) scale({cw / 10:.3f},{bh / 10:.3f})">'
                       f'<text x="0" y="0" font-size="10" fill="{colour[b]}">{b}</text></g>')
        if (i + 1) % 5 == 0 or i == 0:
            out.append(f'<text class="ax" x="{x + 2}" y="{h + 12}">{i + 1}</text>')
    out.append('</svg>')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(out) + '\n')


def run(ctx) -> None:
    sc3 = load_fasta_dir(ctx.sacCer3)
    nuclear = {k: v for k, v in sc3.items() if k != 'chrM'}

    # ---- collect the four element tables -------------------------------------
    records = []
    # Records whose stored sequence is not plain ACGT cannot be located by sequence.
    # They were skipped silently (code review P13); they are now counted, printed and
    # recorded in release.json.
    skipped: dict[str, int] = collections.Counter()
    for table, (kind, pmid, src_asm) in TABLES.items():
        for row in v2.load_table(table):
            seq_field = 'sequence' if 'sequence' in row else 'seq'
            seq = v2.unescape(str(row.get(seq_field, ''))).lstrip('.').upper()
            if not re.fullmatch(r'[ACGT]+', seq or ''):
                skipped[table] += 1
                continue
            chrom = int(row['chr'])
            row_pmid = str(row.get('pubmed_id', '') or '').strip()
            if row_pmid in ('', '0', 'NULL'):
                row_pmid = pmid
            records.append({
                'sequence': seq, 'element_type': kind, 'study_pmid': row_pmid,
                'source_table': table, 'source_id': row.get('id') or row.get('ID', ''),
                'source_assembly': src_asm,
                # UCSC names sacCer1 and sacCer2 chromosomes alike (code review P13:
                # the two branches of the conditional this replaced were identical).
                'source_chromosome': 'chr%d' % chrom,
                'source_start': row['start'], 'source_end': row['end'],
                'source_strand': (row.get('strand') or '').strip(),
                'source_name': v2.unescape(str(row.get('name', ''))),
                'score': str(row.get('score', '')).strip(),
                # v2 records an integer per confirmed element in an `offset` column.
                # Its meaning is not documented in the schema, so it is carried
                # through unchanged rather than interpreted.
                'source_offset': str(row.get('offset', '') or '').strip(),
                'chrom_num': chrom,
                'element_class': 'A',
            })

    # ---- Reuter et al. 2024: A elements and B2 elements -----------------------
    for cls, fname in (('A', REUTER_A), ('B2', REUTER_B2)):
        path = ROOT / 'reference' / fname
        with path.open(newline='') as fh:
            for i, row in enumerate(csv.DictReader(fh, delimiter='\t'), start=1):
                seq = (row.get('sequence') or '').upper()
                start, end = row['start'], row['end']
                if cls == 'B2':
                    # Take the published interval, not the stored element: read
                    # it as 1-based inclusive and B2_WIDTH wide, anchored on
                    # published_end, and read the sequence off the assembly.
                    pe = int(row['published_end'])
                    ps = pe - B2_WIDTH + 1
                    chrseq = nuclear.get(row['chromosome'])
                    if chrseq is None or ps < 1 or pe > len(chrseq):
                        continue
                    seq = chrseq[ps - 1:pe].upper()
                    if (row.get('strand') or '').strip() == '-':
                        seq = rc(seq)
                    start, end = str(ps), str(pe)
                if not re.fullmatch(r'[ACGT]+', seq or ''):
                    skipped['Reuter2024_' + cls] += 1
                    continue
                records.append({
                    'sequence': seq,
                    # Keep the agreed vocabulary: element_type is evidence
                    # (confirmed | predicted); the class lives in element_class.
                    'element_type': ((row.get('element_type') or '').strip()
                                     if (row.get('element_type') or '').strip()
                                     in ('confirmed', 'predicted') else 'predicted'),
                    'element_class': cls,
                    'study_pmid': REUTER_PMID,
                    'source_table': 'Reuter2024_' + cls,
                    'source_id': str(i),
                    'source_assembly': 'sacCer3',
                    'source_chromosome': row['chromosome'],
                    'source_start': start, 'source_end': end,
                    'source_strand': (row.get('strand') or '').strip(),
                    'source_name': (row.get('source_name') or '').strip(),
                    'score': '',
                    'source_offset': '',
                    'chrom_num': CHR_NUM[row['chromosome']],
                    # The window column of the B2 table belongs to the superseded
                    # 31 bp reading and is not comparable with the window built
                    # here, so it is not carried as a check.
                    'given_window': ('' if cls == 'B2'
                                     else (row.get('motif_window') or '').strip().upper()),
                })

    # ---- curated elements from the primary literature ------------------------
    # One row per element, each citing the paper that defined it. Located in
    # sacCer3 by sequence like every other source; the published coordinates are
    # carried as source_* and used only to resolve a sequence that occurs more
    # than once.
    lit_path = ROOT / 'reference' / LIT_B
    if lit_path.exists():
        with lit_path.open(newline='') as fh:
            for row in csv.DictReader(fh, delimiter='\t'):
                seq = (row.get('sequence') or '').upper()
                if not re.fullmatch(r'[ACGT]+', seq or ''):
                    skipped[LIT_B_TABLE] += 1
                    continue
                records.append({
                    'sequence': seq,
                    'element_type': ((row.get('element_type') or '').strip()
                                     if (row.get('element_type') or '').strip()
                                     in ('confirmed', 'predicted') else 'confirmed'),
                    'element_class': (row.get('element_class') or '').strip(),
                    'study_pmid': (row.get('study_pmid') or '').strip(),
                    'source_table': LIT_B_TABLE,
                    'source_id': (row.get('source_id') or '').strip(),
                    'source_assembly': 'sacCer3',
                    'source_chromosome': row['chromosome'],
                    'source_start': row['start'], 'source_end': row['end'],
                    'source_strand': (row.get('strand') or '').strip(),
                    'source_name': (row.get('origin_name') or '').strip(),
                    'score': '',
                    'source_offset': '',
                    'chrom_num': CHR_NUM[row['chromosome']],
                    # A functionally defined element is not in the frame the B2
                    # matrix was trained in, so it neither takes a motif window
                    # nor contributes to that matrix.
                    'no_motif_window': True,
                })

    # ---- locate every distinct sequence in sacCer3 ---------------------------
    index: dict[str, list[tuple[str, int, int, str]]] = {}
    for seq in {r['sequence'] for r in records}:
        found = []
        for name, chrseq in nuclear.items():
            for strand, probe in (('+', seq), ('-', rc(seq))):
                i = chrseq.find(probe)
                while i != -1:
                    found.append((name, i + 1, i + len(probe), strand))
                    i = chrseq.find(probe, i + 1)
        index[seq] = found

    counts = {'unique': 0, 'resolved-by-proximity': 0, 'ambiguous': 0, 'unanchored': 0}
    for r in records:
        found = index[r['sequence']]
        expect_chr = 'chr' + ROMAN[r['chrom_num']]
        if len(found) == 1:
            hit, status = found[0], 'unique'
        elif not found:
            hit, status = None, 'unanchored'
        else:
            same = [h for h in found if h[0] == expect_chr]
            near = sorted(same, key=lambda h: abs(h[1] - int(r['source_start'])))
            if near and abs(near[0][1] - int(r['source_start'])) <= PROXIMITY_LIMIT:
                hit, status = near[0], 'resolved-by-proximity'
            else:
                hit, status = None, 'ambiguous'
        counts[status] += 1
        r['anchor_status'] = status
        if hit is None:
            r.update(chromosome='', start='', end='', strand='')
        else:
            r.update(chromosome=hit[0], start=str(hit[1]), end=str(hit[2]), strand=hit[3])

    # ---- accessions, in genome order; unplaced records last ------------------
    placed = sorted([r for r in records if r['start']],
                    key=lambda r: (ROMAN.index(r['chromosome'][3:]), int(r['start'])))
    unplaced = sorted([r for r in records if not r['start']],
                      key=lambda r: (r['chrom_num'], int(r['source_start'])))
    # Accessions are frozen by (source_table, source_id) in reference/element_accessions.tsv.
    # A new source appends after the highest existing number; nothing is renumbered,
    # so a published ODB-EL accession keeps meaning the same element for ever.
    frozen = {}
    acc_path = ROOT / 'reference' / ACCESSION_MAP
    if acc_path.exists():
        with acc_path.open(newline='') as fh:
            for row in csv.DictReader(fh, delimiter='\t'):
                frozen[(row['source_table'], row['source_id'])] = row['accession']
    next_n = max([int(a.rsplit('-', 1)[1]) for a in frozen.values()] or [0]) + 1
    minted: list[tuple[str, str, str]] = []
    for r in placed + unplaced:
        key = (r['source_table'], str(r['source_id']))
        if key in frozen:
            r['accession'] = frozen[key]
        else:
            r['accession'] = f'ODB-EL-{next_n:04d}'
            next_n += 1
            minted.append((key[0], key[1], r['accession']))
        r['species'] = 'Saccharomyces cerevisiae'
        r['assembly'] = 'sacCer3' if r['start'] else ''
        r['length'] = str(len(r['sequence']))
    # A newly issued accession must be frozen the moment it is published: the map was
    # once only ever read, and adding one row to reference/literature_B_elements.tsv
    # renumbered ten published elements (code review P2). The build does not write
    # reference/ (P8): bin/freeze_accessions.py appends these rows for review.
    ctx.pending_accessions['element_accessions.tsv'] = [
        dict(source_table=t, source_id=i, accession=a) for t, i, a in minted]
    if minted:
        print(f'  {len(minted)} new element accession(s) not yet frozen in '
              f'reference/{ACCESSION_MAP}: {minted[0][2]} to {minted[-1][2]}')

    # ---- link to released origins by position --------------------------------
    # After every site exists (L12). An element links to EVERY row whose linkage
    # interval holds it (Phase 10 brief 1.7: an element may link to more than one
    # origin). A row's linkage intervals are its own interval, widened for a site built
    # from calls to its position +/- LINK_BP, and the interval of the OriDB v2 record
    # whose accession it carries (A elements were annotated against those intervals).
    # `origin_accession` names the primary link (contained before overlapping, then the
    # nearest position, then the accession); `origin_accessions` lists every link.
    by_chr: dict[str, list[tuple[dict, list[tuple[int, int]]]]] = {}
    for o in ctx.sites:
        if o['assembly'] != 'sacCer3':
            continue
        spans = [(int(o['start']), int(o['end']))]
        if o.get('site_key'):
            p = int(o['position'])
            spans.append((min(int(o['start']), p - LINK_BP), max(int(o['end']), p + LINK_BP)))
        rec = o.get('v2_record')
        if rec is not None and rec is not o and rec['chromosome'] == o['chromosome']:
            spans.append((int(rec['start']), int(rec['end'])))
        by_chr.setdefault(o['chromosome'], []).append((o, spans))
    link_counts = {'contained': 0, 'overlapping': 0, 'unlinked': 0}
    n_multi = 0
    for r in placed + unplaced:
        r['origin_accession'], r['relation'], r['origin_accessions'] = '', 'unlinked', ''
        if not r['start']:
            link_counts['unlinked'] += 1
            continue
        s, e = int(r['start']), int(r['end'])
        hits = []
        for o, spans in by_chr.get(r['chromosome'], []):
            rel_ = ('contained' if any(a <= s and e <= b for a, b in spans) else
                    'overlapping' if any(s <= b and e >= a for a, b in spans) else '')
            if rel_:
                pos = int(o.get('position') or (int(o['start']) + int(o['end'])) // 2)
                hits.append(((rel_ != 'contained', abs(pos - (s + e) // 2), o['accession']),
                             o['accession'], rel_))
        if hits:
            hits.sort()
            r['origin_accession'], r['relation'] = hits[0][1], hits[0][2]
            r['origin_accessions'] = ';'.join(sorted(h[1] for h in hits))
            n_multi += len(hits) > 1
        link_counts[r['relation']] += 1
    link_counts['linked_to_more_than_one'] = n_multi

    # ---- anchor each element, take its motif window ---------------------------
    for r in placed + unplaced:
        off = OFFSET_CORRECTIONS.get((r['source_table'], r['source_id']),
                                     r['source_offset'])
        if off == '':
            off = STUDY_OFFSET.get(r['source_table'], '')
        r['acs_offset'] = str(off)
        r['core_index'] = str(FRAME_ORIGIN - int(off)) if off != '' else ''
        r['motif_window'] = ''
        r['core_match'] = ''
        r['published_start'] = ''
        r['published_end'] = ''
        if r['element_class'] == 'B2':
            # B2 has its own motif; the ACS core index does not apply. Take the
            # 33 bp window around the published interval and VERIFY it against
            # sacCer3 rather than trusting the supplied string.
            if r['start'] and not r.get('no_motif_window'):
                w = motif_window(nuclear, r['chromosome'], int(r['start']),
                                 int(r['end']), r['strand'], B2_CORE_INDEX)
                if w:
                    r['motif_window'] = w
                    r['published_start'] = str(MOTIF_UP - B2_CORE_INDEX + 1)
                    r['published_end'] = str(int(r['published_start']) + len(r['sequence']) - 1)
                    given = r.get('given_window') or ''
                    if given and given != w:
                        r['window_disagrees'] = '1'
            continue
        if r['start'] and r['core_index'] != '' and int(r['core_index']) >= 0:
            w = motif_window(nuclear, r['chromosome'], int(r['start']), int(r['end']),
                             r['strand'], int(r['core_index']))
            if w:
                r['motif_window'] = w
                r['core_match'] = str(core_score(w[MOTIF_UP:MOTIF_UP + MOTIF_CORE]))
                # Where this study's own published sequence sits in the window,
                # as 1-based column numbers. Elements are 10 to 33 bp, so the
                # span differs per record; the rest of the window is genomic
                # context this build added.
                first = MOTIF_UP - int(r['core_index']) + 1
                last = first + len(r['sequence']) - 1
                r['published_start'] = str(max(1, first))
                r['published_end'] = str(min(MOTIF_WIDTH, last))

    # ---- derive the matrix from the well-anchored confirmed elements ----------
    train = [r for r in placed
             if r['element_class'] == 'A' and r['element_type'] == 'confirmed'
             and r['motif_window']]
    excluded = [r['accession'] for r in placed + unplaced
                if r['element_class'] == 'A' and r['element_type'] == 'confirmed'
                and not r['motif_window']]
    bases = 'ACGT'
    background = {b: 0.0 for b in bases}
    total = 0
    for chrseq in nuclear.values():
        for b in bases:
            background[b] += chrseq.count(b)
        total += len(chrseq)
    background = {b: background[b] / total for b in bases}

    col_counts = [{b: 0.25 for b in bases} for _ in range(MOTIF_WIDTH)]
    for r in train:
        for i, b in enumerate(r['motif_window']):
            col_counts[i][b] += 1
    freqs, weights, info = [], [], []
    for col in col_counts:
        tot = sum(col.values())
        f = {b: col[b] / tot for b in bases}
        freqs.append(f)
        weights.append({b: math.log2(f[b] / background[b]) for b in bases})
        # Information content relative to the sacCer3 base composition, not to a
        # uniform background: the genome is 62% AT, so an all-T column is far less
        # surprising here than 2 bits. Logo heights and the reported total use this.
        info.append(sum(f[b] * math.log2(f[b] / background[b]) for b in bases))

    def consensus_letter(f: dict[str, float]) -> str:
        order = sorted(bases, key=lambda b: -f[b])
        if f[order[0]] >= 0.75:
            return order[0]
        pairs = {frozenset('AT'): 'W', frozenset('CG'): 'S', frozenset('AC'): 'M',
                 frozenset('GT'): 'K', frozenset('AG'): 'R', frozenset('CT'): 'Y'}
        if f[order[0]] + f[order[1]] >= 0.85:
            return pairs[frozenset(order[0] + order[1])]
        return 'n'
    consensus = ''.join(consensus_letter(f) for f in freqs)

    best = sum(max(w.values()) for w in weights)
    worst = sum(min(w.values()) for w in weights)
    for r in placed + unplaced:
        r['motif_score'] = ''
        r['motif_score_pct'] = ''
        if r['element_class'] != 'A':
            continue
        if r['motif_window']:
            sc = sum(weights[i][b] for i, b in enumerate(r['motif_window']))
            r['motif_score'] = f'{sc:.2f}'
            r['motif_score_pct'] = str(int(round(100 * (sc - worst) / (best - worst))))

    write_logo(ASSETS_OUT / 'acs_logo.svg', freqs, info, bases)

    # ---- the B2 motif: its own matrix, derived the same way ------------------
    # B2 is a different element with a different motif, so scoring it against the
    # ACS matrix would be meaningless. Every placed B2 trains its own matrix.
    b2 = [r for r in placed if r['element_class'] == 'B2' and r['motif_window']]
    b2_cols = [{b: 0.25 for b in bases} for _ in range(MOTIF_WIDTH)]
    for r in b2:
        for i, base in enumerate(r['motif_window']):
            b2_cols[i][base] += 1
    b2_freqs, b2_weights, b2_info = [], [], []
    for col in b2_cols:
        tot = sum(col.values())
        f = {b: col[b] / tot for b in bases}
        b2_freqs.append(f)
        b2_weights.append({b: math.log2(f[b] / background[b]) for b in bases})
        b2_info.append(sum(f[b] * math.log2(f[b] / background[b]) for b in bases))
    b2_consensus = ''.join(consensus_letter(f) for f in b2_freqs)
    b2_best = sum(max(w.values()) for w in b2_weights)
    b2_worst = sum(min(w.values()) for w in b2_weights)
    for r in placed + unplaced:
        if r['element_class'] != 'B2' or not r['motif_window']:
            continue
        sc = sum(b2_weights[i][base] for i, base in enumerate(r['motif_window']))
        r['motif_score'] = f'{sc:.2f}'
        r['motif_score_pct'] = str(int(round(100 * (sc - b2_worst) / (b2_best - b2_worst))))
    if b2:
        write_logo(ASSETS_OUT / 'b2_logo.svg', b2_freqs, b2_info, bases)

    header = ['accession', 'species', 'assembly', 'chromosome', 'start', 'end', 'strand',
              'sequence', 'length', 'element_class', 'element_type', 'study_pmid',
              'origin_accession', 'origin_accessions',
              'relation', 'anchor_status', 'source_table', 'source_id', 'source_assembly',
              'source_chromosome', 'source_start', 'source_end', 'source_strand',
              'source_name', 'score', 'source_offset', 'acs_offset', 'core_index',
              'published_start', 'published_end',
              'core_match', 'motif_score', 'motif_score_pct', 'motif_window']
    ctx.elements = placed + unplaced
    ctx.notes['element_header'] = header
    # Every study the element layer cites needs a citation record; the release
    # stage builds studies.tsv from these and from the evidence (citations()).
    ctx.notes['element_pmids'] = {r['study_pmid'] for r in records if r['study_pmid']}

    # ---- release metadata ----------------------------------------------------
    rel = ctx.release
    rel['acs_motif'] = {
        'width': MOTIF_WIDTH,
        'window': f'-{MOTIF_UP} to +{MOTIF_UP + MOTIF_CORE - 1 + MOTIF_DOWN - MOTIF_UP}',
        'core_columns': [MOTIF_UP + 1, MOTIF_UP + MOTIF_CORE],
        'consensus': consensus,
        'derivation': 'Position weight matrix built from the experimentally confirmed A '
                      'elements, extended into sacCer3 either side of the 11 bp core. The '
                      'window was chosen by information content, not assumed: it runs from '
                      '3 bp upstream of the core to 19 bp downstream, and includes the WTW '
                      'motif that Chang et al. (PMID 18573888) place 17-19 bp from the ACS, '
                      'which this matrix reproduces independently. Information content is '
                      'measured against the sacCer3 base composition, not a uniform '
                      'background, and the logo is drawn on the same scale.',
        'training_elements': len(train),
        'excluded_elements': excluded,
        'information_content_bits': round(sum(info), 2),
        'information_by_column': [round(v, 2) for v in info],
        'background': {b: round(background[b], 4) for b in bases},
        'logo': 'assets/acs_logo.svg',
        'logo_column_width': LOGO_COL_W,
        'logo_left_pad': LOGO_PAD_L,
        'applies_to_element_class': 'A',
    }
    if b2:
        rel['b2_motif'] = {
            'width': MOTIF_WIDTH,
            'window': 'element at columns 2-%d' % (B2_WIDTH + 1),
            'applies_to_element_class': 'B2',
            'consensus': b2_consensus,
            'derivation': 'Position weight matrix built from the placed B2 elements of '
                          'Reuter et al. 2024 (PMID 39181881). The published interval is '
                          'read as 1-based inclusive and %d bp wide, anchored on its end, '
                          'and the element occupies columns 2-%d of the window, with one '
                          'base of genomic context upstream. Measured against the sacCer3 '
                          'base composition, by the same recipe as the ACS matrix. B2 is '
                          'a distinct element from the A element and is scored against '
                          % (B2_WIDTH, B2_WIDTH + 1) + 
                          'this matrix, not against the ACS matrix.',
            'training_elements': len(b2),
            'information_content_bits': round(sum(b2_info), 2),
            'information_by_column': [round(v, 2) for v in b2_info],
            'background': {b: round(background[b], 4) for b in bases},
            'logo': 'assets/b2_logo.svg',
            'logo_column_width': LOGO_COL_W,
            'logo_left_pad': LOGO_PAD_L,
        }
    rel['elements'] = {
        'description': 'A and B2 elements from the four OriDB v2 element tables and '
                       'from Reuter et al. 2024, each located in sacCer3 by its stored '
                       'sequence rather than by its stored coordinates.',
        'studies': {t: {'element_type': k, 'pmid': p, 'source_assembly': a}
                    for t, (k, p, a) in TABLES.items()},
        'anchor_status_counts': counts,
        'link_counts': link_counts,
        'skipped_not_acgt': dict(sorted(skipped.items())),
    }
    unresolved = counts['ambiguous'] + counts['unanchored']
    ctx.issues['elements'] = []
    if unresolved:
        ctx.issues['elements'].append({
            'id': ISSUE_ID,
            'text': f'{unresolved} of {len(records)} origin elements could not be placed in '
                    'sacCer3 from their sequence alone - either the sequence does not occur '
                    'in the current assembly, or it occurs several times with none near the '
                    'coordinate v2 recorded. They are published without coordinates rather '
                    'than placed on a guess; see anchor_status in elements.tsv.',
            'accessions': []})

    print(f'  elements: {len(records)} records')
    if skipped:
        print(f'  WARNING: skipped, sequence not ACGT: {dict(skipped)}', file=sys.stderr)
    print(f'  anchoring: {counts}')
    print(f'  linking:   {link_counts}')

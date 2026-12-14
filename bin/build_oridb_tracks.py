#!/usr/bin/env python3
"""Render the OriDB records as browser tracks.

The site's own data - origin intervals, origin elements and the ARS-negative
fragments - are published as bigBed so that a reader looking at a genome-wide
profile can see OriDB's calls in the same window, and so that the embedded
viewer on an origin page has something to draw besides other people's data.

One assembly per run. Coordinates in the TSVs are 1-based and fully closed;
BED is 0-based half-open, so every start loses one. Nothing here is written by
hand that can be read from the release: the tier vocabulary, the colours and
the shading all come from the same place the website gets them.

Usage:
    python3 bin/build_oridb_tracks.py \
        --data-dir public/data --assembly sacCer3 \
        --chrom-sizes /path/to/oridb-data-hub/sacCer3.chrom.sizes \
        --out /path/to/oridb-data-hub/sacCer3/oridb_v3
    python3 bin/build_oridb_tracks.py \
        --data-dir public/data --assembly ASM294v2 \
        --chrom-sizes /path/to/oridb-data-hub/GCF_000002945.1.chrom.sizes \
        --out /path/to/oridb-data-hub/GCF_000002945.1/oridb_v3

The tables must be the ones release.json describes (their md5s are checked), and
the dataset.json written beside the tracks records the release, its generation
date, those md5s and the checksum of every file. pipeline_revision is the commit
the script ran from, or null when the script has uncommitted changes; once they
are committed, `--out DIR --stamp` fills it in without rebuilding, after checking
that the committed script and the track files are the ones recorded.

Building requires bedToBigBed (UCSC) on PATH; --stamp does not.
"""
import argparse
import csv
import datetime
import hashlib
import json
import os
import subprocess
import sys

# Tier colours and scores are the ones the site's BED export (public/export.php)
# writes, so a track drawn from the hub and a file downloaded from the site cannot
# disagree. Confirmed, Likely and Unsupported are the tier chips' colours (the
# Unsupported chip was darkened to #646b75 for contrast). 'Not assessed' is white
# on the page, which is invisible against a browser background, so the export's
# mid grey is used instead. The score column shades the same order for browsers
# that colour by score rather than by itemRgb. Dubious (an amber brown) and the class
# "v2 record: not supported by v3 data" (a lighter grey) came with 3.0.0-trial.3;
# Unsupported stays for S. pombe and for tombstones of earlier releases.
TIER_RGB = {
    'Confirmed':    '26,127,75',
    'Likely':       '47,125,155',
    'Dubious':      '138,90,31',
    'v2 record: not supported by v3 data': '124,131,141',
    'Unsupported':  '100,107,117',
    'Not assessed': '160,166,173',
}
TIER_SHADE = {'Confirmed': 1000, 'Likely': 700, 'Dubious': 500,
              'v2 record: not supported by v3 data': 300, 'Unsupported': 400,
              'Not assessed': 200}

# Element colour follows the origin-page figure (public/app/elements_view.php)
# exactly, so a track and a figure cannot disagree. The hue carries the SIDE of
# the origin - A in blue, every B element in brown, whether B2 or B3 - and the
# shade carries the evidence: dark for an experimentally defined element, pale for a predicted
# one. Giving each class its own hue made a B3 read as a near-A, which is the
# confusion worth avoiding; the class itself is in the feature name
# (ACCESSION_CLASS, as in the site's elements BED export) and in elementClass.
# The score is the export's too: 1000 experimentally defined, 500 predicted, so a browser that
# shades by score rather than itemRgb still separates the two.
ELEMENT_RGB = {
    ('A', 'experimentally_defined'): '21,70,127',     # #15467f
    ('A', 'predicted'): '183,208,232',   # #b7d0e8
    ('B', 'experimentally_defined'): '138,74,18',     # #8a4a12
    ('B', 'predicted'): '240,206,164',   # #f0cea4
}
ELEMENT_SHADE = {'experimentally_defined': 1000, 'predicted': 500}
ARS_NEGATIVE_RGB = '178,34,34'

ORIGINS_AS = """table oridbOrigins
"OriDB %(release)s replication origins"
    (
    string  chrom;        "Reference sequence"
    uint    chromStart;   "Start, 0-based"
    uint    chromEnd;     "End, exclusive"
    string  name;         "OriDB accession"
    uint    score;        "Shaded by tier: Confirmed 1000 to Not assessed 200"
    char[1] strand;       "Not applicable to an origin"
    uint    thickStart;   "The origin's position, 0-based (the feature is its functional interval)"
    uint    thickEnd;     "The origin's position, end exclusive (one base)"
    uint    reserved;     "Tier colour, as itemRgb"
    string  tier;         "Evidence tier"
    string  arsNegative;  "Inside a fragment that failed an ARS assay"
    uint    nSupport;     "Datasets that support this origin"
    string  originName;   "Historical OriDB name, where one exists"
    string  okseqOem;     "Ok-seq firing efficiency (OEM), or '.' if unresolved"
    string  replTime;     "Median replication time in minutes, or '.' if unresolved"
    )
"""

ELEMENTS_AS = """table oridbElements
"OriDB %(release)s origin elements"
    (
    string  chrom;        "Reference sequence"
    uint    chromStart;   "Start, 0-based"
    uint    chromEnd;     "End, exclusive"
    string  name;         "OriDB element accession with its class appended, as in the BED export"
    uint    score;        "1000 for an experimentally defined element, 500 for a predicted one"
    char[1] strand;       "Strand the element matches on"
    uint    thickStart;   "Same as chromStart"
    uint    thickEnd;     "Same as chromEnd"
    uint    reserved;     "Colour, as itemRgb: blue A, brown B; dark experimentally defined, pale predicted"
    string  accession;    "OriDB element accession"
    string  elementClass; "A, B2 or B3"
    string  evidence;     "experimentally_defined or predicted"
    string  origin;       "Accession of the origin this element belongs to"
    string  studyPmid;    "PubMed ID of the study that defined it"
    string  motifScore;   "Motif score in bits, or '.' where not scored"
    )
"""

ARS_NEGATIVE_AS = """table oridbArsNegative
"OriDB %(release)s fragments that failed an ARS assay"
    (
    string  chrom;        "Reference sequence"
    uint    chromStart;   "Start, 0-based"
    uint    chromEnd;     "End, exclusive"
    string  name;         "Fragment identifier"
    uint    score;        "Not used"
    char[1] strand;       "Not applicable"
    uint    thickStart;   "Same as chromStart"
    uint    thickEnd;     "Same as chromEnd"
    uint    reserved;     "Colour, as itemRgb"
    string  result;       "Reported outcome of the assay"
    string  pmid;         "PubMed ID of the study"
    string  fragmentName; "Name used in the source study"
    string  otherNames;   "Other names for the same fragment"
    )
"""


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def read_tsv(path):
    with open(path, newline='') as fh:
        return list(csv.DictReader(fh, delimiter='\t'))


def dash(value):
    """BED has no null. A field that is empty in the release stays visibly empty."""
    return value if value not in ('', None) else '.'


def rgb_to_int(rgb):
    r, g, b = (int(x) for x in rgb.split(','))
    return (r << 16) + (g << 8) + b


def origins_rows(data_dir, assembly):
    rows = []
    for o in read_tsv(os.path.join(data_dir, 'origins.tsv')):
        if o['assembly'] != assembly or o['start'] == '':
            continue
        start, end = int(o['start']) - 1, int(o['end'])
        # The feature is the functional interval; the thick part marks the position.
        pos = int(o['position']) if o.get('position') else (int(o['start']) + int(o['end'])) // 2
        if not start < pos <= end:
            sys.exit(f"{o['accession']}: position {pos} lies outside {o['start']}-{o['end']}")
        rgb = TIER_RGB.get(o['status'], TIER_RGB['Unsupported'])
        rows.append([
            o['chromosome'], start, end, o['accession'],
            TIER_SHADE.get(o['status'], 0), '.', pos - 1, pos, rgb_to_int(rgb),
            o['status'], o['ars_negative'] or 'no', int(o['n_support'] or 0),
            dash(o['name'] or o['systematic']),
            dash(o['okseq_activity_oem']), dash(o['median_replication_time_composite_min']),
        ])
    return rows, ORIGINS_AS, 'bed9+6'


def elements_rows(data_dir, assembly):
    rows = []
    for e in read_tsv(os.path.join(data_dir, 'elements.tsv')):
        if e['assembly'] != assembly or e['start'] == '':
            continue   # an element that could not be placed has no position to draw
        start, end = int(e['start']) - 1, int(e['end'])
        side = 'A' if e['element_class'] == 'A' else 'B'
        if e['element_type'] not in ELEMENT_SHADE or not e['element_class'].startswith(('A', 'B')):
            sys.exit(f"{e['accession']}: unknown class or type "
                     f"{e['element_class']!r}/{e['element_type']!r}; add it to ELEMENT_RGB")
        rgb = ELEMENT_RGB[(side, e['element_type'])]
        rows.append([
            e['chromosome'], start, end, f"{e['accession']}_{e['element_class']}",
            ELEMENT_SHADE[e['element_type']],
            e['strand'] if e['strand'] in ('+', '-') else '.',
            start, end, rgb_to_int(rgb),
            e['accession'], e['element_class'], e['element_type'],
            dash(e['origin_accession']), dash(e['study_pmid']), dash(e['motif_score']),
        ])
    return rows, ELEMENTS_AS, 'bed9+6'


def ars_negative_rows(data_dir, assembly):
    rows = []
    for r in read_tsv(os.path.join(data_dir, 'ars_negative_fragments.tsv')):
        if r['assembly'] != assembly or r['start'] == '':
            continue
        start, end = int(r['start']) - 1, int(r['end'])
        rows.append([
            r['chromosome'], start, end, r['fragment_id'], 0, '.', start, end,
            rgb_to_int(ARS_NEGATIVE_RGB),
            dash(r['result']), dash(r['pmid']), dash(r['name']), dash(r['other_names']),
        ])
    return rows, ARS_NEGATIVE_AS, 'bed9+4'


BUILDERS = {
    'origins': origins_rows,
    'elements': elements_rows,
    'ars_negative_fragments': ars_negative_rows,
}

# The release tables each track is read from, and the fields indexed for search. An
# element's name carries its class (ODB-EL-0187_A), so its bare accession is indexed
# as well: a reader typing ODB-EL-0187 into the browser's position box still finds it.
SOURCES = {'origins': 'origins.tsv', 'elements': 'elements.tsv',
           'ars_negative_fragments': 'ars_negative_fragments.tsv'}
INDEX = {'origins': 'name', 'elements': 'name,accession', 'ars_negative_fragments': 'name'}

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCRIPT_REL = 'bin/build_oridb_tracks.py'


def md5(path):
    h = hashlib.md5()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def git(*args):
    """Output of a git command in this repository, or None outside a checkout."""
    try:
        return subprocess.run(['git', '-C', REPO, *args], check=True,
                              capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def pipeline_revision():
    """The commit this script was run from, or None if the script differs from it.

    A revision is only worth recording if checking it out reproduces the run, so a
    script with uncommitted changes records no revision. --stamp fills it in once the
    change is committed, after checking that the committed script is this one.
    """
    head = git('rev-parse', 'HEAD')
    if head is None or git('status', '--porcelain', '--', SCRIPT_REL):
        return None
    return head


def check_sources(data_dir, release, names):
    """md5 and row count of each table read, which must be what release.json says."""
    out, bad = {}, []
    for name in names:
        f = SOURCES[name]
        digest = md5(os.path.join(data_dir, f))
        declared = release.get('files', {}).get(f, {})
        if declared.get('md5') != digest:
            bad.append(f"{f}: md5 {digest}, release.json says {declared.get('md5')}")
        out[f] = {'md5': digest, 'rows': declared.get('rows')}
    if bad:
        sys.exit("the tables are not the release that release.json describes; "
                 "refresh the release before building tracks from it:\n  " + "\n  ".join(bad))
    return out


def write_track(name, rows, autosql, bedtype, chrom_sizes, out_dir, release):
    """Sort, write the BED and its .as, and convert. An empty set writes nothing:
    a bigBed with no features is a track that says something false about the data."""
    for stale in ('bed', 'as', 'bb'):
        path = os.path.join(out_dir, f'{name}.{stale}')
        if not rows and os.path.exists(path):
            sys.exit(f"{path} exists but this release has no {name} on the assembly; "
                     f"remove it rather than serve a track from another release")
    if not rows:
        print(f"{name}: no records on this assembly, no track written")
        return None
    rows.sort(key=lambda r: (r[0], r[1], r[2], r[3]))
    bed = os.path.join(out_dir, f'{name}.bed')
    asf = os.path.join(out_dir, f'{name}.as')
    bb = os.path.join(out_dir, f'{name}.bb')
    with open(bed, 'w') as fh:
        for r in rows:
            fh.write('\t'.join(str(x) for x in r) + '\n')
    with open(asf, 'w') as fh:
        fh.write(autosql % {'release': release})
    subprocess.run(['bedToBigBed', f'-as={asf}', f'-type={bedtype}', '-tab',
                    f'-extraIndex={INDEX[name]}', bed, chrom_sizes, bb], check=True)
    print(f"{name}: {len(rows)} features -> {bb} ({os.path.getsize(bb)} bytes)")
    return bb


def stamp(out_dir):
    """Fill in pipeline_revision of a built dataset.json, once the script is committed.

    Needs no bedToBigBed: it checks that the committed script is byte-for-byte the one
    the record says built the tracks, and that each track file is unchanged, then
    writes the commit. Anything that does not match is refused.
    """
    path = os.path.join(out_dir, 'dataset.json')
    record = json.load(open(path))
    prov = record['provenance']
    head = pipeline_revision()
    if head is None:
        sys.exit(f"{SCRIPT_REL} has uncommitted changes, or this is not a checkout; commit first")
    committed = subprocess.run(['git', '-C', REPO, 'show', f'{head}:{SCRIPT_REL}'],
                               check=True, capture_output=True).stdout
    digest = hashlib.sha256(committed).hexdigest()
    if digest != prov.get('pipeline_sha256'):
        sys.exit(f"{SCRIPT_REL} at {head[:12]} is not the script that built {path} "
                 f"(sha256 {digest} against {prov.get('pipeline_sha256')})")
    for t in record['tracks']:
        if sha256(os.path.join(out_dir, t['file'])) != t['sha256']:
            sys.exit(f"{t['file']} has changed since {path} was written")
    prov['pipeline_revision'] = head
    with open(path, 'w') as fh:
        json.dump(record, fh, indent=2)
        fh.write('\n')
    print(f"{path}: pipeline_revision {head}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--data-dir', default='public/data')
    ap.add_argument('--assembly')
    ap.add_argument('--chrom-sizes')
    ap.add_argument('--out', required=True)
    ap.add_argument('--stamp', action='store_true',
                    help='only fill in pipeline_revision of an existing --out/dataset.json')
    a = ap.parse_args()

    if a.stamp:
        stamp(a.out)
        return
    if not (a.assembly and a.chrom_sizes):
        ap.error('--assembly and --chrom-sizes are required to build')

    release = json.load(open(os.path.join(a.data_dir, 'release.json')))
    os.makedirs(a.out, exist_ok=True)
    sizes = {l.split('\t')[0] for l in open(a.chrom_sizes) if l.strip()}

    written, counts, read = [], {}, []
    for name, builder in BUILDERS.items():
        rows, autosql, bedtype = builder(a.data_dir, a.assembly)
        unknown = sorted({r[0] for r in rows} - sizes)
        if unknown:
            sys.exit(f"{name}: sequences not in {a.chrom_sizes}: {unknown}")
        out = write_track(name, rows, autosql, bedtype, a.chrom_sizes, a.out,
                          release['release'])
        if out:
            written.append((name, os.path.basename(out)))
            counts[os.path.basename(out)] = len(rows)
            read.append(name)
    tables = check_sources(a.data_dir, release, read)

    # The hub describes every dataset with a dataset.json, and the website's Data hub
    # page is generated from those records. This one says what it is, which release it
    # came from - its generation date and the md5 of every table read, which must equal
    # release.json's - and the checksum of each file, so a served track can be tied
    # back to the release that produced it.
    species = {'sacCer3': 'Saccharomyces cerevisiae',
               'ASM294v2': 'Schizosaccharomyces pombe'}.get(a.assembly, '')
    with open(os.path.abspath(__file__), 'rb') as fh:
        script_sha = hashlib.sha256(fh.read()).hexdigest()
    record = {
        'dataset_id': f'oridb_v3-{a.assembly.lower()}',
        'title': f'OriDB {release["release"]} records on {a.assembly}',
        'organism': species,
        'assembly': a.assembly,
        'measurement': 'curated origin records, not a measurement',
        'scale': 'intervals; origins scored and coloured by evidence tier, '
                 'elements by side (A blue, B brown) and evidence (dark experimentally defined, '
                 'pale predicted)',
        'source': {
            'repository': 'https://github.com/DNAReplicationLab/oridb-v3',
            'release': release['release'],
            'release_generated': release['generated'],
            'tables': tables,
        },
        'provenance': {
            'pipeline': 'oridb-v3/' + SCRIPT_REL,
            'pipeline_revision': pipeline_revision(),
            'pipeline_sha256': script_sha,
            'generated': datetime.datetime.now(datetime.timezone.utc)
                                  .strftime('%Y-%m-%dT%H:%M:%SZ'),
        },
        'tracks': [{
            'file': f,
            'plain_bed': f[:-3] + '.bed',
            'autosql': f[:-3] + '.as',
            'source_table': SOURCES[name],
            'features': counts[f],
            'sha256': sha256(os.path.join(a.out, f)),
        } for name, f in written],
    }
    with open(os.path.join(a.out, 'dataset.json'), 'w') as fh:
        json.dump(record, fh, indent=2)
        fh.write('\n')
    print(f"{a.assembly}: {len(written)} track(s) from release {release['release']} "
          f"(generated {release['generated']})")


if __name__ == '__main__':
    main()

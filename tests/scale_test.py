#!/usr/bin/env python3
"""Memory per request on a tenfold synthetic release (code review A2).

Copies public/ into a scratch directory, replaces its data/ with every released table
repeated ten times (copy k renumbers accession n to n + 1000k, so ODB-SC-0144 has
copies ODB-SC-1144 ... ODB-SC-9144, and every column that holds an accession follows),
then renders each page and endpoint in its own PHP process with memory_limit=128M and
reports the peak memory. A request that exceeds the limit, or fails, fails the test.

    python3 tests/scale_test.py [--factor 10] [--limit 128M] [--store tsv|sqlite]

Synthetic data: the copies overlap their originals, so region searches and neighbour
lookups see ten origins where there was one. That is harsher than a real catalogue ten
times the size, which would spread over the same genome.
"""
import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACC = re.compile(r'ODB-S([CP])-(\d{4})')
# Columns holding origin accessions, per table (lists are ';'-separated).
ACCESSION_COLUMNS = {
    'origins.tsv': ['accession'],
    'evidence.tsv': ['accession'],
    'retired.tsv': ['accession', 'merged_into'],
    'v2_sources.tsv': ['accession'],
    'elements.tsv': ['origin_accession', 'origin_accessions'],
    'evidence_matrix.tsv': ['accession', 'held_by'],
    'calls.tsv': ['site', 'origin'],
    'v2_associations.tsv': ['v2_accession', 'accession', 'linked_sites', 'linked_origins'],
}


def renumber(value, k):
    return ACC.sub(lambda m: 'ODB-S%s-%04d' % (m.group(1), int(m.group(2)) + 1000 * k), value)


def make_data(src, dst, factor):
    os.makedirs(dst, exist_ok=True)
    for name in sorted(os.listdir(src)):
        path = os.path.join(src, name)
        if os.path.isdir(path):
            continue
        if not name.endswith('.tsv'):
            shutil.copy(path, os.path.join(dst, name))
            continue
        with open(path, newline='') as fh:
            rows = list(csv.reader(fh, delimiter='\t', quoting=csv.QUOTE_NONE))
        header, body = rows[0], rows[1:]
        cols = [header.index(c) for c in ACCESSION_COLUMNS.get(name, []) if c in header]
        out = [header]
        for k in range(factor):
            for r in body:
                r2 = list(r)
                for i in cols:
                    r2[i] = renumber(r2[i], k)
                out.append(r2)
        with open(os.path.join(dst, name), 'w', newline='') as fh:
            for r in out:
                fh.write('\t'.join(r) + '\n')


def requests(data):
    """Every page and endpoint, with the arguments that make it do the most work."""
    origins = list(csv.DictReader(open(os.path.join(data, 'origins.tsv')), delimiter='\t'))
    species = sorted({o['species'] for o in origins})
    first = {sp: next(o['accession'] for o in origins if o['species'] == sp) for sp in species}
    reqs = [(p, {}) for p in ('index.php', 'browse.php', 'search.php', 'guide.php', 'methods.php',
                              'studies.php', 'datahub.php', 'downloads.php', 'release-notes.php',
                              'cite.php', 'about.php', 'development.php')]
    for sp in species:
        reqs += [('browse.php', {'species': sp, 'page': '3'}),
                 ('origin.php', {'id': first[sp]}),
                 ('api/origin.php', {'id': first[sp]}),
                 ('api/v1/origin.php', {'id': first[sp]})]
        for fmt in ('bed', 'tsv', 'json', 'elements'):
            reqs.append(('export.php', {'format': fmt, 'species': sp}))
    reqs += [('origin.php', {'id': 'ODB-SC-0144'}), ('origin.php', {'id': 'ODB-SC-9144'}),
             ('search.php', {'q': 'ARS1'}), ('search.php', {'q': 'chrIV:1-1500000'}),
             ('search.php', {'q': 'chrIV:462000'}),
             ('export.php', {'format': 'tsv'}), ('export.php', {'format': 'json'}),
             ('export.php', {'format': 'archive'}),
             ('api/origins.php', {}), ('api/v1/origins.php', {}),
             ('api/v1/origins.php', {'limit': '1000'}), ('api/v1/release.php', {})]
    release = json.load(open(os.path.join(data, 'release.json')))
    for f in release['files']:
        reqs.append(('export.php', {'format': 'file', 'name': f}))
    return reqs


def run(public, page, query, limit, store):
    script = os.path.join(public, page)
    if not os.path.isfile(script):
        return None, 'absent', ''
    code = ('$_GET = json_decode(%r, true); $_SERVER["REQUEST_METHOD"] = "GET";'
            '$_SERVER["SCRIPT_NAME"] = %r;'
            'register_shutdown_function(function () { fwrite(STDERR, "\\nPEAK:" . memory_get_peak_usage(true)'
            ' . " STATUS:" . http_response_code()); });'
            'ob_start(function ($b) { return ""; }, 1 << 20); require %r;'
            % (json.dumps(query), '/' + page, script))
    env = dict(os.environ)
    if store:
        env['ORIDB_STORE'] = store
    p = subprocess.run(['php', '-d', 'memory_limit=' + limit, '-r', code], capture_output=True,
                       text=True, env=env)
    m = re.search(r'PEAK:(\d+) STATUS:(\S*)', p.stderr)
    peak = int(m.group(1)) if m else None
    err = p.stderr[:p.stderr.rfind('PEAK:')] if m else p.stderr
    status = m.group(2) if m else '?'
    ok = p.returncode == 0 and 'Allowed memory size' not in p.stderr and 'Fatal' not in err
    return peak, status if ok else 'FAILED', err.strip()[:300]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--factor', type=int, default=10)
    ap.add_argument('--limit', default='128M')
    ap.add_argument('--store', choices=['tsv', 'sqlite'], default=None,
                    help='force a store (default: the one the website would choose)')
    ap.add_argument('--keep', action='store_true', help='keep the scratch copy')
    args = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix='oridb-scale-')
    public = os.path.join(tmp, 'public')
    shutil.copytree(os.path.join(ROOT, 'public'), public,
                    ignore=shutil.ignore_patterns('data', 'cache'))
    make_data(os.path.join(ROOT, 'public', 'data'), os.path.join(public, 'data'), args.factor)
    failures = 0
    worst = 0
    for page, query in requests(os.path.join(public, 'data')):
        peak, status, err = run(public, page, query, args.limit, args.store)
        if status == 'absent':
            continue
        label = page + ('?' + '&'.join('%s=%s' % kv for kv in query.items()) if query else '')
        if status == 'FAILED' or peak is None:
            failures += 1
            print('FAIL  %-60s %s' % (label, err.replace('\n', ' ')))
            continue
        worst = max(worst, peak)
        print('ok    %-60s %6.1f MB  HTTP %s' % (label, peak / 2**20, status))
    print('\nlargest peak %.1f MB at %dx; %d request(s) failed' % (worst / 2**20, args.factor, failures))
    if args.keep:
        print('scratch copy kept at', tmp)
    else:
        shutil.rmtree(tmp)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())

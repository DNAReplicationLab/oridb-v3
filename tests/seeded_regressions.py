#!/usr/bin/env python3
"""Seed 43 regressions into scratch copies of the tree and check that CI catches each.

    python3 tests/seeded_regressions.py [--out FILE] [CASE ...]

The code review seeded 35 regressions and found that 30 passed lint, the smoke test
and the checksum step (finding T2). Its table of cases was not kept, so this list is
rebuilt from the review's text: the five cases it names (every S. cerevisiae origin
shifted 1,000 bp, Likely and Unsupported swapped, both minted sites deleted, 500
origins dropped, a BED export left 1-based) and thirty more of the same kinds.

Each case copies the working tree, makes one change, and runs what CI runs:

  data   a released table edited by hand, with release.json's checksums edited to
         match (the strongest version: the checksum step alone cannot see it).
  code   a pipeline defect, with the release rebuilt from the defective code and
         committed consistently, so the rebuild-and-diff job passes by construction.
  app    a defect in a page, an export or the API.
  stale  a change committed without the rebuild that should go with it.

The checks are those of .github/workflows/test.yml: the checksum verifier, the smoke
test, golden values with --pages, the stored-rank check, pyflakes, and (for code and
stale cases) the rebuild through bin/build_all.sh compared with the committed files.
A data case is caught by the rebuild by construction, since the rebuild restores the
committed inputs' output; it is reported from the faster checks. Nothing in the
working tree is changed. Needs php, python3 with requirements.txt, bedToBigBed, and
reference/genomes/ (run bin/fetch_genomes.py first). About 25 minutes.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLES = ('origins.tsv', 'evidence.tsv', 'studies.tsv', 'ars_negative_fragments.tsv', 'retired.tsv',
          'v2_sources.tsv', 'elements.tsv', 'evidence_matrix.tsv', 'calls.tsv',
          'v2_associations.tsv')


# ------------------------------------------------------------------ helpers
def read(d: Path, name: str) -> tuple[list[str], list[dict[str, str]]]:
    lines = (d / 'public' / 'data' / name).read_text().rstrip('\n').split('\n')
    h = lines[0].split('\t')
    return h, [dict(zip(h, ln.split('\t'))) for ln in lines[1:]]


def write(d: Path, name: str, h: list[str], rows: list[dict[str, str]]) -> None:
    (d / 'public' / 'data' / name).write_text(
        '\t'.join(h) + '\n' + ''.join('\t'.join(r[c] for c in h) + '\n' for r in rows))


def edit(d: Path, name: str, fn) -> None:
    h, rows = read(d, name)
    rows = fn(rows)
    write(d, name, h, rows)


def sed(path: Path, old: str, new: str, count: int = 1) -> None:
    s = path.read_text()
    if old not in s:
        raise SystemExit(f'seed failed: {old!r} not in {path}')
    path.write_text(s.replace(old, new, count))


def refresh_checksums(d: Path) -> None:
    """The adversarial version of a hand edit: release.json is made to agree."""
    p = d / 'public' / 'data' / 'release.json'
    rel = json.loads(p.read_text())
    for name in TABLES:
        f = d / 'public' / 'data' / name
        b = f.read_bytes()
        rel['files'][name].update(md5=hashlib.md5(b).hexdigest(),
                                  sha256=hashlib.sha256(b).hexdigest(), bytes=len(b),
                                  rows=b.count(b'\n') - 1)
    p.write_text(json.dumps(rel, indent=2, ensure_ascii=False) + '\n')


def raw_build(d: Path) -> bool:
    """The pipeline steps and the swap, WITHOUT the checks bin/build_all.sh runs, as a
    maintainer bypassing them would commit. False if a step itself fails."""
    env = dict(os.environ, ORIDB_BUILD_DIR=str(d / 'build' / 'data'))
    shutil.rmtree(d / 'build', ignore_errors=True)
    (d / 'build' / 'data').mkdir(parents=True)
    s1, s3 = 'reference/genomes/sacCer1', 'reference/genomes/sacCer3'
    if subprocess.run([sys.executable, 'bin/build.py', '--sacCer1', s1, '--sacCer3', s3],
                      cwd=d, env=env, capture_output=True).returncode:
        return False
    for f in (d / 'build' / 'data').iterdir():
        shutil.copy(f, d / 'public' / 'data' / f.name)
    for f in (d / 'build' / 'assets').iterdir():
        shutil.copy(f, d / 'public' / 'assets' / f.name)
    return True


def run(d: Path, cmd: list[str]) -> bool:
    """True if the check PASSES (the regression got through)."""
    return subprocess.run(cmd, cwd=d, capture_output=True).returncode == 0


def fast_checks(d: Path) -> dict[str, bool]:
    php = shutil.which('php') or 'php'
    return {
        'checksums': run(d, [php, 'bin/refresh_release_checksums.php', '--check']),
        'smoke': run(d, [php, 'bin/smoke_test.php']),
        'golden': run(d, [sys.executable, 'tests/golden_values.py', '--pages']),
        'ranks': run(d, [sys.executable, 'bin/build_origin_ranks.py', '--check']),
        'pyflakes': run(d, [sys.executable, '-m', 'pyflakes', 'bin', 'tests']),
        # CI's unit job: the v3-first rules each have a test (tests/unit/test_v3first.py),
        # which is the only check that sees a rule whose effect is nil on this release.
        'unit': run(d, [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests/unit',
                        '-t', 'tests/unit']),
    }


def rebuild_diff(d: Path) -> bool:
    """True if bin/build_all.sh succeeds AND reproduces the committed files."""
    keep = {p: p.read_bytes() for sub in ('public/data', 'reference')
            for p in (d / sub).rglob('*') if p.is_file() and 'genomes' not in p.parts}
    keep.update({p: p.read_bytes() for p in (d / 'public' / 'assets').glob('*.svg')})
    if subprocess.run(['bash', 'bin/build_all.sh'], cwd=d, capture_output=True).returncode:
        return False
    after = {p for sub in ('public/data', 'reference') for p in (d / sub).rglob('*')
             if p.is_file() and 'genomes' not in p.parts}
    after |= set((d / 'public' / 'assets').glob('*.svg'))
    return after == set(keep) and all(p.read_bytes() == b for p, b in keep.items())


# ------------------------------------------------------------------ the cases
def sc(rows):
    return [r for r in rows if r['species'] == 'Saccharomyces cerevisiae']


def d01(d):  # every S. cerevisiae origin shifted 1,000 bp
    def f(rows):
        for r in sc(rows):
            r['start'], r['end'] = str(int(r['start']) + 1000), str(int(r['end']) + 1000)
        return rows
    edit(d, 'origins.tsv', f)


def d02(d):  # Likely and Dubious swapped
    def f(rows):
        for r in rows:
            r['status'] = {'Likely': 'Dubious', 'Dubious': 'Likely'}.get(r['status'], r['status'])
        return rows
    edit(d, 'origins.tsv', f)


def d03(d):  # two sites with no v2 record deleted, with their matrix rows
    gone = {'ODB-SC-0837', 'ODB-SC-0840'}
    edit(d, 'origins.tsv', lambda rows: [r for r in rows if r['accession'] not in gone])
    edit(d, 'evidence_matrix.tsv', lambda rows: [r for r in rows if r['accession'] not in gone])


def d04(d):  # 500 origins dropped
    edit(d, 'origins.tsv', lambda rows: rows[:300] + rows[800:])


def d05(d):  # ARS1 moved by 1 bp
    def f(rows):
        for r in rows:
            if r['accession'] == 'ODB-SC-0144':
                r['start'] = str(int(r['start']) + 1)
        return rows
    edit(d, 'origins.tsv', f)


def d06(d):  # a Confirmed origin relabelled Likely
    def f(rows):
        for r in rows:
            if r['accession'] == 'ODB-SC-0001':
                r['status'] = 'Likely'
        return rows
    edit(d, 'origins.tsv', f)


def d07(d):  # every firing efficiency blanked
    def f(rows):
        for r in rows:
            r['okseq_activity_oem'] = ''
        return rows
    edit(d, 'origins.tsv', f)


def d08(d):  # one firing efficiency changed
    def f(rows):
        for r in rows:
            if r['accession'] == 'ODB-SC-0144':
                r['okseq_activity_oem'] = '0.5991'
        return rows
    edit(d, 'origins.tsv', f)


def d09(d):  # one base of an element sequence changed
    def f(rows):
        for r in rows:
            if r['accession'] == 'ODB-EL-0001':
                r['sequence'] = ('G' if r['sequence'][5] != 'G' else 'C').join(
                    [r['sequence'][:5], r['sequence'][6:]])
        return rows
    edit(d, 'elements.tsv', f)


def d10(d):  # an element moved by 1 bp, sequence unchanged
    def f(rows):
        for r in rows:
            if r['accession'] == 'ODB-EL-0500' and r['start']:
                r['start'], r['end'] = str(int(r['start']) + 1), str(int(r['end']) + 1)
        return rows
    edit(d, 'elements.tsv', f)


def d11(d):  # the ARS102 assay record deleted
    edit(d, 'evidence.tsv', lambda rows: [r for r in rows if not (
        r['source_table'] == 'sc_cloned_ori' and r['source_id'] == '1')])


def d12(d):  # an assay record's coordinates changed
    def f(rows):
        for r in rows:
            if r['source_table'] == 'sc_cloned_ori' and r['source_id'] == '57':
                r['start'] = str(int(r['start']) + 10)
        return rows
    edit(d, 'evidence.tsv', f)


def d13(d):  # an origin row duplicated
    edit(d, 'origins.tsv', lambda rows: rows[:10] + [dict(rows[9])] + rows[10:])


def d14(d):  # one call made to support two sites
    def f(rows):
        held = [r for r in rows if r['held_by']]
        r = held[0]
        r['supported'], r['held_by'] = 'yes', ''
        return rows
    edit(d, 'evidence_matrix.tsv', f)


def d15(d):  # n_support wrong on one site
    def f(rows):
        for r in rows:
            if r['accession'] == 'ODB-SC-0144':
                r['n_support'] = '1'
        return rows
    edit(d, 'origins.tsv', f)


def d16(d):  # the lift undone: sacCer1 coordinates published as sacCer3
    def f(rows):
        for r in sc(rows):
            if r['source_start']:
                r['start'], r['end'] = r['source_start'], r['source_end']
        return rows
    edit(d, 'origins.tsv', f)


def d17(d):  # firing-efficiency ranks reversed
    def f(rows):
        n = [r for r in rows if r['okseq_activity_rank']]
        for r in n:
            r['okseq_activity_rank'] = str(int(r['okseq_activity_rank_of']) + 1 - int(r['okseq_activity_rank']))
        return rows
    edit(d, 'origins.tsv', f)


def d18(d):  # release.json's tier counts edited, tables untouched
    p = d / 'public' / 'data' / 'release.json'
    rel = json.loads(p.read_text())
    rel['tiers']['counts']['Saccharomyces cerevisiae | Likely'] += 18
    p.write_text(json.dumps(rel, indent=2, ensure_ascii=False) + '\n')


def d19(d):  # ten ARS-negative fragments dropped
    edit(d, 'ars_negative_fragments.tsv', lambda rows: rows[10:])


def d20(d):  # a cited study dropped
    edit(d, 'studies.tsv', lambda rows: [r for r in rows if r['pmid'] != '17067396'])


def d21(d):  # half the v2 study links dropped
    edit(d, 'v2_sources.tsv', lambda rows: rows[::2])


def c01(d):  # the site-imprecision cap tripled
    sed(d / 'bin' / 'oridb' / 'support.py', 'SITE_IMPRECISION_CAP_BP = 500', 'SITE_IMPRECISION_CAP_BP = 1500')


def c02(d):  # Likely needs only one dataset
    sed(d / 'bin' / 'oridb' / 'stages' / 'tier.py', "return 'licensing' in kinds and 'firing' in kinds",
        "return len(kinds) >= 1")


def c03(d):  # one context call allowed to support several sites
    sed(d / 'bin' / 'oridb' / 'stages' / 'tier.py', '    resolve_shared_calls(on_sites)\n',
        '    pass\n')


def c08(d):  # the cannot-link constraint dropped: separate Confirmed assays may merge
    sed(d / 'bin' / 'oridb' / 'stages' / 'sites.py', 'return bool(a) and bool(b) and not (a & b)',
        'return False')
    # The constraint splits no locus at rank <= 500, so the release does not change and
    # only the unit test can see the defect.


def c09(d):  # an Ok-seq peak joins the first locus in reach, not the nearest
    sed(d / 'bin' / 'oridb' / 'stages' / 'sites.py',
        "            key = (g, abs(p['anchor'] - L['position']), L['site_key'])",
        "            key = (-int(L['position']), L['site_key'])")


def c10(d):  # a joined call widens an assay-defined origin's interval (the call wins)
    sed(d / 'bin' / 'oridb' / 'stages' / 'sites.py',
        "        s['mcm_calls'].sort(key=lambda c: (c['anchor'], c['name']))\n",
        "        s['mcm_calls'].sort(key=lambda c: (c['anchor'], c['name']))\n"
        "        if s['mcm_calls']:\n"
        "            s['start'] = str(min(int(s['start']), s['mcm_calls'][0]['anchor']))\n"
        "            s['end'] = str(max(int(s['end']), s['mcm_calls'][-1]['anchor']))\n")


def c13(d):  # the MCM half-width dropped: single-call origins are one base again
    sed(d / 'bin' / 'oridb' / 'release.py', "    'mcm_half_width_bp': 90,", "    'mcm_half_width_bp': 0,")


def c14(d):  # a call in reach of two assay-defined origins joins the farther
    sed(d / 'bin' / 'oridb' / 'stages' / 'sites.py',
        "            key = (d, abs(c['anchor'] - mid), o['site_key'])",
        "            key = (-d, abs(c['anchor'] - mid), o['site_key'])")


def c15(d):  # an assay-defined origin positioned at its best call even outside the fragment
    sed(d / 'bin' / 'oridb' / 'stages' / 'sites.py',
        "        if best is not None and int(s['start']) <= best['anchor'] <= int(s['end']):",
        "        if best is not None:")


def c11(d):  # ARS-negative raised by any overlapping fragment, not a spanning one
    sed(d / 'bin' / 'oridb' / 'stages' / 'attach_evidence.py',
        "        whole = union_covers(s, e, [(r.start, r.end) for r in hits])",
        "        whole = bool(hits)")


def c12(d):  # an Ok-seq-only site tiered Likely
    sed(d / 'bin' / 'oridb' / 'stages' / 'tier.py',
        "    return 'Likely' if meets_likely(kinds) else 'Dubious'",
        "    return 'Likely' if meets_likely(kinds) or row.get('origin_basis') == 'okseq_only' else 'Dubious'")


def c04(d):  # an off-by-one in the lift
    sed(d / 'bin' / 'oridb' / 'lift.py', 'ns, ne = pa + 1, pb + 1', 'ns, ne = pa, pb')


def c05(d):  # minus-strand elements published as the plus-strand sequence
    p = d / 'bin' / 'oridb' / 'stages' / 'elements.py'
    s = p.read_text()
    new = re.sub(r"(\n    ctx.elements = placed \+ unplaced)",
                 "\n    for r in placed:\n        if r.get('strand') == '-':\n"
                 "            r['sequence'] = rc(r['sequence'])\\1", s, count=1)
    if new == s or 'rc' not in s:
        raise SystemExit('seed failed: c05')
    p.write_text(new)


def c06(d):  # the 2D gel table no longer read
    sed(d / 'bin' / 'oridb' / 'assays.py',
        "                                      (GEL, 'sc_2D_gel', 'enzyme')):",
        "                                      ):")


def c07(d):  # efficiency ranked lowest-first
    sed(d / 'bin' / 'oridb' / 'ranks.py', "('okseq_activity_oem', 'okseq_activity', 'high')",
        "('okseq_activity_oem', 'okseq_activity', 'low')")


def a01(d):  # the BED export left 1-based
    sed(d / 'public' / 'export.php', "$start = (int) $o['start'] - 1;", "$start = (int) $o['start'];")


def a02(d):  # the BED export loses the Dubious sites
    sed(d / 'public' / 'export.php', "    foreach ($rows as $o) {\n        [$score, $rgb]",
        "    foreach ($rows as $o) {\n        if ($o['status'] === 'Dubious') { continue; }\n        [$score, $rgb]")


def a03(d):  # the API drops the name field
    sed(d / 'public' / 'api' / 'origin.php', "$origin['evidence_records'] = Data::evidenceFor($accession);",
        "unset($origin['name']);\n$origin['evidence_records'] = Data::evidenceFor($accession);")


def a04(d):  # the trial noindex removed
    sed(d / 'public' / 'app' / 'header.php', '<meta name="robots" content="noindex, nofollow">', '')


def s01(d):  # origins.tsv hand-edited, checksums NOT refreshed
    def f(rows):
        for r in rows:
            if r['accession'] == 'ODB-SC-0093':
                r['name'] = 'ARS305x'
        return rows
    edit(d, 'origins.tsv', f)


def s02(d):  # a code change committed without its rebuild
    c01(d)


def s03(d):  # an input changed without a rebuild
    p = d / 'reference' / 'datasets.tsv'
    s = p.read_text()
    seeded = s.replace('\tthickStart\t1000\t', '\tthickStart\t2000\t', 1)   # the Ok-seq window
    assert seeded != s, 's03: the Ok-seq window is not where the case expects it'
    p.write_text(seeded)


CASES = {
    'd01': ('data', 'every S. cerevisiae origin shifted 1,000 bp', d01),
    'd02': ('data', 'Likely and Dubious swapped', d02),
    'd03': ('data', 'two sites with no v2 record deleted', d03),
    'd04': ('data', '500 origins dropped', d04),
    'd05': ('data', 'ARS1 (ODB-SC-0144) start moved 1 bp', d05),
    'd06': ('data', 'a Confirmed origin relabelled Likely', d06),
    'd07': ('data', 'every firing efficiency blanked', d07),
    'd08': ('data', 'one firing efficiency changed', d08),
    'd09': ('data', 'one base of an element sequence changed', d09),
    'd10': ('data', 'an element moved 1 bp', d10),
    'd11': ('data', 'an assay record deleted', d11),
    'd12': ('data', "an assay record's start moved 10 bp", d12),
    'd13': ('data', 'an origin row duplicated', d13),
    'd14': ('data', 'one call supports two sites', d14),
    'd15': ('data', 'n_support wrong on one site', d15),
    'd16': ('data', 'sacCer1 coordinates published as sacCer3', d16),
    'd17': ('data', 'firing-efficiency ranks reversed', d17),
    'd18': ('data', "release.json's tier counts edited", d18),
    'd19': ('data', 'ten ARS-negative fragments dropped', d19),
    'd20': ('data', 'a cited study dropped from studies.tsv', d20),
    'd21': ('data', 'half the v2 study links dropped', d21),
    'c01': ('code', 'site-imprecision cap 500 -> 1,500 bp', c01),
    'c02': ('code', 'Likely needs one dataset, not two', c02),
    'c03': ('code', 'one context call may support several sites', c03),
    'c04': ('code', 'off-by-one in the lift', c04),
    'c05': ('code', 'minus-strand elements published as plus-strand sequence', c05),
    'c06': ('code', 'the 2D gel table no longer read', c06),
    'c07': ('code', 'efficiency ranked lowest-first', c07),
    'c08': ('code', 'cannot-link constraint dropped (no effect at rank 500)', c08),
    'c09': ('code', 'Ok-seq peak joins a locus in reach, not the nearest', c09),
    'c10': ('code', "a joined call widens an assay-defined origin's interval", c10),
    'c11': ('code', 'ARS-negative raised by a partial fragment', c11),
    'c12': ('code', 'an Ok-seq-only site tiered Likely', c12),
    'c13': ('code', 'MCM half-width 90 -> 0 bp (single-base origins)', c13),
    'c14': ('code', 'a call joins the farther of two assay-defined origins in reach', c14),
    'c15': ('code', 'assay-defined origin positioned at a call outside its fragment', c15),
    'a01': ('app', 'BED export left 1-based', a01),
    'a02': ('app', 'BED export drops the Dubious sites', a02),
    'a03': ('app', "API's origin record loses its name", a03),
    'a04': ('app', 'trial noindex removed from the header', a04),
    's01': ('stale', 'origins.tsv hand-edited, checksums not refreshed', s01),
    's02': ('stale', 'code change committed without the rebuild', s02),
    's03': ('stale', 'input (support window) changed without the rebuild', s03),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cases', nargs='*')
    ap.add_argument('--out', type=Path)
    args = ap.parse_args()
    names = args.cases or list(CASES)
    work = Path(tempfile.mkdtemp(prefix='oridb-seeded.'))
    results = []
    for name in names:
        kind, what, fn = CASES[name]
        d = work / name
        shutil.copytree(ROOT, d, ignore=shutil.ignore_patterns('.git', 'build'), symlinks=True)
        fn(d)
        row = {'case': name, 'kind': kind, 'regression': what}
        if kind == 'data':
            refresh_checksums(d)
        if kind == 'code':
            row['build'] = 'ok' if raw_build(d) else 'step failed'
        checks = fast_checks(d)
        if kind in ('code', 'stale'):
            checks['rebuild'] = rebuild_diff(d)
        else:
            checks['rebuild'] = None   # data/app: see the docstring
        caught = [k for k, passed in checks.items() if passed is False]
        row.update({k: ('-' if v is None else 'pass' if v else 'FAIL') for k, v in checks.items()})
        if kind == 'code' and row['build'] != 'ok':
            caught.append('build')
        row['caught_by'] = ', '.join(caught) or 'NOT CAUGHT'
        results.append(row)
        print(f"{name}  {kind:5s}  {row['caught_by']:45s}  {what}", flush=True)
        shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(work, ignore_errors=True)
    if args.out:
        cols = ['case', 'kind', 'regression', 'build', 'checksums', 'smoke', 'golden', 'ranks',
                'pyflakes', 'unit', 'rebuild', 'caught_by']
        with args.out.open('w', newline='') as fh:
            w = csv.DictWriter(fh, cols, delimiter='\t', extrasaction='ignore', restval='')
            w.writeheader()
            w.writerows(results)
    missed = [r['case'] for r in results if r['caught_by'] == 'NOT CAUGHT']
    print(f'\n{len(results) - len(missed)} of {len(results)} seeded regressions caught'
          + (f'; NOT caught: {", ".join(missed)}' if missed else ''))
    sys.exit(1 if missed else 0)


if __name__ == '__main__':
    main()

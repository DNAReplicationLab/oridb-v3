#!/usr/bin/env bash
# Regression tests for the pipeline defects closed in Phase 2 (code review P1, P2,
# P3, P7, T3 and T7), and for two hub checks added with them. Each case copies the
# working tree to a scratch directory, makes the one change that used to slip
# through, and checks that the build or the harness now behaves as documented.
# Nothing in the repository is modified.
#
#   tests/phase2_regressions.sh            # every case
#   tests/phase2_regressions.sh p1 t3      # named cases only
#
# Needs python3 with pyliftover, and php. The assemblies are copied from
# reference/genomes/ when present (bin/fetch_genomes.py verifies them either way).
# Not wired into CI yet; that is Phase 3. A full run takes about fifteen minutes,
# most of it in four pipeline builds and one static build.
set -uo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
WORK=$(mktemp -d "${TMPDIR:-/tmp}/oridb-phase2.XXXXXX")
PHP=$(command -v php || true)
[ -n "$PHP" ] || { echo "php is required" >&2; exit 2; }
failed=0

copy() {   # copy NAME -> prints the path of a fresh copy of the working tree
    local dest="$WORK/$1"
    mkdir -p "$dest"
    tar -C "$REPO" --exclude=./.git --exclude=./build -cf - . | tar -C "$dest" -xf -
    echo "$dest"
}
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; failed=$((failed + 1)); }
build() { (cd "$1" && bash bin/build_all.sh) > "$1.log" 2>&1; }
# Since Phase 5 the build never writes reference/ (code review P8): a build that issues
# an accession the maps do not hold stops before publishing, with build/data written, and
# bin/freeze_accessions.py adds the rows for review. frozen_gate NAME DIR passes when the
# build stopped there and did not touch reference/.
frozen_gate() {
    local d=$2
    grep -q 'accession(s) issued by this build are not frozen' "$d.log" || return 1
    grep -q '^== swap' "$d.log" && return 1
    [ -f "$d/build/data/origins.tsv" ]
}

# P1: a site with no frozen accession is minted, not crashed on, and frozen on request.
case_p1() {
    local d; d=$(copy p1)
    sed -i.bak '/^ODB-SC-0837	/d' "$d/reference/origin_accessions.tsv" && rm "$d/reference/origin_accessions.tsv.bak"
    cp "$d/reference/origin_accessions.tsv" "$WORK/p1.map"
    if build "$d"; then fail "p1: the build published a site whose accession is not frozen"; return; fi
    grep -q UnboundLocalError "$d.log" && { fail "p1: the build crashed minting a site"; return; }
    frozen_gate p1 "$d" || { fail "p1: build failed, but not at the freeze gate ($(tail -1 "$d.log"))"; return; }
    cmp -s "$WORK/p1.map" "$d/reference/origin_accessions.tsv" || { fail "p1: the build wrote reference/origin_accessions.tsv"; return; }
    # Since 3.0.0-trial.3 the site is the MCM locus at chrXV:976552 (Foss rank 469); since
    # 3.0.0-trial.3.1 its interval is the call +/- 90 bp, so it is found by its position.
    local row; row=$(awk -F'\t' '$4=="chrXV" && $5=="976462" && $6=="976642" && $7=="976552" {print $1}' "$d/build/data/origins.tsv")
    if [ -z "$row" ] || [ "$row" = "ODB-SC-0837" ]; then
        fail "p1: no newly minted site at chrXV:976552 (got '$row')"; return
    fi
    (cd "$d" && python3 bin/freeze_accessions.py) >> "$d.log" 2>&1 || { fail "p1: freeze_accessions.py failed"; return; }
    if ! grep -q "^$row	Saccharomyces cerevisiae	chrXV	976462	976642	3.0.0-" "$d/reference/origin_accessions.tsv"; then
        fail "p1: $row was not frozen in reference/origin_accessions.tsv with a release"; return
    fi
    pass "p1: the site is re-minted at its locus as $row; the build stops unfrozen, and freeze_accessions.py freezes it"
}

# P2: a new element source appends an accession; no published one moves.
case_p2() {
    local d; d=$(copy p2)
    # A real chrI sequence, so the new element sorts first in genome order: the
    # position most likely to push every later number along.
    printf 'TEST_B2\tARS102\tB2\tpredicted\t21558171\tchrI\t1001\t1020\t+\t%s\tregression test row\n' \
        "$(python3 - "$d" <<'EOF2'
import sys, pathlib
fa = pathlib.Path(sys.argv[1], 'reference/genomes/sacCer3/chrI.fa').read_text().split('\n', 1)[1]
print(fa.replace('\n', '')[1000:1020].upper())
EOF2
)" >> "$d/reference/literature_B_elements.tsv"
    cut -f1,16,17 "$d/public/data/elements.tsv" | tail -n +2 | sort > "$WORK/p2.before"
    cp "$d/reference/element_accessions.tsv" "$WORK/p2.map"
    if build "$d"; then fail "p2: the build published an element whose accession is not frozen"; return; fi
    frozen_gate p2 "$d" || { fail "p2: build failed, but not at the freeze gate ($(tail -1 "$d.log"))"; return; }
    cmp -s "$WORK/p2.map" "$d/reference/element_accessions.tsv" || { fail "p2: the build wrote reference/element_accessions.tsv"; return; }
    cut -f1,16,17 "$d/build/data/elements.tsv" | tail -n +2 | sort > "$WORK/p2.after"
    local moved added
    moved=$(comm -23 "$WORK/p2.before" "$WORK/p2.after" | wc -l | tr -d ' ')
    added=$(comm -13 "$WORK/p2.before" "$WORK/p2.after")
    if [ "$moved" != 0 ]; then fail "p2: $moved published accession(s) moved"; return; fi
    if [ "$(printf '%s\n' "$added" | cut -f1)" != "ODB-EL-1668" ]; then
        fail "p2: expected one new accession ODB-EL-1668, got: $added"; return
    fi
    (cd "$d" && python3 bin/freeze_accessions.py) >> "$d.log" 2>&1 || { fail "p2: freeze_accessions.py failed"; return; }
    if ! grep -q $'^LiteratureB\tTEST_B2\tODB-EL-1668\r$' "$d/reference/element_accessions.tsv"; then
        fail "p2: the new accession was not written to reference/element_accessions.tsv"; return
    fi
    pass "p2: no published accession moved; the new element is ODB-EL-1668, frozen on request"
}

# P3: an assay whose end falls in a chain gap stops the build unless excepted.
case_p3() {
    local d; d=$(copy p3)
    # sacCer1 chrII 238075 has no alignment in the chain; ARS208 ends at 237879.
    printf 'Regression\tgap1\t21558171\tsacCer1\tchrII\t237600\t238075\tpositive\tstrong\tstrong_function\t\t\tregression test row\n' \
        >> "$d/reference/curated_ars_assays.tsv"
    if build "$d"; then fail "p3: build succeeded with an unmapped assay"; return; fi
    if ! grep -q 'not listed in reference/lift_exceptions.tsv' "$d.log" \
       || ! grep -q 'evidence.tsv Regression:gap1' "$d.log"; then
        fail "p3: build failed, but not with the unmapped-record message ($(tail -1 "$d.log"))"; return
    fi
    pass "p3: an assay ending in a chain gap fails the build and is named"

    # Listing it lets the lift through; a listed record that maps is refused.
    local e; e=$(copy p3b)
    cp "$d/reference/curated_ars_assays.tsv" "$e/reference/"
    printf 'evidence.tsv\tRegression:gap1\tregression test\n' >> "$e/reference/lift_exceptions.tsv"
    if (cd "$e" && python3 bin/build.py --until attach_evidence \
            --sacCer1 reference/genomes/sacCer1 --sacCer3 reference/genomes/sacCer3) > "$e.log" 2>&1; then
        pass "p3: the same record passes the lift once listed in reference/lift_exceptions.tsv"
    else
        fail "p3: a listed exception still failed the lift ($(tail -1 "$e.log"))"
    fi
    local f; f=$(copy p3c)
    printf 'origins.tsv\tODB-SC-0001\tregression test\n' >> "$f/reference/lift_exceptions.tsv"
    if (cd "$f" && python3 bin/build.py --until attach_evidence \
            --sacCer1 reference/genomes/sacCer1 --sacCer3 reference/genomes/sacCer3) > "$f.log" 2>&1; then
        fail "p3: a stale exception (a record that maps) was accepted"
    elif grep -q 'lists record(s) that are not unmapped' "$f.log"; then
        pass "p3: a stale exception is refused"
    else
        fail "p3: stale exception failed for another reason ($(tail -1 "$f.log"))"
    fi
}

# P7: a PMID missing from the cache stops the build, which neither fetches nor rewrites.
case_p7() {
    local d; d=$(copy p7)
    sed -i.bak '/^39181881	/d' "$d/reference/pubmed_cache.tsv" && rm "$d/reference/pubmed_cache.tsv.bak"
    cp "$d/reference/pubmed_cache.tsv" "$WORK/p7.cache"
    if build "$d"; then fail "p7: build succeeded with PMID 39181881 missing from the cache"; return; fi
    if ! grep -q 'no citation record for PMID(s) 39181881' "$d.log" \
       || ! grep -q 'bin/refresh_pubmed_cache.py 39181881' "$d.log"; then
        fail "p7: build failed, but not with the unresolved-PMID message ($(tail -1 "$d.log"))"; return
    fi
    if ! cmp -s "$WORK/p7.cache" "$d/reference/pubmed_cache.tsv"; then
        fail "p7: the build rewrote reference/pubmed_cache.tsv"; return
    fi
    pass "p7: an uncached PMID fails the build with a message naming it; the cache is untouched"
}

# T3: the harness needs no php on PATH, and a page that fails fails the run.
case_t3() {
    local d; d=$(copy t3a)
    mkdir -p "$WORK/emptybin"
    if env PATH="$WORK/emptybin" "$PHP" "$d/bin/smoke_test.php" > "$d.smoke" 2>&1 \
       && ! grep -q 'not found' "$d.smoke" && grep -q '^ok    index.php  .* [0-9][0-9][0-9][0-9]* bytes' "$d.smoke"; then
        pass "t3: smoke test with no php on PATH renders the real pages (PHP_BINARY)"
    else
        fail "t3: smoke test with no php on PATH did not render the pages ($(grep -m1 -v '^ok' "$d.smoke"))"
    fi
    if (cd "$d" && env PATH="$WORK/emptybin" "$PHP" bin/build_static.php) > "$d.static" 2>&1 \
       && grep -q '<!DOCTYPE html>' "$d/build/static/index.html"; then
        pass "t3: static build with no php on PATH writes real pages"
    else
        fail "t3: static build with no php on PATH ($(tail -1 "$d.static"))"
    fi

    local e; e=$(copy t3b)
    printf '<?php throw new RuntimeException("regression test");\n' | cat - "$e/public/guide.php" > "$e/guide.tmp"
    mv "$e/guide.tmp" "$e/public/guide.php"
    if (cd "$e" && "$PHP" bin/smoke_test.php) > "$e.smoke" 2>&1; then
        fail "t3: smoke test passed with a page that throws"
    elif grep -q '^FAIL  guide.php' "$e.smoke"; then
        pass "t3: a page that throws fails the smoke test"
    else
        fail "t3: smoke test failed, but not on guide.php"
    fi
    if (cd "$e" && "$PHP" bin/build_static.php) > "$e.static" 2>&1; then
        fail "t3: static build exited 0 with a page that throws"
    elif grep -q 'guide.php exited with status' "$e.static"; then
        pass "t3: a page that throws fails the static build"
    else
        fail "t3: static build failed, but not on guide.php ($(tail -1 "$e.static"))"
    fi

    local f; f=$(copy t3c)
    printf '\n<?php exit(3);\n' >> "$f/public/methods.php"
    if (cd "$f" && "$PHP" bin/smoke_test.php) > "$f.smoke" 2>&1; then
        fail "t3: smoke test passed with a page that exits 3 after printing a full page"
    elif grep -q '^FAIL  methods.php .*exit status 3' "$f.smoke"; then
        pass "t3: a page that prints a full page and then exits 3 fails the smoke test"
    else
        fail "t3: smoke test failed, but not on methods.php's exit status"
    fi
}

# T7: checks that could not fire.
case_t7() {
    local form n=0 total
    # The current origin count, read from the release, so the case follows the data.
    total=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["files"]["origins.tsv"]["rows"])' "$REPO/public/data/release.json")
    for form in "$(printf "%'d" "$total" 2>/dev/null | grep , || python3 -c "print(f'{$total:,}')") origins" "<b>$total</b> origins"; do
        n=$((n + 1))
        local d; d=$(copy "t7count$n")
        printf '\n<p>%s</p>\n' "$form" >> "$d/public/guide.php"
        if (cd "$d" && "$PHP" bin/smoke_test.php) > "$d.smoke" 2>&1; then
            fail "t7: '$form' written into a page passed the hard-coded-count check"
        elif grep -q "^FAIL  hard-coded count: guide.php contains $total" "$d.smoke"; then
            pass "t7: '$form' is caught as a hard-coded count"
        else
            fail "t7: '$form' failed the smoke test, but not as a hard-coded count"
        fi
    done

    local e; e=$(copy t7app)
    printf '<?php // regression test\n?><link rel="stylesheet" href="assets/style.css">\n' > "$e/public/app/zz_regression.php"
    if (cd "$e" && "$PHP" bin/smoke_test.php) > "$e.smoke" 2>&1; then
        fail "t7: a bare asset URL under public/app passed"
    elif grep -q '^FAIL  unversioned asset reference in zz_regression.php' "$e.smoke"; then
        pass "t7: files under public/app are now examined (array_merge, not +)"
    else
        fail "t7: smoke test failed, but not on the public/app asset check"
    fi

    local f; f=$(copy t7missing)
    rm "$f/reference/datasets.tsv"
    if (cd "$f" && "$PHP" bin/smoke_test.php) > "$f.smoke" 2>&1; then
        fail "t7: smoke test passed with reference/datasets.tsv absent"
    elif grep -q '^FAIL  missing input: .*reference/datasets.tsv' "$f.smoke"; then
        pass "t7: an absent input file fails the smoke test"
    else
        fail "t7: smoke test failed, but not on the missing input"
    fi
}

# Hub: the panel's default element track, and the hub tracks' source tables.
case_hub() {
    local d; d=$(copy hubjb)
    python3 - "$d/public/assets/jbrowse.json" <<'EOF'
import json, sys
p = sys.argv[1]; j = json.load(open(p))
j['defaults']['sacCer3'] = [t for t in j['defaults']['sacCer3'] if 'elements' not in t]
json.dump(j, open(p, 'w'), indent=4)
EOF
    if (cd "$d" && "$PHP" bin/smoke_test.php) > "$d.smoke" 2>&1; then
        fail "hub: smoke test passed with no default element track"
    elif grep -q '^FAIL  jbrowse.json has no sacCer3 default track' "$d.smoke"; then
        pass "hub: losing the default element track fails the smoke test"
    else
        fail "hub: smoke test failed, but not on the element track"
    fi

    local e; e=$(copy hubmd5/oridb-v3)
    mkdir -p "$WORK/hubmd5/oridb-data-hub/sacCer3/oridb_v3"
    python3 - "$e/public/data/release.json" "$WORK/hubmd5/oridb-data-hub/sacCer3/oridb_v3/dataset.json" <<'EOF'
import json, sys
rel = json.load(open(sys.argv[1]))
tables = {n: {'md5': rel['files'][n]['md5'], 'rows': rel['files'][n]['rows']}
          for n in ('origins.tsv', 'elements.tsv', 'ars_negative_fragments.tsv')}
tables['origins.tsv']['md5'] = '0' * 32
json.dump({'source': {'tables': tables}}, open(sys.argv[2], 'w'))
EOF
    if (cd "$e" && "$PHP" bin/smoke_test.php) > "$e.smoke" 2>&1; then
        fail "hub: smoke test passed with a hub built from another origins.tsv"
    elif grep -q "^FAIL  the hub's OriDB tracks were built from other tables: origins.tsv" "$e.smoke"; then
        pass "hub: a hub track built from another origins.tsv fails the smoke test"
    else
        fail "hub: smoke test failed, but not on the hub tables"
    fi
}

# A4 (Phase 5): a row that does not fit its table stops the page, rather than vanishing.
case_a4() {
    local d; d=$(copy a4)
    printf 'ODB-SC-9999\ttoo few fields\n' >> "$d/public/data/studies.tsv"
    if (cd "$d" && "$PHP" -r 'require "public/app/bootstrap.php"; Data::study("23562327");') \
            > "$d.php" 2>&1; then
        fail "a4: a malformed row in studies.tsv was read without an error"
    elif grep -q 'Malformed data file studies.tsv, line ' "$d.php"; then
        pass "a4: a malformed row stops Data.php with the file and line named"
    else
        fail "a4: Data.php failed, but not with the malformed-row message ($(tail -1 "$d.php"))"
    fi
}

cases=("$@")
[ ${#cases[@]} -gt 0 ] || cases=(p1 p2 p3 p7 t3 t7 hub a4)
for c in "${cases[@]}"; do "case_$c"; done
echo
echo "$failed failure(s); scratch copies and logs in $WORK"
[ "$failed" -eq 0 ]

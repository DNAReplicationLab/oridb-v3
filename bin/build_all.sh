#!/usr/bin/env bash
# Run the whole data pipeline, in order, stopping at the first failure.
#
# The steps depend on each other's output and each one silently produces a
# complete-looking set of files from the wrong input: a release once shipped with
# unlifted sacCer1 coordinates, no per-origin values and no element links, because
# step 2 did not run and nothing downstream noticed. Use this script rather than
# the separate commands, and never redirect its stderr away.
#
#   bin/build_all.sh
#
# It takes no arguments: every input is in this repository. The v2 records are the
# frozen extract in reference/v2/, and the two assemblies are fetched from UCSC into
# reference/genomes/ on first use and verified against reference/genomes.tsv.
#
# The steps write into build/data, which starts empty, so a step that writes nothing
# is a missing file rather than last build's copy. bin/write_release.py writes
# release.json from what the steps recorded, the data checks run against build/data,
# and only then is the release moved into public/data, in one rename. If the page
# smoke test then fails, the previous public/data is put back (code review T6).
set -euo pipefail

if [ "$#" -ne 0 ]; then
    sed -n '2,20p' "$0" >&2
    exit 64
fi
cd "$(dirname "$0")/.."
sac1=reference/genomes/sacCer1; sac3=reference/genomes/sacCer3
export ORIDB_BUILD_DIR="$PWD/build/data"
rm -rf build/data build/assets build/data.prev build/assets.prev build/data.failed
mkdir -p build/data build/assets

echo "== 0/6 fetch_genomes"   >&2; python3 bin/fetch_genomes.py
echo "== 1/6 build_from_v2"   >&2; python3 bin/build_from_v2.py
echo "== 2/6 lift_to_saccer3" >&2; python3 bin/lift_to_saccer3.py --sacCer1 "$sac1" --sacCer3 "$sac3"
echo "== 3/6 build_elements"  >&2; python3 bin/build_elements.py --sacCer3 "$sac3"
echo "== 4/6 build_tiers"     >&2; python3 bin/build_tiers.py
echo "== 5/6 compare_sgd"     >&2; python3 bin/compare_sgd.py
echo "== 6/6 write_release"   >&2; python3 bin/write_release.py

echo "== data checks (build/data)" >&2
python3 bin/build_origin_ranks.py --check --data-dir build/data
python3 tests/golden_values.py --data-dir build/data

# The swap. public/data also holds three files the build does not make; they are
# carried into the new directory, and anything else there is an error, so a file
# that a step stopped writing cannot linger in the served copy.
echo "== swap build/data -> public/data" >&2
for f in public/data/* public/data/.htaccess; do
    name=$(basename "$f")
    [ -e "build/data/$name" ] && continue
    case "$name" in
        LICENSE|datahub.json|.htaccess) cp -p "$f" "build/data/$name" ;;
        *) echo "public/data/$name is not made by the build and not a known site file" >&2; exit 1 ;;
    esac
done
mkdir -p build/assets.prev
cp -p public/assets/acs_logo.svg public/assets/b2_logo.svg build/assets.prev/
mv public/data build/data.prev
mv build/data public/data
cp build/assets/acs_logo.svg build/assets/b2_logo.svg public/assets/

echo "== checksums and smoke test (public/data)" >&2
if ! php bin/refresh_release_checksums.php --check || ! ORIDB_SKIP_HUB_CHECK=1 php bin/smoke_test.php; then
    echo "the release failed its checks in public/data: restoring the previous one" >&2
    mv public/data build/data.failed && mv build/data.prev public/data
    cp build/assets.prev/*.svg public/assets/
    exit 1
fi
rm -rf build/data.prev build/assets.prev

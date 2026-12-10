#!/usr/bin/env bash
# Cut a release: the data, OriDB's tracks in the hub, and the site's hub description,
# in the order they depend on each other (code review P6).
#
#   bin/release.sh                 # needs ../oridb-data-hub, bedToBigBed on PATH
#   bin/release.sh --after-hub-push
#
# 1. bin/build_all.sh: the release, checked, into public/data.
# 2. bin/render_docs.py: counts and rule text stamped into README.md and docs/.
# 3. bin/build_oridb_tracks.py, once per assembly, into the hub checkout, then the
#    hub's own make_trackhub.py over every dataset and its make_descriptions.py, as the
#    hub's CI does. The track builder refuses tables that differ from release.json.
# 4. The commands that commit this repository's build and then the hub. The hub is
#    pushed BEFORE this repository, so the site never describes tracks the hub does
#    not yet serve.
# --after-hub-push, once both are committed and the hub is pushed:
# 5. --stamp writes the build script's commit into each dataset.json (no rebuild).
# 6. bin/build_datahub.php and bin/build_jbrowse.php regenerate datahub.json and
#    jbrowse.json. build_datahub.php fails if the hub's OriDB tracks were built from
#    other tables than release.json describes. write_release.py --site-files then
#    records their checksums.
# Before step 1: if a released table will change, set RELEASE and RELEASE_DATE in
# bin/oridb/release.py and add a section to CHANGELOG.md (CI checks both).
set -euo pipefail
cd "$(dirname "$0")/.."
HUB=${ORIDB_HUB:-../oridb-data-hub}
[ -d "$HUB/.git" ] || { echo "no hub checkout at $HUB (set ORIDB_HUB)" >&2; exit 1; }
ASSEMBLIES=("sacCer3 sacCer3 sacCer3.chrom.sizes" "ASM294v2 GCF_000002945.1 GCF_000002945.1.chrom.sizes")

if [ "${1:-}" != "--after-hub-push" ]; then
    command -v bedToBigBed >/dev/null || { echo "bedToBigBed is not on PATH" >&2; exit 1; }
    echo "== 1 data build" >&2;   bin/build_all.sh
    echo "== 2 documents" >&2;    python3 bin/render_docs.py && python3 bin/render_docs.py --check
    echo "== 3 hub tracks" >&2
    for a in "${ASSEMBLIES[@]}"; do
        set -- $a
        python3 bin/build_oridb_tracks.py --data-dir public/data --assembly "$1" \
            --chrom-sizes "$HUB/$3" --out "$HUB/$2/oridb_v3"
    done
    (cd "$HUB" && for genome in $(awk '/^genome /{print $2}' genomes.txt); do
        for dir in "$genome"/*/; do
            dataset=$(basename "$dir")
            spec="docs/containers_${dataset}_${genome}.json"
            [ -f "$spec" ] || spec="docs/containers_${dataset}.json"
            python3 bin/make_trackhub.py --hub-root . --genome "$genome" --dataset "$dataset" --spec "$spec"
        done
    done
    # The description pages are generated from the trackDb and each dataset.json; the
    # hub's CI fails if they are stale (bin/make_descriptions.py --check).
    python3 bin/make_descriptions.py --hub-root .)
    release=$(python3 -c 'import json;print(json.load(open("public/data/release.json"))["release"])')
    cat <<MSG
== 4 commit, in this order
  cd $(pwd) && git add -A && git commit     # the release $release
  cd $HUB && git add -A && git commit && git push
  cd $(pwd) && bin/release.sh --after-hub-push
MSG
    exit 0
fi

echo "== 5 stamp the hub tracks with the build script's commit" >&2
for a in "${ASSEMBLIES[@]}"; do
    set -- $a
    python3 bin/build_oridb_tracks.py --out "$HUB/$2/oridb_v3" --stamp
done
echo "== 6 the site's hub description" >&2
php bin/build_datahub.php --hub-root "$HUB"
php bin/build_jbrowse.php --hub-root "$HUB"
python3 bin/write_release.py --site-files
php bin/refresh_release_checksums.php --check
cat <<MSG
== then commit the stamp in the hub, and datahub.json, jbrowse.json and release.json here:
  cd $HUB && git add -A && git commit -m "Stamp OriDB tracks with their build commit" && git push
  cd $(pwd) && git add public/data/datahub.json public/assets/jbrowse.json public/data/release.json && git commit && git push
MSG

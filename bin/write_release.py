#!/usr/bin/env python3
"""The command line of the release writer, bin/oridb/release.py.

    python3 bin/write_release.py --site-files  # refresh site_files in public/data/release.json

The build (bin/build.py) writes release.json itself, once, at the end; this command is
for after bin/build_datahub.php or bin/build_jbrowse.php has regenerated a site file. It
rewrites that one block of the committed release.json and nothing else. Neither changes
released data, so neither needs a new release identifier. Without --site-files it turns
a build directory's release.partial.json into release.json, as the build used to.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oridb.release import refresh_site_files, write_build  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--site-files', action='store_true',
                    help='refresh only the site_files block of public/data/release.json')
    args = ap.parse_args()
    refresh_site_files() if args.site_files else write_build()


if __name__ == '__main__':
    main()

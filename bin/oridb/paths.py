"""Where the build reads and writes."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / 'reference'
PUBLIC_DATA = ROOT / 'public' / 'data'
# Every stage writes into the build directory, never into public/data: bin/build_all.sh
# starts it empty, and only a finished, checked release is swapped into public/data
# (code review T6). ORIDB_BUILD_DIR overrides it.
BUILD = Path(os.environ.get('ORIDB_BUILD_DIR', ROOT / 'build' / 'data'))
# The two logos are written beside the build directory and moved with the release.
ASSETS_OUT = BUILD.parent / 'assets'

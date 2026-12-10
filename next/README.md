# Prepared for 3.0.0-trial.3

Written by the build (`bin/oridb/stages/preview.py`); do not edit. These files are new
released outputs that the implementation plan publishes with 3.0.0-trial.3. Until then
they live here, outside the web root and outside `release.json`, so that the served
release stays byte-identical while CI's rebuild-diff still checks them.

- `calls.tsv`: one row per call per registered dataset, active or pending: the site it
  supports, the site whose support limit holds it, or unassigned with the nearest site
  (code review L5). Columns: `docs/data-dictionary.md`.
- `calibration.json`: the tier rule's sensitivity on Confirmed origins, with and without
  datasets that are not independent of the OriDB origin list; the rate at which a
  randomly placed interval of the same width meets the rule; and a threshold sweep with
  the projection of the 10 December 2026 Reuter ruling (code review L4, site review R071).

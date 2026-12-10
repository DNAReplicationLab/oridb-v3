# The Data hub page, the browser panel and OriDB's own tracks in the hub

> **Status.** Current. How `public/data/datahub.json`, `public/assets/jbrowse.json` and the
> hub's `oridb_v3/` tracks are built. `bin/release.sh` runs these steps in order for a
> release; this note explains each.

The **Data hub** page is built separately, because the hub is a different repository with
its own release cycle:

```bash
php bin/build_datahub.php --hub-root /path/to/oridb-data-hub      # a checkout on disk
php bin/build_datahub.php --hub-url https://dnareplicationlab.github.io/oridb-data-hub/hub.txt
```

That reads the hub's own `hub.txt`, trackDb chain and per-dataset `dataset.json` and
writes `public/data/datahub.json`. The page states nothing about the hub that this file
does not carry, so a track added to the hub appears on the page at the next build and
nothing on the page can contradict what the hub serves.

Two more steps hang off the hub, both of which must be rerun when it changes:

```bash
php bin/build_jbrowse.php --hub-root /path/to/oridb-data-hub   # after build_datahub.php
python3 bin/build_oridb_tracks.py --assembly sacCer3 \
    --chrom-sizes /path/to/oridb-data-hub/sacCer3.chrom.sizes \
    --out /path/to/oridb-data-hub/sacCer3/oridb_v3                # needs bedToBigBed
```

`build_jbrowse.php` turns the hub description into `public/assets/jbrowse.json`, which the
browser panel on an origin page reads: the assemblies, their sequence files, every track,
and which handful to draw by default — the last taken from the hub's own *overview*
section rather than chosen here. How a profile is drawn is also the hub's decision, not
this repository's: `negateValues` turns the y-axis over so an early replication time reads
as a peak; where the hub fixes the axis (`autoScale off`: fork direction from -1 to +1, copy
number, replication time in minutes) both bounds of `viewLimits` are used, and the hub's
reference line (`yLineMark`) becomes the pivot between the plot's two colours; where the hub
lets the axis follow the data (`autoScale on`, as for occupancy), the panel autoscales too;
and `graphTypeDefault points` turns the fill off, leaving a trace rather than a block of
colour. The fill is turned off on the XY plot rather
than by selecting JBrowse's `line` rendering, which in 4.3.0 ignores `inverted` and so
draws an upside-down profile against a correctly labelled axis. `build_oridb_tracks.py` goes the other way, rendering
this database's origins, elements and ARS-negative fragments as bigBed **into the hub**,
so the records can be drawn beside the data they were called from. Run it once per
assembly, then regenerate the hub's trackDb with the hub's own `bin/make_trackhub.py`.

The second form reads the **published** hub over HTTPS and needs no second checkout, so it
can run in CI as a staleness check — the same shape of check the hub repository runs on its
own `trackDb.txt`:

```bash
php bin/build_datahub.php --hub-url https://dnareplicationlab.github.io/oridb-data-hub/hub.txt \
  && git diff --exit-code -- public/data/datahub.json
```

Both forms produce the same file: it records no generation time and no source, so a
regenerated copy can be compared byte for byte. The network is
never the default, and a hub that cannot be read fails the build with a message and writes
nothing, so the page can never be served a half-described hub.


<?php
declare(strict_types=1);

/**
 * Describe the hub to JBrowse, from the description the site already has.
 *
 *     php bin/build_jbrowse.php [--hub-root DIR]
 *
 * The browser panel on an origin page needs the same facts the Data hub page needs -
 * which assemblies exist, which tracks they carry and where the files are - so this
 * reads public/data/datahub.json rather than parsing the hub a second time. Run
 * bin/build_datahub.php first; this is the step after it.
 *
 * Two things the UCSC hub does not have to say, and JBrowse does:
 *
 *   - the reference sequence. UCSC fetches sacCer3 from its own servers; a browser
 *     running in the reader's page has to be told where the .2bit is.
 *   - which tracks to draw. The hub answers that already: its `overview` section is
 *     one reference track per measurement type, drawn by default, so the panel's
 *     default set is taken from there rather than listed here by hand, less the
 *     files in PANEL_OFF_BY_DEFAULT (still listed, switched on from the selector).
 *
 * One thing datahub.json does not carry, and the panel needs: how the hub DRAWS each
 * profile - whether its y-axis is fixed at viewLimits or follows the data (autoScale),
 * the reference line it marks (yLineMark), its colours, and whether a call set is shaded
 * by score. Those are read from the hub's trackDb chain under --hub-root, the checkout
 * this script already reads the sequence files from, so the panel shows a profile on the
 * scale UCSC does (site review R117).
 *
 * Output: public/assets/jbrowse.json, read by assets/origin-browser.js. It goes in
 * assets/ rather than data/ because the panel fetches it over HTTP from the reader's
 * browser, and public/data carries a deny-all .htaccess.
 */

$root = dirname(__DIR__);
$opts = ['hub-root' => dirname($root) . '/oridb-data-hub'];
for ($i = 1; $i < $argc; $i++) {
    if (preg_match('/^--([a-z-]+)(?:=(.*))?$/', $argv[$i], $m)) {
        $opts[$m[1]] = ($m[2] ?? '') !== '' ? $m[2] : ($argv[++$i] ?? '');
    }
}

$hubFile = $root . '/public/data/datahub.json';
if (!is_readable($hubFile)) {
    fwrite(STDERR, "no public/data/datahub.json; run bin/build_datahub.php first\n");
    exit(1);
}
$hub = json_decode((string) file_get_contents($hubFile), true, 512, JSON_THROW_ON_ERROR);
$base = rtrim((string) $hub['hub']['base_url'], '/') . '/';

/**
 * Display settings of every stanza in one genome's trackDb chain, keyed by track name.
 *
 * Only what the panel needs, and with a container's setting inherited by its subtracks,
 * as UCSC inherits it. An include is relative to the file that names it.
 *
 * @return array<string,array<string,string>>
 */
function hub_display_settings(string $hubRoot, string $rel): array
{
    $path = $hubRoot . '/' . $rel;
    if (!is_readable($path)) {
        return [];
    }
    $stanzas = [];
    $cur = [];
    $flush = static function () use (&$cur, &$stanzas): void {
        if (isset($cur['track'])) {
            $stanzas[$cur['track']] = $cur;
        }
        $cur = [];
    };
    foreach (preg_split('/\R/', (string) file_get_contents($path)) as $raw) {
        $line = trim($raw);
        if (str_starts_with($line, 'include ')) {
            $flush();
            $dir = dirname($rel);
            $stanzas += hub_display_settings($hubRoot, ($dir === '.' ? '' : $dir . '/') . substr($line, 8));
            continue;
        }
        if ($line === '' || $line[0] === '#') {
            $flush();
            continue;
        }
        [$key, $value] = array_pad(explode(' ', $line, 2), 2, '');
        if ($key === 'track') {
            $flush();
        }
        $cur[$key] = trim($value);
    }
    $flush();
    $keys = ['autoScale', 'yLineOnOff', 'yLineMark', 'color', 'altColor', 'spectrum', 'scoreMin'];
    $out = [];
    foreach ($stanzas as $name => $st) {
        $parent = isset($st['parent']) ? ($stanzas[explode(' ', $st['parent'])[0]] ?? []) : [];
        foreach ($keys as $k) {
            $v = $st[$k] ?? (isset($parent['container']) ? ($parent[$k] ?? null) : null);
            if ($v !== null) {
                $out[$name][$k] = $v;
            }
        }
    }
    return $out;
}

/** A UCSC colour, "r,g,b", as CSS; null when it is not one. */
function css_colour(string $rgb, float $towardsWhite = 0.0): ?string
{
    if (!preg_match('/^\s*(\d+),(\d+),(\d+)\s*$/', $rgb, $m)) {
        return null;
    }
    $c = array_map(static fn (string $x): int => (int) round((int) $x + (255 - (int) $x) * $towardsWhite),
        [$m[1], $m[2], $m[3]]);
    return sprintf('#%02x%02x%02x', ...$c);
}

/**
 * Both bounds of a trackDb `viewLimits`, in the values the file actually holds.
 *
 * A negated track is stored the right way up and turned over for display, so UCSC's
 * limits are written in the negated space: `viewLimits -85:-25` on a replication time
 * means the file runs from 25 to 85 minutes.
 *
 * @return array{0:float,1:float}|null
 */
function view_limits(string $viewLimits, bool $negated): ?array
{
    if (!preg_match('/^\s*(-?[\d.]+)\s*:\s*(-?[\d.]+)\s*$/', $viewLimits, $m)) {
        return null;
    }
    [$low, $high] = [min((float) $m[1], (float) $m[2]), max((float) $m[1], (float) $m[2])];
    return $negated ? [-$high, -$low] : [$low, $high];
}

/** A hub track's `type` line decides which JBrowse track and adapter it becomes. */
function adapter_for(string $type, string $url): ?array
{
    if (str_starts_with($type, 'bigWig')) {
        return ['track' => 'QuantitativeTrack',
                'adapter' => ['type' => 'BigWigAdapter', 'bigWigLocation' => ['uri' => $url]]];
    }
    if (str_starts_with($type, 'bigBed')) {
        return ['track' => 'FeatureTrack',
                'adapter' => ['type' => 'BigBedAdapter', 'bigBedLocation' => ['uri' => $url]]];
    }
    return null;   // a type JBrowse has no adapter for is left out rather than guessed at
}

// Overview files the panel lists but does not draw until the reader switches them on,
// by their path under the hub's genome directory. The panel opens on one origin a few
// kilobases wide, where the McGuffee 2013 initiation zones (a median 4,750 bp, set by
// the 2 kb smoothing rather than by the origin) cover the whole view and say little
// the fork-direction profile does not; UCSC still draws them in the overview.
const PANEL_OFF_BY_DEFAULT = ['mcguffee2013/okseq.initiation_sites.bb'];

// OriDB's own features are drawn in the colours the website uses, read from fields
// of the bigBed itself. These are the display rules written here: the hub carries
// the colours as itemRgb, which JBrowse's feature renderer does not read. Both sets
// must stay equal to bin/build_oridb_tracks.py, which writes the itemRgb, and so to
// the site's BED export (tiers) and origin-page figure (elements).
//
// Origins by tier, from the `tier` field.
const TIER_COLOUR_JEXL = "jexl:get(feature,'tier')=='Confirmed'?'#1a7f4b'"
    . ":get(feature,'tier')=='Likely'?'#2f7d9b'"
    . ":get(feature,'tier')=='Unsupported'?'#646b75':'#a0a6ad'";
// Elements by side and evidence, from `elementClass` and `evidence`: A blue and every
// B element (B2, B3) brown, dark where confirmed and pale where predicted.
const ELEMENT_COLOUR_JEXL = "jexl:get(feature,'elementClass')=='A'"
    . "?(get(feature,'evidence')=='experimentally_defined'?'#15467f':'#b7d0e8')"
    . ":(get(feature,'evidence')=='experimentally_defined'?'#8a4a12':'#f0cea4')";
// The pale fills of predicted elements need an edge to be seen on white; the figure
// draws the same edge, in the side's dark colour.
const ELEMENT_EDGE_JEXL = "jexl:get(feature,'elementClass')=='A'?'#15467f':'#8a4a12'";

// No generation time: it changed on every run, so the file never matched a rebuild.
$out = [
    'hub' => ['base_url' => $base, 'url' => $hub['hub']['url']],
    'assemblies' => [],
    'tracks' => [],
    'defaults' => [],
];

$missing = [];
foreach ($hub['genomes'] as $g) {
    // Two names, and they are not always the same. $genome is what the hub calls the
    // assembly - for pombe, UCSC's GenArk accession - and so where the files live.
    // $assembly is the assembly the records are curated on, which is what an origin
    // page asks for when it looks up its own assembly field. Keying the config on the
    // curated name is what lets the hub rename a genome without breaking the panel.
    $genome = $g['genome'];
    $assembly = $g['assembly'] ?? $genome;
    $settings = hub_display_settings($opts['hub-root'], $genome . '/trackDb.txt');
    if ($settings === []) {
        $missing[] = "{$genome}/trackDb.txt";
    }
    $twoBit = "{$genome}/{$genome}.2bit";
    $alias  = "{$genome}/{$genome}.refNameAliases.txt";
    foreach ([$twoBit, $alias, "{$genome}.chrom.sizes"] as $rel) {
        if (!is_readable($opts['hub-root'] . '/' . $rel)) {
            $missing[] = $rel;
        }
    }

    $out['assemblies'][$assembly] = [
        'name' => $assembly,
        'sequence' => [
            'type' => 'ReferenceSequenceTrack',
            'trackId' => $assembly . '-ref',
            'adapter' => [
                'type' => 'TwoBitAdapter',
                'twoBitLocation' => ['uri' => $base . $twoBit],
                // Optional, and worth giving: with it JBrowse reads the sequence
                // names from a 40-byte text file instead of the 2bit's header.
                'chromSizesLocation' => ['uri' => $base . $genome . '.chrom.sizes'],
            ],
        ],
        'refNameAliases' => [
            'adapter' => ['type' => 'RefNameAliasAdapter', 'location' => ['uri' => $base . $alias]],
        ],
    ];

    // One JBrowse track per FILE. The hub deliberately shows the same file in more
    // than one place - a profile appears in its own section and again in the
    // overview - and two tracks over one file would just be the same picture twice.
    $byUrl = [];
    $defaults = [];
    $priority = [];
    $multi = [];
    foreach ($g['datasets'] as $ds) {
        foreach ($ds['groups'] as $group) {
            // An overview container of several bigWigs becomes one overlaid track,
            // so its files are not added to the default list individually below.
            $overlay = ($group['container'] ?? '') === 'multiWig'
                && (($group['section'] ?? $group['track']) === 'oridb_overview')
                && count($group['tracks']) > 1;
            foreach ($group['tracks'] as $t) {
                $a = adapter_for((string) $t['type'], (string) $t['url']);
                if ($a === null) {
                    continue;
                }
                // The hub says which tracks it means to be drawn by default by putting
                // them in the overview supertrack. An overview entry is usually a
                // stand-alone track, and is then its own group; one that overlays
                // several files is a multiWig container whose group is the container,
                // so the test is the section the group sits in, not the group's name.
                $isOverview = ($group['section'] ?? $group['track']) === 'oridb_overview';
                if (!isset($byUrl[$t['url']])) {
                    // How a quantitative track is drawn. `autoscale: local` is
                    // JBrowse's default and is stated anyway, because it is the
                    // behaviour the panel depends on: the y-axis takes the range of
                    // the data in the window, not of the whole genome, so a 5 kb view
                    // of one origin is not flattened by a peak on another chromosome.
                    // `inverted` turns the axis over for a track the hub marked
                    // negateValues, so an early replication time is a peak and an
                    // origin reads as one.
                    //
                    // Further settings come from the hub rather than from a judgement
                    // made here. The scale (below): JBrowse pulls a linear y-axis down
                    // to zero whenever the data are all positive, and a replication
                    // time that runs from 27 to 83 minutes is then drawn in the top two
                    // thirds of the panel; the hub's `viewLimits` already states the
                    // range the profile is worth reading over. (Until R117 only its
                    // lower bound was used, and the maximum floated with the window, so
                    // a fork-direction profile had no fixed zero and a capped occupancy
                    // track rescaled to its tallest peak.) And `graphTypeDefault points` is a trackDb saying
                    // this profile is a continuous trace rather than a
                    // bar chart, and is drawn here by turning the fill off: a filled
                    // area under a replication time is a block of colour whose top
                    // edge is the only part carrying information.
                    //
                    // The fill is turned off on the XY plot rather than by asking for
                    // JBrowse's own line renderer, which cannot be used on a track
                    // that is drawn upside down. In 4.3.0 LinePlotRenderer computes
                    // its own pixel position, `height - (value - min) * scale`, and
                    // never reads `inverted`; the y-axis labels are drawn by the
                    // display, which does read it, so the two disagree and an early
                    // replication time is drawn as a trough against an axis that says
                    // it is a peak. The XY plot takes `inverted` as a render prop and
                    // honours it.
                    //
                    // Since R117 the hub's own choice of scale is followed whole. Where the
                    // hub fixes the axis (autoScale off) - fork direction from -1 to +1,
                    // copy number, replication time in minutes - both bounds of viewLimits
                    // are given, so zero sits at the same height in every window and a
                    // value can be read off the axis as it can at UCSC. Where the hub lets
                    // the axis follow the data (autoScale on or group: occupancy, whose
                    // range no fixed window fits), the panel autoscales too, with no bound.
                    // A reference line (yLineMark) has no JBrowse 4.3 equivalent; it is
                    // drawn as the pivot of the XY plot's two colours instead - the hub's
                    // colour above the line, a paler tint below - so the line is where the
                    // colour changes. For fork direction the pivot is zero, which is also
                    // the bars' baseline.
                    $display = null;
                    $set = $settings[$t['track']] ?? [];
                    if ($a['track'] === 'QuantitativeTrack') {
                        $display = [
                            'type' => 'LinearWiggleDisplay',
                            'displayId' => $assembly . '-' . $t['track'] . '-display',
                            'autoscale' => 'local',
                        ];
                        $inverted = (bool) ($t['negated'] ?? false);
                        if ($inverted) {
                            $display['inverted'] = true;
                        }
                        $fixed = ($set['autoScale'] ?? 'off') === 'off';
                        $limits = $fixed ? view_limits((string) ($t['viewLimits'] ?? ''), $inverted) : null;
                        if ($limits !== null) {
                            $display['minScore'] = $limits[0];
                            $display['maxScore'] = $limits[1];
                        }
                        $renderer = [];
                        if (($t['graphType'] ?? '') === 'points') {
                            $renderer['filled'] = false;
                        }
                        $pos = css_colour((string) ($set['color'] ?? ''));
                        if ($pos !== null) {
                            $neg = css_colour((string) ($set['altColor'] ?? ''))
                                ?? css_colour((string) $set['color'], 0.55);
                            $renderer['posColor'] = $pos;
                            $renderer['negColor'] = $neg;
                            $pivot = ($set['yLineOnOff'] ?? 'off') === 'on' && isset($set['yLineMark'])
                                ? (float) $set['yLineMark'] : null;
                            if ($pivot !== null) {
                                // Stored values are the right way up; a negated track's
                                // line is written in the negated space, like its limits.
                                $renderer['bicolorPivotValue'] = $inverted ? -$pivot : $pivot;
                            } else {
                                // No reference line: one colour throughout.
                                $renderer['negColor'] = $pos;
                            }
                        }
                        if ($renderer !== []) {
                            $display['renderers'] = ['XYPlotRenderer' => $renderer];
                        }
                    }
                    $byUrl[$t['url']] = [
                        'type' => $a['track'],
                        'trackId' => $assembly . '-' . $t['track'],
                        'name' => $t['shortLabel'],
                        'description' => $t['longLabel'],
                        'assemblyNames' => [$assembly],
                        'category' => [$ds['title']],
                        'adapter' => $a['adapter'],
                    ];
                    if ($display !== null) {
                        $byUrl[$t['url']]['displays'] = [$display];
                    }
                    // The OriDB records are recognised by where they live in the hub,
                    // not by file name alone: another dataset may one day ship an
                    // origins.bb of its own, which has no `tier` field to colour by.
                    $oridb = ($ds['id'] ?? '') === 'oridb_v3';
                    if ($oridb && $t['file'] === 'origins.bb') {
                        $byUrl[$t['url']]['displays'] = [[
                            'type' => 'LinearBasicDisplay',
                            'displayId' => $assembly . '-' . $t['track'] . '-display',
                            'renderer' => ['type' => 'SvgFeatureRenderer',
                                           'color1' => TIER_COLOUR_JEXL],
                        ]];
                    }
                    // A call set the hub shades by score (`spectrum on`) is shaded here too,
                    // in its own colour, from pale (a weak call) to full (score 1000), with
                    // scoreMin as the floor. Without this every call was drawn alike, and
                    // a Pu-seq origin firing in 0.1% of cells looked like one firing in
                    // 80% (site review R115).
                    if (!$oridb && $a['track'] === 'FeatureTrack' && ($set['spectrum'] ?? 'off') === 'on'
                        && preg_match('/^\s*(\d+),(\d+),(\d+)\s*$/', (string) ($set['color'] ?? ''), $c)) {
                        $floor = max(0, min(1000, (int) ($set['scoreMin'] ?? 0)));
                        $byUrl[$t['url']]['displays'] = [[
                            'type' => 'LinearBasicDisplay',
                            'displayId' => $assembly . '-' . $t['track'] . '-display',
                            'renderer' => ['type' => 'SvgFeatureRenderer',
                                           'color1' => "jexl:'rgba({$c[1]},{$c[2]},{$c[3]},'"
                                               . "+(get(feature,'score')<{$floor}?" . ($floor / 1000)
                                               . ":get(feature,'score')/1000)+')'"],
                        ]];
                    }
                    // Elements are drawn compact and unlabelled, in a row tall enough
                    // for every one of them. An origin carries up to eleven, several
                    // at the same position (one element reported by three studies),
                    // and with labels each takes a row of its own: at the default
                    // height the panel then cut off the lower rows without saying so,
                    // drawing fewer elements than the release has. Unlabelled, they
                    // stack only where they overlap on screen - at most ten rows in
                    // any origin page's window - and 120 px holds that. The name
                    // (ACCESSION_CLASS) is shown on hover and click, and the element
                    // table on the same page lists them all.
                    if ($oridb && $t['file'] === 'elements.bb') {
                        $byUrl[$t['url']]['displays'] = [[
                            'type' => 'LinearBasicDisplay',
                            'displayId' => $assembly . '-' . $t['track'] . '-display',
                            'height' => 120,
                            'renderer' => ['type' => 'SvgFeatureRenderer',
                                           'color1' => ELEMENT_COLOUR_JEXL,
                                           'outline' => ELEMENT_EDGE_JEXL,
                                           'displayMode' => 'compact',
                                           'showLabels' => false],
                        ]];
                    }
                }
                $offByDefault = in_array(substr((string) $t['url'], strlen($base . $genome . '/')),
                                         PANEL_OFF_BY_DEFAULT, true);
                if ((($isOverview && !$overlay) && !$offByDefault) || ($t['panel_default'] ?? false)) {
                    $defaults[] = $byUrl[$t['url']]['trackId'];
                    $priority[$byUrl[$t['url']]['trackId']] = $t['priority'] ?? 99;
                }
            }
            // An overview container holding more than one bigWig is drawn as ONE
            // overlaid track rather than a row per file, which is what the hub's
            // `aggregate solidOverlay` means and the only way a strand pair reads as a
            // single picture: plus above the axis, minus below, on a shared y-axis.
            // MultiXYPlotRenderer is JBrowse's overlay; MultiRowXYPlotRenderer would
            // stack them and lose the comparison. The per-file tracks stay in the list
            // as well - they are the same URLs, already deduplicated above, and a
            // reader may still want one strand on its own.
            if ($overlay) {
                $subadapters = [];
                foreach ($group['tracks'] as $t) {
                    if (!str_starts_with((string) $t['type'], 'bigWig')) {
                        continue;
                    }
                    $subadapters[] = [
                        'type' => 'BigWigAdapter',
                        'name' => $t['shortLabel'],
                        'bigWigLocation' => ['uri' => $t['url']],
                    ];
                }
                if (count($subadapters) > 1) {
                    $id = $assembly . '-' . $group['track'];
                    $multi[] = [
                        'type' => 'MultiQuantitativeTrack',
                        'trackId' => $id,
                        'name' => $group['shortLabel'],
                        'description' => $group['longLabel'],
                        'assemblyNames' => [$assembly],
                        'category' => [$ds['title']],
                        'adapter' => ['type' => 'MultiWiggleAdapter',
                                      'subadapters' => $subadapters],
                        'displays' => [[
                            'type' => 'MultiLinearWiggleDisplay',
                            'displayId' => $id . '-display',
                            'defaultRendering' => 'xyplot',
                            'renderers' => ['MultiXYPlotRenderer' => ['filled' => true]],
                            'autoscale' => 'local',
                        ]],
                    ];
                    $defaults[] = $id;
                    $priority[$id] = $group['tracks'][0]['priority'] ?? 99;
                }
            }
        }
    }
    // Overlaid tracks first: they are the ones the panel draws, and a reader opening
    // the selector should meet them before the eighteen single files behind them.
    $out['tracks'][$assembly] = array_merge($multi, array_values($byUrl));
    // The panel draws its default tracks in the order of this list, so it is sorted
    // by the hub's own `priority` rather than by the order the datasets happened to
    // be read in. Annotation takes the first priorities, so genes head the panel and
    // the measurements follow in the order the events they capture occur.
    uasort($defaults, fn($a, $b) => $priority[$a] <=> $priority[$b]);
    $out['defaults'][$assembly] = array_values(array_unique($defaults));
}

if ($missing !== []) {
    fwrite(STDERR, "sequence files not found in {$opts['hub-root']}: "
        . implode(', ', $missing) . "\n"
        . "The panel cannot draw an assembly whose sequence it cannot read.\n");
    exit(1);
}

file_put_contents($root . '/public/assets/jbrowse.json',
    json_encode($out, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES) . "\n");

foreach ($out['tracks'] as $assembly => $tracks) {
    printf("%s: %d track(s), %d drawn by default\n",
        $assembly, count($tracks), count($out['defaults'][$assembly]));
}
echo "-> public/assets/jbrowse.json\n";

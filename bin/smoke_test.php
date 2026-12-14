<?php
declare(strict_types=1);

/**
 * Smoke test: render every page with representative parameters and fail on any
 * PHP diagnostic or empty output. Run from the repository root:
 *
 *     php bin/smoke_test.php
 */

error_reporting(E_ALL);
ini_set('display_errors', '1');

$cases = [
    ['index.php', []],
    ['browse.php', []],
    ['browse.php', ['species' => 'Schizosaccharomyces pombe']],
    ['browse.php', ['page' => '3']],
    ['browse.php', ['species' => '<script>', 'chr' => '../../etc/passwd', 'page' => '-5']],
    ['origin.php', ['id' => 'ODB-SC-0001']],
    ['origin.php', ['id' => 'ODB-SC-0011']],
    ['origin.php', ['id' => 'ODB-SC-0831']],
    ['origin.php', ['id' => 'ODB-SP-0001']],
    ['origin.php', ['id' => 'ODB-SP-0014']],
    ['origin.php', ['id' => '"><script>alert(1)</script>']],
    ['origin.php', ['id' => 'ODB-SC-0123', 'from' => '"><script>alert(1)</script>']],
    ['origin.php', ['id' => 'ODB-SC-0123', 'from' => 'ODB-SC-0831']],
    ['origin.php', ['id' => 'ODB-SC-0093']],
    ['origin.php', ['id' => 'ODB-SC-0004']],
    ['search.php', ['q' => 'ARS305']],
    ['search.php', ['q' => "' OR 1=1 --"]],
    ['search.php', ['region' => 'chrIV:100000-200000']],
    ['search.php', ['region' => 'nonsense((']],
    ['search.php', ['region' => 'IV:462,000–463,000']],
    ['search.php', ['region' => 'chr4:462500']],
    ['search.php', ['region' => 'I:100000']],
    ['search.php', ['q' => 'chrIV:462000-463000']],
    ['search.php', ['q' => ['array']]],
    ['guide.php', []],
    ['methods.php', []],
    ['release-notes.php', []],
    ['development.php', []],
    ['studies.php', []],
    ['downloads.php', []],
    ['datahub.php', []],
    ['about.php', []],
    ['export.php', ['format' => 'bed', 'species' => 'Saccharomyces cerevisiae']],
    ['export.php', ['format' => 'tsv']],
    ['export.php', ['format' => 'bed']],
    ['export.php', ['format' => 'nonsense']],
    ['export.php', ['format' => 'elements', 'species' => 'Saccharomyces cerevisiae']],
    ['export.php', ['format' => 'file', 'name' => 'origins.tsv']],
    ['export.php', ['format' => 'json']],
    ['api/origins.php', ['chr' => 'chrI']],
    ['api/origin.php', ['id' => 'ODB-SC-0003']],
    ['api/origin.php', ['id' => 'MISSING']],
    ['404.php', []],
];

$root = dirname(__DIR__);
$failures = 0;

/**
 * Run PHP code in a child of THIS interpreter and return [output, exit status],
 * with stderr folded into the output.
 *
 * The harness once shelled out to a bare `php` and ignored the exit status: with no
 * php on PATH every page case reported ok on the shell's "php: not found", and a
 * page that died part-way through passed if what it had printed looked like a page
 * (code review T3). PHP_BINARY and proc_open with an argument list need no shell
 * and no PATH, and a non-zero status now fails the case that produced it.
 */
function php_run(string $code, array $ini = []): array
{
    if (PHP_BINARY === '' || !is_executable(PHP_BINARY)) {
        fwrite(STDERR, "FAIL  cannot find the PHP interpreter running this test (PHP_BINARY)\n");
        exit(1);
    }
    $cmd = [PHP_BINARY];
    foreach ($ini as $k => $v) {
        $cmd[] = '-d';
        $cmd[] = $k . '=' . $v;
    }
    $cmd[] = '-r';
    $cmd[] = $code;
    $proc = proc_open($cmd, [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['redirect', 1]], $pipes);
    if (!is_resource($proc)) {
        fwrite(STDERR, 'FAIL  could not start ' . PHP_BINARY . "\n");
        exit(1);
    }
    fclose($pipes[0]);
    $out = (string) stream_get_contents($pipes[1]);
    fclose($pipes[1]);

    return [$out, proc_close($proc)];
}

/** Render a page as a GET request; returns [output, exit status]. */
function render_page(string $script, array $query, array $ini = []): array
{
    return php_run(
        '$_GET = ' . var_export($query, true) . ';'
        . '$_SERVER["REQUEST_METHOD"]="GET";'
        . 'require ' . var_export($script, true) . ';',
        $ini
    );
}

/**
 * Read a file a check depends on, or stop. Three checks once passed when their
 * input was absent, because a missing file read as an empty one (code review T7).
 */
function read_input(string $path): string
{
    if (!is_file($path)) {
        echo "FAIL  missing input: {$path}\n";
        exit(1);
    }

    return (string) file_get_contents($path);
}

foreach ($cases as [$page, $query]) {
    $script = $root . '/public/' . $page;
    if (!is_file($script)) {
        $failures++;
        printf("FAIL  %-52s %s\n", $page, 'no such page');
        continue;
    }
    [$out, $status] = render_page($script, $query, ['display_errors' => '1', 'error_reporting' => 'E_ALL']);
    $label = $page . ($query ? '?' . http_build_query($query) : '');

    $bad = preg_match('/(Fatal error|Parse error|Warning:|Deprecated:|Notice:|Uncaught)/', $out) === 1;
    $empty = strlen(trim($out)) < 20;

    if ($bad || $empty || $status !== 0) {
        $failures++;
        $why = $bad ? trim(explode("\n", $out)[0]) : ($status !== 0 ? "exit status {$status}" : 'empty output');
        printf("FAIL  %-52s %s\n", $label, $why);
    } else {
        printf("ok    %-52s %6d bytes\n", $label, strlen($out));
    }
}

// Staleness check 2: a page must not hard-code a count that the data supplies.
// "458 origins" was written into search.php by hand and would have gone wrong the
// day the Likely and Dubious tiers were added.
$release = json_decode(read_input($root . '/public/data/release.json'), true);
$facts = [];
foreach ($release['files'] as $meta) {
    // A count under 20 (retired.tsv has 10 rows) is indistinguishable from the small
    // numbers that code and prose use for other things, so only larger ones are facts.
    if ((int) $meta['rows'] >= 20) {
        $facts[(string) $meta['rows']] = true;
    }
}
$perSpecies = [];
foreach (explode("\n", rtrim(read_input($root . '/public/data/origins.tsv'), "\n")) as $i => $line) {
    if ($i === 0) {
        continue;
    }
    $f = explode("\t", $line);
    $perSpecies[$f[1]] = ($perSpecies[$f[1]] ?? 0) + 1;
}
foreach ($perSpecies as $n) {
    $facts[(string) $n] = true;
}
$offenders = [];
// A count is caught however it is written: bare (1572), with a thousands separator
// (1,572), or wrapped in markup (<b>1572</b>). The check once excluded a digit
// next to > or < and never looked for the comma form, so both slipped through
// (code review T7). Digits or a separator-and-digits on either side still stop a
// match, so 15720 or 1,572,000 is not taken for 1572.
foreach (array_merge(glob($root . '/public/*.php'), glob($root . '/public/app/*.php')) as $file) {
    $body = read_input($file);
    foreach (array_keys($facts) as $n) {
        $n = (string) $n;
        $forms = [preg_quote($n, '/')];
        if (strlen($n) > 3) {
            $forms[] = preg_quote(number_format((int) $n), '/');
        }
        $re = '/(?<![\d,.])(?:' . implode('|', $forms) . ')(?![\d]|[,.]\d)/';
        if (preg_match($re, $body) === 1) {
            $offenders[] = basename($file) . ' contains ' . $n;
        }
    }
}
if ($offenders !== []) {
    $failures++;
    echo "FAIL  hard-coded count: " . implode('; ', $offenders) . "\n";
} else {
    echo "ok    no page hard-codes a record count\n";
}

// Staleness check: a page must not assert an assembly name of its own. The banner
// once claimed coordinates were "not lifted" and went silently wrong the day they
// were. Anything assembly-specific belongs in data/release.json, which the pages read.
$offenders = [];
foreach (glob($root . '/public/*.php') as $file) {
    $body = read_input($file);
    if (preg_match('/\b(sacCer[123]|ASM294v2)\b/', $body) === 1) {
        $offenders[] = basename($file);
    }
}
foreach (glob($root . '/public/app/*.php') as $file) {
    if (basename($file) === 'Data.php') {
        continue; // the storage layer may branch on assembly; it states no facts
    }
    $body = read_input($file);
    if (preg_match('/\b(sacCer[123]|ASM294v2)\b/', $body) === 1) {
        $offenders[] = 'app/' . basename($file);
    }
}
if ($offenders !== []) {
    $failures++;
    echo "FAIL  hard-coded assembly name in: " . implode(', ', $offenders) . "\n";
} else {
    echo "ok    no page hard-codes an assembly name\n";
}

// Jail check: many shared hosts confine PHP to the document root, where anything
// above it does not exist at all. Simulating that with open_basedir catches a
// reintroduced read from outside public/ before it reaches a server.
$jail = $root . '/public';
[$out, $status] = render_page($root . '/public/index.php', [],
                              ['display_errors' => '1', 'open_basedir' => $jail . ':/tmp']);
if ($status !== 0 || str_contains($out, 'open_basedir') || !str_contains($out, '<!DOCTYPE html>')) {
    $failures++;
    echo "FAIL  index.php reads outside the web root (would 500 on a jailed host)\n";
} else {
    echo "ok    renders with PHP confined to the web root\n";
}

// Output-escaping check: hostile input must never appear unescaped.
[$out, $status] = render_page($root . '/public/search.php', ['q' => '<img src=x onerror=alert(1)>']);
if ($status !== 0 || !str_contains($out, '<!DOCTYPE html>')) {
    $failures++;
    echo "FAIL  search.php did not render for the escaping check (exit status {$status})\n";
} elseif (str_contains($out, '<img src=x')) {
    $failures++;
    echo "FAIL  search.php reflected unescaped HTML\n";
} else {
    echo "ok    search.php escapes reflected input\n";
}

// The element alignment on an origin page must sit under the logo's columns.
// Both derive from release.json; the label column has to be at least as wide as
// the logo's left gutter, or the motif and the elements under it will drift.
$rel = json_decode(read_input($root . '/public/data/release.json'), true);
$css = read_input($root . '/public/assets/style.css');
$php = read_input($root . '/public/origin.php');
$motif = $rel['acs_motif'] ?? [];
preg_match('/--lblw:\s*(\d+)px/', $css, $m);
$lblw = isset($m[1]) ? (int) $m[1] : -1;
$colw = (int) ($motif['logo_column_width'] ?? 0);
$padl = (int) ($motif['logo_left_pad'] ?? 0);
if ($colw <= 0 || $padl <= 0 || $lblw < $padl) {
    $failures++;
    echo "FAIL  alignment geometry is missing or the label column is narrower than the logo gutter\n";
} elseif (!str_contains($php, "logo_column_width") || !str_contains($php, "logo_left_pad")
          || preg_match('/--colw:\s*\d/', $php)) {
    $failures++;
    echo "FAIL  origin.php hard-codes the alignment column width instead of reading it\n";
} else {
    echo "ok    element alignment is pinned to the logo geometry\n";
}

// Every static asset must be referenced through Data::asset(), which appends a
// content hash. A bare assets/ URL means a changed stylesheet or logo sits in
// browser and edge caches until they expire - which is how the alignment and
// the motif once went stale on the live site while the HTML was current.
$bare = [];
// array_merge, not +: glob() returns lists, and + on two lists keeps only the keys
// the first lacks, so no file under public/app was ever examined (code review T7).
foreach (array_merge(glob($root . '/public/*.php'), glob($root . '/public/app/*.php')) as $tpl) {
    $src = read_input($tpl);
    if (preg_match('/(?:href|src)="assets\/[^"?]+"/', $src)) {
        $bare[] = basename($tpl);
    }
}
if ($bare !== []) {
    $failures++;
    echo 'FAIL  unversioned asset reference in ' . implode(', ', $bare) . "\n";
} else {
    echo "ok    assets are referenced with a content hash\n";
}

// Nothing is reached by hovering alone (Phase 12, WCAG 1.4.13): no :hover rule in the
// stylesheet may show, hide or generate content; hover may only restyle.
preg_match_all('/([^{}]*:hover[^{}]*)\{([^}]*)\}/', $css, $hov, PREG_SET_ORDER);
$hoverContent = array_filter($hov, static fn (array $m): bool
    => preg_match('/\b(display|visibility|content|opacity|clip|height|max-height)\s*:/', $m[2]) === 1);
if ($hoverContent !== []) {
    $failures++;
    echo 'FAIL  a :hover rule shows or hides content: ' . trim(reset($hoverContent)[1]) . "\n";
} else {
    echo 'ok    ' . count($hov) . " :hover rule(s), none of which shows or hides content\n";
}

// release.json must not accumulate the same known issue twice. Build steps that
// append to it can be rerun individually, and an unconditional append duplicates.
$issues = $rel['known_issues'] ?? [];
$texts = array_map(static fn ($i) => is_array($i) ? ($i['text'] ?? '') : (string) $i, $issues);
if (count($texts) !== count(array_unique($texts))) {
    $failures++;
    echo "FAIL  release.json lists the same known issue more than once\n";
} else {
    printf("ok    %d known issue(s), none duplicated\n", count($texts));
}

// ---------------------------------------------------------------------------
// Pipeline integrity. None of this was checked until a release shipped with
// unlifted sacCer1 coordinates, no per-origin values and no element links: every
// page rendered, every count looked plausible, and the data was wrong. A build
// step that does not run must fail here rather than look fine.
$readTsv = static function (string $name): array {
    $path = dirname(__DIR__) . '/public/data/' . $name;
    $path = str_contains($name, '..') ? realpath($path) ?: $path : $path;
    $lines = explode("\n", rtrim(read_input($path), "\n"));
    $header = explode("\t", array_shift($lines));
    return array_map(
        static fn (string $l): array => array_combine($header, array_pad(explode("\t", $l), count($header), '')),
        $lines
    );
};

$origins = $readTsv('origins.tsv');
$expectedAssembly = [
    'Saccharomyces cerevisiae' => 'sacCer3',
    'Schizosaccharomyces pombe' => 'ASM294v2',
];
$wrongAssembly = [];
$noLift = 0;
foreach ($origins as $o) {
    $want = $expectedAssembly[$o['species']] ?? null;
    if ($want !== null && $o['assembly'] !== $want) {
        $wrongAssembly[$o['species'] . ' on ' . $o['assembly']] = true;
    }
    if (($o['lift_status'] ?? '') === '') {
        $noLift++;
    }
}
if ($wrongAssembly !== [] || $noLift > 0) {
    echo 'FAIL  origins are not on the current assembly: '
       . implode('; ', array_keys($wrongAssembly))
       . ($noLift > 0 ? "; {$noLift} without a lift_status" : '')
       . " - the lift did not run\n";
    $failures++;
} else {
    echo "ok    every origin is on the current assembly, with a lift status\n";
}

// The ARS-negative fragments were published on sacCer1 for one release because the
// lift step did not know about the file. Coordinates without an assembly are
// worse than no coordinates.
$fragments = $readTsv('ars_negative_fragments.tsv');
$wrongFragments = [];
foreach ($fragments as $f) {
    if (($f['assembly'] ?? '') !== 'sacCer3') {
        $wrongFragments[$f['assembly'] ?? '(no assembly column)'] = true;
    }
}
if ($fragments !== [] && $wrongFragments !== []) {
    echo 'FAIL  ars_negative_fragments.tsv is on ' . implode(', ', array_keys($wrongFragments))
       . ", not the current assembly\n";
    $failures++;
} else {
    printf("ok    %d ARS-negative fragment(s) on the current assembly\n", count($fragments));
}

// Evidence records: direct evidence must show in the tier, an assay strength is
// one of three grades or blank, and a negative assay cited by a site or recorded
// against one must exist as a published fragment.
$evidenceRows = $readTsv('evidence.tsv');
$statusOf = [];
foreach ($origins as $o) {
    $statusOf[$o['accession']] = $o['status'];
}
$fragmentIds = [];
foreach ($fragments as $f) {
    $fragmentIds[$f['fragment_id']] = true;
}
$badStrength = 0;
$unconfirmed = [];
$orphanNegative = [];
foreach ($evidenceRows as $e) {
    $negative = $e['method'] === 'plasmid (ARS assay, negative)';
    $strength = $e['strength'] ?? null;
    if ($strength === null
        || !in_array($strength, ['', 'strong', 'weak', 'very weak'], true)
        || ($strength !== '' && $e['method'] !== 'plasmid (ARS assay)')) {
        $badStrength++;
    }
    if (!$negative && ($statusOf[$e['accession']] ?? '') !== 'Confirmed') {
        $unconfirmed[$e['accession']] = true;
    }
    if ($negative && !isset($fragmentIds[$e['source_table'] . ':' . $e['source_id']])) {
        $orphanNegative[$e['source_table'] . ':' . $e['source_id']] = true;
    }
}
foreach ($origins as $o) {
    foreach (array_filter(explode(';', $o['ars_negative_fragments'] ?? '')) as $id) {
        if (!isset($fragmentIds[$id])) {
            $orphanNegative[$id] = true;
        }
    }
}
if ($badStrength > 0) {
    echo "FAIL  {$badStrength} evidence record(s) with a missing or invalid assay strength\n";
    $failures++;
} else {
    $graded = count(array_filter($evidenceRows, static fn(array $e): bool => $e['strength'] !== ''));
    printf("ok    %d of %d evidence record(s) carry an assay strength, all valid\n",
        $graded, count($evidenceRows));
}
if ($unconfirmed !== []) {
    echo 'FAIL  direct evidence at a site that is not Confirmed: '
       . implode(', ', array_keys($unconfirmed)) . "\n";
    $failures++;
} else {
    echo "ok    every site with a positive ARS assay or a 2D gel is Confirmed\n";
}
if ($orphanNegative !== []) {
    echo 'FAIL  negative assay(s) absent from ars_negative_fragments.tsv: '
       . implode(', ', array_keys($orphanNegative)) . "\n";
    $failures++;
} else {
    echo "ok    every negative assay recorded against a site is a published fragment\n";
}

// The element layer is useless unless its records reach an origin page.
$linked = 0;
foreach ($readTsv('elements.tsv') as $e) {
    if (($e['origin_accession'] ?? '') !== '') {
        $linked++;
    }
}
if ($linked === 0) {
    echo "FAIL  no element is linked to an origin - the element layer is orphaned\n";
    $failures++;
} else {
    printf("ok    %d element record(s) linked to an origin\n", $linked);
}

// Per-origin values: empty for one origin is a result, empty for all is a bug.
$withValue = 0;
foreach ($origins as $o) {
    if (($o['okseq_activity_oem'] ?? '') !== ''
        || ($o['median_replication_time_composite_min'] ?? '') !== '') {
        $withValue++;
    }
}
if ($withValue === 0) {
    echo "FAIL  no origin carries an activity or a replication time - "
       . "the elements stage did not annotate\n";
    $failures++;
} else {
    printf("ok    %d origin(s) carry an activity or a replication time\n", $withValue);
}

// A rank is derived from the values, so it can be left behind by a rebuild and
// go on looking plausible: a stale rank is wrong in a way no reader can see.
// Check the two that matter - every value has a rank and no blank does - and
// that the best-ranked origin really is the best one.
foreach ([['okseq_activity_oem', 'okseq_activity', 'high'],
          ['median_replication_time_composite_min', 'replication_time', 'low']] as [$valueCol, $prefix, $better]) {
    $values = [];
    $best = null;
    $mismatched = 0;
    foreach ($origins as $o) {
        $hasValue = ($o[$valueCol] ?? '') !== '';
        $hasRank = ($o[$prefix . '_rank'] ?? '') !== '';
        if ($hasValue !== $hasRank) {
            $mismatched++;
        } elseif ($hasValue) {
            // Ties share a rank, so the ranks are counted as a list rather than
            // keyed by rank, which would quietly drop every origin after a tie.
            $values[] = (float) $o[$valueCol];
            if ((int) $o[$prefix . '_rank'] === 1) {
                $best = (float) $o[$valueCol];
            }
        }
    }
    if ($mismatched > 0) {
        printf("FAIL  %d origin(s) have a %s but no rank, or the other way about - "
             . "run bin/build_origin_ranks.py\n", $mismatched, $valueCol);
        $failures++;
        continue;
    }
    $extreme = $values === [] ? null : ($better === 'high' ? max($values) : min($values));
    if ($best === null || $best !== $extreme) {
        printf("FAIL  the origin ranked 1 by %s is not the %s one - "
             . "run bin/build_origin_ranks.py\n", $prefix, $better === 'high' ? 'highest' : 'lowest');
        $failures++;
    } else {
        printf("ok    %d origin(s) ranked by %s, best = %s\n", count($values), $prefix, (string) $best);
    }
}

// An origin carried from v2 with no assay record of its own must SAY so, and must cite
// the v2 mapping studies it rests on, in its OriDB v2 history panel. Showing "0
// experimental records" above an empty table reads as "this origin is unfounded", when
// what is missing is v2's per-origin citation and not the evidence. Checked by
// rendering the first such origin rather than by reading the template.
$evidenced = [];
foreach ($readTsv('evidence.tsv') as $e) {
    $evidenced[$e['accession']] = true;
}
$relic = null;
foreach ($origins as $o) {
    if (!isset($evidenced[$o['accession']]) && ($o['legacy_id'] ?? '') !== '') {
        $relic = $o['accession'];
        break;
    }
}
if ($relic === null) {
    echo "ok    every origin has an assay record; the no-assay line is not needed\n";
} else {
    [$out, $status] = render_page($root . '/public/origin.php', ['id' => $relic]);
    if ($status !== 0) {
        $failures++;
        echo "FAIL  origin.php?id={$relic} exited with status {$status}\n";
    } elseif (!str_contains($out, 'No ARS (plasmid) assay or 2D gel is recorded for this origin')) {
        $failures++;
        echo "FAIL  {$relic} has no assay record and its page does not say so\n";
    } elseif (preg_match('/<th scope="col">Fragment/', $out)) {
        $failures++;
        echo "FAIL  {$relic} shows an empty assay-record table\n";
    } elseif (!str_contains($out, 'id="v2"') || !str_contains($out, 'Genome-wide mapping studies that listed it in OriDB v2')) {
        $failures++;
        echo "FAIL  {$relic} rests on v2 mapping studies and does not cite them in its v2 panel\n";
    } else {
        echo "ok    {$relic} cites the v2 mapping studies it rests on\n";
    }
}

// An accession names one site, so it appears once. the tier step used to append
// its minted novel sites on every run without checking whether a row already held
// that accession, taking origins.tsv from 1,580 to 1,590 rows and the matrix from
// 4,195 to 4,245 on a second run, and growing without bound after that. Every copy
// was byte-identical, because reference/origin_accessions.tsv keeps the number
// stable, so nothing else in this file could see it. Counting is the only check
// that can.
$seen = [];
$repeated = [];
foreach ($origins as $o) {
    $acc = $o['accession'];
    if (isset($seen[$acc])) {
        $repeated[$acc] = true;
    }
    $seen[$acc] = true;
}
if ($repeated) {
    $names = array_slice(array_keys($repeated), 0, 5);
    echo 'FAIL  ' . count($repeated) . ' repeated accession(s) in origins.tsv: '
        . implode(', ', $names) . (count($repeated) > 5 ? ', ...' : '') . "\n";
    $failures++;
} else {
    echo 'ok    ' . count($origins) . " origin(s), no accession repeated\n";
}

// The same defect doubled the matrix: one row per site per dataset, no more.
$pairs = [];
$repeatedPairs = 0;
$matrixRows = $readTsv('evidence_matrix.tsv');
foreach ($matrixRows as $m) {
    $key = $m['accession'] . "\t" . $m['dataset_id'];
    if (isset($pairs[$key])) {
        $repeatedPairs++;
    }
    $pairs[$key] = true;
}
if ($repeatedPairs > 0) {
    echo "FAIL  {$repeatedPairs} repeated (accession, dataset) row(s) in evidence_matrix.tsv\n";
    $failures++;
} else {
    echo 'ok    ' . count($matrixRows) . " matrix row(s), one per site per dataset\n";
}

// One call supports one site. This is not implied by the row-uniqueness check above:
// the rows are distinct, it is the CALL that is shared. It went wrong once already --
// the pass that assigns a call to its nearest site ran before the novel sites were
// minted, so every minted site was exempt and ODB-SC-0831 was published as supported
// by a timing call that ODB-SC-0123 held, with the two halves of its own page
// disagreeing. Counting is the only check that sees it.
$owners = [];
$shared = [];
// Since 3.0.0-trial.3 a corroborating dataset (Reuter) is shown at every row within
// its limit and is never counted, so only counting and context calls are checked; an
// OriDB v2 record that no site matches shows an unheld context call without holding it.
$tierUseOf = [];
foreach ($rel['tiers']['datasets'] as $d) {
    $tierUseOf[$d['dataset_id']] = $d['tier_use'] ?? '';
}
$basisOf = [];
foreach ($origins as $o) {
    $basisOf[$o['accession']] = $o['origin_basis'] ?? '';
}
foreach ($matrixRows as $m) {
    if ($m['supported'] !== 'yes' || $m['call'] === ''
        || ($tierUseOf[$m['dataset_id']] ?? '') === 'corroborates'
        || ($basisOf[$m['accession']] ?? '') === 'v2_record') {
        continue;
    }
    $key = $m['dataset_id'] . "\t" . $m['call'];
    if (isset($owners[$key])) {
        $shared[$key] = true;
    }
    $owners[$key] = $m['accession'];
}
if ($shared !== []) {
    $names = array_slice(array_keys($shared), 0, 3);
    echo 'FAIL  ' . count($shared) . ' call(s) support more than one site: '
        . implode('; ', array_map(static fn ($k) => str_replace("\t", ' ', $k), $names)) . "\n";
    $failures++;
} else {
    echo 'ok    ' . count($owners) . " supported call(s), each held by one site\n";
}

// One pairing decides the tier and the value, so an origin carries a value for a
// dataset exactly when the matrix says that dataset supports it. These were two
// separate rules until Nov 2026 and they disagreed in public: a page showed a
// dataset supporting a site while the value said the call belonged to a neighbour,
// and the two loaders differed by 1 bp on every distance. This fails if they ever
// drift apart again.
$valueColumn = [
    'mcguffee2013_okseq' => ['okseq_activity_oem', 'okseq_call', 'okseq_distance_bp'],
    'muller2014_trep' => ['median_replication_time_composite_min',
                          'replication_time_call', 'replication_time_distance_bp'],
];
$byAccession = [];
foreach ($origins as $o) {
    $byAccession[$o['accession']] = $o;
}
$mismatch = [];
foreach ($matrixRows as $m) {
    if (!isset($valueColumn[$m['dataset_id']], $byAccession[$m['accession']])) {
        continue;
    }
    [$vcol, $ccol, $dcol] = $valueColumn[$m['dataset_id']];
    $site = $byAccession[$m['accession']];
    $hasValue = ($site[$vcol] ?? '') !== '';
    if ($hasValue !== ($m['supported'] === 'yes')) {
        $mismatch[] = $m['accession'] . '/' . $m['dataset_id'] . ' supported='
            . $m['supported'] . ' value=' . ($hasValue ? 'yes' : 'no');
    } elseif ($hasValue && ($site[$ccol] !== $m['call'] || $site[$dcol] !== $m['distance_bp'])) {
        $mismatch[] = $m['accession'] . '/' . $m['dataset_id'] . ' call or distance differs';
    }
}
if ($mismatch !== []) {
    echo 'FAIL  ' . count($mismatch) . ' tier/value disagreement(s): '
        . implode('; ', array_slice($mismatch, 0, 3)) . "\n";
    $failures++;
} else {
    echo "ok    every value matches the call and distance the tier assigned\n";
}

// The tier is derived from the matrix, so every site of a species some dataset
// covers must appear in it. A species with no dataset has no rows by definition.
$inMatrix = [];
foreach ($readTsv('evidence_matrix.tsv') as $m) {
    $inMatrix[$m['accession']] = true;
}
$covered = [];
foreach ($readTsv('../../reference/datasets.tsv') as $row) {
    $covered[$row['species']] = true;
}
$missing = 0;
foreach ($origins as $o) {
    if (isset($covered[$o['species']]) && !isset($inMatrix[$o['accession']])) {
        $missing++;
    }
}
if ($missing > 0) {
    echo "FAIL  {$missing} tiered site(s) absent from evidence_matrix.tsv\n";
    $failures++;
} else {
    echo "ok    every tiered site appears in the evidence matrix\n";
}

// The BED export announced "Confirmed origins" for a release in which it held
// every tier. An export that does not say what it contains is worse than one
// that is merely incomplete, so the header and the rows are checked against
// each other.
$species = 'Saccharomyces cerevisiae';
$expectedTiers = [];
foreach ($origins as $o) {
    if ($o['species'] === $species) {
        $expectedTiers[$o['status']] = true;
    }
}
[$bed, $bedStatus] = render_page($root . '/public/export.php',
                                 ['format' => 'bed', 'species' => $species], ['display_errors' => '1']);
// The origin BED is BED9: integer start, end, score, thickStart and thickEnd (the
// position, one base inside the interval), a strand, and an r,g,b colour per tier. A text tier in column 7 (thickStart) made it invalid
// BED, which bedToBigBed rejects; the tier now travels as the colour and the score.
$bedColours = [];
$bedBad = [];
$bedRows = 0;
foreach (explode("\n", trim($bed)) as $line) {
    if ($line === '' || $line[0] === '#' || str_starts_with($line, 'track')) {
        continue;
    }
    $bedRows++;
    $c = explode("\t", $line);
    $ok = count($c) === 9
        && ctype_digit($c[1]) && ctype_digit($c[2]) && (int) $c[1] < (int) $c[2]
        && ctype_digit($c[4]) && (int) $c[4] <= 1000 && in_array($c[5], ['+', '-', '.'], true)
        // thickStart-thickEnd mark the position: one base inside the interval (3.0.0-trial.3.1).
        && ctype_digit($c[6]) && ctype_digit($c[7]) && (int) $c[7] === (int) $c[6] + 1
        && (int) $c[6] >= (int) $c[1] && (int) $c[7] <= (int) $c[2]
        && preg_match('/^\d{1,3},\d{1,3},\d{1,3}$/', $c[8]) === 1;
    if (!$ok) {
        $bedBad[] = $line;
    }
    $bedColours[$c[8] ?? ''] = true;
}
$expectedRows = 0;
foreach ($origins as $o) {
    $expectedRows += $o['species'] === $species ? 1 : 0;
}
if ($bedStatus !== 0) {
    echo "FAIL  the origin BED export exited with status {$bedStatus}\n";
    $failures++;
} elseif ($bedBad !== [] || $bedRows !== $expectedRows || count($bedColours) !== count($expectedTiers)) {
    echo 'FAIL  the origin BED export is not valid BED9 with one colour per tier: '
       . count($bedBad) . ' bad row(s), ' . $bedRows . ' row(s), ' . count($bedColours) . " colour(s)\n";
    $failures++;
} elseif (preg_match('/^#.*\bConfirmed origins\b/m', $bed) === 1) {
    echo "FAIL  the BED export header still claims Confirmed origins only\n";
    $failures++;
} else {
    printf("ok    the origin BED export is valid BED9, %d rows, one colour for each of %d tiers\n",
           $bedRows, count($expectedTiers));
}

// Export requests are validated: a coordinate format needs a species, and an unknown
// format, species or file is refused rather than answered with some other file.
$exportStatus = static function (array $query) use ($root): string {
    [$out] = php_run('$_GET = ' . var_export($query, true) . ';'
        . 'require ' . var_export($root . '/public/export.php', true) . ';');
    return $out;
};
$refusals = [
    ['format' => 'bed'],
    ['format' => 'nonsense'],
    ['format' => 'bed', 'species' => 'Homo sapiens'],
    ['format' => 'file', 'name' => '../app/Data.php'],
];
$notRefused = [];
foreach ($refusals as $q) {
    if (!str_starts_with($exportStatus($q), 'Bad request')) {
        $notRefused[] = http_build_query($q);
    }
}
// http_response_code() is not observable from a CLI child once it exits, so the 400
// itself is checked in the source: every refusal goes through the one branch.
$exportSrc = read_input($root . '/public/export.php');
if (!preg_match('/if \(!\$req\[\'ok\'\]\) \{\s*http_response_code\(400\);/', $exportSrc)) {
    $notRefused[] = '(export.php no longer sends 400 on a refused request)';
}
if ($notRefused !== []) {
    echo 'FAIL  export.php did not refuse: ' . implode('; ', $notRefused) . "\n";
    $failures++;
} else {
    echo "ok    export.php refuses bad requests with 400\n";
}

// Every registered dataset must be citable. Without this, a dataset renders on
// every origin page as a bare "PMID nnnn (citation not yet in the study table)",
// which is what happened to Foss 2024 when a commit on another branch carried an
// older element step forward and dropped the step that adds them.
$studyPmids = [];
foreach ($readTsv('studies.tsv') as $st) {
    $studyPmids[$st['pmid']] = true;
}
$uncited = [];
foreach ($readTsv('../../reference/datasets.tsv') as $d) {
    if (($d['study_pmid'] ?? '') !== '' && !isset($studyPmids[$d['study_pmid']])) {
        $uncited[$d['dataset_id']] = $d['study_pmid'];
    }
}
if ($uncited !== []) {
    $parts = [];
    foreach ($uncited as $id => $pmid) {
        $parts[] = $id . ' (PMID ' . $pmid . ')';
    }
    echo 'FAIL  registered dataset(s) with no citation in studies.tsv: '
       . implode(', ', $parts) . "\n";
    $failures++;
} else {
    echo "ok    every registered dataset has a citation record\n";
}

// Repeated builds have appended to studies.tsv before now.
$seen = [];
$dupes = 0;
foreach ($readTsv('studies.tsv') as $st) {
    if (isset($seen[$st['pmid']])) {
        $dupes++;
    }
    $seen[$st['pmid']] = true;
}
if ($dupes > 0) {
    echo "FAIL  studies.tsv has {$dupes} duplicate PMID row(s)\n";
    $failures++;
} else {
    echo "ok    studies.tsv has no duplicate PMIDs\n";
}

// ---------------------------------------------------------------------------
// Origin-page sentences. Every fixed sentence on an origin page is a claim with a
// precondition, and the 30 Nov 2026 review found five printed where the precondition
// did not hold (S. pombe pages saying "nothing has looked here" under a Confirmed
// badge, new sites "carried forward from v2", "lies inside" for a fragment that only
// overlaps). Every origin page is rendered here and each sentence is checked against
// the record it describes.
require_once $root . '/public/app/bootstrap.php';
$capPy = preg_match('/^SITE_IMPRECISION_CAP_BP\s*=\s*(\d+)/m',
    read_input($root . '/bin/oridb/support.py'), $m) === 1 ? (int) $m[1] : -1;
if ($capPy !== ORIDB_SITE_IMPRECISION_CAP_BP) {
    echo "FAIL  the site-imprecision cap differs: bin/oridb/support.py {$capPy}, explain.php "
       . ORIDB_SITE_IMPRECISION_CAP_BP . "\n";
    $failures++;
}
$limitBad = 0;
foreach ($matrixRows as $mr) {
    $d = dataset_by_id($mr['dataset_id']);
    $o = Data::origin($mr['accession']);
    if ($d === null || $o === null || $mr['distance_bp'] === '') {
        continue;
    }
    // A call that built the site supports it by construction (Phase 10): an Ok-seq
    // peak joins an MCM locus whose interval it reaches, not by distance to the position.
    if ($mr['supported'] === 'yes' && $mr['counts_towards_tier'] === 'yes'
        && in_array($o['origin_basis'] ?? '', ['mcm_locus', 'okseq_only'], true)) {
        continue;
    }
    $within = (int) $mr['distance_bp'] <= support_limit($d, $o);
    if (($mr['supported'] === 'yes' || $mr['held_by'] !== '') !== $within) {
        $limitBad++;
    }
}
if ($limitBad > 0) {
    echo "FAIL  {$limitBad} matrix row(s) disagree with the limit the pages print\n";
    $failures++;
} else {
    echo "ok    every printed limit agrees with the matrix (supported or held = within the limit)\n";
}

$renderOrigin = static function (string $id) use ($root): string {
    $_GET = ['id' => $id];
    ob_start();
    include $root . '/public/origin.php';
    return (string) ob_get_clean();
};
$plain = static fn (string $html): string => trim((string) preg_replace('/\s+/u', ' ',
    html_entity_decode(strip_tags((string) preg_replace('#<(script|style)\b.*?</\1>#s', '', $html)), ENT_QUOTES, 'UTF-8')));
$violations = [];
$checked = 0;
foreach (Data::origins() as $o) {
    $acc = $o['accession'];
    $html = $renderOrigin($acc);
    $t = $plain($html);
    $checked++;
    $ev = Data::evidenceFor($acc);
    $sup = Data::supportFor($acc);
    $neg = Data::negativeAssaysFor($o);
    $pos = array_filter($ev, static fn (array $e): bool => !Data::isNegativeAssay($e));
    $ars = array_filter($pos, static fn (array $e): bool => !str_contains($e['method'], '2D gel'));
    $gel = count($pos) - count($ars);
    $counted = array_filter($sup, static fn (array $r): bool => $r['counts_towards_tier'] === 'yes');
    $k = count(array_filter($counted, static fn (array $r): bool => $r['supported'] === 'yes'));
    $firingYes = array_filter($counted, static fn (array $r): bool => $r['measures'] === 'firing' && $r['supported'] === 'yes');
    $orcYes = array_filter($sup, static fn (array $r): bool => $r['measures'] === 'orc-without-mcm' && $r['supported'] === 'yes');
    $isNew = $o['legacy_id'] === '';
    $scoredSp = Data::speciesIsScored($o['species']);
    $flagsO = array_values(array_filter(explode(';', (string) ($o['flags'] ?? ''))));
    $isV2 = $o['status'] === 'v2 record: not supported by v3 data';
    // Phase 12 page structure: the panels present, in the order they are printed.
    preg_match_all('/<section class="panel" id="([a-z0-9]+)"/', $html, $pm);
    $panelsSeen = $pm[1];
    $fixed = $isV2 ? ['v2', 'evidence', 'activity', 'genome', 'elements', 'ids']
        : ['evidence', 'activity', 'genome', 'elements', 'v2', 'ids'];
    preg_match_all('/<li><a href="#([a-z0-9]+)"><span class="n" aria-hidden="true">(\d+)<\/span>/', $html, $nm);
    preg_match_all('/<h2 id="([a-z0-9]+)-h"><span class="n" aria-hidden="true">(\d+)<\/span>/', $html, $hm);
    // The badge row, as text, against the tier, qualifier and flag columns.
    preg_match('/<ul class="badges"[^>]*>(.*?)<\/ul>/s', $html, $bm);
    preg_match_all('/<li class="[^"]*">(.*?)<\/li>/s', $bm[1] ?? '', $bl);
    $badgeText = array_map(static fn (string $x): string => trim(html_entity_decode(strip_tags($x), ENT_QUOTES, 'UTF-8')), $bl[1]);
    $wantBadges = array_merge([$o['status']], ($o['confirmed_qualifier'] ?? '') !== '' ? [$o['confirmed_qualifier']] : [],
        array_values(array_intersect(['contested', 'weak assay only', 'needs-curation'], $flagsO)),
        ($o['ars_negative'] ?? 'no') === 'yes' ? ['ARS-negative'] : []);
    // Every tip button opens a popover that exists exactly once.
    preg_match_all('/popovertarget="([^"]+)"/', $html, $tm);
    $tipsOk = true;
    foreach (array_unique($tm[1]) as $tid) {
        if (substr_count($html, 'id="' . $tid . '"') !== 1 || !str_contains($html, '<span popover id="' . $tid . '"')) {
            $tipsOk = false;
        }
    }
    preg_match('/<aside class="caveats[^"]*"[^>]*>(.*?)<\/aside>/s', $html, $cm);
    $cav = $plain($cm[1] ?? '');
    $verdict = preg_match('/<p class="verdict">(.*?)<\/p>/s', $html, $vm) === 1 ? $plain($vm[1]) : '';
    $gelGroups = count(array_unique(array_map(static fn (array $e): string => $e['start'] . '-' . $e['end'] . $e['detail'], array_filter($pos,
        static fn (array $e): bool => str_contains($e['method'], '2D gel')))));
    $rules = [
        'says "New in OriDB v3" only for an origin with no v2 record'
            => str_contains($t, 'New in OriDB v3') === $isNew,
        'never says "nothing has looked here"' => !str_contains($t, 'nothing has looked here'),
        'says "not yet been scored" only for an unscored species'
            => !str_contains($t, 'not yet been scored') || !$scoredSp,
        'says "Not assessed:" only on a Not assessed page'
            => !str_contains($t, 'Not assessed:') || $o['status'] === 'Not assessed',
        'has exactly one h1' => substr_count($html, '<h1') === 1,
        'prints its panels in the fixed order, numbered 1..n in the index and the headings'
            => $panelsSeen === array_values(array_intersect($fixed, $panelsSeen))
                && $nm[1] === $panelsSeen && $hm[1] === $panelsSeen
                && array_map('intval', $nm[2]) === range(1, count($panelsSeen))
                && array_map('intval', $hm[2]) === range(1, count($panelsSeen)),
        'always has Evidence, Genome view where served, and Identifiers panels'
            => in_array('evidence', $panelsSeen, true) && in_array('ids', $panelsSeen, true),
        'badge row equals the tier, qualifier and flag columns' => $badgeText === $wantBadges,
        'every tip button opens a popover that exists exactly once' => $tipsOk,
        'no title attribute carries content (hover-only)' => preg_match('/<(?!title)[a-z][^>]*\stitle="/i',
            (string) preg_replace('#<svg\b.*?</svg>#s', '', $html)) !== 1,
        'verdict leads with the tier evidence: Confirmed counts its gels and ARS assays'
            => $o['status'] !== 'Confirmed'
                || ((count($ars) === 0 || str_contains($verdict, count($ars) . ' positive ARS assay'))
                    && ($gel === 0 || str_contains($verdict, 'Confirmed by ' . $gel . ' 2D gel'))),
        'verdict names a Likely origin\'s MCM call and Ok-seq peak'
            => $o['status'] !== 'Likely' || (str_contains($verdict, 'MCM call') && str_contains($verdict, 'Ok-seq peak')),
        'verdict says a Dubious origin rests on one call set' => $o['status'] !== 'Dubious' || str_contains($verdict, 'One call set only'),
        'verdict says a v2 record keeps no v3 support' => !$isV2 || str_contains($verdict, 'OriDB v2 listed an origin here'),
        'groups identical 2D-gel records into one row each'
            => $gel <= 1 || substr_count($html, '<th scope="row"><button type="button" class="term" popovertarget="tip-gel"') === $gelGroups,
        'a plasmid-only Confirmed origin prints the plasmid caveat, visible'
            => ($o['confirmed_qualifier'] ?? '') !== 'plasmid assay only' || str_contains($cav, 'Plasmid assay only.'),
        'a contested origin prints the contested caveat, visible'
            => !in_array('contested', $flagsO, true) || str_contains($cav, 'Contested. The same'),
        'a weak-assay-only origin prints the weak caveat, visible'
            => !in_array('weak assay only', $flagsO, true) || str_contains($cav, 'Weak assay only.'),
        'an ARS-negative origin prints the flag or the contested caveat, visible'
            => ($o['ars_negative'] ?? 'no') !== 'yes' || str_contains($cav, 'ARS-negative.') || str_contains($cav, 'Contested.'),
        'a needs-curation origin prints the caveat, visible'
            => !in_array('needs-curation', $flagsO, true) || str_contains($cav, 'Needs curation.'),
        'a Dubious origin prints the calibration note, visible'
            => $o['status'] !== 'Dubious' || str_contains($cav, 'Dubious describes the evidence, not the origin.'),
        'no caveat box is folded' => preg_match('/<details[^>]*>(?:(?!<\/details>).)*class="caveats/s', $html) !== 1,
        'says "a fragment overlapping part" only where a negative fragment covers part'
            => !str_contains($t, 'overlapping part of this origin failed') || array_filter($neg, static fn ($n) => !$n['spans']) !== [],
        'says "spans the whole origin" only where a negative fragment spans it'
            => !str_contains($t, 'spans the whole origin') || array_filter($neg, static fn ($n) => $n['spans']) !== [],
        'never says a fragment the origin "lies inside"' => !str_contains($t, 'lies inside a fragment'),
        'prints the ORC-without-MCM caution exactly where a footprint is within the limit'
            => str_contains($t, 'ORC footprint without MCM') === ($orcYes !== []),
        'never shows the ORC non-origin set as supporting' => !str_contains($t, 'ORC footprints annotated as non-origins'),
        'gives the ARS-assay caveat only on a Confirmed page resting on ARS assays alone'
            => !str_contains($t, 'acted as an origin on a plasmid') || ($o['status'] === 'Confirmed' && $gel === 0 && $ars !== []),
        'says no assay is recorded only where none is'
            => !str_contains($t, 'No ARS (plasmid) assay or 2D gel is recorded') || $ev === [],
        'omits Activity and timing exactly where no value is assigned (D7)'
            => in_array('activity', $panelsSeen, true)
                === (($o['okseq_activity_oem'] ?? '') !== '' || ($o['median_replication_time_composite_min'] ?? '') !== ''),
        'says "none assigned" for activity only where a value is empty'
            => !str_contains($t, 'none assigned') || ($o['okseq_activity_oem'] ?? '') === ''
                || ($o['median_replication_time_composite_min'] ?? '') === '',
        'shows an element section exactly where element records lie within the origin (D7)'
            => str_contains($html, 'id="elements"') === (Data::elementsFor($acc) !== []),
        'shows the OriDB v2 panel exactly where a v2 record exists or links here'
            => in_array('v2', $panelsSeen, true) === (!$isNew || Data::v2AssociationsFor($acc) !== []),
        'shows the v2 status of its own v2 record (R015)'
            => $isNew || ($o['v2_status'] ?? '') === '' || preg_match('/Status in OriDB v2 ?' . preg_quote($o['v2_status'], '/') . '/', $t) === 1,
        'shows the neighbours card (R038)' => str_contains($t, $isV2 ? 'Nearest v3 origins' : 'Neighbours'),
        'every UCSC link that promises the hub carries hubUrl'
            => preg_match_all('/<a href="([^"]*)">UCSC (?:Genome Browser )?with the OriDB (?:data )?hub/', $html, $mm) === 0
                || array_filter($mm[1], static fn (string $u): bool => !str_contains($u, 'hubUrl=')) === [],
        'no "from N assay records" count stands in for the reason' => preg_match('/from \d+ assay record/', $t) !== 1,
        'no "top N%" rank wording' => preg_match('/top \d+%/', $t) !== 1,
        'no range-percentage motif score' => preg_match('/\d+%, \d+ bp,/', $t) !== 1,
        'no literal NULL' => preg_match('/\bNULL\b/', $t) !== 1,
    ];
    foreach ($rules as $rule => $holds) {
        if (!$holds) {
            $violations[$rule][] = $acc;
        }
    }
}
if ($violations !== []) {
    foreach ($violations as $rule => $accs) {
        echo 'FAIL  origin page ' . $rule . ': ' . count($accs) . ' page(s), e.g. '
           . implode(', ', array_slice($accs, 0, 3)) . "\n";
    }
    $failures += count($violations);
} else {
    echo "ok    {$checked} origin page(s): every fixed sentence prints only where it is true\n";
}

// Every tip links to its entry in the Guide, which owns the definition: each anchor a tip
// names must exist there, once.
[$guideHtml] = render_page($root . '/public/guide.php', []);
$missingAnchors = [];
foreach (term_definitions() as $key => [$termTitle, $def, $anchor]) {
    if (substr_count($guideHtml, 'id="' . $anchor . '"') !== 1) {
        $missingAnchors[] = "{$key} -> guide.php#{$anchor}";
    }
}
if ($missingAnchors !== []) {
    $failures++;
    echo 'FAIL  tips link to Guide anchors that do not exist once: ' . implode(', ', $missingAnchors) . "\n";
} else {
    echo 'ok    ' . count(term_definitions()) . " tip(s), each linked to one Guide entry\n";
}

// The origin-page panel draws OriDB's own elements by default. jbrowse.json is
// generated from the hub by bin/build_jbrowse.php; a regeneration that lost the
// element track from the sacCer3 defaults would leave the panel without it.
$jb = json_decode(read_input($root . '/public/assets/jbrowse.json'), true);
$elementDefault = null;
foreach ($jb['tracks']['sacCer3'] ?? [] as $t) {
    $uri = $t['adapter']['bigBedLocation']['uri'] ?? '';
    if (str_ends_with($uri, 'oridb_v3/elements.bb')
        && in_array($t['trackId'] ?? '', $jb['defaults']['sacCer3'] ?? [], true)) {
        $elementDefault = $t['trackId'];
        break;
    }
}
if ($elementDefault === null) {
    $failures++;
    echo "FAIL  jbrowse.json has no sacCer3 default track reading oridb_v3/elements.bb\n";
} else {
    echo "ok    the sacCer3 panel draws OriDB's elements by default ({$elementDefault})\n";
}

// The hub's copy of OriDB's own tracks must come from this release's tables: its
// dataset.json records the md5 of every table it read (code review P6). Checked
// only where a checkout of the hub sits beside this repository, as it does on the
// maintainer's machine; CI has none, and says so rather than passing silently.
$hubDataset = dirname($root) . '/oridb-data-hub/sacCer3/oridb_v3/dataset.json';
if (getenv('ORIDB_SKIP_HUB_CHECK') === '1') {
    // bin/build_all.sh: the hub's tracks are rebuilt FROM this release afterwards, by
    // bin/release.sh, whose build_datahub.php step enforces the same equality.
    echo "skip  inside the data build: the hub is rebuilt from this release by bin/release.sh\n";
} elseif (!is_dir(dirname($root) . '/oridb-data-hub')) {
    echo "skip  no ../oridb-data-hub checkout: hub track tables not compared with the release\n";
} else {
    $hub = json_decode(read_input($hubDataset), true);
    $stale = [];
    $tables = $hub['source']['tables'] ?? [];
    if ($tables === []) {
        $stale[] = '(dataset.json records no source tables)';
    }
    foreach ($tables as $name => $meta) {
        $want = $rel['files'][$name]['md5'] ?? '(not in release.json)';
        if (($meta['md5'] ?? '') !== $want) {
            $stale[] = "{$name} hub {$meta['md5']} release {$want}";
        }
    }
    if ($stale !== []) {
        $failures++;
        echo 'FAIL  the hub\'s OriDB tracks were built from other tables: ' . implode('; ', $stale) . "\n";
    } else {
        printf("ok    the hub's OriDB tracks were built from this release's %d table(s)\n", count($tables));
    }
}

// Tombstones (code review P4, R059): every withdrawn accession answers 410 Gone with its
// reason, links to the site it was merged into, and is listed on the release notes; the
// API answers 410 as well. A retired accession must not also be a current origin.
$retiredRows = array_map(static fn (string $l): array => explode("\t", $l),
    array_slice(explode("\n", rtrim(read_input($root . '/public/data/retired.tsv'), "\n")), 1));
$tomb = [];
[$notes] = render_page($root . '/public/release-notes.php', []);
foreach ($retiredRows as [$acc, $in, $reason, $merged]) {
    [$out] = php_run('$_GET = ["id" => ' . var_export($acc, true) . '];'
        . 'register_shutdown_function(function () { echo "\nHTTP_STATUS:" . http_response_code(); });'
        . 'require ' . var_export($root . '/public/origin.php', true) . ';');
    // D5 (10 Dec 2026): a merged accession redirects (301) to the origin holding its
    // records, which prints a notice; a plain withdrawal answers 410.
    $want = $merged !== '' ? '301' : '410';
    if (!str_contains($out, 'HTTP_STATUS:' . $want)) {
        $tomb[] = "{$acc} does not answer {$want}";
    }
    if (!str_contains($out, htmlspecialchars($reason, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'))) {
        $tomb[] = "{$acc} does not print its reason";
    }
    if ($merged !== '' && !str_contains($out, 'origin.php?id=' . $merged . '&amp;from=' . $acc)) {
        $tomb[] = "{$acc} does not redirect to {$merged}";
    }
    if ($merged !== '') {
        [$target] = render_page($root . '/public/origin.php', ['id' => $merged, 'from' => $acc]);
        if (!str_contains($target, 'class="redirnote"') || !str_contains($target, 'You followed ' . $acc)) {
            $tomb[] = "{$merged} does not say that {$acc} was merged into it";
        }
    }
    if (!str_contains($notes, 'origin.php?id=' . $acc)) {
        $tomb[] = "release notes do not link {$acc}";
    }
    [$api] = php_run('$_GET = ["id" => ' . var_export($acc, true) . '];'
        . 'register_shutdown_function(function () { echo "\nHTTP_STATUS:" . http_response_code(); });'
        . 'require ' . var_export($root . '/public/api/origin.php', true) . ';');
    if (!str_contains($api, 'HTTP_STATUS:410')) {
        $tomb[] = "api/origin.php for {$acc} does not answer 410";
    }
}
[$unknown] = php_run('$_GET = ["id" => "ODB-SC-9999"];'
    . 'register_shutdown_function(function () { echo "\nHTTP_STATUS:" . http_response_code(); });'
    . 'require ' . var_export($root . '/public/origin.php', true) . ';');
if (!str_contains($unknown, 'HTTP_STATUS:404')) {
    $tomb[] = 'an accession never issued does not answer 404';
}
if ($retiredRows === []) {
    $tomb[] = 'retired.tsv is empty';
}
if ($tomb !== []) {
    $failures++;
    echo 'FAIL  tombstones: ' . implode('; ', $tomb) . "\n";
} else {
    echo 'ok    ' . count($retiredRows) . " withdrawn accession(s): merged ones redirect with a notice, the rest answer 410, all with their reason, and are listed\n";
}

// Generated prose (code review D1, D2): the pages print the tier definitions, the tier
// rule, the support rule and the value-assignment rule from release.json, not from text
// of their own. Each is looked for, as rendered, on the page that states it.
$plain = static fn (string $html): string => trim((string) preg_replace('/\s+/', ' ',
    html_entity_decode(strip_tags($html), ENT_QUOTES | ENT_HTML5, 'UTF-8')));
$ruleText = static fn (string $t): string => trim((string) preg_replace('/\s+/', ' ',
    preg_replace(['/\[([^\]]+)\]\([^)]+\)/', '/\*\*([^*]+)\*\*/', '/\*([^*]+)\*/'], ['$1', '$1', '$1'], $t)));
$prose = [];
[$guide] = render_page($root . '/public/guide.php', []);
[$index] = render_page($root . '/public/index.php', []);
[$methods] = render_page($root . '/public/methods.php', []);
foreach ($rel['tiers']['definitions'] as $tier => $def) {
    foreach (['guide.php' => $guide, 'index.php' => $index] as $page => $html) {
        if (!str_contains($plain($html), $ruleText($def))) {
            $prose[] = "{$page} does not print the release's definition of {$tier}";
        }
    }
}
foreach ($rel['tiers']['steps'] as $i => $step) {
    if (!str_contains($plain($methods), $ruleText($step))) {
        $prose[] = 'methods.php does not print step ' . ($i + 1) . ' of the tier rule';
    }
}
foreach (['limit', 'one_call_one_origin', 'anchors'] as $k) {
    if (!str_contains($plain($methods), $ruleText($rel['support_rule'][$k]))) {
        $prose[] = "methods.php does not print the support rule ({$k})";
    }
}
if (!str_contains($plain($methods), $ruleText($rel['per_origin_values']['assignment_rule']['summary']))) {
    $prose[] = 'methods.php does not print the value-assignment rule';
}
foreach ($rel['data_sources'] as $src) {
    if (!str_contains($methods, htmlspecialchars((string) $src['source'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'))) {
        $prose[] = "methods.php does not list the data source {$src['source']}";
        break;
    }
}
if ($prose !== []) {
    $failures++;
    echo 'FAIL  generated prose: ' . implode('; ', $prose) . "\n";
} else {
    echo "ok    pages print the tier definitions, tier rule, support rule, value rule and data sources from release.json\n";
}

// A trial release is not indexed: every page carries robots noindex, so the static
// mirror on GitHub Pages carries it too (code review T9). Checked on one page and on
// the 404 page, which share the header.
if (str_contains((string) $rel['release'], 'trial')) {
    $noindex = [];
    foreach (['index.php', '404.php', 'origin.php'] as $p) {
        [$out] = render_page($root . '/public/' . $p, $p === 'origin.php' ? ['id' => 'ODB-SC-0001'] : []);
        if (preg_match('/<meta name="robots" content="noindex/', $out) !== 1) {
            $noindex[] = $p;
        }
    }
    if ($noindex !== []) {
        $failures++;
        echo 'FAIL  a trial release must not be indexed; no robots noindex on ' . implode(', ', $noindex) . "\n";
    } else {
        echo "ok    trial release: pages carry robots noindex\n";
    }
}

printf("\n%d case(s) failed.\n", $failures);
exit($failures === 0 ? 0 : 1);

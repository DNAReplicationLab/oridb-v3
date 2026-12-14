<?php
declare(strict_types=1);

/**
 * Render the trial site to flat HTML in build/static/.
 *
 * Purpose: a no-PHP preview that can be served from GitHub Pages while the
 * PHP site is being reviewed. The HTML is produced by the SAME templates that
 * run on the server, so the preview cannot drift from the live site.
 *
 *     php bin/build_static.php
 */

$root = dirname(__DIR__);
require_once $root . '/public/app/bootstrap.php';

$out = $root . '/build/static';
if (!is_dir($out)) {
    mkdir($out, 0o755, true);
}

/** Map a dynamic URL onto a flat filename. */
function static_name(string $page, array $query): string
{
    $query = array_filter($query, static fn ($v): bool => (string) $v !== '');
    if ($query === []) {
        return $page === 'index.php' ? 'index.html' : basename($page, '.php') . '.html';
    }
    $bits = [];
    foreach ($query as $k => $v) {
        $bits[] = preg_replace('/[^A-Za-z0-9]+/', '-', (string) $v);
    }

    return basename($page, '.php') . '-' . trim(strtolower(implode('-', $bits)), '-') . '.html';
}

/**
 * Render one page in an isolated process and return its output; stop the build if
 * the page is missing or its process does not exit 0.
 *
 * This once shelled out to a bare `php` and ignored the exit status, so with no php
 * on PATH every page of the mirror was the shell's "php: not found", and a page that
 * threw was written out as its stack trace, both with exit 0 (code review T3). The
 * child is now this interpreter (PHP_BINARY), started without a shell, and stderr is
 * still folded into the output as before so a page renders byte for byte as it did.
 */
function render(string $root, string $page, array $query): string
{
    $script = $root . '/public/' . $page;
    if (!is_file($script)) {
        fwrite(STDERR, "build_static: no such page: public/{$page}\n");
        exit(1);
    }
    if (PHP_BINARY === '' || !is_executable(PHP_BINARY)) {
        fwrite(STDERR, "build_static: cannot find the PHP interpreter running this script (PHP_BINARY)\n");
        exit(1);
    }
    $code = '$_GET = ' . var_export($query, true) . ';'
        . '$_SERVER["REQUEST_METHOD"]="GET";'
        . 'define("ORIDB_STATIC", true);'
        . 'define("ORIDB_CURRENT_PAGE", ' . var_export(basename($page), true) . ');'
        . 'require ' . var_export($script, true) . ';';
    $proc = proc_open([PHP_BINARY, '-r', $code],
                      [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['redirect', 1]], $pipes);
    if (!is_resource($proc)) {
        fwrite(STDERR, 'build_static: could not start ' . PHP_BINARY . "\n");
        exit(1);
    }
    fclose($pipes[0]);
    $html = (string) stream_get_contents($pipes[1]);
    fclose($pipes[1]);
    $status = proc_close($proc);
    if ($status !== 0) {
        $label = $page . ($query ? '?' . http_build_query($query) : '');
        fwrite(STDERR, "build_static: {$label} exited with status {$status}:\n"
            . implode("\n", array_slice(explode("\n", trim($html)), 0, 5)) . "\n");
        exit(1);
    }

    return $html;
}

$targets = [
    ['index.php', []],
    ['about.php', []],
    ['guide.php', []],
    ['methods.php', []],
    ['release-notes.php', []],
    ['development.php', []],
    ['downloads.php', []],
    ['cite.php', []],
    ['datahub.php', []],
    ['studies.php', []],
    ['search.php', []],
    ['browse.php', []],
];

foreach (Data::speciesList() as $species) {
    $n = count(Data::query(species: $species));
    $pages = (int) ceil($n / 100);
    for ($p = 1; $p <= $pages; $p++) {
        $targets[] = ['browse.php', ['species' => $species, 'page' => $p]];
    }
}
foreach (Data::origins() as $o) {
    $targets[] = ['origin.php', ['id' => $o['accession']]];
}
// A withdrawn accession keeps a page: the live site answers 410 Gone with the reason,
// and the mirror, which cannot send a status, serves the same tombstone.
foreach (Data::retiredAll() as $r) {
    $targets[] = ['origin.php', ['id' => $r['accession']]];
    // A merged accession redirects to its origin with a notice (D5): the mirror cannot
    // send a 301, so the accession's page refreshes to a copy of the target that
    // carries the notice.
    if (($r['merged_into'] ?? '') !== '' && Data::origin($r['merged_into']) !== null) {
        $targets[] = ['origin.php', ['id' => $r['merged_into'], 'from' => $r['accession']]];
    }
}

// Dynamic endpoints with no PHP in a static mirror: alias them to pre-rendered files.
$map = [];
foreach (Data::origins() as $o) {
    $map['api/origin.php?id=' . $o['accession']] = 'api/origin-' . $o['accession'] . '.json';
    $map['api/v1/origin.php?id=' . $o['accession']] = 'api/v1/origin-' . $o['accession'] . '.json';
}
// Every export the Downloads page offers, declared once and used twice: to alias the
// link and to write the file. The file name comes from export_request(), the same
// function export.php names its downloads with, so the mirror and the live site
// cannot name a file differently.
$queries = [];
foreach (Data::speciesList() as $species) {
    foreach (['accession', 'legacy', 'both'] as $names) {
        $queries[] = $names === 'accession'
            ? ['format' => 'bed', 'species' => $species]
            : ['format' => 'bed', 'species' => $species, 'names' => $names];
    }
    if (Data::speciesHasElements($species)) {
        $queries[] = ['format' => 'elements', 'species' => $species];
    }
    $queries[] = ['format' => 'tsv', 'species' => $species];
    $queries[] = ['format' => 'json', 'species' => $species];
    // The one-tier downloads Downloads and Browse link to.
    foreach (array_keys(Data::tierCounts($species)) as $tier) {
        $queries[] = ['format' => 'tsv', 'species' => $species, 'tier' => $tier];
        $queries[] = ['format' => 'bed', 'species' => $species, 'tier' => $tier];
    }
}
$queries[] = ['format' => 'matrix'];
$queries[] = ['format' => 'ars_negative'];
$queries[] = ['format' => 'tsv'];
$queries[] = ['format' => 'json'];
foreach (release_file_names() as $file) {
    $queries[] = ['format' => 'file', 'name' => $file];
}
$queries[] = ['format' => 'archive'];
$exports = [];
foreach ($queries as $query) {
    $req = export_request($query);
    if (!$req['ok']) {
        fwrite(STDERR, 'export refused: ' . http_build_query($query) . ': ' . $req['error'] . "\n");
        exit(1);
    }
    $exports[$req['filename']] = $query;
}
foreach ($exports as $file => $query) {
    $map['export.php?' . http_build_query($query)] = $file;
}

foreach ($targets as [$page, $query]) {
    $map[$page . '?' . http_build_query(array_filter($query, static fn ($v): bool => (string) $v !== ''))]
        = static_name($page, $query);
}

$written = 0;
foreach ($targets as [$page, $query]) {
    $html = render($root, $page, $query);

    // Rewrite internal links onto the flat filenames.
    // A fragment is carried across unchanged: pages link to named sections of each
    // other, and dropping the #anchor would silently land the reader at the top.
    $html = preg_replace_callback(
        '/(href=")([a-z0-9_\/-]+\.php)(\?[^"#]*)?(#[^"]*)?(")/i',
        static function (array $m) use ($map): string {
            $query = [];
            if (($m[3] ?? '') !== '') {
                parse_str(html_entity_decode(ltrim($m[3], '?'), ENT_QUOTES, 'UTF-8'), $query);
            }
            $query = array_filter($query, static fn ($v): bool => (string) $v !== '');
            $key = $m[2] . '?' . http_build_query($query);
            $file = $map[$key] ?? static_name($m[2], $query);

            return $m[1] . $file . ($m[4] ?? '') . $m[5];
        },
        $html
    );

    // The refresh of a merged accession's page names a dynamic URL too.
    $html = preg_replace_callback(
        '/(<meta http-equiv="refresh" content="0; url=)([a-z0-9_\/-]+\.php)(\?[^"#]*)?(")/i',
        static function (array $m) use ($map): string {
            $query = [];
            if (($m[3] ?? '') !== '') {
                parse_str(html_entity_decode(ltrim($m[3], '?'), ENT_QUOTES, 'UTF-8'), $query);
            }
            $key = $m[2] . '?' . http_build_query($query);

            return $m[1] . ($map[$key] ?? static_name($m[2], $query)) . $m[4];
        },
        $html
    );

    file_put_contents($out . '/' . static_name($page, $query), $html);
    $written++;
}

// Per-origin JSON, standing in for the live API: version 1, and the unversioned
// records earlier mirrors served.
if (!is_dir($out . '/api/v1')) {
    mkdir($out . '/api/v1', 0o755, true);
}
foreach (Data::origins() as $o) {
    file_put_contents(
        $out . '/api/origin-' . $o['accession'] . '.json',
        render($root, 'api/origin.php', ['id' => $o['accession']])
    );
    file_put_contents(
        $out . '/api/v1/origin-' . $o['accession'] . '.json',
        render($root, 'api/v1/origin.php', ['id' => $o['accession']])
    );
}
file_put_contents($out . '/api/v1/release.json', render($root, 'api/v1/release.php', []));

// Assets and bulk exports.
if (!is_dir($out . '/assets')) {
    mkdir($out . '/assets', 0o755, true);
}
// Recursive: assets/ gained a subdirectory when the browser bundle was vendored,
// and a flat copy() silently left the static build without it.
$copyTree = static function (string $from, string $to) use (&$copyTree): void {
    if (!is_dir($to)) {
        mkdir($to, 0o755, true);
    }
    foreach (glob($from . '/*') ?: [] as $item) {
        $target = $to . '/' . basename($item);
        is_dir($item) ? $copyTree($item, $target) : copy($item, $target);
    }
};
if (!is_dir($root . '/public/assets')) {
    fwrite(STDERR, "build_static: public/assets is missing\n");
    exit(1);
}
$copyTree($root . '/public/assets', $out . '/assets');
foreach ($exports as $file => $query) {
    file_put_contents($out . '/' . $file, render($root, 'export.php', $query));
}
file_put_contents($out . '/.nojekyll', '');

// Every internal link in the mirror must resolve to something written. This is the
// check that would have caught an export listed on a page but never rendered, and a
// page linked from the nav but not in $targets. External links, anchors and mailto
// are not ours to verify.
$missing = [];
foreach (glob($out . '/*.html') ?: [] as $file) {
    preg_match_all('/href="([^"#:]+)(?:#[^"]*)?"/', (string) file_get_contents($file), $m);
    foreach ($m[1] as $href) {
        // Assets carry a ?v=<hash> for cache busting; the file on disk does not.
        $href = explode('?', $href)[0];
        if ($href === '' || str_starts_with($href, '//')) {
            continue;
        }
        if (!file_exists($out . '/' . $href)) {
            $missing[$href][] = basename($file);
        }
    }
}
if ($missing !== []) {
    foreach ($missing as $href => $pages) {
        fwrite(STDERR, "broken link: {$href} (from " . implode(', ', array_unique($pages)) . ")\n");
    }
    fwrite(STDERR, count($missing) . " unresolved internal link target(s)\n");
    exit(1);
}

printf("Wrote %d HTML pages plus %d exports and assets to %s; every internal link resolves\n",
       $written, count($exports), $out);

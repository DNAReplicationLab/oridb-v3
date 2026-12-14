<?php
declare(strict_types=1);

/**
 * OriDB v3.0 trial - bootstrap.
 * No database server, no Composer, no external dependencies: the release is the
 * versioned flat files in ../data, read through the Data facade (app/Data.php) and
 * one of its stores (app/Store.php: the .tsv files, or a SQLite copy of them).
 * Pages call Data, never a file; but a page may
 * still rely on the shape Data returns (every value a string, rows in file order),
 * so a new store is accepted only when it passes the same golden values and page
 * tests as the flat-file one (code review A3).
 */

/**
 * ORIDB_ROOT is the web root. src/ and data/ live INSIDE it, as public/app and
 * public/data, because shared hosts commonly jail PHP to the document root -
 * files above it are not merely unreadable, they do not exist for PHP. Both
 * directories carry a deny-all .htaccess, so they are on disk but not servable.
 */
if (PHP_SAPI !== 'cli' && realpath((string) ($_SERVER['SCRIPT_FILENAME'] ?? '')) === __FILE__) {
    // Reached directly over HTTP: a library, not a page (code review A8).
    http_response_code(404);
    exit;
}
define('ORIDB_ROOT', dirname(__DIR__));
define('ORIDB_APP_DIR', ORIDB_ROOT . '/app');
define('ORIDB_DATA_DIR', ORIDB_ROOT . '/data');

require_once __DIR__ . '/errors.php';
oridb_install_error_handling();
oridb_reject_array_parameters();

require_once __DIR__ . '/Store.php';
require_once __DIR__ . '/Data.php';
require_once __DIR__ . '/explain.php';

/** Escape for HTML output. Every value printed in a template goes through this. */
function h(mixed $s): string
{
    return htmlspecialchars((string) $s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

/** Build an internal URL with a query string. */
function u(string $path, array $query = []): string
{
    return $query === [] ? $path : $path . '?' . http_build_query($query);
}

/** Format an integer coordinate with thousands separators. */
function bp(int|string $n): string
{
    return number_format((int) $n);
}

/**
 * "Saccharomyces cerevisiae" to "S. cerevisiae". Three pages abbreviated species
 * names with their own copy of this, which is two copies too many; a name that is
 * one word is returned unchanged rather than mangled.
 */
function species_abbrev(string $species): string
{
    $parts = explode(' ', $species);
    return count($parts) > 1 ? substr($parts[0], 0, 1) . '. ' . $parts[1] : $species;
}

/**
 * An id for a species section, so a page can be sectioned by species and linked
 * into. Derived from the name, never a fixed list: a third species sections
 * itself.
 */
function species_slug(string $species): string
{
    return 'sp-' . strtolower(preg_replace('/[^A-Za-z0-9]+/', '-', $species) ?? '');
}

function send_404(string $message = 'Not found'): never
{
    http_response_code(404);
    $title = 'Not found';
    require ORIDB_APP_DIR . '/header.php';
    echo '<h1>Not found</h1><p>' . h($message) . '</p>';
    require ORIDB_APP_DIR . '/footer.php';
    exit;
}

/**
 * The tombstone of a withdrawn accession: HTTP 410 Gone, the reason, the release that
 * withdrew it and, where it was merged, a link to the site it was merged into. An
 * accession is never reused, so it resolves to this page for good (code review P4).
 *
 * @param array<string,string> $r a row of retired.tsv
 */
function send_410(array $r): never
{
    http_response_code(410);
    $title = 'Withdrawn: ' . $r['accession'];
    require ORIDB_APP_DIR . '/header.php';
    echo '<div class="tomb" role="region" aria-labelledby="t-h">'
        . '<p class="muted">HTTP 410 Gone &middot; accession withdrawn</p>'
        . '<h1 id="t-h">' . h($r['accession']) . ' has been withdrawn</h1>'
        . '<dl class="glance">'
        . '<div><dt>Withdrawn in</dt><dd>' . h($r['retired_in']) . '</dd></div>';
    if (($r['merged_into'] ?? '') !== '') {
        echo '<div><dt>Merged into</dt><dd><a class="mono" href="' . h(u('origin.php', ['id' => $r['merged_into']]))
            . '">' . h($r['merged_into']) . '</a>, which now holds its records</dd></div>';
    }
    echo '<div class="wide"><dt>Reason</dt><dd>' . h($r['reason']) . '</dd></div></dl>'
        . '<p class="small">This accession is not reused. Every withdrawn accession is listed in the '
        . '<a href="release-notes.php#retired">release notes</a> and in the release file '
        . '<span class="mono">retired.tsv</span>.</p></div>';
    require ORIDB_APP_DIR . '/footer.php';
    exit;
}

/**
 * A merged accession (decision D5 of 10 December 2026): answer 301 with the origin
 * that holds its records, which prints a notice saying why. The body is the same
 * notice as a page, for clients that do not follow redirects, and for the static
 * mirror, which cannot send a status and refreshes to the target instead.
 *
 * @param array<string,string> $r a row of retired.tsv with merged_into set
 */
function send_merged(array $r): never
{
    $target = Data::origin($r['merged_into']);
    $url = u('origin.php', ['id' => $r['merged_into'], 'from' => $r['accession']]);
    http_response_code(301);
    if (!headers_sent()) {
        header('Location: ' . $url);
    }
    $title = $r['accession'] . ' was merged into ' . ($target !== null ? origin_display_name($target) : $r['merged_into']);
    $metaRefresh = $url;
    require ORIDB_APP_DIR . '/header.php';
    $name = $target !== null ? origin_display_name($target) : $r['merged_into'];
    echo '<div class="tomb" role="region" aria-labelledby="t-h">'
        . '<p class="muted">Accession withdrawn &middot; merged</p>'
        . '<h1 id="t-h">' . h($r['accession']) . ' was merged into ' . h($name) . '</h1>'
        . '<p><a class="go" href="' . h($url) . '">Go to ' . h($name)
        . ($name !== $r['merged_into'] ? ' (' . h($r['merged_into']) . ')' : '') . '</a></p>'
        . '<dl class="glance">'
        . '<div><dt>Withdrawn in</dt><dd>' . h($r['retired_in']) . '</dd></div>'
        . '<div><dt>Merged into</dt><dd><a class="mono" href="' . h($url) . '">' . h($r['merged_into']) . '</a>, which holds its records</dd></div>'
        . '<div class="wide"><dt>Reason</dt><dd>' . h($r['reason']) . '</dd></div>'
        . '</dl>'
        . '<p class="small">An accession is never reused. Every withdrawn accession is listed in the '
        . '<a href="release-notes.php#retired">release notes</a> and in the release file <span class="mono">retired.tsv</span>.</p>'
        . '</div>';
    require ORIDB_APP_DIR . '/footer.php';
    exit;
}

/**
 * CSS modifier for a tier chip. The tiers are ordered by how much is known, and
 * the colours follow that order rather than implying good and bad: a site nobody
 * has looked at is not a failed one.
 */
function tier_class(string $tier): string
{
    return [
        'Confirmed' => 'confirmed',
        'Likely' => 'likely',
        'Dubious' => 'dubious',
        'v2 record: not supported by v3 data' => 'v2record',
        'Unsupported' => 'unsupported',
        'Not assessed' => 'unassessed',
    ][$tier] ?? 'unsupported';
}


/** The species a file of coordinates on this assembly belongs to, from release.json. */
function species_of_assembly(string $assembly): ?string
{
    return Data::release()['assemblies'][$assembly]['species'] ?? null;
}

/** "Saccharomyces cerevisiae" to "s-cerevisiae", for file names. */
function species_file_slug(string $species): string
{
    return strtolower((string) preg_replace('/[^A-Za-z0-9]+/', '-', species_abbrev($species)));
}

/**
 * Check an export request and name the file it produces. One function for the
 * live export and the static mirror, so the two cannot name a file differently.
 * Every download is named oridb-<release>-<species>-<content>.<ext>, so the two
 * species' files never overwrite each other in a downloads folder.
 *
 * @param array<string,mixed> $query the export.php query parameters
 * @return array{ok:bool, error?:string, format?:string, species?:?string, names?:string, file?:string, filename?:string}
 */
function export_request(array $query): array
{
    $release = Data::release();
    $stamp = (string) preg_replace('/[^A-Za-z0-9._-]/', '', (string) $release['release']);
    foreach ($query as $k => $v) {
        if (!is_string($v)) {
            return ['ok' => false, 'error' => "Parameter '{$k}' must be a single value."];
        }
    }
    $format = (string) ($query['format'] ?? 'tsv');
    // Every parameter a format takes, and nothing else: a parameter a format does not
    // read is refused, never ignored, so tier=Confirmed cannot quietly return every tier
    // (site review R094).
    $takes = [
        'bed' => ['format', 'species', 'names', 'tier'],
        'elements' => ['format', 'species'],
        'tsv' => ['format', 'species', 'tier'],
        'json' => ['format', 'species', 'tier'],
        'matrix' => ['format'], 'ars_negative' => ['format'], 'refuted' => ['format'],
        'file' => ['format', 'name'],
        'archive' => ['format'],
    ];
    if (!isset($takes[$format])) {
        return ['ok' => false, 'error' => 'Unknown format. Use bed, elements, tsv, json, matrix, ars_negative, '
            . 'file or archive.'];
    }
    $unknown = array_diff(array_keys($query), $takes[$format]);
    if ($unknown !== []) {
        return ['ok' => false, 'error' => "format={$format} takes no parameter '" . implode("', '", $unknown)
            . "'. It takes: " . implode(', ', $takes[$format]) . '.'];
    }
    $species = isset($query['species']) && $query['species'] !== '' ? (string) $query['species'] : null;
    if ($species !== null && !in_array($species, Data::speciesList(), true)) {
        return ['ok' => false, 'error' => 'Unknown species. Use one of: ' . implode(', ', Data::speciesList()) . '.'];
    }
    $tier = isset($query['tier']) && $query['tier'] !== '' ? (string) $query['tier'] : null;
    $tiers = array_keys((array) ($release['tiers']['definitions'] ?? []));
    if ($tier !== null && !in_array($tier, $tiers, true)) {
        return ['ok' => false, 'error' => 'Unknown tier. Use one of: ' . implode(', ', $tiers) . '.'];
    }
    $slug = $species !== null ? species_file_slug($species) : 'all-species';
    // A tier filter is in the file name, so a filtered file is never mistaken for the whole.
    $tierPart = $tier !== null ? '-' . strtolower((string) preg_replace('/[^A-Za-z0-9]+/', '-', $tier)) : '';
    $name = static fn (string $content, string $ext, ?string $sl = null): string
        => 'oridb-' . $stamp . '-' . ($sl ?? $slug) . '-' . $content . '.' . $ext;

    switch ($format) {
        case 'bed':
            // Coordinates on two assemblies cannot share one BED file.
            if ($species === null) {
                return ['ok' => false, 'error' => 'A BED file needs a species: add species=' . rawurlencode(Data::speciesList()[0]) . ' or another.'];
            }
            $names = (string) ($query['names'] ?? 'accession');
            if (!in_array($names, ['accession', 'legacy', 'both'], true)) {
                return ['ok' => false, 'error' => "names must be accession, legacy or both."];
            }
            $content = 'origins' . $tierPart . ($names === 'accession' ? '' : '-' . $names . '-names');

            return ['ok' => true, 'format' => 'bed', 'species' => $species, 'names' => $names, 'tier' => $tier,
                    'filename' => $name($content, 'bed')];
        case 'elements':
            if ($species === null || !Data::speciesHasElements($species)) {
                return ['ok' => false, 'error' => 'Element files need a species that has element records: '
                    . implode(', ', array_filter(Data::speciesList(), [Data::class, 'speciesHasElements'])) . '.'];
            }

            return ['ok' => true, 'format' => 'elements', 'species' => $species,
                    'filename' => $name('elements', 'bed')];
        case 'tsv':
        case 'json':
            return ['ok' => true, 'format' => $format, 'species' => $species, 'tier' => $tier,
                    'filename' => $name('origins' . $tierPart, $format)];
        case 'matrix':
        case 'ars_negative':
        case 'refuted':
            // Served as stored. Both files hold one species in this release; the file
            // name says which, read from the records rather than assumed. 'refuted' is the
            // name this format had until 3.0.0-trial.3.2 (site review R016), still answered
            // so that old links work.
            $format = $format === 'refuted' ? 'ars_negative' : $format;
            $sp = $format === 'matrix' ? matrix_species() : ars_negative_species();
            $content = $format === 'matrix' ? 'evidence-matrix' : 'ars-negative-fragments';

            return ['ok' => true, 'format' => $format, 'species' => null,
                    'filename' => $name($content, 'tsv', $sp !== null ? species_file_slug($sp) : 'all-species')];
        case 'file':
            // Every released table, and the two files that describe them: release.json
            // (checksums, rules, the data dictionary) and the licence (site review R093).
            $file = (string) ($query['name'] ?? '');
            if (!in_array($file, release_file_names(), true)) {
                return ['ok' => false, 'error' => 'name must be one of the release files: '
                    . implode(', ', release_file_names()) . '.'];
            }

            return ['ok' => true, 'format' => 'file', 'file' => $file, 'filename' => 'oridb-' . $stamp . '-' . $file];
        default: // archive
            return ['ok' => true, 'format' => 'archive', 'filename' => 'oridb-' . $stamp . '-release-files.tar'
                . (function_exists('gzencode') ? '.gz' : '')];
    }
}

/**
 * ETag and Last-Modified for an answer that is a function of the release files, the
 * request and the code (exports and the API; code review A10), and a 304 when the
 * client already holds it. The ETag changes when release.json (and so any released
 * table), the script or the shared code changes.
 */
function send_cache_validators(string $script): void
{
    if (PHP_SAPI === 'cli' || headers_sent()) {
        return;
    }
    $stat = static fn (string $f): string => @filemtime($f) . ':' . @filesize($f);
    $etag = 'W/"' . substr(hash('sha256', implode('|', [
        $stat(ORIDB_DATA_DIR . '/release.json'), $stat($script), $stat(ORIDB_APP_DIR . '/bootstrap.php'),
        $stat(ORIDB_APP_DIR . '/Data.php'), $stat(ORIDB_APP_DIR . '/api.php'), http_build_query($_GET),
    ])), 0, 32) . '"';
    header('ETag: ' . $etag);
    header('Last-Modified: ' . gmdate('D, d M Y H:i:s', (int) @filemtime(ORIDB_DATA_DIR . '/release.json')) . ' GMT');
    header('Cache-Control: no-cache');
    $match = (string) ($_SERVER['HTTP_IF_NONE_MATCH'] ?? '');
    if ($match !== '' && in_array($etag, array_map('trim', explode(',', $match)), true)) {
        http_response_code(304);
        exit;
    }
}

/**
 * The files a reader can download as released: every table named in release.json,
 * then release.json and LICENSE.
 *
 * @return list<string>
 */
function release_file_names(): array
{
    return array_merge(array_keys((array) Data::release()['files']), ['release.json', 'LICENSE']);
}

/** The single species of the evidence matrix, or null if it holds several. */
function matrix_species(): ?string
{
    static $species = false;
    if ($species === false) {
        // The species of the origins the matrix rows name, read without loading either table.
        $inMatrix = [];
        foreach (Data::each('evidence_matrix', ['accession']) as $r) {
            $inMatrix[$r['accession']] = true;
        }
        $seen = [];
        foreach (Data::each('origins', ['accession', 'species']) as $o) {
            if (isset($inMatrix[$o['accession']])) {
                $seen[$o['species']] = true;
            }
        }
        $species = count($seen) === 1 ? (string) array_key_first($seen) : null;
    }

    return $species;
}

/** The single species of the ARS-negative fragment file, or null if it holds several. */
function ars_negative_species(): ?string
{
    $seen = [];
    foreach (Data::groupCount('ars_negative_fragments', ['assembly']) as $g) {
        $seen[(string) species_of_assembly((string) $g['assembly'])] = true;
    }

    return count($seen) === 1 ? ((string) array_key_first($seen) ?: null) : null;
}

/**
 * A link to Browse, filtered by species and optionally tier. The static mirror has
 * one set of pages per species and no filtered views, so there a tier link falls
 * back to the species' first page rather than to a page that was never written.
 */
function browse_url(string $species, string $tier = ''): string
{
    if (defined('ORIDB_STATIC')) {
        return u('browse.php', ['species' => $species, 'page' => 1]);
    }

    return u('browse.php', $tier === '' ? ['species' => $species] : ['species' => $species, 'tier' => $tier]);
}

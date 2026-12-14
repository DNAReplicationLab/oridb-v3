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
    $species = isset($query['species']) && $query['species'] !== '' ? (string) $query['species'] : null;
    if ($species !== null && !in_array($species, Data::speciesList(), true)) {
        return ['ok' => false, 'error' => 'Unknown species. Use one of: ' . implode(', ', Data::speciesList()) . '.'];
    }
    $slug = $species !== null ? species_file_slug($species) : 'all-species';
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
            $content = 'origins' . ($names === 'accession' ? '' : '-' . $names . '-names');

            return ['ok' => true, 'format' => 'bed', 'species' => $species, 'names' => $names,
                    'filename' => $name($content, 'bed')];
        case 'elements':
            if ($species === null || !Data::speciesHasElements($species)) {
                return ['ok' => false, 'error' => 'Element files need a species that has element records: '
                    . implode(', ', array_filter(Data::speciesList(), [Data::class, 'speciesHasElements'])) . '.'];
            }

            return ['ok' => true, 'format' => 'elements', 'species' => $species,
                    'filename' => $name('elements', 'bed')];
        case 'tsv':
            return ['ok' => true, 'format' => 'tsv', 'species' => $species, 'filename' => $name('origins', 'tsv')];
        case 'json':
            return ['ok' => true, 'format' => 'json', 'species' => $species, 'filename' => $name('origins', 'json')];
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
            $file = (string) ($query['name'] ?? '');
            if (!isset($release['files'][$file])) {
                return ['ok' => false, 'error' => 'name must be one of the release files: '
                    . implode(', ', array_keys($release['files'])) . '.'];
            }

            return ['ok' => true, 'format' => 'file', 'file' => $file, 'filename' => 'oridb-' . $stamp . '-' . $file];
        default:
            return ['ok' => false, 'error' => 'Unknown format. Use bed, elements, tsv, json, matrix, ars_negative or file.'];
    }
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

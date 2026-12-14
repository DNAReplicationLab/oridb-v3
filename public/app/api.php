<?php
declare(strict_types=1);

if (!defined('ORIDB_ROOT')) {
    // A library, not a page: reached directly over HTTP (php -S, or a server that
    // ignores .htaccess), it answers 404 and runs nothing (code review A8).
    http_response_code(404);
    exit;
}

/*
 * API v1 (code review A6; site review R106, R107), shared by the endpoints in api/v1/.
 *
 * Every answer is a JSON object with "api_version" and "release". Values are typed from
 * the data dictionary in release.json: an integer column is a number, a decimal column a
 * number, a list column an array, and a blank value null (the dictionary says what a
 * blank means for each column). A request with a parameter the endpoint does not take,
 * or a value it cannot use, is answered 400 with a JSON error, never with some other
 * data. Lists are paged (limit at most API_MAX_LIMIT). CORS is open.
 */

const API_VERSION = '1';
const API_DEFAULT_LIMIT = 100;
const API_MAX_LIMIT = 1000;

/** Headers common to every API answer, and the cache validators. */
function api_headers(string $script): void
{
    if (!headers_sent()) {
        header('Content-Type: application/json; charset=utf-8');
        header('Access-Control-Allow-Origin: *');
    }
    send_cache_validators($script);
}

/** Send one JSON object, with the version and release first, and stop. */
function api_send(array $body, int $status = 200): never
{
    if (!headers_sent()) {
        http_response_code($status);
    }
    $head = ['api_version' => API_VERSION, 'release' => (string) Data::release()['release']];
    echo json_encode($head + $body, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR), "\n";
    exit;
}

/** A 400 (or other) error as JSON: what was wrong, and how to ask instead. */
function api_error(int $status, string $error, string $message, array $extra = []): never
{
    api_send(['error' => $error, 'status' => $status, 'message' => $message] + $extra, $status);
}

/**
 * Refuse a parameter the endpoint does not take.
 *
 * @param list<string> $takes
 */
function api_check_parameters(array $takes): void
{
    $unknown = array_diff(array_keys($_GET), $takes);
    if ($unknown !== []) {
        api_error(400, 'bad request', "Unknown parameter '" . implode("', '", $unknown) . "'.",
            ['parameters' => $takes]);
    }
}

/** A whole number from the query, within bounds, or a 400. */
function api_int(string $name, ?int $default, int $min, ?int $max = null): ?int
{
    if (!isset($_GET[$name]) || $_GET[$name] === '') {
        return $default;
    }
    $v = (string) $_GET[$name];
    if (preg_match('/^\d{1,10}$/', $v) !== 1 || (int) $v < $min || ($max !== null && (int) $v > $max)) {
        api_error(400, 'bad request', "{$name} must be a whole number from {$min}"
            . ($max !== null ? " to {$max}" : ' up') . '.');
    }

    return (int) $v;
}

/**
 * The columns of a released table with their types, from release.json's data dictionary.
 *
 * @return array<string,string> column => type
 */
function api_column_types(string $table): array
{
    static $types = [];
    if (!isset($types[$table])) {
        $types[$table] = [];
        foreach ((array) (Data::release()['schema']['tables'][$table . '.tsv']['columns'] ?? []) as $c) {
            $types[$table][(string) $c['name']] = (string) $c['type'];
        }
    }

    return $types[$table];
}

/**
 * One row of a released table, typed. Every column is kept, in file order.
 *
 * @param array<string,string> $row
 * @return array<string,mixed>
 */
function api_typed(string $table, array $row): array
{
    $types = api_column_types($table);
    $out = [];
    foreach ($row as $k => $v) {
        $t = $types[$k] ?? 'text';
        if ($t === 'list') {
            $out[$k] = $v === '' ? [] : explode(';', $v);
        } elseif ($v === '') {
            $out[$k] = null;
        } elseif ($t === 'integer') {
            $out[$k] = (int) $v;
        } elseif ($t === 'decimal') {
            $out[$k] = (float) $v;
        } else {
            $out[$k] = $v;
        }
    }

    return $out;
}

/** @param list<array<string,string>> $rows @return list<array<string,mixed>> */
function api_typed_rows(string $table, array $rows): array
{
    return array_map(static fn (array $r): array => api_typed($table, $r), $rows);
}

/**
 * The full record of one origin: its row, and every release record that names it -
 * the same records its page is drawn from (site review R107).
 *
 * @param array<string,string> $origin
 * @return array<string,mixed>
 */
function api_origin_record(array $origin): array
{
    $acc = $origin['accession'];
    $evidence = Data::evidenceFor($acc);
    $elements = Data::elementsFor($acc);
    $support = Data::supportFor($acc);
    $v2sources = Data::v2SourcesFor($acc);
    $pmids = [];
    foreach ([[$evidence, 'pmid'], [$elements, 'study_pmid'], [$support, 'study_pmid'], [$v2sources, 'pmid']] as [$rows, $col]) {
        foreach ($rows as $r) {
            if (($r[$col] ?? '') !== '') {
                $pmids[$r[$col]] = true;
            }
        }
    }
    $refs = [];
    foreach (array_keys($pmids) as $pmid) {
        $s = Data::study((string) $pmid);
        if ($s !== null) {
            $refs[] = api_typed('studies', $s);
        }
    }

    return [
        'origin' => api_typed('origins', $origin),
        'evidence' => api_typed_rows('evidence', $evidence),
        'elements' => api_typed_rows('elements', $elements),
        'dataset_support' => api_typed_rows('evidence_matrix', $support),
        'calls' => api_typed_rows('calls', Data::callsFor($acc)),
        'v2_records' => api_typed_rows('v2_associations', Data::v2AssociationsFor($acc)),
        'v2_sources' => api_typed_rows('v2_sources', $v2sources),
        'references' => $refs,
        'links' => ['page' => u('origin.php', ['id' => $acc]), 'self' => u('api/v1/origin.php', ['id' => $acc])],
    ];
}

/*
 * The unversioned API (api/origin.php, api/origins.php) keeps the key names of 3.0.0-trial.3.1
 * for the clients that already use it; api/v1 and the release files use the new names.
 * Old key => new key, renamed in the release files in 3.0.0-trial.3.2.
 */
const API_LEGACY_ORIGIN_KEYS = ['site_basis' => 'origin_basis'];

/** An origins.tsv row with the trial.3.1 key names, in the same order. */
function legacy_origin_keys(array $origin): array
{
    $back = array_flip(API_LEGACY_ORIGIN_KEYS);
    $out = [];
    foreach ($origin as $k => $v) {
        $out[$back[$k] ?? $k] = $v;
    }
    return $out;
}

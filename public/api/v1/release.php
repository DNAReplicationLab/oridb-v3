<?php
declare(strict_types=1);
require_once dirname(__DIR__, 2) . '/app/bootstrap.php';
require_once ORIDB_APP_DIR . '/api.php';

/*
 * GET api/v1/release.php
 *
 * What this release is: its identifier and date, the assemblies and species, the tier
 * definitions, every release file with its rows, bytes, checksums and download address,
 * the archive of all of them, and the data dictionary (every column of every table, with
 * its type and what a blank means). The full metadata is release.json, a release file.
 */
api_headers(__FILE__);
api_check_parameters([]);
$release = Data::release();
$files = [];
foreach (release_file_names() as $f) {
    $meta = (array) ($release['files'][$f] ?? []);
    $path = ORIDB_DATA_DIR . '/' . $f;
    $files[$f] = [
        'rows' => $meta['rows'] ?? null,
        'bytes' => $meta['bytes'] ?? (is_file($path) ? filesize($path) : null),
        'sha256' => $meta['sha256'] ?? (is_file($path) ? hash_file('sha256', $path) : null),
        'md5' => $meta['md5'] ?? null,
        'url' => u('export.php', ['format' => 'file', 'name' => $f]),
    ];
}
api_send([
    'generated' => $release['generated'],
    'coordinate_convention' => $release['coordinate_convention'],
    'assemblies' => $release['assemblies'],
    'species' => Data::speciesList(),
    'tiers' => $release['tiers']['definitions'] ?? [],
    'flags' => $release['tiers']['labels']['flags'] ?? [],
    'files' => $files,
    'archive' => u('export.php', ['format' => 'archive']),
    'schema' => $release['schema'] ?? null,
]);

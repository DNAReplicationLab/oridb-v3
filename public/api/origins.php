<?php
declare(strict_types=1);
require_once dirname(__DIR__) . '/app/bootstrap.php';
require_once dirname(__DIR__) . '/app/api.php';

header('Content-Type: application/json; charset=utf-8');
header('Access-Control-Allow-Origin: *');
header('Deprecation: true');
header('Link: <v1/origins.php>; rel="successor-version"');

$filter = Data::originFilter(
    species: isset($_GET['species']) ? (string) $_GET['species'] : null,
    chromosome: isset($_GET['chr']) ? (string) $_GET['chr'] : null,
    text: isset($_GET['q']) ? (string) $_GET['q'] : null,
    from: isset($_GET['from']) ? (int) $_GET['from'] : null,
    to: isset($_GET['to']) ? (int) $_GET['to'] : null,
);

// The unversioned list, kept as it was for existing clients (every match, every value a
// string, the trial.3.1 key site_basis for origin_basis); streamed one origin at a time so
// it stays within memory however large the catalogue grows (code review A2). New clients:
// api/v1/origins.php, which pages.
$flags = JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR;
echo "{\n    \"release\": " . json_encode(Data::release()['release'], $flags)
    . ",\n    \"count\": " . Data::count('origins', $filter) . ",\n    \"origins\": [";
$n = 0;
foreach (Data::each('origins', null, $filter) as $o) {
    echo ($n++ > 0 ? ',' : '') . "\n        " . str_replace("\n", "\n        ", json_encode(legacy_origin_keys($o), $flags));
}
echo $n > 0 ? "\n    ]\n}" : "]\n}";

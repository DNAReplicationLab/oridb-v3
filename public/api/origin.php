<?php
declare(strict_types=1);
require_once dirname(__DIR__) . '/app/bootstrap.php';
require_once dirname(__DIR__) . '/app/api.php';

header('Content-Type: application/json; charset=utf-8');
header('Access-Control-Allow-Origin: *');
// The unversioned endpoint keeps the trial.3.1 shape for clients that use it: values as
// strings, element_type "confirmed" and the key site_basis (renamed experimentally_defined
// and origin_basis in the release files in 3.0.0-trial.3.2). New clients:
// api/v1/origin.php, which is typed and complete.
header('Deprecation: true');
header('Link: <' . u('v1/origin.php', ['id' => (string) ($_GET['id'] ?? '')]) . '>; rel="successor-version"');

$accession = (string) ($_GET['id'] ?? '');
$origin = $accession !== '' ? Data::origin($accession) : null;

$withdrawn = $origin === null && $accession !== '' ? Data::retired($accession) : null;
if ($withdrawn !== null) {
    http_response_code(410);
    echo json_encode(['error' => 'withdrawn'] + $withdrawn, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES);
    exit;
}
if ($origin === null) {
    http_response_code(404);
    echo json_encode(['error' => 'not found', 'accession' => $accession]);
    exit;
}

$origin = legacy_origin_keys($origin);
$origin['evidence_records'] = Data::evidenceFor($accession);
$origin['elements'] = array_map(static function (array $e): array {
    if ($e['element_type'] === 'experimentally_defined') {
        $e['element_type'] = 'confirmed';
    }
    return $e;
}, Data::elementsFor($accession));
$origin['references'] = [];
foreach ($origin['evidence_records'] as $e) {
    $study = Data::study($e['pmid']);
    if ($study !== null) {
        $origin['references'][$study['pmid']] = $study;
    }
}
$origin['references'] = array_values($origin['references']);

echo json_encode($origin, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES);

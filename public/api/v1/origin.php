<?php
declare(strict_types=1);
require_once dirname(__DIR__, 2) . '/app/bootstrap.php';
require_once ORIDB_APP_DIR . '/api.php';

/*
 * GET api/v1/origin.php?id=ODB-SC-0144
 *
 * One origin with every record the release holds about it: its row of origins.tsv, its
 * assay records, elements, call-set support (the evidence-matrix rows), calls, OriDB v2
 * records and v2 mapping studies, and the publications they cite. Typed values.
 * 400 for an id that is not an accession, 404 for one never issued, 410 for a withdrawn
 * one (with the release that withdrew it, the reason and, where it was merged, the
 * accession that holds its records).
 */
api_headers(__FILE__);
api_check_parameters(['id']);
$id = (string) ($_GET['id'] ?? '');
if (preg_match('/^ODB-S[CP]-\d{4}$/', $id) !== 1) {
    api_error(400, 'bad request', 'id must be an origin accession such as ODB-SC-0144.');
}
$origin = Data::origin($id);
if ($origin === null) {
    $retired = Data::retired($id);
    if ($retired !== null) {
        api_send(['error' => 'withdrawn', 'status' => 410] + api_typed('retired', $retired), 410);
    }
    api_error(404, 'not found', "No origin has the accession {$id}.", ['accession' => $id]);
}
api_send(api_origin_record($origin));

<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';
// Reads nothing from data/, and prints <base href> so its links resolve however deep the
// missing URL was (code review A4; site review R090). A missing API address answers JSON.
oridb_error_response(404, 'Not found', oridb_is_api_request()
    ? 'No such API endpoint. The endpoints are listed on the Downloads page, under Programmatic access.'
    : 'That page does not exist on the trial website. Try Browse or Search, or the menu above.');

<?php
declare(strict_types=1);
require_once dirname(__DIR__, 2) . '/app/bootstrap.php';
require_once ORIDB_APP_DIR . '/api.php';

/* GET api/v1/: the endpoints of API v1. Documented on Downloads, under Programmatic access. */
api_headers(__FILE__);
api_check_parameters([]);
api_send([
    'documentation' => 'downloads.php#api',
    'endpoints' => [
        'origin' => ['url' => 'api/v1/origin.php?id=ODB-SC-0144',
                     'answers' => 'one origin with every record that names it; 400, 404 or 410 otherwise'],
        'origins' => ['url' => 'api/v1/origins.php?species=Saccharomyces%20cerevisiae&chr=IV&limit=100',
                      'parameters' => ['species', 'chr', 'from', 'to', 'q', 'tier', 'ars_negative', 'flag', 'limit', 'offset'],
                      'answers' => 'origins in genome order, paged: total, limit, offset, next, origins'],
        'release' => ['url' => 'api/v1/release.php',
                      'answers' => 'the release, its files with checksums, and the data dictionary'],
    ],
    'limits' => ['default_limit' => API_DEFAULT_LIMIT, 'max_limit' => API_MAX_LIMIT],
    'values' => 'typed from the data dictionary: integer and decimal columns are numbers, list columns '
        . 'arrays, a blank value null; coordinates are 1-based and fully closed',
]);

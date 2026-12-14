<?php
declare(strict_types=1);
require_once dirname(__DIR__, 2) . '/app/bootstrap.php';
require_once ORIDB_APP_DIR . '/api.php';

/*
 * GET api/v1/origins.php?species=...&chr=IV&from=1&to=500000&tier=Confirmed&limit=100
 *
 * Origins in genome order, one page at a time, as typed rows of origins.tsv. Filters:
 * species, chr (chrIV, IV, iv and 4 all mean chrIV), from and to (bp; an origin is kept
 * when its interval reaches the range), q (text in the accession or any name), tier,
 * ars_negative (yes or no) and flag (one of the flags). limit (1 to 1000, default 100)
 * and offset page through the matches; "next" is the address of the next page, or null.
 */
api_headers(__FILE__);
api_check_parameters(['species', 'chr', 'from', 'to', 'q', 'tier', 'ars_negative', 'flag', 'limit', 'offset']);
$release = Data::release();
$str = static fn (string $k): ?string => isset($_GET[$k]) && $_GET[$k] !== '' ? (string) $_GET[$k] : null;

$species = $str('species');
if ($species !== null && !in_array($species, Data::speciesList(), true)) {
    api_error(400, 'bad request', 'Unknown species.', ['allowed' => Data::speciesList()]);
}
$chromosome = null;
if (($chr = $str('chr')) !== null) {
    $resolved = Data::resolveChromosome($chr, $species);
    if ($resolved === []) {
        api_error(400, 'bad request', "No chromosome called {$chr}" . ($species !== null ? " in {$species}" : '') . '.');
    }
    if (count($resolved) > 1) {
        api_error(400, 'bad request', "{$chr} names a chromosome in more than one species: add species.",
            ['species' => array_keys($resolved)]);
    }
    [$species, $chromosome] = [(string) array_key_first($resolved), (string) reset($resolved)];
}
$from = api_int('from', null, 1);
$to = api_int('to', null, 1);
if ($from !== null && $to !== null && $to < $from) {
    api_error(400, 'bad request', 'to must not be less than from.');
}
$tier = $str('tier');
$tiers = array_keys((array) ($release['tiers']['definitions'] ?? []));
if ($tier !== null && !in_array($tier, $tiers, true)) {
    api_error(400, 'bad request', 'Unknown tier.', ['allowed' => $tiers]);
}
$arsNegative = $str('ars_negative');
if ($arsNegative !== null && !in_array($arsNegative, ['yes', 'no'], true)) {
    api_error(400, 'bad request', 'ars_negative must be yes or no.');
}
$flag = $str('flag');
$flags = array_keys((array) ($release['tiers']['labels']['flags'] ?? []));
if ($flag !== null && !in_array($flag, $flags, true)) {
    api_error(400, 'bad request', 'Unknown flag.', ['allowed' => $flags]);
}
$limit = (int) api_int('limit', API_DEFAULT_LIMIT, 1, API_MAX_LIMIT);
$offset = (int) api_int('offset', 0, 0);

$where = Data::originFilter(species: $species, chromosome: $chromosome, text: $str('q'), from: $from, to: $to,
                            tier: $tier, arsNegative: $arsNegative);
if ($flag !== null) {
    $where[] = ['flags', 'has', $flag];
}
$page = Data::queryPage($where, $limit, $offset);
$next = $offset + $limit < $page['total'] ? u('api/v1/origins.php', ['offset' => $offset + $limit] + $_GET) : null;
api_send([
    'total' => $page['total'],
    'limit' => $limit,
    'offset' => $offset,
    'next' => $next,
    'origins' => api_typed_rows('origins', $page['rows']),
]);

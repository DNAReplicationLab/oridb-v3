<?php
declare(strict_types=1);

/*
 * The two stores give the same website (code review A3).
 *
 *   php tests/store_equivalence.php
 *
 * Renders every page, every export, the API and a sample of origin pages (every tier,
 * the v2-record class, withdrawn, merged and unknown accessions) twice, once with
 * ORIDB_STORE=tsv and once with ORIDB_STORE=sqlite, and requires byte-identical output
 * and the same exit status. A store may be faster or smaller; it may not answer
 * differently. Exit status 1 on any difference.
 */

$root = dirname(__DIR__);
require $root . '/public/app/bootstrap.php';

function render_with(string $store, string $script, array $query): array
{
    $code = '$_GET = ' . var_export($query, true) . ';$_SERVER["REQUEST_METHOD"]="GET";'
        . '$_SERVER["SCRIPT_NAME"]=' . var_export('/' . $script, true) . ';'
        . 'require ' . var_export(dirname(__DIR__) . '/public/' . $script, true) . ';';
    $env = getenv();
    $env['ORIDB_STORE'] = $store;
    $proc = proc_open([PHP_BINARY, '-r', $code], [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['redirect', 1]],
                      $pipes, null, $env);
    fclose($pipes[0]);
    $out = (string) stream_get_contents($pipes[1]);
    fclose($pipes[1]);

    return [$out, proc_close($proc)];
}

$cases = [];
foreach (glob($root . '/public/*.php') ?: [] as $page) {
    $cases[] = [basename($page), []];
}
foreach (Data::speciesList() as $sp) {
    $cases[] = ['browse.php', ['species' => $sp, 'page' => '2']];
    foreach (['bed', 'tsv', 'json', 'elements'] as $f) {
        $cases[] = ['export.php', ['format' => $f, 'species' => $sp]];
    }
    $cases[] = ['api/origins.php', ['species' => $sp]];
}
foreach (['tsv', 'json', 'matrix', 'ars_negative', 'refuted'] as $f) {
    $cases[] = ['export.php', ['format' => $f]];
}
$cases[] = ['search.php', ['q' => 'ARS1']];
$cases[] = ['search.php', ['q' => 'chrIV:400000-600000']];
$cases[] = ['search.php', ['q' => 'iv 462000']];
$cases[] = ['api/origins.php', []];
// Origin pages: the first two of each tier and species, and the withdrawn accessions.
$seen = [];
foreach (Data::each('origins', ['accession', 'species', 'status']) as $o) {
    $k = $o['species'] . $o['status'];
    if (($seen[$k] = ($seen[$k] ?? 0) + 1) <= 2) {
        $cases[] = ['origin.php', ['id' => $o['accession']]];
        $cases[] = ['api/origin.php', ['id' => $o['accession']]];
    }
}
foreach (Data::retiredAll() as $r) {
    $cases[] = ['origin.php', ['id' => $r['accession']]];
    $cases[] = ['api/origin.php', ['id' => $r['accession']]];
}
$cases[] = ['origin.php', ['id' => 'ODB-SC-9999']];
foreach (glob($root . '/public/api/v1/*.php') ?: [] as $ep) {
    $cases[] = ['api/v1/' . basename($ep), []];
}
$cases[] = ['api/v1/origin.php', ['id' => 'ODB-SC-0144']];
$cases[] = ['api/v1/origins.php', ['species' => 'Saccharomyces cerevisiae', 'limit' => '50', 'offset' => '100']];

$differ = 0;
foreach ($cases as [$script, $query]) {
    if (!is_file($root . '/public/' . $script)) {
        continue;
    }
    [$a, $sa] = render_with('tsv', $script, $query);
    [$b, $sb] = render_with('sqlite', $script, $query);
    if ($a !== $b || $sa !== $sb) {
        $differ++;
        echo 'FAIL  ', $script, $query ? '?' . http_build_query($query) : '', " differs between the stores\n";
    }
}
printf("%s  %d request(s) rendered with both stores; %d differ\n", $differ ? 'FAIL' : 'ok  ', count($cases), $differ);
exit($differ ? 1 : 0);

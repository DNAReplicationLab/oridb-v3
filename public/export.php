<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

// Every request is checked before anything is sent: an unknown format, species or
// option is an error (HTTP 400), not a silent fallback to some other file.
$req = export_request($_GET);
if (!$req['ok']) {
    http_response_code(400);
    header('Content-Type: text/plain; charset=utf-8');
    echo 'Bad request: ' . $req['error'] . "\n";
    exit;
}
$format   = $req['format'];
$species  = $req['species'] ?? null;
$filename = $req['filename'];
$release  = Data::release();
$rows     = Data::sortGenomic(Data::query(species: $species));

if ($format === 'bed') {
    // BED9: chrom, start, end, name, score, strand, thickStart, thickEnd, itemRgb. The
    // feature is the origin's functional interval and thickStart-thickEnd its position.
    // Column 4 holds one name, chosen by the caller: the stable accession (default),
    // the historical OriDB name, or both joined with a pipe. The tier is carried by
    // the colour (itemRgb) and the score, both legal BED; the tier as text, and
    // every other field, is in the TSV export.
    $names = $req['names'];
    $label = static function (array $o) use ($names): string {
        $legacy = $o['name'] !== '' ? $o['name']
            : ($o['systematic'] !== '' ? $o['systematic'] : $o['accession']);
        return match ($names) {
            'legacy' => $legacy,
            'both'   => $o['accession'] . '|' . $legacy,
            default  => $o['accession'],
        };
    };
    // The colours of the tier chips on the site.
    $style = [
        'Confirmed'    => [1000, '26,127,75'],
        'Likely'       => [700, '47,125,155'],
        'Dubious'      => [500, '138,90,31'],
        'v2 record: not supported by v3 data' => [300, '124,131,141'],
        'Unsupported'  => [400, '100,107,117'],
        'Not assessed' => [200, '160,166,173'],
    ];
    header('Content-Type: text/plain; charset=utf-8');
    header('Content-Disposition: attachment; filename="' . $filename . '"');
    header('Access-Control-Allow-Origin: *');
    $assembly = $rows !== [] ? $rows[0]['assembly'] : '';
    $tiers = [];
    foreach ($rows as $o) {
        $tiers[$o['status']] = ($tiers[$o['status']] ?? 0) + 1;
    }
    $naming = match ($names) {
        'legacy' => 'column 4 is the historical OriDB name (ARS-style, or the systematic name where none exists)',
        'both'   => 'column 4 is accession|historical name',
        default  => 'column 4 is the OriDB accession',
    };
    echo "# OriDB {$release['release']} - {$species} origins, all tiers - assembly {$assembly}\n";
    echo "# BED9, 0-based start, end not included; {$naming}\n";
    echo "# chromStart-chromEnd is the origin's functional interval; thickStart-thickEnd marks its position (one base)\n";
    foreach ($style as $tier => [$score, $rgb]) {
        if (isset($tiers[$tier])) {
            echo "# {$tier}: {$tiers[$tier]} origins, score {$score}, colour {$rgb}\n";
        }
    }
    echo "# the tier as text, both names and every other field are in the TSV export\n";
    echo 'track name="OriDB origins" description="OriDB ' . $release['release']
       . ' origins, coloured by tier" visibility=2 itemRgb="On"' . "\n";
    foreach ($rows as $o) {
        [$score, $rgb] = $style[$o['status']] ?? [0, '0,0,0'];
        $start = (int) $o['start'] - 1;   // stored coordinates are 1-based inclusive
        $end = (int) $o['end'];
        // The feature is the functional interval; the thick part marks the position.
        $pos = (int) ($o['position'] !== '' ? $o['position'] : intdiv((int) $o['start'] + (int) $o['end'], 2));
        echo implode("\t", [$o['chromosome'], $start, $end, $label($o), $score, '.', $pos - 1, $pos, $rgb]), "\n";
    }
    exit;
}

// The evidence matrix, the ARS-negative fragments and the release files are served
// as they are stored: they are already flat tables, and reshaping would lose the
// column names and the checksum.
if ($format === 'matrix' || $format === 'refuted' || $format === 'file') {
    $file = match ($format) {
        'matrix' => 'evidence_matrix.tsv',
        'refuted' => 'refuted_fragments.tsv',
        default => (string) $req['file'],
    };
    header(str_ends_with($file, '.json') ? 'Content-Type: application/json; charset=utf-8'
        : 'Content-Type: text/tab-separated-values; charset=utf-8');
    header('Content-Disposition: attachment; filename="' . $filename . '"');
    readfile(ORIDB_DATA_DIR . '/' . $file);
    exit;
}

if ($format === 'elements') {
    header('Content-Type: text/plain; charset=utf-8');
    header('Content-Disposition: attachment; filename="' . $filename . '"');
    header('Access-Control-Allow-Origin: *');
    // Column 4 is the accession with the class appended, so a browser labels the
    // feature with what it is; the score carries the evidence, so confirmed and
    // predicted elements shade apart under useScore.
    $elementShade = ['confirmed' => 1000, 'predicted' => 500];
    $placed = array_values(array_filter(
        Data::elements(),
        static fn (array $e): bool => $e['start'] !== '' && $e['species'] === $species
    ));
    usort($placed, static fn (array $a, array $b): int
        => [Data::chromosomeRank($a['chromosome']), (int) $a['start']] <=> [Data::chromosomeRank($b['chromosome']), (int) $b['start']]);
    $byClass = [];
    foreach ($placed as $e) {
        $key = $e['element_class'] . ' ' . $e['element_type'];
        $byClass[$key] = ($byClass[$key] ?? 0) + 1;
    }
    ksort($byClass);
    $breakdown = [];
    foreach ($byClass as $key => $n) {
        $breakdown[] = $n . ' ' . $key;
    }
    echo "# OriDB {$release['release']} - {$species} origin elements (A, B2 and B3) - assembly "
        . Data::elementAssembly() . "\n";
    echo '# ' . implode(', ', $breakdown) . "\n";
    echo "# BED6, 0-based start, end not included. Column 4 is the element accession with its class\n";
    echo "# appended; column 5 is 1000 for a confirmed element and 500 for a predicted one. Records\n";
    echo "# with no position in this assembly are omitted; all fields are in elements.tsv.\n";
    echo 'track name="OriDB origin elements" description="OriDB ' . $release['release']
       . ' origin elements" visibility=2 useScore=1' . "\n";
    foreach ($placed as $e) {
        echo implode("\t", [$e['chromosome'], (int) $e['start'] - 1, (int) $e['end'],
                            $e['accession'] . '_' . $e['element_class'],
                            $elementShade[$e['element_type']] ?? 500,
                            $e['strand'] ?: '.']), "\n";
    }
    exit;
}

if ($format === 'json') {
    header('Content-Type: application/json; charset=utf-8');
    header('Content-Disposition: attachment; filename="' . $filename . '"');
    $out = ['release' => $release['release'], 'origins' => []];
    foreach ($rows as $o) {
        $o['evidence_records'] = Data::evidenceFor($o['accession']);
        $o['elements'] = Data::elementsFor($o['accession']);
        $out['origins'][] = $o;
    }
    echo json_encode($out, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES);
    exit;
}

// tsv
header('Content-Type: text/tab-separated-values; charset=utf-8');
header('Content-Disposition: attachment; filename="' . $filename . '"');
if ($rows !== []) {
    echo implode("\t", array_keys($rows[0])), "\n";
    foreach ($rows as $o) {
        echo implode("\t", array_values($o)), "\n";
    }
}

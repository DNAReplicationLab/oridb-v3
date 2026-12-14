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

// Cache validators (code review A10): a client that holds this export is answered 304.
send_cache_validators(__FILE__);

// The evidence matrix, the ARS-negative fragments and the release files are served
// as they are stored: they are already flat tables, and reshaping would lose the
// column names and the checksum. Read in chunks, never whole (code review A2).
if ($format === 'matrix' || $format === 'ars_negative' || $format === 'file') {
    $file = match ($format) {
        'matrix' => 'evidence_matrix.tsv',
        'ars_negative' => 'ars_negative_fragments.tsv',
        default => (string) $req['file'],
    };
    header(match (true) {
        str_ends_with($file, '.json') => 'Content-Type: application/json; charset=utf-8',
        str_ends_with($file, '.tsv') => 'Content-Type: text/tab-separated-values; charset=utf-8',
        default => 'Content-Type: text/plain; charset=utf-8',
    });
    header('Content-Disposition: attachment; filename="' . $filename . '"');
    header('Access-Control-Allow-Origin: *');
    $sha = (string) ($release['files'][$file]['sha256'] ?? '');
    if ($sha !== '') {
        // The checksum release.json records, so a client can verify what it received.
        header('Repr-Digest: sha-256=:' . base64_encode((string) hex2bin($sha)) . ':');
    }
    readfile(ORIDB_DATA_DIR . '/' . $file);
    exit;
}

// Every release file in one archive (site review R093): a tar of the tables,
// release.json and LICENSE under oridb-<release>/, gzip-compressed where PHP has zlib.
// Built as it is sent, one file at a time; every member carries the release date, so
// the same release always gives the same tar.
if ($format === 'archive') {
    header('Content-Type: ' . (str_ends_with($filename, '.gz') ? 'application/gzip' : 'application/x-tar'));
    header('Content-Disposition: attachment; filename="' . $filename . '"');
    $mtime = (int) strtotime((string) $release['generated'] . ' 00:00:00 UTC');
    $dir = 'oridb-' . preg_replace('/[^A-Za-z0-9._-]/', '', (string) $release['release']) . '/';
    $z = str_ends_with($filename, '.gz') && function_exists('deflate_init')
        ? deflate_init(ZLIB_ENCODING_GZIP, ['level' => 9]) : null;
    $out = static function (string $bytes, bool $last = false) use ($z): void {
        echo $z !== null ? deflate_add($z, $bytes, $last ? ZLIB_FINISH : ZLIB_NO_FLUSH) : $bytes;
    };
    $written = 0;
    foreach (release_file_names() as $f) {
        $path = ORIDB_DATA_DIR . '/' . $f;
        $size = (int) filesize($path);
        $h = str_pad($dir . $f, 100, "\0") . str_pad("0000644\0", 8, "\0") . "0000000\0" . "0000000\0"
            . sprintf("%011o\0", $size) . sprintf("%011o\0", $mtime) . '        ' . '0'
            . str_repeat("\0", 100) . "ustar\0" . '00' . str_pad('oridb', 32, "\0") . str_pad('oridb', 32, "\0")
            . str_repeat("\0", 8) . str_repeat("\0", 8) . str_repeat("\0", 155) . str_repeat("\0", 12);
        $sum = 0;
        for ($i = 0; $i < 512; $i++) {
            $sum += ord($h[$i]);
        }
        $h = substr_replace($h, sprintf("%06o\0 ", $sum), 148, 8);
        $out($h);
        $fh = fopen($path, 'rb');
        while (!feof($fh)) {
            $out((string) fread($fh, 1 << 16));
        }
        fclose($fh);
        $pad = (512 - $size % 512) % 512;
        $out(str_repeat("\0", $pad));
        $written += 512 + $size + $pad;
    }
    // Two empty blocks end the archive; pad to a whole 10 KiB record, as tar does.
    $written += 1024;
    $out(str_repeat("\0", 1024 + (10240 - $written % 10240) % 10240), true);
    exit;
}

// Origins in genome order, streamed: a request holds one row at a time, not the table.
$tier     = $req['tier'] ?? null;
$filter   = Data::originFilter(species: $species, tier: $tier);
$rows     = Data::each('origins', null, $filter, 'genomic');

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
    $assembly = '';
    foreach (Data::each('origins', ['assembly'], $filter, 'genomic', 1) as $first) {
        $assembly = $first['assembly'];
    }
    $tiers = [];
    foreach (Data::groupCount('origins', ['status'], $filter) as $g) {
        $tiers[(string) $g['status']] = (int) $g['n'];
    }
    $naming = match ($names) {
        'legacy' => 'column 4 is the historical OriDB name (ARS-style, or the systematic name where none exists)',
        'both'   => 'column 4 is accession|historical name',
        default  => 'column 4 is the OriDB accession',
    };
    echo "# OriDB {$release['release']} - {$species} origins, " . ($tier !== null ? "{$tier} only" : 'all tiers')
        . " - assembly {$assembly}\n";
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

if ($format === 'elements') {
    header('Content-Type: text/plain; charset=utf-8');
    header('Content-Disposition: attachment; filename="' . $filename . '"');
    header('Access-Control-Allow-Origin: *');
    // Column 4 is the accession with the class appended, so a browser labels the
    // feature with what it is; the score carries the evidence, so confirmed and
    // predicted elements shade apart under useScore.
    $elementShade = ['experimentally_defined' => 1000, 'predicted' => 500];
    $placed = [];
    foreach (Data::each('elements', ['accession', 'chromosome', 'start', 'end', 'strand', 'element_class', 'element_type'],
                        [['species', '=', (string) $species], ['start', '!=', '']]) as $e) {
        $placed[] = $e;
    }
    usort($placed, static fn (array $a, array $b): int
        => [Data::chromosomeRank($a['chromosome']), (int) $a['start']] <=> [Data::chromosomeRank($b['chromosome']), (int) $b['start']]);
    $byClass = [];
    foreach ($placed as $e) {
        $key = $e['element_class'] . ' ' . str_replace('_', ' ', $e['element_type']);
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
    echo "# appended; column 5 is 1000 for an experimentally defined element and 500 for a predicted\n";
    echo "# one. Records with no position in this assembly are omitted; all fields are in\n";
    echo "# elements.tsv.\n";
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
    // Streamed one origin at a time, in the layout json_encode(..., JSON_PRETTY_PRINT)
    // gives the whole document, so the file is what it was when it was built in memory.
    $flags = JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR;
    echo "{\n    \"release\": " . json_encode($release['release'], $flags) . ",\n    \"origins\": [";
    $n = 0;
    foreach ($rows as $o) {
        $o['evidence_records'] = Data::evidenceFor($o['accession']);
        $o['elements'] = Data::elementsFor($o['accession']);
        echo ($n++ > 0 ? ',' : '') . "\n        " . str_replace("\n", "\n        ", json_encode($o, $flags));
    }
    echo $n > 0 ? "\n    ]\n}" : "]\n}";
    exit;
}

// tsv
header('Content-Type: text/tab-separated-values; charset=utf-8');
header('Content-Disposition: attachment; filename="' . $filename . '"');
$n = 0;
foreach ($rows as $o) {
    if ($n++ === 0) {
        echo implode("\t", array_keys($o)), "\n";
    }
    echo implode("\t", array_values($o)), "\n";
}

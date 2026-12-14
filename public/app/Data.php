<?php
declare(strict_types=1);

if (!defined('ORIDB_ROOT')) {
    // A library, not a page: reached directly over HTTP (php -S, or a server that
    // ignores .htaccess), it answers 404 and runs nothing (code review A8).
    http_response_code(404);
    exit;
}

/**
 * Read-only accessor over the released flat files.
 *
 * This is the ONLY place that knows where the data physically lives. When the
 * trial grows a MariaDB back end, re-implement these methods against PDO and
 * the pages do not change.
 */
final class Data
{
    /** @var array<string, list<array<string,string>>> */
    private static array $tables = [];
    /** @var array<string, array<string, list<array<string,string>>>> */
    private static array $indexes = [];

    /** @return list<array<string,string>> */
    private static function table(string $name): array
    {
        if (isset(self::$tables[$name])) {
            return self::$tables[$name];
        }
        $path = ORIDB_DATA_DIR . '/' . $name . '.tsv';
        $fh = @fopen($path, 'rb');
        if ($fh === false) {
            throw new RuntimeException("Cannot open data file: {$name}.tsv");
        }
        $header = explode("\t", rtrim((string) fgets($fh), "\r\n"));
        $rows = [];
        $n = 1;
        while (($line = fgets($fh)) !== false) {
            $n++;
            $line = rtrim($line, "\r\n");
            $fields = explode("\t", $line);
            // A row that does not fit the table is an error, never skipped: skipping
            // it once made a record vanish from every page with no diagnostic (code
            // review A4). The build checks every value against schema/released_tables.json;
            // this guards the served copy against truncation or a hand edit.
            if ($line === '' || count($fields) !== count($header)) {
                fclose($fh);
                throw new RuntimeException("Malformed data file {$name}.tsv, line {$n}: "
                    . count($fields) . ' field(s), the header has ' . count($header));
            }
            $rows[] = array_combine($header, $fields);
        }
        fclose($fh);

        return self::$tables[$name] = $rows;
    }

    /** @return array<string, list<array<string,string>>> */
    private static function indexBy(string $name, string $column): array
    {
        $key = $name . ':' . $column;
        if (isset(self::$indexes[$key])) {
            return self::$indexes[$key];
        }
        $idx = [];
        foreach (self::table($name) as $row) {
            $idx[$row[$column]][] = $row;
        }

        return self::$indexes[$key] = $idx;
    }

    /** @return list<array<string,string>> */
    public static function origins(): array
    {
        return self::table('origins');
    }

    /** @return array<string,string>|null */
    public static function origin(string $accession): ?array
    {
        $idx = self::indexBy('origins', 'accession');

        return $idx[$accession][0] ?? null;
    }

    /**
     * A withdrawn accession: its row of retired.tsv (accession, retired_in, reason,
     * merged_into), or null if the accession was never withdrawn.
     *
     * @return array<string,string>|null
     */
    public static function retired(string $accession): ?array
    {
        return self::indexBy('retired', 'accession')[$accession][0] ?? null;
    }

    /** @return list<array<string,string>> */
    public static function retiredAll(): array
    {
        return self::table('retired');
    }

    /**
     * The calls of calls.tsv that a row created, joined, is corroborated by or carries
     * as context: the released record of which call belongs where, so the page and the
     * download cannot disagree (origin-page brief, section 9).
     *
     * @return list<array<string,string>>
     */
    public static function callsFor(string $accession): array
    {
        return array_values(array_filter(
            self::indexBy('calls', 'site')[$accession] ?? [],
            static fn (array $c): bool => $c['assignment'] !== 'unassigned'
        ));
    }

    /**
     * The nearest catalogued origin on each side of a row, on the same chromosome,
     * with the edge-to-edge distance in bp (0 when they overlap). OriDB v2 records that
     * no v3 origin matches are not neighbours of anything: they are history, not
     * origins (review R038). Computed from origins.tsv, so it moves with the data.
     *
     * @return array{left: ?array{origin: array<string,string>, distance: int},
     *               right: ?array{origin: array<string,string>, distance: int}}
     */
    public static function neighbours(array $origin): array
    {
        static $byChrom = null;
        if ($byChrom === null) {
            $byChrom = [];
            foreach (self::origins() as $o) {
                if ($o['status'] === 'v2 record: not supported by v3 data') {
                    continue;
                }
                $byChrom[$o['species'] . '|' . $o['chromosome']][] = $o;
            }
        }
        $s = (int) $origin['start'];
        $e = (int) $origin['end'];
        $left = null;
        $right = null;
        foreach ($byChrom[$origin['species'] . '|' . $origin['chromosome']] ?? [] as $o) {
            if ($o['accession'] === $origin['accession']) {
                continue;
            }
            $os = (int) $o['start'];
            $oe = (int) $o['end'];
            $mid = ($os + $oe) / 2;
            $gap = max(0, max($os - $e, $s - $oe));
            // Which side: by midpoint, so an overlapping neighbour still has a side.
            if ($mid < ($s + $e) / 2 || ($mid === ($s + $e) / 2 && $o['accession'] < $origin['accession'])) {
                if ($left === null || $gap < $left['distance']) {
                    $left = ['origin' => $o, 'distance' => $gap];
                }
            } elseif ($right === null || $gap < $right['distance']) {
                $right = ['origin' => $o, 'distance' => $gap];
            }
        }

        return ['left' => $left, 'right' => $right];
    }

    /** @return list<array<string,string>> */
    public static function evidenceFor(string $accession): array
    {
        return self::indexBy('evidence', 'accession')[$accession] ?? [];
    }

    /** @return list<array<string,string>> every origin element (A, B2 or B3), placed or not */
    public static function elements(): array
    {
        return self::table('elements');
    }

    /** The assembly the placed elements are on, read from the records themselves. */
    public static function elementAssembly(): string
    {
        foreach (self::elements() as $e) {
            if ($e['assembly'] !== '') {
                return $e['assembly'];
            }
        }

        return '';
    }

    /**
     * Origin elements linked to an origin, most specific relation first.
     *
     * @return list<array<string,string>>
     */
    public static function elementsFor(string $accession): array
    {
        // An element may link to more than one origin (origin_accessions, 3.0.0-trial.3).
        static $byOrigin = null;
        if ($byOrigin === null) {
            $byOrigin = [];
            foreach (self::elements() as $e) {
                $links = $e['origin_accessions'] ?? $e['origin_accession'];
                foreach (array_filter(explode(';', $links)) as $a) {
                    $byOrigin[$a][] = $e;
                }
            }
        }
        $rows = $byOrigin[$accession] ?? [];
        usort($rows, static function (array $a, array $b): int {
            $rank = ['contained' => 0, 'overlapping' => 1];
            return [$rank[$a['relation']] ?? 2, (int) $a['start']]
                <=> [$rank[$b['relation']] ?? 2, (int) $b['start']];
        });

        return $rows;
    }

    /**
     * The OriDB v2 records behind a row (v2_associations.tsv): the record whose
     * accession it carries, records merged into it, and records that link to it but
     * carry their accession elsewhere.
     *
     * @return list<array<string,string>>
     */
    public static function v2AssociationsFor(string $accession): array
    {
        $out = [];
        foreach (self::table('v2_associations') as $r) {
            if ($r['accession'] === $accession
                || in_array($accession, explode(';', $r['linked_sites']), true)) {
                $out[] = $r;
            }
        }

        return $out;
    }

    /** @return array<string,string>|null */
    /**
     * Which modern datasets were tested against this site, and which support it.
     * Every registered dataset appears, supported or not: a dataset that looked and
     * found nothing is a different statement from a dataset that never looked.
     *
     * @return list<array<string,string>>
     */
    public static function supportFor(string $accession): array
    {
        static $byAccession = null;
        if ($byAccession === null) {
            $byAccession = [];
            foreach (self::table('evidence_matrix') as $row) {
                $byAccession[$row['accession']][] = $row;
            }
        }

        return $byAccession[$accession] ?? [];
    }

    /**
     * The OriDB v2 genome-wide studies that called this site.
     *
     * v2 listed most of its origins from these studies but recorded only the origin,
     * not which study produced it. bin/oridb/stages/associate_v2.py recomputes the link by
     * overlap, so a site with no assay record of its own can still cite the work it
     * rests on instead of showing an empty table.
     *
     * @return list<array<string,string>>
     */
    public static function v2SourcesFor(string $accession): array
    {
        static $byAccession = null;
        if ($byAccession === null) {
            $byAccession = [];
            foreach (self::table('v2_sources') as $row) {
                $byAccession[$row['accession']][] = $row;
            }
        }

        return $byAccession[$accession] ?? [];
    }

    /** @return list<array<string,string>> every fragment cloned that did not replicate */
    public static function refutedFragments(): array
    {
        return self::table('refuted_fragments');
    }

    /** @return array<string,int> site count per tier, in tier order */
    public static function tierCounts(?string $species = null): array
    {
        $order = ['Confirmed' => 0, 'Likely' => 0, 'Dubious' => 0,
                  'v2 record: not supported by v3 data' => 0, 'Unsupported' => 0, 'Not assessed' => 0];
        foreach (self::origins() as $row) {
            if ($species !== null && $row['species'] !== $species) {
                continue;
            }
            $order[$row['status']] = ($order[$row['status']] ?? 0) + 1;
        }

        return array_filter($order, static fn (int $n): bool => $n > 0);
    }

    public static function study(string $pmid): ?array
    {
        if ($pmid === '') {
            return null;
        }

        return self::indexBy('studies', 'pmid')[$pmid][0] ?? null;
    }

    /** @return list<array<string,string>> */
    public static function studies(): array
    {
        return self::table('studies');
    }

    /** @return array<string,mixed> */
    public static function release(): array
    {
        static $release = null;
        if ($release === null) {
            $json = (string) file_get_contents(ORIDB_DATA_DIR . '/release.json');
            $release = json_decode($json, true, 512, JSON_THROW_ON_ERROR);
        }

        return $release;
    }

    /**
     * The track hub description, generated from the hub repository by
     * bin/build_datahub.php. Empty when it has not been built: the hub lives in its
     * own repository, so a checkout of this one need not have seen it.
     *
     * @return array<string,mixed>
     */
    public static function hub(): array
    {
        static $hub = null;
        if ($hub === null) {
            $path = ORIDB_DATA_DIR . '/datahub.json';
            $hub = is_readable($path)
                ? (array) json_decode((string) file_get_contents($path), true, 512, JSON_THROW_ON_ERROR)
                : [];
        }

        return $hub;
    }

    /**
     * The browser-panel configuration, generated from the hub description by
     * bin/build_jbrowse.php. Empty when it has not been built, and an assembly the
     * hub serves no sequence for is simply absent from it: the origin page reads
     * that as "no panel here" rather than drawing an empty frame.
     */
    public static function jbrowse(): array
    {
        static $cfg = null;
        if ($cfg === null) {
            $path = ORIDB_ROOT . '/assets/jbrowse.json';
            $cfg = is_readable($path)
                ? (array) json_decode((string) file_get_contents($path), true, 512, JSON_THROW_ON_ERROR)
                : [];
        }

        return $cfg;
    }

    /**
     * Filter origins. All arguments are optional; omitted filters match everything.
     *
     * @return list<array<string,string>>
     */
    public static function query(
        ?string $species = null,
        ?string $chromosome = null,
        ?string $text = null,
        ?int $from = null,
        ?int $to = null,
        ?string $tier = null,
        ?string $arsNegative = null,
    ): array {
        $text = $text !== null ? mb_strtolower(trim($text)) : null;
        $out = [];
        foreach (self::origins() as $row) {
            if ($species !== null && $species !== '' && $row['species'] !== $species) {
                continue;
            }
            if ($chromosome !== null && $chromosome !== '' && $row['chromosome'] !== $chromosome) {
                continue;
            }
            if ($from !== null && (int) $row['end'] < $from) {
                continue;
            }
            if ($to !== null && (int) $row['start'] > $to) {
                continue;
            }
            if ($tier !== null && $tier !== '' && $row['status'] !== $tier) {
                continue;
            }
            // 'yes' keeps only refuted sites, 'no' excludes them, null ignores the flag.
            if ($arsNegative !== null && $arsNegative !== ''
                && ($row['ars_negative'] ?? 'no') !== $arsNegative) {
                continue;
            }
            if ($text !== null && $text !== '') {
                $hay = mb_strtolower(
                    $row['accession'] . ' ' . $row['name'] . ' ' . $row['systematic'] . ' '
                    . $row['other_names'] . ' ' . $row['legacy_id']
                );
                if (!str_contains($hay, $text)) {
                    continue;
                }
            }
            $out[] = $row;
        }

        return $out;
    }

    /** @return list<string> */
    public static function speciesList(): array
    {
        $s = [];
        foreach (self::origins() as $row) {
            $s[$row['species']] = true;
        }

        return array_keys($s);
    }

    /**
     * Chromosomes present for a species, in karyotype order (I, II, III, IV, V, ...),
     * not in string order, which put chrIX between chrIV and chrV.
     *
     * @return list<string>
     */
    public static function chromosomes(string $species): array
    {
        $c = [];
        foreach (self::origins() as $row) {
            if ($row['species'] === $species) {
                $c[$row['chromosome']] = true;
            }
        }
        $names = array_keys($c);
        usort($names, static fn (string $a, string $b): int
            => [self::chromosomeRank($a), $a] <=> [self::chromosomeRank($b), $b]);

        return $names;
    }

    /**
     * The karyotype position of a sequence name: chrIV, IV, chr4 and 4 all give 4.
     * A name that is not a chromosome number (MT, a contig) sorts after the
     * numbered ones.
     */
    public static function chromosomeRank(string $name): int
    {
        $n = self::chromosomeNumber($name);

        return $n ?? 1000;
    }

    /** The chromosome number named by chrIV, IV, iv, chr4 or 4; null if none. */
    public static function chromosomeNumber(string $name): ?int
    {
        $t = strtoupper(trim($name));
        if (str_starts_with($t, 'CHR')) {
            $t = substr($t, 3);
        } elseif (str_starts_with($t, 'CHROMOSOME')) {
            $t = substr($t, 10);
        }
        $t = trim($t, " _-");
        if ($t === '') {
            return null;
        }
        if (ctype_digit($t)) {
            $n = (int) $t;
            return $n > 0 ? $n : null;
        }
        if (preg_match('/^[IVXL]+$/', $t) !== 1) {
            return null;
        }
        $values = ['I' => 1, 'V' => 5, 'X' => 10, 'L' => 50];
        $n = 0;
        $len = strlen($t);
        for ($i = 0; $i < $len; $i++) {
            $v = $values[$t[$i]];
            $next = $i + 1 < $len ? $values[$t[$i + 1]] : 0;
            $n += $v < $next ? -$v : $v;
        }
        // Reject non-canonical numerals (IIII, VV) by writing the number back out.
        return self::roman($n) === $t ? $n : null;
    }

    private static function roman(int $n): string
    {
        $out = '';
        foreach (['L' => 50, 'XL' => 40, 'X' => 10, 'IX' => 9, 'V' => 5, 'IV' => 4, 'I' => 1] as $r => $v) {
            while ($n >= $v) {
                $out .= $r;
                $n -= $v;
            }
        }

        return $out;
    }

    /**
     * The stored sequence name(s) that a typed chromosome means, per species:
     * "IV", "chr4", "chriv" and "chrIV" all resolve to chrIV for S. cerevisiae,
     * and "1" or "chrI" to I for S. pombe. Exact stored names always match.
     *
     * @return array<string,string> species => stored chromosome name
     */
    public static function resolveChromosome(string $typed, ?string $species = null): array
    {
        $typed = trim($typed);
        $number = self::chromosomeNumber($typed);
        $out = [];
        foreach (self::speciesList() as $sp) {
            if ($species !== null && $species !== '' && $sp !== $species) {
                continue;
            }
            foreach (self::chromosomes($sp) as $c) {
                if (strcasecmp($c, $typed) === 0
                    || ($number !== null && self::chromosomeNumber($c) === $number)) {
                    $out[$sp] = $c;
                    break;
                }
            }
        }

        return $out;
    }

    /**
     * Rows in genome order: species as listed, then karyotype, then start.
     *
     * @param list<array<string,string>> $rows
     * @return list<array<string,string>>
     */
    public static function sortGenomic(array $rows): array
    {
        $speciesOrder = array_flip(self::speciesList());
        usort($rows, static fn (array $a, array $b): int => [
            $speciesOrder[$a['species']] ?? 99, self::chromosomeRank($a['chromosome']),
            $a['chromosome'], (int) $a['start'], (int) $a['end'],
        ] <=> [
            $speciesOrder[$b['species']] ?? 99, self::chromosomeRank($b['chromosome']),
            $b['chromosome'], (int) $b['start'], (int) $b['end'],
        ]);

        return $rows;
    }

    /**
     * The registered genome-wide datasets for a species, in registry order.
     *
     * @return list<array<string,string>>
     */
    public static function datasetsFor(string $species, bool $countingOnly = false): array
    {
        $out = [];
        foreach (self::release()['tiers']['datasets'] ?? [] as $d) {
            if (($d['species'] ?? '') !== $species) {
                continue;
            }
            if ($countingOnly && ($d['counts_towards_tier'] ?? '') !== 'yes') {
                continue;
            }
            $out[] = $d;
        }

        return $out;
    }

    /** True when at least one registered dataset counts towards the tier for this species. */
    public static function speciesIsScored(string $species): bool
    {
        return self::datasetsFor($species, true) !== [];
    }

    /** True when the element layer holds any record for this species. */
    public static function speciesHasElements(string $species): bool
    {
        foreach (self::elements() as $e) {
            if ($e['species'] === $species) {
                return true;
            }
        }

        return false;
    }

    /**
     * How many Confirmed origins of a scored species would fail the test that
     * Likely applies (at least two supporting datasets, one of them licensing).
     * Computed from origins.tsv, so it moves with the data.
     *
     * @return array<string, array{fail:int, confirmed:int}>
     */
    public static function confirmedCalibration(): array
    {
        $out = [];
        foreach (self::origins() as $o) {
            if ($o['status'] !== 'Confirmed' || !self::speciesIsScored($o['species'])) {
                continue;
            }
            // The Likely rule (3.0.0-trial.3): an MCM call and an Ok-seq peak.
            $kinds = array_filter(explode(';', $o['support_kinds'] ?? ''));
            $passes = in_array('licensing', $kinds, true) && in_array('firing', $kinds, true);
            $out[$o['species']] ??= ['fail' => 0, 'confirmed' => 0];
            $out[$o['species']]['confirmed']++;
            if (!$passes) {
                $out[$o['species']]['fail']++;
            }
        }

        return $out;
    }

    /**
     * Species by tier, for the tables on Home and Browse.
     *
     * @return array<string, array<string,int>>
     */
    public static function tierCountsBySpecies(): array
    {
        $out = [];
        foreach (self::speciesList() as $sp) {
            $out[$sp] = self::tierCounts($sp);
        }

        return $out;
    }

    /** Outbound link to the matching genome browser view. */
    /**
     * A URL for a static asset, carrying a short hash of the file's contents.
     * Browsers and edge caches key on the URL, so a changed stylesheet or logo
     * arrives as a new URL rather than waiting for someone's cache to expire.
     */
    public static function asset(string $path): string
    {
        $file = ORIDB_ROOT . '/' . ltrim($path, '/');
        // A vendored file's checksum is already recorded beside it (assets/vendor/SOURCE.json,
        // checked by tests/licences.py): the 5.7 MB browser bundle is not re-hashed on
        // every origin page view (code review A10).
        $vendored = self::vendorChecksums()[basename($file)] ?? '';
        if ($vendored !== '' && dirname($file) === ORIDB_ROOT . '/assets/vendor') {
            return $path . '?v=' . substr($vendored, 0, 8);
        }
        $hash = is_readable($file) ? substr(md5_file($file) ?: '', 0, 8) : '';
        return $hash === '' ? $path : $path . '?v=' . $hash;
    }

    /** @return array<string,string> file name => sha256, from assets/vendor/SOURCE.json */
    private static function vendorChecksums(): array
    {
        static $sums = null;
        if ($sums === null) {
            $sums = [];
            $path = ORIDB_ROOT . '/assets/vendor/SOURCE.json';
            $src = is_readable($path) ? json_decode((string) file_get_contents($path), true) : null;
            foreach ((array) ($src['files'] ?? []) as $name => $meta) {
                if (is_array($meta) && is_string($meta['sha256'] ?? null)) {
                    $sums[(string) $name] = $meta['sha256'];
                }
            }
        }

        return $sums;
    }

    /**
     * Outbound genome-browser links for an origin, each with an honest label.
     *
     * UCSC is opened with the OriDB hub attached (hubUrl), using the genome name and
     * URL parameter the hub itself declares (db= for a UCSC database, genome= for a
     * GenArk assembly), so the tracks the page talks about are the tracks that load.
     * Where the hub does not serve the record's assembly, or the hub description has
     * not been built, the link says so in its label rather than promising the hub.
     *
     * @return list<array{label:string, url:string, hub:bool}>
     */
    public static function browserLinks(array $origin): array
    {
        $pos = $origin['chromosome'] . ':' . $origin['start'] . '-' . $origin['end'];
        $hub = self::hub();
        $links = [];
        foreach ($hub['genomes'] ?? [] as $g) {
            if (($g['assembly'] ?? $g['genome'] ?? '') !== $origin['assembly']) {
                continue;
            }
            $links[] = [
                'label' => 'UCSC Genome Browser, with the OriDB data hub',
                'url' => 'https://genome.ucsc.edu/cgi-bin/hgTracks?'
                    . ($g['ucsc_param'] ?? 'db') . '=' . rawurlencode((string) $g['genome'])
                    . '&hubUrl=' . rawurlencode((string) ($hub['hub']['url'] ?? ''))
                    . '&position=' . rawurlencode($pos),
                'hub' => true,
            ];
            break;
        }
        // The species' own browser, from the species table (reference/species.tsv, in
        // release.json): offered always, or only when there is no hub link. The
        // assembly in the URL is the record's own, so a link cannot point at a build
        // the coordinates do not belong to - which is what OriDB v2 did.
        foreach (self::release()['species'] ?? [] as $sp) {
            if (($sp['species'] ?? '') !== $origin['species'] || ($sp['browser_url'] ?? '') === '') {
                continue;
            }
            if (($sp['browser_when'] ?? '') === 'always' || $links === []) {
                $links[] = [
                    'label' => (string) $sp['browser_label'],
                    'url' => strtr((string) $sp['browser_url'], [
                        '{assembly}' => rawurlencode($origin['assembly']),
                        '{position}' => rawurlencode($pos),
                    ]),
                    'hub' => false,
                ];
            }
        }

        return $links;
    }

    /** The first outbound browser link; kept for callers that want one URL. */
    public static function browserUrl(array $origin): string
    {
        return self::browserLinks($origin)[0]['url'] ?? '';
    }

    /**
     * Every negative ARS assay recorded against an origin, with how much of the
     * origin the tested fragment covers. "spans" means the fragment contains the
     * whole origin interval; otherwise it covers part of it. Several fragments can
     * together span a site (the row's ars_negative flag says so); "spans" is about
     * one fragment alone.
     *
     * @return list<array{record: array<string,string>, spans: bool, covered_pct: int}>
     */
    public static function negativeAssaysFor(array $origin): array
    {
        $s = (int) $origin['start'];
        $e = (int) $origin['end'];
        $width = max(1, $e - $s + 1);
        $out = [];
        foreach (self::evidenceFor($origin['accession']) as $r) {
            if (!self::isNegativeAssay($r)) {
                continue;
            }
            $fs = (int) $r['start'];
            $fe = (int) $r['end'];
            $overlap = max(0, min($e, $fe) - max($s, $fs) + 1);
            $out[] = [
                'record' => $r,
                'spans' => $fs <= $s && $fe >= $e,
                'covered_pct' => (int) floor(100 * $overlap / $width),
            ];
        }

        return $out;
    }

    /** A negative plasmid assay, as opposed to a positive assay or a 2D gel. */
    public static function isNegativeAssay(array $evidenceRow): bool
    {
        return str_contains($evidenceRow['method'], 'negative');
    }
}

<?php
declare(strict_types=1);

if (!defined('ORIDB_ROOT')) {
    // A library, not a page: reached directly over HTTP (php -S, or a server that
    // ignores .htaccess), it answers 404 and runs nothing (code review A8).
    http_response_code(404);
    exit;
}

/*
 * Where the released tables are read from (code review A2, A3).
 *
 * The Data facade (Data.php) asks a Store for rows; pages ask Data. Two stores answer
 * the same questions and are held to the same golden values and page tests:
 *
 *   TsvStore     reads the released .tsv files into memory, as the trial always has.
 *                Needs nothing beyond PHP.
 *   SqliteStore  reads a SQLite copy of the same files, built by PHP on first use into
 *                data/cache/ (and rebuilt whenever a table changes), with indexes for
 *                the lookups the pages make. Needs pdo_sqlite and a writable data/cache/.
 *
 * Data::store() chooses SqliteStore where it can and TsvStore otherwise; ORIDB_STORE=tsv
 * or ORIDB_STORE=sqlite in the environment forces one. The released files stay the
 * record: the SQLite file is a cache, never committed, never published.
 *
 * Every value comes back as a string, exactly as stored, and rows come back in file
 * order unless a query asks for genomic order. Both stores check every row against the
 * schema in release.json (column count, integers, allowed values, patterns, blanks)
 * before answering from it, so a damaged or hand-edited file is an error, not a page
 * that quietly shows something else (Phase 5, section 6).
 *
 * A condition is [column, operator, value]:
 *   '='  '!='   equality on the stored string
 *   'in'        value is a list of strings
 *   '>=' '<='   integer comparison (start and end)
 *   'has'       a ';'-separated list column contains the value
 *   'text'      value is a substring, case-insensitive, of any of the columns named in
 *               column (an array)
 */
interface Store
{
    /** A short name for diagnostics: "tsv" or "sqlite". */
    public function name(): string;

    /** The column names of a table, in file order. @return list<string> */
    public function columns(string $table): array;

    /**
     * Rows of a table. $columns limits the columns returned (null: all); $order is
     * 'file' or 'genomic' (species as first listed in origins.tsv, then karyotype,
     * chromosome name, start, end).
     *
     * @param list<array{0:string|list<string>,1:string,2:mixed}> $where
     * @param list<string>|null $columns
     * @return iterable<array<string,string>>
     */
    public function select(string $table, array $where = [], ?array $columns = null, string $order = 'file',
                           ?int $limit = null, int $offset = 0): iterable;

    /** @param list<array{0:string|list<string>,1:string,2:mixed}> $where */
    public function count(string $table, array $where = []): int;

    /**
     * Row counts by the distinct values of some columns, in order of first appearance.
     *
     * @param list<string> $by
     * @param list<array{0:string|list<string>,1:string,2:mixed}> $where
     * @return list<array<string,string|int>> each with the $by columns and 'n'
     */
    public function groupCount(string $table, array $by, array $where = []): array;
}

/** A released table that is not what the schema says it is. */
final class DataFileError extends RuntimeException
{
}

/**
 * Checks one row against the schema carried in release.json (its "schema" block, copied
 * by the build from schema/released_tables.json). The build checks every file in full
 * (bin/validate_schema.py); this guards the served copy against truncation, a hand edit
 * or a copy from another release. Keys and cross-table rules stay with the build.
 */
final class RowChecker
{
    /** As bin/validate_schema.py's TYPE_PATTERN. */
    private const TYPE_PATTERN = ['integer' => '-?\\d+', 'decimal' => '-?\\d+(\\.\\d+)?', 'pmid' => '\\d+'];

    /** @var array<string, list<array{name:string,type:string,allowed:?array,patterns:list<string>,blank:bool}>> */
    private array $tables = [];

    /** @param array<string,mixed> $schema release.json's schema block (may be empty) */
    public function __construct(array $schema)
    {
        foreach ((array) ($schema['tables'] ?? []) as $file => $t) {
            $cols = [];
            foreach ((array) ($t['columns'] ?? []) as $c) {
                $cols[] = [
                    'name' => (string) $c['name'],
                    'type' => (string) $c['type'],
                    'allowed' => isset($c['allowed']) ? array_flip(array_map('strval', (array) $c['allowed'])) : null,
                    'patterns' => array_map(
                        static fn (string $p): string => '/^(?:' . str_replace('/', '\/', $p) . ')$/u',
                        array_values(array_filter([$c['pattern'] ?? null, self::TYPE_PATTERN[(string) $c['type']] ?? null]))
                    ),
                    'blank' => array_key_exists('blank', $c) && $c['blank'] !== null,
                ];
            }
            $this->tables[preg_replace('/\.tsv$/', '', (string) $file)] = $cols;
        }
    }

    /**
     * The header must be the schema's columns, in order, when the schema knows the table.
     *
     * @param list<string> $header
     */
    public function checkHeader(string $table, array $header): void
    {
        if (!isset($this->tables[$table])) {
            return;
        }
        $want = array_column($this->tables[$table], 'name');
        if ($want !== $header) {
            throw new DataFileError("Data file {$table}.tsv has columns " . implode(',', $header)
                . '; release.json\'s schema says ' . implode(',', $want));
        }
    }

    /**
     * The rules of bin/validate_schema.py, value by value: a blank only where the schema
     * says what a blank means; each item (a list column is split on ";") one of the allowed
     * values where there are any, and matching the column's pattern and its type's.
     *
     * @param list<string> $fields
     */
    public function checkRow(string $table, array $fields, int $line): void
    {
        foreach ($this->tables[$table] ?? [] as $i => $c) {
            $v = $fields[$i];
            if ($v === '') {
                if (!$c['blank']) {
                    $this->fail($table, $line, $c['name'], $v, 'is blank, which the schema does not allow');
                }
                continue;
            }
            foreach ($c['type'] === 'list' ? explode(';', $v) : [$v] as $x) {
                if ($c['allowed'] !== null && !isset($c['allowed'][$x])) {
                    $this->fail($table, $line, $c['name'], $x, 'is not one of the allowed values');
                }
                foreach ($c['patterns'] as $re) {
                    if (preg_match($re, $x) !== 1) {
                        $this->fail($table, $line, $c['name'], $x, 'does not match ' . $re);
                    }
                }
            }
        }
    }

    private function fail(string $table, int $line, string $col, string $v, string $why): never
    {
        throw new DataFileError("Data file {$table}.tsv, line {$line}, column {$col}: "
            . var_export(mb_substr($v, 0, 60), true) . " {$why}");
    }
}

/**
 * Reads a released table line by line: the header, then each row as a list of fields,
 * checked for shape and against the schema. Shared by both stores, so they read the
 * same files the same way.
 *
 * @return Generator<int, list<string>> line number => fields
 */
function oridb_read_tsv(string $dir, string $table, RowChecker $checker, ?array &$header = null): Generator
{
    $path = $dir . '/' . $table . '.tsv';
    $fh = @fopen($path, 'rb');
    if ($fh === false) {
        throw new DataFileError("Cannot open data file: {$table}.tsv");
    }
    try {
        $header = explode("\t", rtrim((string) fgets($fh), "\r\n"));
        $checker->checkHeader($table, $header);
        $n = 1;
        $width = count($header);
        while (($line = fgets($fh)) !== false) {
            $n++;
            $line = rtrim($line, "\r\n");
            $fields = explode("\t", $line);
            // A row that does not fit the table is an error, never skipped: skipping it
            // once made a record vanish from every page with no diagnostic (code review A4).
            if ($line === '' || count($fields) !== $width) {
                throw new DataFileError("Malformed data file {$table}.tsv, line {$n}: "
                    . count($fields) . ' field(s), the header has ' . $width);
            }
            $checker->checkRow($table, $fields, $n);
            yield $n => $fields;
        }
    } finally {
        fclose($fh);
    }
}

/** Shared helpers: the genomic sort key and the in-memory condition test. */
final class StoreRules
{
    /** The karyotype position of a sequence name (Data::chromosomeRank). */
    public static function chromosomeRank(string $name): int
    {
        return Data::chromosomeRank($name);
    }

    /** @param array<string,string> $row */
    public static function matches(array $row, array $where): bool
    {
        foreach ($where as [$col, $op, $value]) {
            $ok = match ($op) {
                '=' => ($row[$col] ?? '') === (string) $value,
                '!=' => ($row[$col] ?? '') !== (string) $value,
                'in' => in_array($row[$col] ?? '', array_map('strval', (array) $value), true),
                '>=' => (int) ($row[$col] ?? 0) >= (int) $value,
                '<=' => (int) ($row[$col] ?? 0) <= (int) $value,
                'has' => in_array((string) $value, explode(';', $row[$col] ?? ''), true),
                'text' => self::textMatch($row, (array) $col, (string) $value),
                default => throw new InvalidArgumentException("Unknown operator {$op}"),
            };
            if (!$ok) {
                return false;
            }
        }

        return true;
    }

    /** @param array<string,string> $row @param list<string> $cols */
    private static function textMatch(array $row, array $cols, string $text): bool
    {
        $hay = [];
        foreach ($cols as $c) {
            $hay[] = $row[$c] ?? '';
        }

        return str_contains(mb_strtolower(implode(' ', $hay)), mb_strtolower($text));
    }
}

/** The released .tsv files, read whole into memory on first use (the trial's store). */
final class TsvStore implements Store
{
    /** @var array<string, list<array<string,string>>> */
    private array $tables = [];
    /** @var array<string, list<string>> */
    private array $headers = [];

    public function __construct(private string $dir, private RowChecker $checker)
    {
    }

    public function name(): string
    {
        return 'tsv';
    }

    /** @return list<array<string,string>> */
    private function table(string $name): array
    {
        if (!isset($this->tables[$name])) {
            $rows = [];
            $header = [];
            foreach (oridb_read_tsv($this->dir, $name, $this->checker, $header) as $fields) {
                $rows[] = array_combine($header, $fields);
            }
            $this->headers[$name] = $header;
            $this->tables[$name] = $rows;
        }

        return $this->tables[$name];
    }

    public function columns(string $table): array
    {
        $this->table($table);

        return $this->headers[$table];
    }

    public function select(string $table, array $where = [], ?array $columns = null, string $order = 'file',
                           ?int $limit = null, int $offset = 0): iterable
    {
        $rows = $where === [] ? $this->table($table)
            : array_values(array_filter($this->table($table), static fn (array $r): bool => StoreRules::matches($r, $where)));
        if ($order === 'genomic') {
            $rows = Data::sortGenomic($rows);
        }
        if ($offset > 0 || $limit !== null) {
            $rows = array_slice($rows, $offset, $limit);
        }
        if ($columns !== null) {
            $keep = array_flip($columns);
            $rows = array_map(static fn (array $r): array => array_intersect_key($r, $keep), $rows);
        }

        return $rows;
    }

    public function count(string $table, array $where = []): int
    {
        return $where === [] ? count($this->table($table)) : count((array) $this->select($table, $where));
    }

    public function groupCount(string $table, array $by, array $where = []): array
    {
        $out = [];
        foreach ($this->select($table, $where) as $r) {
            $key = [];
            foreach ($by as $c) {
                $key[$c] = $r[$c];
            }
            $k = implode("\t", $key);
            $out[$k] ??= $key + ['n' => 0];
            $out[$k]['n']++;
        }

        return array_values($out);
    }
}

/**
 * A SQLite copy of the released .tsv files, built on first use and read with indexed
 * queries, so a request reads the rows it needs rather than whole tables (A2).
 */
final class SqliteStore implements Store
{
    /** Bump when the layout of the cache file changes; old files are then rebuilt. */
    private const LAYOUT = 1;
    /** Columns indexed for lookups, per table. */
    private const INDEXES = [
        'origins' => [['accession'], ['species', 'status'], ['species', 'chromosome']],
        'evidence' => [['accession'], ['pmid']],
        'evidence_matrix' => [['accession']],
        'calls' => [['origin']],
        'v2_sources' => [['accession'], ['pmid']],
        'v2_associations' => [['accession'], ['v2_accession']],
        'elements' => [['species'], ['accession']],
        'retired' => [['accession']],
        'studies' => [['pmid']],
    ];

    private PDO $db;
    /** @var array<string, list<string>> */
    private array $headers = [];

    private function __construct(PDO $db)
    {
        $this->db = $db;
        foreach ($db->query('SELECT tbl, cols FROM _tables') as $r) {
            $this->headers[(string) $r['tbl']] = explode("\t", (string) $r['cols']);
        }
    }

    public function name(): string
    {
        return 'sqlite';
    }

    /**
     * The store for the data files in $dir, building its cache file if needed; null
     * when SQLite cannot be used here (no pdo_sqlite, or no writable cache directory
     * and no current cache file), so the caller falls back to TsvStore.
     *
     * @param list<string> $tables the released tables (release.json "files")
     */
    public static function open(string $dir, array $tables, RowChecker $checker): ?self
    {
        if (!extension_loaded('pdo_sqlite')) {
            return null;
        }
        $cache = $dir . '/cache';
        $key = self::key($dir, $tables);
        $file = $cache . '/oridb-' . $key . '.sqlite';
        if (!is_file($file)) {
            if (!self::build($dir, $tables, $checker, $cache, $file)) {
                return null;
            }
        }
        $db = new PDO('sqlite:' . $file, null, null, [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        ]);
        $db->exec('PRAGMA query_only = 1');

        return new self($db);
    }

    /**
     * Names the cache file after what it was built from: the layout, and the name, size
     * and modification time of release.json and of every table. Any change to a file
     * gives a new name, so a stale cache is never read.
     *
     * @param list<string> $tables
     */
    private static function key(string $dir, array $tables): string
    {
        $parts = ['layout' . self::LAYOUT];
        foreach (array_merge(['release.json'], array_map(static fn (string $t): string => $t . '.tsv', $tables)) as $f) {
            $st = @stat($dir . '/' . $f);
            $parts[] = $f . ':' . ($st === false ? '-' : $st['size'] . ':' . $st['mtime']);
        }

        return substr(hash('sha256', implode('|', $parts)), 0, 16);
    }

    /** @param list<string> $tables */
    private static function build(string $dir, array $tables, RowChecker $checker, string $cache, string $file): bool
    {
        if (!is_dir($cache) && !@mkdir($cache, 0o755) && !is_dir($cache)) {
            return false;
        }
        if (!is_writable($cache)) {
            return false;
        }
        // One builder at a time; a request that finds the lock held is answered from the
        // .tsv files rather than waiting.
        $lock = @fopen($cache . '/build.lock', 'c');
        if ($lock === false) {
            return false;
        }
        try {
            if (!flock($lock, LOCK_EX | LOCK_NB)) {
                return false;
            }
            if (is_file($file)) {
                return true;
            }
            $tmp = $file . '.tmp-' . getmypid();
            @unlink($tmp);
            $db = new PDO('sqlite:' . $tmp, null, null, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
            $db->exec('PRAGMA journal_mode = OFF');
            $db->exec('PRAGMA synchronous = OFF');
            $db->beginTransaction();
            $db->exec('CREATE TABLE _tables (tbl TEXT PRIMARY KEY, cols TEXT NOT NULL)');
            $db->exec('CREATE TABLE _links (tbl TEXT NOT NULL, col TEXT NOT NULL, value TEXT NOT NULL, row INTEGER NOT NULL)');
            $speciesOrder = [];
            foreach ($tables as $t) {
                self::load($db, $dir, $t, $checker, $speciesOrder);
            }
            $db->exec('CREATE INDEX _links_lookup ON _links (tbl, col, value)');
            $db->commit();
            $db = null;
            if (!@rename($tmp, $file)) {
                @unlink($tmp);
                return false;
            }
            // Caches built from earlier copies of the data are of no further use.
            foreach (glob($cache . '/oridb-*.sqlite') ?: [] as $old) {
                if ($old !== $file) {
                    @unlink($old);
                }
            }

            return true;
        } catch (DataFileError $e) {
            throw $e;
        } catch (Throwable $e) {
            error_log('OriDB: could not build the SQLite cache, reading the .tsv files: ' . $e->getMessage());
            if (isset($tmp)) {
                @unlink($tmp);
            }

            return false;
        } finally {
            flock($lock, LOCK_UN);
            fclose($lock);
        }
    }

    /** @param array<string,int> $speciesOrder */
    private static function load(PDO $db, string $dir, string $table, RowChecker $checker, array &$speciesOrder): void
    {
        $header = [];
        $rows = oridb_read_tsv($dir, $table, $checker, $header);
        $rows->current();   // reads the header
        $q = static fn (string $c): string => '"' . str_replace('"', '""', $c) . '"';
        $cols = array_map($q, $header);
        $hasPlace = in_array('chromosome', $header, true) && in_array('start', $header, true);
        $hasSpecies = in_array('species', $header, true);
        $db->exec('CREATE TABLE ' . $q($table) . ' (_row INTEGER PRIMARY KEY, ' . implode(', ', array_map(
            static fn (string $c): string => $c . ' TEXT NOT NULL', $cols))
            . ', _sp INTEGER, _chr INTEGER, _start INTEGER, _end INTEGER)');
        $db->prepare('INSERT INTO _tables (tbl, cols) VALUES (?, ?)')->execute([$table, implode("\t", $header)]);
        $ins = $db->prepare('INSERT INTO ' . $q($table) . ' (_row, ' . implode(', ', $cols) . ', _sp, _chr, _start, _end) VALUES ('
            . implode(', ', array_fill(0, count($cols) + 5, '?')) . ')');
        $link = $db->prepare('INSERT INTO _links (tbl, col, value, row) VALUES (?, ?, ?, ?)');
        $listCols = [];
        foreach ($header as $i => $c) {
            if (in_array($c, ['origin_accessions', 'linked_origins', 'flags', 'support_kinds'], true)) {
                $listCols[$i] = $c;
            }
        }
        $iSp = array_search('species', $header, true);
        $iChr = array_search('chromosome', $header, true);
        $iStart = array_search('start', $header, true);
        $iEnd = array_search('end', $header, true);
        $row = 0;
        foreach ($rows as $fields) {
            $row++;
            $sp = null;
            if ($hasSpecies && $table === 'origins') {
                $speciesOrder[$fields[$iSp]] ??= count($speciesOrder);
            }
            if ($hasSpecies) {
                $sp = $speciesOrder[$fields[$iSp]] ?? 99;
            }
            $chr = $hasPlace ? StoreRules::chromosomeRank($fields[$iChr]) : null;
            $start = $hasPlace && $fields[$iStart] !== '' ? (int) $fields[$iStart] : null;
            $end = $hasPlace && $iEnd !== false && $fields[$iEnd] !== '' ? (int) $fields[$iEnd] : null;
            $ins->execute(array_merge([$row], $fields, [$sp, $chr, $start, $end]));
            foreach ($listCols as $i => $c) {
                foreach (array_unique(array_filter(explode(';', $fields[$i]), 'strlen')) as $v) {
                    $link->execute([$table, $c, $v, $row]);
                }
            }
        }
        foreach (self::INDEXES[$table] ?? [] as $n => $idx) {
            $db->exec('CREATE INDEX ' . $q($table . '_' . $n) . ' ON ' . $q($table) . ' (' . implode(', ', array_map($q, $idx)) . ')');
        }
        if ($hasPlace) {
            $db->exec('CREATE INDEX ' . $q($table . '_place') . ' ON ' . $q($table) . ' (_sp, _chr, "chromosome", _start, _end)');
        }
    }

    public function columns(string $table): array
    {
        if (!isset($this->headers[$table])) {
            throw new DataFileError("No such data table: {$table}");
        }

        return $this->headers[$table];
    }

    /** @return array{0:string, 1:list<mixed>} */
    private function whereSql(string $table, array $where): array
    {
        $q = static fn (string $c): string => '"' . str_replace('"', '""', $c) . '"';
        $header = $this->columns($table);
        $known = static function (string $c) use ($header, $table): string {
            if (!in_array($c, $header, true)) {
                throw new InvalidArgumentException("No column {$c} in {$table}");
            }
            return $c;
        };
        $sql = [];
        $args = [];
        foreach ($where as [$col, $op, $value]) {
            switch ($op) {
                case '=':
                case '!=':
                    $sql[] = 't.' . $q($known($col)) . ($op === '=' ? ' = ?' : ' <> ?');
                    $args[] = (string) $value;
                    break;
                case 'in':
                    $vals = array_map('strval', (array) $value);
                    if ($vals === []) {
                        $sql[] = '0';
                        break;
                    }
                    $sql[] = 't.' . $q($known($col)) . ' IN (' . implode(', ', array_fill(0, count($vals), '?')) . ')';
                    array_push($args, ...$vals);
                    break;
                case '>=':
                case '<=':
                    $c = $known($col);
                    $sql[] = (in_array($c, ['start', 'end'], true) ? 't._' . $c : 'CAST(t.' . $q($c) . ' AS INTEGER)') . ' ' . $op . ' ?';
                    $args[] = (int) $value;
                    break;
                case 'has':
                    $sql[] = 't._row IN (SELECT row FROM _links WHERE tbl = ? AND col = ? AND value = ?)';
                    array_push($args, $table, $known($col), (string) $value);
                    break;
                case 'text':
                    $hay = implode(" || ' ' || ", array_map(static fn (string $c): string => 't.' . $q($known($c)), (array) $col));
                    $sql[] = 'lower(' . $hay . ") LIKE ? ESCAPE '\\'";
                    $args[] = '%' . addcslashes(mb_strtolower((string) $value), '%_\\') . '%';
                    break;
                default:
                    throw new InvalidArgumentException("Unknown operator {$op}");
            }
        }

        return [$sql === [] ? '' : ' WHERE ' . implode(' AND ', $sql), $args];
    }

    public function select(string $table, array $where = [], ?array $columns = null, string $order = 'file',
                           ?int $limit = null, int $offset = 0): iterable
    {
        $q = static fn (string $c): string => '"' . str_replace('"', '""', $c) . '"';
        $header = $this->columns($table);
        $cols = $columns ?? $header;
        foreach ($cols as $c) {
            if (!in_array($c, $header, true)) {
                throw new InvalidArgumentException("No column {$c} in {$table}");
            }
        }
        [$w, $args] = $this->whereSql($table, $where);
        $sql = 'SELECT ' . implode(', ', array_map(static fn (string $c): string => 't.' . $q($c), $cols))
            . ' FROM ' . $q($table) . ' t' . $w
            . ($order === 'genomic' ? ' ORDER BY t._sp, t._chr, t."chromosome", t._start, t._end, t._row' : ' ORDER BY t._row');
        if ($limit !== null || $offset > 0) {
            $sql .= ' LIMIT ' . ($limit ?? -1) . ' OFFSET ' . max(0, $offset);
        }
        $st = $this->db->prepare($sql);
        $st->execute($args);
        while (($r = $st->fetch()) !== false) {
            yield array_map('strval', $r);
        }
    }

    public function count(string $table, array $where = []): int
    {
        [$w, $args] = $this->whereSql($table, $where);
        $st = $this->db->prepare('SELECT COUNT(*) FROM "' . str_replace('"', '""', $table) . '" t' . $w);
        $st->execute($args);

        return (int) $st->fetchColumn();
    }

    public function groupCount(string $table, array $by, array $where = []): array
    {
        $q = static fn (string $c): string => '"' . str_replace('"', '""', $c) . '"';
        $header = $this->columns($table);
        foreach ($by as $c) {
            if (!in_array($c, $header, true)) {
                throw new InvalidArgumentException("No column {$c} in {$table}");
            }
        }
        [$w, $args] = $this->whereSql($table, $where);
        $cols = implode(', ', array_map(static fn (string $c): string => 't.' . $q($c), $by));
        $st = $this->db->prepare('SELECT ' . $cols . ', COUNT(*) AS n, MIN(t._row) AS first FROM ' . $q($table) . ' t'
            . $w . ' GROUP BY ' . $cols . ' ORDER BY first');
        $st->execute($args);
        $out = [];
        foreach ($st->fetchAll() as $r) {
            $row = [];
            foreach ($by as $c) {
                $row[$c] = (string) $r[$c];
            }
            $row['n'] = (int) $r['n'];
            $out[] = $row;
        }

        return $out;
    }
}

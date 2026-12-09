<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

$q      = trim((string) (is_string($_GET['q'] ?? null) ? $_GET['q'] : ''));
$region = trim((string) (is_string($_GET['region'] ?? null) ? $_GET['region'] : ''));
$total  = count(Data::origins());
$limit  = 200;

$speciesList = Data::speciesList();
$species = isset($_GET['species']) && in_array($_GET['species'], $speciesList, true)
    ? (string) $_GET['species']
    : '';

/**
 * Read a region as typed. Accepts chrIV:462000-463000, IV:462,000-463,000,
 * chr4 462000 463000, the en dash the site itself prints, ".." and a single
 * position. Returns null when the text is not a region.
 *
 * @return array{chr:string, from:?int, to:?int}|null
 */
$parseRegion = static function (string $text): ?array {
    $t = str_replace(["\u{2013}", "\u{2014}", "\u{2212}", "\u{2010}", "\u{2011}"], '-', $text);
    $t = trim($t);
    $re = '/^([A-Za-z0-9_.]+?)\s*(?:[:\s]\s*([\d,]+)\s*(?:(?:-|\.\.|\s|to)\s*([\d,]+))?)?$/i';
    if (preg_match($re, $t, $m) !== 1) {
        return null;
    }
    $from = ($m[2] ?? '') !== '' ? (int) str_replace(',', '', $m[2]) : null;
    $to = ($m[3] ?? '') !== '' ? (int) str_replace(',', '', $m[3]) : null;
    if ($from !== null && $to !== null && $to < $from) {
        [$from, $to] = [$to, $from];
    }

    return ['chr' => $m[1], 'from' => $from, 'to' => $to];
};

$mode = '';          // 'region', 'point' or 'text'
$results = [];       // list of [origin, matched-on or distance note]
$notes = [];
$error = '';

// The name box also takes a region, so the box on Home can be used for either.
$regionText = $region;
if ($regionText === '' && $q !== '') {
    $p = $parseRegion($q);
    if ($p !== null && $p['from'] !== null && Data::resolveChromosome($p['chr'], $species) !== []) {
        $regionText = $q;
    }
}

if ($regionText !== '') {
    $p = $parseRegion($regionText);
    $resolved = $p !== null ? Data::resolveChromosome($p['chr'], $species) : [];
    if ($p === null) {
        $error = 'Could not read that as a region. Try chrIV:462000-463000 or IV:462,000-463,000.';
    } elseif ($resolved === []) {
        $error = 'No chromosome called "' . $p['chr'] . '"'
            . ($species !== '' ? ' in ' . $species : '') . '.';
    } else {
        if (count($resolved) > 1) {
            $parts = [];
            foreach ($resolved as $sp => $c) {
                $parts[] = $c . ' in ' . species_abbrev($sp);
            }
            $notes[] = 'That chromosome name exists in more than one species, so this shows '
                . implode(' and ', $parts) . '. Choose a species to narrow it.';
        }
        $rows = [];
        foreach ($resolved as $sp => $c) {
            foreach (Data::query(species: $sp, chromosome: $c) as $o) {
                $rows[] = $o;
            }
        }
        $rows = Data::sortGenomic($rows);
        if ($p['from'] !== null && $p['to'] === null) {
            // One position: the origins containing it, or else the nearest on each side.
            $mode = 'point';
            $pos = $p['from'];
            $inside = array_values(array_filter($rows,
                static fn (array $o): bool => (int) $o['start'] <= $pos && (int) $o['end'] >= $pos));
            if ($inside !== []) {
                foreach ($inside as $o) {
                    $results[] = [$o, 'contains this position'];
                }
            } else {
                $notes[] = 'No origin contains position ' . bp($pos) . '; the nearest on each side are shown.';
                foreach ($resolved as $sp => $c) {
                    $left = null;
                    $right = null;
                    foreach ($rows as $o) {
                        if ($o['species'] !== $sp) {
                            continue;
                        }
                        if ((int) $o['end'] < $pos) {
                            $left = $o;
                        } elseif ($right === null && (int) $o['start'] > $pos) {
                            $right = $o;
                        }
                    }
                    if ($left !== null) {
                        $results[] = [$left, bp($pos - (int) $left['end']) . ' bp to the left'];
                    }
                    if ($right !== null) {
                        $results[] = [$right, bp((int) $right['start'] - $pos) . ' bp to the right'];
                    }
                }
            }
        } else {
            $mode = 'region';
            foreach ($rows as $o) {
                if ($p['from'] !== null && (int) $o['end'] < $p['from']) {
                    continue;
                }
                if ($p['to'] !== null && (int) $o['start'] > $p['to']) {
                    continue;
                }
                $results[] = [$o, ''];
            }
        }
    }
} elseif ($q !== '') {
    // Name search. Exact matches first, then prefixes, then any substring; each
    // row says which field matched, so ARS1 is not left unexplained under ARS416.
    $mode = 'text';
    $needle = mb_strtolower($q);
    $fields = [
        'accession' => 'accession',
        'name' => 'name',
        'other_names' => 'other name',
        'systematic' => 'systematic name',
        'legacy_id' => 'OriDB v2 record',
    ];
    $scored = [];
    foreach (Data::query(species: $species ?: null, text: $q) as $o) {
        $best = null;
        foreach ($fields as $col => $label) {
            $values = $col === 'other_names'
                ? array_filter(array_map('trim', explode(',', $o[$col] ?? '')))
                : [(string) ($o[$col] ?? '')];
            foreach ($values as $v) {
                $lv = mb_strtolower($v);
                if ($lv === '' || !str_contains($lv, $needle)) {
                    continue;
                }
                $rank = $lv === $needle ? 0 : (str_starts_with($lv, $needle) ? 1 : 2);
                if ($best === null || $rank < $best[0]) {
                    $best = [$rank, $label . ($col === 'name' || $col === 'accession' ? '' : ': ' . $v)];
                }
            }
        }
        $best ??= [3, ''];
        $scored[] = [$best[0], $o, ($best[0] === 0 ? 'exact ' : '') . $best[1]];
    }
    $order = array_flip(array_map(static fn (array $o): string => $o['accession'], Data::sortGenomic(
        array_map(static fn (array $s): array => $s[1], $scored))));
    usort($scored, static fn (array $a, array $b): int
        => [$a[0], $order[$a[1]['accession']]] <=> [$b[0], $order[$b[1]['accession']]]);
    foreach ($scored as $s) {
        $results[] = [$s[1], $s[2]];
    }
}

$title = 'Search';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>Search</h1>

<?php if (defined('ORIDB_STATIC')): ?>
  <div class="note">
    <strong>Search needs the live site.</strong>
    This is a static preview, which runs no code, so queries cannot be answered here. Use the
    search on <a href="https://v3.oridb.org/search.php">v3.oridb.org</a>, or
    <a href="browse.php">browse</a> the <?= h(bp($total)) ?> origins: every one has its own page,
    and your browser&rsquo;s find-in-page works on the browse tables.
  </div>
<?php else: ?>

<?php
$speciesSelect = static function (string $id) use ($speciesList, $species): void { ?>
  <div>
    <label for="<?= h($id) ?>">Species</label>
    <select name="species" id="<?= h($id) ?>">
      <option value="">any</option>
      <?php foreach ($speciesList as $s): ?>
        <option value="<?= h($s) ?>"<?= $s === $species ? ' selected' : '' ?>><?= h($s) ?></option>
      <?php endforeach; ?>
    </select>
  </div>
<?php }; ?>

<form class="filters" method="get" action="search.php" aria-label="Search by name">
  <div>
    <label for="q">Name, other name or accession</label>
    <input type="text" name="q" id="q" value="<?= h($q) ?>" size="28" aria-describedby="q-help">
  </div>
  <?php $speciesSelect('species-q'); ?>
  <button type="submit">Search</button>
</form>
<p class="help" id="q-help">
  Matches any part of the accession, name, other names, systematic name or OriDB v2 record, ignoring
  case; exact matches are listed first. Examples:
  <a href="<?= h(u('search.php', ['q' => 'ARS1'])) ?>">ARS1</a>,
  <a href="<?= h(u('search.php', ['q' => 'ODB-SC-0144'])) ?>">ODB-SC-0144</a>,
  <a href="<?= h(u('search.php', ['q' => 'IV-462'])) ?>">IV-462</a>.
  Gene names are not searched.
</p>

<form class="filters" method="get" action="search.php" aria-label="Search by region">
  <div>
    <label for="region">Genomic region or position</label>
    <input type="text" name="region" id="region" value="<?= h($region) ?>" size="28" aria-describedby="region-help">
  </div>
  <?php $speciesSelect('species-region'); ?>
  <button type="submit">Search</button>
</form>
<p class="help" id="region-help">
  Chromosome and coordinates, 1-based: <span class="mono">chrIV:462000-463000</span>,
  <span class="mono">IV:462,000&ndash;463,000</span> or <span class="mono">chr4 462000 463000</span>.
  A single position lists the origin containing it, or the nearest on each side.
  <em>S.&nbsp;pombe</em> chromosomes are I, II and III; choose the species when a name exists in both.
</p>

<?php endif; ?>

<?php if ($error !== ''): ?>
  <div class="note"><?= h($error) ?></div>
<?php endif; ?>
<?php foreach ($notes as $n): ?>
  <p class="note"><?= h($n) ?></p>
<?php endforeach; ?>

<?php if (($q !== '' || $region !== '') && $error === ''): ?>
  <p>
    <?= h(n_of(count($results), 'match', 'matches')) ?>.
    <?php if (count($results) > $limit): ?>
      <strong>Showing the first <?= h((string) $limit) ?> of <?= h(bp(count($results))) ?><?=
        $mode === 'text' ? ', best matches first' : ', in genome order' ?>.</strong>
      Narrow the search or choose a species to see the rest.
    <?php endif; ?>
  </p>
  <?php if ($results === []): ?>
    <div class="note">
      <strong>Nothing found.</strong>
      This release holds <?= h(bp($total)) ?> origins, including every origin OriDB v2 listed, so a
      name from v2 should match. Try a shorter fragment such as <span class="mono">ARS30</span>,
      an accession such as <span class="mono">ODB-SC-0042</span>, or
      <a href="browse.php">browse a chromosome</a>.
    </div>
  <?php else: ?>
  <div class="tablewrap">
  <table>
    <thead><tr><th scope="col">Accession</th><th scope="col">Name</th><th scope="col">Tier</th>
      <th scope="col">Species</th><th scope="col">Position</th><th scope="col" class="num">Width</th>
      <?php if ($mode === 'text'): ?><th scope="col">Matched on</th><?php endif; ?>
      <?php if ($mode === 'point'): ?><th scope="col">Relation to the position</th><?php endif; ?></tr></thead>
    <tbody>
    <?php foreach (array_slice($results, 0, $limit) as [$o, $why]): ?>
      <tr>
        <td class="mono"><a href="<?= h(u('origin.php', ['id' => $o['accession']])) ?>"><?= h($o['accession']) ?></a></td>
        <td><?= $o['name'] !== '' ? h($o['name']) : empty_mark('n/a') ?></td>
        <td><span class="tag <?= h(tier_class($o['status'])) ?>"><?= h($o['status']) ?></span></td>
        <td><em><?= h(species_abbrev($o['species'])) ?></em></td>
        <td class="mono"><?= h($o['chromosome']) ?>:<?= h(bp($o['start'])) ?>&ndash;<?= h(bp($o['end'])) ?></td>
        <td class="num"><?= h(bp((int) $o['end'] - (int) $o['start'] + 1)) ?>&nbsp;bp</td>
        <?php if ($mode === 'text' || $mode === 'point'): ?><td><?= h($why) ?></td><?php endif; ?>
      </tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
  <?php endif; ?>
<?php endif; ?>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

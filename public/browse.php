<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

$speciesList = Data::speciesList();
$species = isset($_GET['species']) && in_array($_GET['species'], $speciesList, true)
    ? (string) $_GET['species']
    : $speciesList[0];
$chromosomes = Data::chromosomes($species);
$chromosome = isset($_GET['chr']) && in_array($_GET['chr'], $chromosomes, true) ? (string) $_GET['chr'] : '';

$tiers   = array_keys(Data::tierCounts($species));
$tier    = isset($_GET['tier']) && in_array($_GET['tier'], $tiers, true) ? (string) $_GET['tier'] : '';
// The ARS-negative flag (URL parameter "refuted", kept so old links work) is orthogonal to the tier: a site can be Confirmed and ARS-negative.
$refuted = in_array($_GET['refuted'] ?? '', ['yes', 'no'], true) ? (string) $_GET['refuted'] : '';

$rows    = Data::sortGenomic(Data::query(species: $species, chromosome: $chromosome ?: null,
                       tier: $tier ?: null, arsNegative: $refuted ?: null));
$counts  = Data::tierCounts($species);
$perPage = 100;
$page    = max(1, (int) ($_GET['page'] ?? 1));
$pages   = max(1, (int) ceil(count($rows) / $perPage));
$page    = min($page, $pages);
$slice   = array_slice($rows, ($page - 1) * $perPage, $perPage);

$title = 'Browse';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>Browse origins</h1>

<?php if (defined('ORIDB_STATIC')): ?>
  <p class="small">
    Static preview: filtering needs the live site. Showing <em><?= h($species) ?></em>.
    <?php foreach ($speciesList as $alt): if ($alt === $species) { continue; } ?>
      Switch to <a href="<?= h(u('browse.php', ['species' => $alt, 'page' => 1])) ?>"><em><?= h($alt) ?></em></a>.
    <?php endforeach; ?>
  </p>
<?php else: ?>
<form class="filters" method="get" action="browse.php">
  <div>
    <label for="species">Species</label>
    <select name="species" id="species">
      <?php foreach ($speciesList as $s): ?>
        <option value="<?= h($s) ?>"<?= $s === $species ? ' selected' : '' ?>><?= h($s) ?></option>
      <?php endforeach; ?>
    </select>
  </div>
  <div>
    <label for="chr">Chromosome</label>
    <select name="chr" id="chr">
      <option value="">all</option>
      <?php foreach ($chromosomes as $c): ?>
        <option value="<?= h($c) ?>"<?= $c === $chromosome ? ' selected' : '' ?>><?= h($c) ?></option>
      <?php endforeach; ?>
    </select>
  </div>
  <div>
    <label for="tier">Tier</label>
    <select name="tier" id="tier">
      <option value="">all</option>
      <?php foreach ($tiers as $t): ?>
        <option value="<?= h($t) ?>"<?= $t === $tier ? ' selected' : '' ?>><?= h($t) ?></option>
      <?php endforeach; ?>
    </select>
  </div>
  <div>
    <label for="refuted">ARS-negative flag</label>
    <select name="refuted" id="refuted">
      <option value="">either</option>
      <option value="yes"<?= $refuted === 'yes' ? ' selected' : '' ?>>flagged ARS-negative</option>
      <option value="no"<?= $refuted === 'no' ? ' selected' : '' ?>>not flagged</option>
    </select>
  </div>
  <button type="submit">Apply</button>
</form>
<?php endif; ?>

<p class="legend">
  <em><?= h(species_abbrev($species)) ?></em>:
  <?php $i = 0; foreach ($counts as $t => $n): ?><?= $i++ > 0 ? ', ' : '' ?><a href="<?= h(browse_url($species, $t)) ?>"><?= h(bp($n)) ?> <?= h($t) ?></a><?php endforeach; ?>.
  <a href="guide.php#tiers">What the tiers mean</a>; the
  <span class="tag warn">ARS-negative</span> flag is <a href="guide.php#ars-negative">explained in the Guide</a>.
  <em>Direct assay</em> lists the positive ARS assays and 2D gels recorded for an origin.
</p>
<p><?= h(n_of(count($rows), 'origin')) ?> match. Showing
  <?php if ($rows !== []): ?><?= h(bp(($page - 1) * $perPage + 1)) ?>&ndash;<?= h(bp(min(count($rows), $page * $perPage))) ?>,<?php endif; ?>
  page <?= h((string) $page) ?> of <?= h((string) $pages) ?>, in genome order.</p>

<div class="tablewrap">
<table>
  <thead>
    <tr><th scope="col">Accession</th><th scope="col">Name</th><th scope="col">Tier</th><th scope="col">Systematic name</th><th scope="col">Chromosome</th>
        <th scope="col" class="num">Start</th><th scope="col" class="num">End</th><th scope="col" class="num">Width (bp)</th><th scope="col">Direct assay</th></tr>
  </thead>
  <tbody>
  <?php foreach ($slice as $o): ?>
    <tr>
      <td class="mono"><a href="<?= h(u('origin.php', ['id' => $o['accession']])) ?>"><?= h($o['accession']) ?></a></td>
      <td><?= $o['name'] !== '' ? h($o['name']) : empty_mark('n/a') ?></td>
      <td><span class="tag <?= h(tier_class($o['status'])) ?>"><?= h($o['status']) ?></span>
          <?php if (($o['ars_negative'] ?? 'no') === 'yes'): ?>
            <span class="tag warn">ARS-negative</span>
          <?php endif; ?></td>
      <td class="mono"><?= h($o['systematic']) ?></td>
      <td><?= h($o['chromosome']) ?></td>
      <td class="num"><?= h(bp($o['start'])) ?></td>
      <td class="num"><?= h(bp($o['end'])) ?></td>
      <td class="num"><?= h(bp((int) $o['end'] - (int) $o['start'] + 1)) ?></td>
      <td><?= $o['evidence'] !== '' ? h(str_replace(';', ', ', $o['evidence'])) : empty_mark('none') ?></td>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>

<div class="pager">
  <?php if ($page > 1): ?>
    <a href="<?= h(u('browse.php', ['species' => $species, 'chr' => $chromosome, 'tier' => $tier, 'refuted' => $refuted, 'page' => $page - 1])) ?>">&larr; Previous</a>
  <?php endif; ?>
  <?php if ($page < $pages): ?>
    <a href="<?= h(u('browse.php', ['species' => $species, 'chr' => $chromosome, 'tier' => $tier, 'refuted' => $refuted, 'page' => $page + 1])) ?>">Next &rarr;</a>
  <?php endif; ?>
</div>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

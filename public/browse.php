<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

// Until 3.0.0-trial.3.2 the ARS-negative filter was the parameter "refuted" (site review
// R016). An old link is answered with a permanent redirect to the same view.
if (isset($_GET['refuted']) && !defined('ORIDB_STATIC')) {
    $query = [];
    foreach ($_GET as $k => $v) {
        $query[$k === 'refuted' ? 'ars_negative' : $k] = $v;
    }
    http_response_code(301);
    header('Location: ' . u('browse.php', $query));
    exit;
}

$speciesList = Data::speciesList();
$species = isset($_GET['species']) && in_array($_GET['species'], $speciesList, true)
    ? (string) $_GET['species']
    : $speciesList[0];
$chromosomes = Data::chromosomes($species);
$chromosome = isset($_GET['chr']) && in_array($_GET['chr'], $chromosomes, true) ? (string) $_GET['chr'] : '';

$tiers   = array_keys(Data::tierCounts($species));
$tier    = isset($_GET['tier']) && in_array($_GET['tier'], $tiers, true) ? (string) $_GET['tier'] : '';
// The ARS-negative flag is orthogonal to the tier: an origin can be Confirmed and ARS-negative.
$arsNegative = in_array($_GET['ars_negative'] ?? '', ['yes', 'no'], true) ? (string) $_GET['ars_negative'] : '';

$filter  = Data::originFilter(species: $species, chromosome: $chromosome ?: null,
                       tier: $tier ?: null, arsNegative: $arsNegative ?: null);
$counts  = Data::tierCounts($species);
$perPage = 100;
$nRows   = Data::count('origins', $filter);
$page    = max(1, (int) ($_GET['page'] ?? 1));
$pages   = max(1, (int) ceil($nRows / $perPage));
$page    = min($page, $pages);
$slice   = Data::queryPage($filter, $perPage, ($page - 1) * $perPage)['rows'];

$title = 'Browse';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>Browse origins</h1>

<?php if (defined('ORIDB_STATIC')): ?>
  <p class="small">
    Static preview: filtering needs the live website. Showing <em><?= h($species) ?></em>.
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
    <label for="ars_negative">ARS-negative flag</label>
    <select name="ars_negative" id="ars_negative">
      <option value="">either</option>
      <option value="yes"<?= $arsNegative === 'yes' ? ' selected' : '' ?>>flagged ARS-negative</option>
      <option value="no"<?= $arsNegative === 'no' ? ' selected' : '' ?>>not flagged</option>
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
<p><?= h(n_of($nRows, 'origin')) ?> match. Showing
  <?php if ($nRows > 0): ?><?= h(bp(($page - 1) * $perPage + 1)) ?>&ndash;<?= h(bp(min($nRows, $page * $perPage))) ?>,<?php endif; ?>
  page <?= h((string) $page) ?> of <?= h((string) $pages) ?>, in genome order.</p>

<div class="tablewrap">
<table>
  <thead>
    <tr><th scope="col">Accession</th><th scope="col">Name</th><th scope="col">Tier</th><th scope="col">Chromosome</th>
        <th scope="col" class="num">Start</th><th scope="col" class="num">End</th><th scope="col" class="num">Width (bp)</th><th scope="col">Direct assay</th></tr>
  </thead>
  <tbody>
  <?php foreach ($slice as $o): ?>
    <tr>
      <td class="mono"><a href="<?= h(u('origin.php', ['id' => $o['accession']])) ?>"><?= h($o['accession']) ?></a></td>
      <td><?= origin_name_cell($o) ?></td>
      <td><span class="tag <?= h(tier_class($o['status'])) ?>"><?= h($o['status']) ?></span>
          <?php if (($o['ars_negative'] ?? 'no') === 'yes'): ?>
            <span class="tag warn">ARS-negative</span>
          <?php endif; ?></td>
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
    <a href="<?= h(u('browse.php', ['species' => $species, 'chr' => $chromosome, 'tier' => $tier, 'ars_negative' => $arsNegative, 'page' => $page - 1])) ?>">&larr; Previous</a>
  <?php endif; ?>
  <?php if ($page < $pages): ?>
    <a href="<?= h(u('browse.php', ['species' => $species, 'chr' => $chromosome, 'tier' => $tier, 'ars_negative' => $arsNegative, 'page' => $page + 1])) ?>">Next &rarr;</a>
  <?php endif; ?>
</div>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

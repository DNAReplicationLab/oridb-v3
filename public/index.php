<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

$release = Data::release();
$bySpecies = Data::tierCountsBySpecies();
$definitions = tier_definitions();
$title = 'Home';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>OriDB: the DNA replication origin database</h1>
<p class="lede">
  A replication origin is a place on a chromosome where DNA replication starts. OriDB catalogues
  the replication origins of budding yeast and fission yeast, each with the experiments that
  support it and an <a href="guide.php#tiers">evidence tier</a> that says how strong that support is.
  New to origins? Start with the <a href="guide.php#primer">Guide</a>.
</p>

<?php if (!defined('ORIDB_STATIC')): ?>
<form class="filters search-home" method="get" action="search.php" role="search">
  <div>
    <label for="home-q">Find an origin by name, accession or region</label>
    <input type="text" name="q" id="home-q" placeholder="ARS1, ODB-SC-0144, chrIV:462000-463000" size="34">
  </div>
  <button type="submit">Search</button>
</form>
<?php endif; ?>

<div class="tablewrap">
<table class="species-tiers">
  <caption>Origins in release <?= h($release['release']) ?>, by species and tier</caption>
  <thead><tr><th scope="col">Species</th>
    <?php foreach (array_keys($definitions) as $tier): ?>
      <th scope="col" class="num"><span class="tag <?= h(tier_class($tier)) ?>"><?= h($tier) ?></span></th>
    <?php endforeach; ?>
    <th scope="col" class="num">All</th></tr></thead>
  <tbody>
  <?php foreach ($bySpecies as $sp => $counts): ?>
    <tr><th scope="row"><a href="<?= h(browse_url($sp)) ?>"><em><?= h($sp) ?></em></a></th>
      <?php foreach (array_keys($definitions) as $tier): $n = $counts[$tier] ?? 0; ?>
        <td class="num"><?= $n > 0
            ? '<a href="' . h(browse_url($sp, $tier)) . '">' . h(bp($n)) . '</a>'
            : '0' ?></td>
      <?php endforeach; ?>
      <td class="num"><?= h(bp(array_sum($counts))) ?></td></tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>

<dl class="facts tiers">
  <?php foreach ($definitions as $tier => $text): ?>
    <dt><span class="tag <?= h(tier_class($tier)) ?>"><?= h($tier) ?></span></dt>
    <dd><?= $text ?></dd>
  <?php endforeach; ?>
  <dt><span class="tag warn">ARS-negative</span></dt>
  <dd>A flag, not a tier. <?= ars_negative_definition() ?></dd>
</dl>
<p><a href="guide.php#tiers">More on the tiers</a>, and the <a href="methods.php#tier-rule">rule in full</a>.</p>

<h2>Start here</h2>
<ul>
  <li><a href="browse.php">Browse</a> origins by species, chromosome and tier.</li>
  <li><a href="search.php">Search</a> by name, accession or genomic region.</li>
  <li><a href="guide.php">Guide</a>: what an origin is, what the tiers mean, how to read a page.</li>
  <li><a href="methods.php">Methods</a>: how every tier and value is derived.</li>
  <li><a href="studies.php">Studies</a>: the
      <?= h(bp((int) $release['files']['studies.tsv']['rows'])) ?> publications the records come from.</li>
  <li><a href="datahub.php">Data hub</a>: genome-wide replication data as a UCSC track hub.</li>
  <li><a href="downloads.php">Downloads</a>: the release as TSV, BED and JSON.</li>
</ul>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

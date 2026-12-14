<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

$release = Data::release();
$speciesList = Data::speciesList();
$matrixSpecies = matrix_species();
$arsNegativeSpecies = ars_negative_species();

/** A download link labelled with the file name it saves as. */
$link = static function (array $query): string {
    $req = export_request($query);
    return '<a href="' . h(u('export.php', $query)) . '">' . h($req['filename'] ?? '') . '</a>';
};

$title = 'Downloads';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>Downloads</h1>
<p class="lede">
  Release <strong><?= h($release['release']) ?></strong>. Every file is named
  <span class="mono">oridb-&lt;release&gt;-&lt;species&gt;-&lt;content&gt;</span>, so files for the two
  species do not overwrite each other.
</p>

<nav class="sectionnav" aria-label="Sections of this page">
  <?php foreach ($speciesList as $sp): ?>
    <a href="#<?= h(species_slug($sp)) ?>"><em><?= h(species_abbrev($sp)) ?></em></a>
  <?php endforeach; ?>
  <a href="#whole-release">Both species</a>
  <a href="#release-files">Release files</a>
  <a href="#conventions">Conventions</a>
  <a href="#cite">How to cite</a>
  <a class="top" href="#main">Top</a>
</nav>

<h2>Which file do I want?</h2>
<ul>
  <li>To view origins in a genome browser: the <strong>BED</strong> file for your species, coloured by tier.</li>
  <li>To analyse origins with every field (tier, names, values, ranks, original coordinates): the <strong>TSV</strong>.</li>
  <li>To work with origins and their assay and element records together: the <strong>JSON</strong>.</li>
  <li>To reproduce or check the tiers: the <strong>evidence matrix</strong> and the release files below.</li>
</ul>

<?php foreach ($speciesList as $sp):
    $nOrigins = Data::count('origins', [['species', '=', $sp]]);
    $build = '';
    foreach (Data::each('origins', ['assembly'], [['species', '=', $sp]], 'file', 1) as $first) {
        $build = $first['assembly'];
    }
    $abbrev = species_abbrev($sp); ?>
<h2 id="<?= h(species_slug($sp)) ?>"><em><?= h($sp) ?></em></h2>
<p><?= h(n_of($nOrigins, 'origin')) ?> on <span class="mono"><?= h($build) ?></span>.</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">File</th><th scope="col">Contents</th></tr></thead>
  <tbody>
    <tr><td><?= $link(['format' => 'bed', 'species' => $sp]) ?></td>
        <td>Origins, BED9: accession as the name, coloured and scored by tier.</td></tr>
    <tr><td><?= $link(['format' => 'bed', 'species' => $sp, 'names' => 'legacy']) ?></td>
        <td>The same, with the historical OriDB name as the name
          (also as <?= $link(['format' => 'bed', 'species' => $sp, 'names' => 'both']) ?>, named
          <span class="mono">accession|name</span>).</td></tr>
    <?php if (Data::speciesHasElements($sp)): ?>
    <tr><td><?= $link(['format' => 'elements', 'species' => $sp]) ?></td>
        <td>A, B2 and B3 elements, BED6. The name is the accession with the class appended
          (<span class="mono">ODB-EL-0187_A</span>); score 1000 for an experimentally defined element, 500 for a
          predicted one. Records with no position in the assembly are omitted.</td></tr>
    <?php endif; ?>
    <tr><td><?= $link(['format' => 'tsv', 'species' => $sp]) ?></td>
        <td>Origins with every column: tier, names, OriDB v2 record, original coordinates and lift
          status, and firing efficiency and replication time with ranks where they exist.</td></tr>
    <tr><td><?= $link(['format' => 'json', 'species' => $sp]) ?></td>
        <td>One object per origin, with its assay records and element records.</td></tr>
    <?php if ($matrixSpecies === $sp): ?>
    <tr><td><?= $link(['format' => 'matrix']) ?></td>
        <td>Evidence matrix: one row per origin per registered call set, with the nearest call, its
          distance and whether it detects the origin. The tiers are computed from this and the
          assay records.</td></tr>
    <?php endif; ?>
    <?php if ($arsNegativeSpecies === $sp): ?>
    <tr><td><?= $link(['format' => 'ars_negative']) ?></td>
        <td>Every cloned fragment that failed an ARS assay, including those that overlap no origin.</td></tr>
    <?php endif; ?>
  </tbody>
</table>
</div>
<?php if ($matrixSpecies !== $sp && !Data::speciesIsScored($sp)): ?>
  <p>No genome-wide call set is yet scored for <em><?= h($abbrev) ?></em>, so there is no evidence
    matrix for it<?= $arsNegativeSpecies !== $sp ? ', and no ARS-negative fragment is recorded for it' : '' ?>.</p>
<?php endif; ?>
<?php endforeach; ?>

<h2 id="whole-release">Both species</h2>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">File</th><th scope="col">Contents</th></tr></thead>
  <tbody>
    <tr><td><?= $link(['format' => 'tsv']) ?></td>
        <td>All origins, same columns as the per-species TSV.</td></tr>
    <tr><td><?= $link(['format' => 'json']) ?></td>
        <td>All origins with their assay and element records.</td></tr>
  </tbody>
</table>
</div>
<p>There is no BED file for both species: their coordinates are on different assemblies.</p>

<h2 id="release-files">Release files</h2>
<p>
  The files the website is built from, exactly as served. Their checksums let a copy deposited
  elsewhere be proved identical.
</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">File</th><th scope="col" class="num">Rows</th><th scope="col">MD5</th></tr></thead>
  <tbody>
  <?php foreach ($release['files'] as $name => $meta): ?>
    <tr>
      <td><a class="mono" href="<?= h(u('export.php', ['format' => 'file', 'name' => $name])) ?>"><?= h($name) ?></a></td>
      <td class="num"><?= h(bp((int) $meta['rows'])) ?></td>
      <td class="mono"><?= h($meta['md5']) ?></td>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>

<h2 id="conventions">Conventions</h2>
<ul>
  <li>TSV and JSON coordinates are <?= h($release['coordinate_convention']) ?>, as on the website.
      BED coordinates follow the BED convention: 0-based start, end not included.</li>
  <li>Each record carries its assembly. Records lifted from an older assembly also keep their
      original coordinates, with the result of a sequence check.</li>
  <li>An empty field means no value, never zero; see <a href="guide.php#empty-values">Empty values</a>.</li>
  <li>The column <span class="mono">status</span> is the tier, and <span class="mono">ars_negative</span>
      the ARS-negative flag. Column meanings for the values are in <span class="mono">release.json</span>.</li>
  <li>Programmatic access: <span class="mono">api/origin.php?id=ODB-SC-0144</span> returns one
      origin as JSON, and <span class="mono">api/origins.php</span> lists origins, filtered by
      <span class="mono">species</span>, <span class="mono">chr</span>, <span class="mono">q</span>,
      <span class="mono">from</span> and <span class="mono">to</span>. Values are returned as strings.</li>
</ul>

<h2 id="cite">How to cite</h2>
<p>
  Cite this release by its identifier, <strong>OriDB <?= h($release['release']) ?></strong>, with the
  two OriDB papers (Nieduszynski <em>et al.</em> 2007, Siow <em>et al.</em> 2012) and the studies
  behind the records you use. The full references, a suggested citation, BibTeX and the licence
  and its scope are on <a href="cite.php">How to cite</a>.
</p>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

$release = Data::release();
$schema = (array) ($release['schema'] ?? []);
$speciesList = Data::speciesList();
$exampleAccession = 'ODB-SC-0144';
foreach (Data::each('origins', ['accession'], [], 'file', 1) as $first) {
    $exampleAccession = Data::origin('ODB-SC-0144') !== null ? 'ODB-SC-0144' : $first['accession'];
}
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
  <a href="#dictionary">Data dictionary</a>
  <a href="#conventions">Conventions</a>
  <a href="#api">Programmatic access</a>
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
  The files the website is built from, exactly as served, under the names they download as.
  Their checksums let a copy deposited elsewhere be proved identical (every download of a
  table also carries its sha256 in a <span class="mono">Repr-Digest</span> header).
  <a href="<?= h(u('export.php', ['format' => 'archive'])) ?>">Every release file in one archive</a>
  (<span class="mono"><?= h((string) (export_request(['format' => 'archive'])['filename'] ?? '')) ?></span>).
  What each column means is in the <a href="#dictionary">data dictionary</a> below.
</p>
<div class="tablewrap">
<table class="release-files">
  <thead><tr><th scope="col">File</th><th scope="col">Contents</th><th scope="col" class="num">Rows</th>
             <th scope="col" class="num">Columns</th><th scope="col" class="num">Bytes</th><th scope="col">SHA-256</th></tr></thead>
  <tbody>
  <?php foreach (release_file_names() as $name):
      $meta = (array) ($release['files'][$name] ?? []);
      $table = (array) ($schema['tables'][$name] ?? []);
      $path = ORIDB_DATA_DIR . '/' . $name;
      $sha = (string) ($meta['sha256'] ?? (is_file($path) ? hash_file('sha256', $path) : ''));
      $bytes = (int) ($meta['bytes'] ?? (is_file($path) ? filesize($path) : 0));
      $about = $table['description'] ?? ($name === 'release.json'
          ? 'The release itself: its identifier and date, the rules and parameters the tiers were built with, the known issues, the checksum of every file, and the data dictionary.'
          : ($name === 'LICENSE' ? 'The licence of these files (CC BY 4.0) and of records derived from third-party publications.' : '')); ?>
    <tr>
      <td><a class="mono" href="<?= h(u('export.php', ['format' => 'file', 'name' => $name])) ?>"><?= h(export_request(['format' => 'file', 'name' => $name])['filename'] ?? $name) ?></a>
        <?php if ($table !== []): ?><br><a class="small" href="#dict-<?= h(preg_replace('/[^a-z0-9]+/', '-', $name)) ?>">columns</a><?php endif; ?></td>
      <td class="small"><?= h((string) $about) ?></td>
      <td class="num"><?= isset($meta['rows']) ? h(bp((int) $meta['rows'])) : empty_mark('not a table') ?></td>
      <td class="num"><?= $table !== [] ? h((string) count((array) $table['columns'])) : empty_mark('not a table') ?></td>
      <td class="num"><?= h(bp($bytes)) ?></td>
      <td class="mono small"><?= h($sha) ?></td>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>

<h2 id="dictionary">Data dictionary</h2>
<p>
  Every column of every table: its type, unit, allowed values, and what an empty value means
  there. A column whose blank is marked &ldquo;never&rdquo; always holds a value. The same dictionary
  is in <span class="mono">release.json</span> (<span class="mono">schema</span>), and the build
  checks every file against it. Types:
</p>
<ul class="small">
  <?php foreach ((array) ($schema['types'] ?? []) as $type => $meaning): ?>
    <li><span class="mono"><?= h((string) $type) ?></span>: <?= h((string) $meaning) ?></li>
  <?php endforeach; ?>
</ul>
<?php foreach ((array) ($schema['tables'] ?? []) as $file => $table): ?>
<details id="dict-<?= h(preg_replace('/[^a-z0-9]+/', '-', (string) $file)) ?>">
  <summary><span class="mono"><?= h((string) $file) ?></span>: <?= h((string) $table['description']) ?></summary>
  <div class="tablewrap">
  <table class="dictionary">
    <thead><tr><th scope="col">Column</th><th scope="col">Type</th><th scope="col">Meaning</th><th scope="col">Empty means</th></tr></thead>
    <tbody>
    <?php foreach ((array) $table['columns'] as $c): ?>
      <tr>
        <td class="mono"><?= h((string) $c['name']) ?></td>
        <td class="small"><?= h((string) $c['type']) ?><?= isset($c['unit']) ? '<br>' . h((string) $c['unit']) : '' ?></td>
        <td class="small"><?= h((string) $c['description']) ?>
          <?php if (isset($c['allowed'])): ?><br>Values: <?= h(implode('; ', array_map('strval', (array) $c['allowed']))) ?>.<?php endif; ?></td>
        <td class="small"><?= $c['blank'] === null ? 'never empty' : h((string) $c['blank']) ?></td>
      </tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
</details>
<?php endforeach; ?>

<h2 id="conventions">Conventions</h2>
<ul>
  <li>TSV and JSON coordinates are <?= h($release['coordinate_convention']) ?>, as on the website.
      BED coordinates follow the BED convention: 0-based start, end not included.</li>
  <li>Each record carries its assembly. Records lifted from an older assembly also keep their
      original coordinates, with the result of a sequence check.</li>
  <li>An empty field means no value, never zero; what it means for each column is in the
      <a href="#dictionary">data dictionary</a>, and see <a href="guide.php#empty-values">Empty values</a>.</li>
  <li>The column <span class="mono">status</span> is the tier, and <span class="mono">ars_negative</span>
      the ARS-negative flag.</li>
  <li>The TSV, JSON and BED downloads take a tier: add <span class="mono">tier=Confirmed</span> (or
      another tier) to the address, as in
      <a href="<?= h(u('export.php', ['format' => 'tsv', 'species' => $speciesList[0], 'tier' => 'Confirmed'])) ?>">the
      Confirmed <em><?= h(species_abbrev($speciesList[0])) ?></em> origins</a>. Browse offers the
      same downloads for the view it shows.</li>
</ul>

<h2 id="api">Programmatic access</h2>
<p>
  API version 1 answers JSON from the live website (the static preview serves the per-origin
  records only). Values are typed from the data dictionary: whole and decimal numbers are numbers,
  list columns are arrays, and an empty value is <span class="mono">null</span>. Any website may
  call it (CORS is open). A parameter an endpoint does not take, or a value it cannot use, is
  answered <strong>400</strong> with a JSON object saying what was wrong; an accession never issued
  is <strong>404</strong>, and a withdrawn one <strong>410</strong>, with the release that withdrew it
  and the accession it was merged into, if any.
</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Endpoint</th><th scope="col">Answers</th></tr></thead>
  <tbody>
    <tr><td class="mono"><a href="<?= h(u('api/v1/origin.php', ['id' => $exampleAccession])) ?>">api/v1/origin.php?id=<?= h($exampleAccession) ?></a></td>
        <td>One origin: its row of <span class="mono">origins.tsv</span>, its assay records, elements,
          call-set support (its rows of the evidence matrix), calls, OriDB v2 records and v2 mapping
          studies, and the publications they cite.</td></tr>
    <tr><td class="mono">api/v1/origins.php</td>
        <td>Origins in genome order, a page at a time: <span class="mono">total</span>,
          <span class="mono">limit</span>, <span class="mono">offset</span>, <span class="mono">next</span>
          (the address of the next page, or null) and <span class="mono">origins</span>. Filters:
          <span class="mono">species</span>; <span class="mono">chr</span> (chrIV, IV, iv and 4 all mean
          chrIV); <span class="mono">from</span> and <span class="mono">to</span> in bp (an origin is kept
          when its interval reaches the range); <span class="mono">q</span> (text in the accession or a
          name); <span class="mono">tier</span>; <span class="mono">ars_negative</span>
          (<span class="mono">yes</span> or <span class="mono">no</span>); <span class="mono">flag</span>
          (<?= h(implode(', ', array_keys((array) ($release['tiers']['labels']['flags'] ?? [])))) ?>).
          <span class="mono">limit</span> is 1 to 1,000 (default 100).</td></tr>
    <tr><td class="mono">api/v1/release.php</td>
        <td>The release: identifier, date, assemblies, tier definitions, every release file with its
          checksums and address, the archive, and the data dictionary.</td></tr>
  </tbody>
</table>
</div>
<p class="small">
  The unversioned <span class="mono">api/origin.php</span> and <span class="mono">api/origins.php</span>
  of earlier trial releases still answer as they did (every value a string, no paging, element
  evidence named <span class="mono">confirmed</span>), marked deprecated; use version 1.
</p>

<h2 id="cite">How to cite</h2>
<p>
  Cite this release by its identifier, <strong>OriDB <?= h($release['release']) ?></strong>, with the
  two OriDB papers (Nieduszynski <em>et al.</em> 2007, Siow <em>et al.</em> 2012) and the studies
  behind the records you use. The full references, a suggested citation, BibTeX and the licence
  and its scope are on <a href="cite.php">How to cite</a>.
</p>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

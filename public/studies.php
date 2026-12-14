<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

/*
 * Studies: every publication the release draws on, by species, with what it contributes
 * along each route (site review R092, R095, R098 to R102, R104).
 *
 * The routes, each counted from the release files:
 *   - assays (evidence.tsv): origins a positive ARS assay or 2D gel of the study supports,
 *     and origins its negative ARS assays were recorded against, counted apart (R101);
 *   - ARS-negative fragments (ars_negative_fragments.tsv): every fragment the study found
 *     negative, at an origin or not;
 *   - elements (elements.tsv): A, B2 and B3 element records it defined or predicted;
 *   - call sets (the registry in release.json): genome-wide call sets scored against the
 *     origins;
 *   - OriDB v2 mapping (v2_sources.tsv): origins OriDB v2 listed from its genome-wide map.
 * A study is placed under every species it bears on. A zero is printed as a dash, said
 * once in the legend; nothing on the page is N/A (R104). Each table also gives the
 * methods behind the counts (R102). Publications cited only by the data hub, and the
 * OriDB papers, are listed after the tables (R098).
 */

$release = Data::release();
$speciesList = Data::speciesList();
$speciesOf = [];
foreach (Data::each('origins', ['accession', 'species']) as $o) {
    $speciesOf[$o['accession']] = $o['species'];
}

/** @var array<string, array<string, array<string, array<string,bool>|int>>> pmid => species => route => set or count */
$c = [];
$methods = [];   // pmid => species => method label => true
$add = static function (string $pmid, string $sp, string $route, ?string $key, string $method) use (&$c, &$methods): void {
    if ($pmid === '' || $sp === '') {
        return;
    }
    if ($key === null) {
        $c[$pmid][$sp][$route] = ($c[$pmid][$sp][$route] ?? 0) + 1;
    } else {
        $c[$pmid][$sp][$route][$key] = true;
    }
    $methods[$pmid][$sp][$method] = true;
};

$uncited = 0;
foreach (Data::each('evidence', ['accession', 'method', 'pmid']) as $e) {
    if ($e['pmid'] === '') {
        $uncited++;
        continue;
    }
    $negative = Data::isNegativeAssay($e);
    $method = str_contains($e['method'], '2D gel') ? '2D gel' : 'ARS assay';
    $add($e['pmid'], $speciesOf[$e['accession']] ?? '', $negative ? 'negative' : 'supported', $e['accession'], $method);
}
foreach (Data::each('ars_negative_fragments', ['fragment_id', 'assembly', 'pmid']) as $f) {
    $add($f['pmid'], (string) species_of_assembly($f['assembly']), 'fragments', null, 'ARS assay');
}
foreach (Data::each('elements', ['species', 'study_pmid', 'element_class', 'element_type']) as $el) {
    $add($el['study_pmid'], $el['species'], 'elements', null,
        $el['element_class'] . ' elements, ' . element_basis($el['element_type']));
}
foreach ((array) ($release['tiers']['datasets'] ?? []) as $d) {
    $add((string) ($d['study_pmid'] ?? ''), (string) ($d['species'] ?? ''), 'callsets', null,
        ucfirst(dataset_title($d)) . ' (' . measures_label((string) ($d['measures'] ?? '')) . ')');
}
foreach (Data::each('v2_sources', ['accession', 'study', 'pmid', 'description']) as $v) {
    $add($v['pmid'], $speciesOf[$v['accession']] ?? '', 'v2', $v['accession'],
        v2_method_label($v['study'], $v['description']));
}

$count = static fn (string $pmid, string $sp, string $route): int
    => is_array($c[$pmid][$sp][$route] ?? null) ? count($c[$pmid][$sp][$route]) : (int) ($c[$pmid][$sp][$route] ?? 0);

$studies = Data::studies();
usort($studies, static fn (array $a, array $b) => [$b['year'], $a['first_author']] <=> [$a['year'], $b['first_author']]);
$sections = [];
foreach ($speciesList as $sp) {
    $sections[$sp] = array_values(array_filter($studies, static fn (array $s): bool => isset($c[$s['pmid']][$sp])));
}
// A cited study that no route places under a species would be a curation gap; it is
// listed rather than dropped. In this release there is none.
$unplaced = array_values(array_filter($studies, static fn (array $s): bool => !isset($c[$s['pmid']])));
$elementSpecies = [];
foreach (Data::groupCount('elements', ['species']) as $g) {
    $elementSpecies[(string) $g['species']] = true;
}

// Publications the data hub draws tracks from that no release record cites (R098).
$inTable = array_flip(array_column($studies, 'pmid'));
$hubOnly = [];
foreach ((array) (Data::hub()['genomes'] ?? []) as $g) {
    foreach ((array) ($g['datasets'] ?? []) as $d) {
        $pmid = (string) ($d['source']['pubmed'] ?? '');
        if ($pmid !== '' && !isset($inTable[$pmid])) {
            $hubOnly[$pmid] ??= ['pmid' => $pmid, 'doi' => (string) ($d['source']['doi'] ?? ''),
                                 'titles' => [], 'organism' => (string) ($d['organism'] ?? '')];
            $hubOnly[$pmid]['titles'][] = (string) $d['title'];
        }
    }
}

$cell = static function (int $n): string {
    return $n > 0 ? '<td class="num">' . h(bp($n)) . '</td>'
        : '<td class="num zero"><span aria-hidden="true">&ndash;</span><span class="vh">none</span></td>';
};

$title = 'Studies';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>Source publications</h1>
<p class="lede">
  The publications the records in this release come from, by species. A publication contributes
  along one or more of five routes, and the table counts each route separately.
  <?php if ($uncited > 0): ?><?= h(ucfirst(n_of($uncited, 'assay record'))) ?> carried from
  OriDB v2 have no citation yet and are not counted here; they are listed in the
  <a href="release-notes.php#known-issues">known issues</a>.<?php endif; ?>
</p>
<ul>
  <li><strong>Assays</strong>: origins at which the study reported a positive ARS assay or 2D gel
      (<em>supported</em>), and origins its negative ARS assays were recorded against
      (<em>tested negative</em>). An origin can be both, from different fragments.</li>
  <li><strong>ARS-negative fragments</strong>: every fragment the study found unable to replicate a
      plasmid, whether or not it lies at an origin (<span class="mono">ars_negative_fragments.tsv</span>).</li>
  <li><strong>Elements</strong>: A, B2 or B3 element records the study defined or predicted. One
      element reported by two studies is one record each.</li>
  <li><strong>Call sets</strong>: registered genome-wide call sets from the study, scored against
      every origin of the species (<a href="methods.php#datasets">Methods</a>).</li>
  <li><strong>v2 mapping</strong>: origins OriDB v2 listed from the study&rsquo;s genome-wide map,
      linked by overlap (<a href="methods.php#v2-studies">Methods</a>). These do not count towards
      the tier.</li>
</ul>
<p>
  <span aria-hidden="true">&ndash;</span> means the study contributed nothing by that route.
  <strong>Method</strong> names what each route&rsquo;s records were measured by.
</p>
<nav class="sectionnav" aria-label="Sections of this page">
  <?php foreach ($speciesList as $sp): ?>
    <a href="#<?= h(species_slug($sp)) ?>"><em><?= h(species_abbrev($sp)) ?></em></a>
  <?php endforeach; ?>
  <?php if ($unplaced !== []): ?><a href="#unplaced">Not placed</a><?php endif; ?>
  <a href="#other">Other publications</a>
  <a class="top" href="#main">Top</a>
</nav>

<?php
$table = static function (array $rows, bool $withElements, string $sp) use ($count, $methods, $cell): void { ?>
<div class="tablewrap">
<table class="studies">
  <thead>
    <tr><th scope="col" rowspan="2">Reference</th><th scope="col" rowspan="2">Title</th>
        <th scope="col" rowspan="2">Method</th>
        <th scope="colgroup" colspan="2" class="num">Origins with assays</th>
        <th scope="col" rowspan="2" class="num">ARS-negative fragments</th>
        <?php if ($withElements): ?><th scope="col" rowspan="2" class="num">Elements</th><?php endif; ?>
        <th scope="col" rowspan="2" class="num">Call sets</th><th scope="col" rowspan="2" class="num">v2 mapping</th></tr>
    <tr><th scope="col" class="num">supported</th><th scope="col" class="num">tested negative</th></tr>
  </thead>
  <tbody>
  <?php foreach ($rows as $s): $p = $s['pmid']; ?>
    <tr>
      <td>
        <a href="https://pubmed.ncbi.nlm.nih.gov/<?= h($p) ?>/" rel="noopener">
          <?= h(study_surname($s)) ?><?= (int) $s['n_authors'] > 1 ? ' <em>et al.</em>' : '' ?>
          <?= h($s['year']) ?></a>
        <?php if ($s['doi'] !== ''): ?>
          <br><a class="small mono" href="https://doi.org/<?= h($s['doi']) ?>" rel="noopener"><?= h($s['doi']) ?></a>
        <?php endif; ?>
        <br><span class="small"><?= h($s['journal']) ?></span>
      </td>
      <td><?= h($s['title']) ?></td>
      <td class="small"><?= h(implode('; ', array_keys($methods[$p][$sp] ?? []))) ?></td>
      <?= $cell($count($p, $sp, 'supported')) ?><?= $cell($count($p, $sp, 'negative')) ?>
      <?= $cell($count($p, $sp, 'fragments')) ?>
      <?php if ($withElements): ?><?= $cell($count($p, $sp, 'elements')) ?><?php endif; ?>
      <?= $cell($count($p, $sp, 'callsets')) ?><?= $cell($count($p, $sp, 'v2')) ?>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<?php }; ?>

<?php foreach ($speciesList as $sp): $rows = $sections[$sp]; ?>
<h2 id="<?= h(species_slug($sp)) ?>"><em><?= h($abbrev = species_abbrev($sp)) ?></em></h2>
<p>
  <?= h(n_of(count($rows), 'publication')) ?>.
  <?php if (!isset($elementSpecies[$sp])): ?>
    No element in this release belongs to <em><?= h($abbrev) ?></em>, so there is no Elements
    column here: the element layer covers one species so far.
  <?php endif; ?>
</p>
<?php if ($rows === []): ?>
  <p class="small">No publication in the release bears on this species yet.</p>
<?php else: ?>
  <?php $table($rows, isset($elementSpecies[$sp]), $sp); ?>
<?php endif; ?>
<?php endforeach; ?>

<?php if ($unplaced !== []): ?>
<h2 id="unplaced">Cited, but by no record of a species</h2>
<p class="small">These publications are in <span class="mono">studies.tsv</span>, but no assay,
  fragment, element, call set or v2 mapping record cites them. That is a curation gap.</p>
<ul>
  <?php foreach ($unplaced as $s): ?>
    <li><a href="https://pubmed.ncbi.nlm.nih.gov/<?= h($s['pmid']) ?>/" rel="noopener"><?= h(study_short($s['pmid'])) ?></a>: <?= h($s['title']) ?></li>
  <?php endforeach; ?>
</ul>
<?php endif; ?>

<h2 id="other">Other publications</h2>
<p>
  <strong>OriDB itself.</strong> Nieduszynski <em>et al.</em> (2007) <cite>Nucleic Acids Research</cite>
  35:D40&ndash;D46 (PMID <a href="https://pubmed.ncbi.nlm.nih.gov/17065467/">17065467</a>), the first
  release, and Siow <em>et al.</em> (2012) <cite>Nucleic Acids Research</cite> 40:D682&ndash;D686
  (PMID <a href="https://pubmed.ncbi.nlm.nih.gov/22121216/">22121216</a>), OriDB v2. Full references
  and how to cite this release: <a href="cite.php">How to cite</a>.
</p>
<?php if ($hubOnly !== []): ?>
<p>
  <strong>Data hub only.</strong> These publications supply tracks on the
  <a href="datahub.php">Data hub</a> and in the genome view on origin pages, but no release record
  cites them, so they are not counted above.
</p>
<ul>
  <?php foreach ($hubOnly as $hp): ?>
    <li><?= h(implode('; ', array_unique($hp['titles']))) ?>
      <?php if ($hp['organism'] !== ''): ?>(<em><?= h(species_abbrev($hp['organism'])) ?></em>)<?php endif; ?>.
      PMID <a href="https://pubmed.ncbi.nlm.nih.gov/<?= h($hp['pmid']) ?>/" rel="noopener"><?= h($hp['pmid']) ?></a><?php if ($hp['doi'] !== ''): ?>,
      <a class="mono" href="https://doi.org/<?= h($hp['doi']) ?>" rel="noopener"><?= h($hp['doi']) ?></a><?php endif; ?>.</li>
  <?php endforeach; ?>
</ul>
<?php endif; ?>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

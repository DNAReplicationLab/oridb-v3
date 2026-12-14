<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

/**
 * Release notes: what this release is, what is known to be wrong with it, and
 * what changed since OriDB v2. The banner on every page links here. The known
 * issues are read from release.json, which the build writes, so the list cannot
 * drift from the data it describes.
 */
$release = Data::release();
$repo = 'https://github.com/DNAReplicationLab/oridb-v3/blob/main/';
$scored = array_values(array_filter(Data::speciesList(), [Data::class, 'speciesIsScored']));
$unscored = array_values(array_filter(Data::speciesList(),
    static fn (string $s): bool => !Data::speciesIsScored($s)));

// v2 status against v3 tier, from origins.tsv.
$cross = [];
$v2States = [];
$v3Tiers = [];
foreach (Data::each('origins', ['species', 'legacy_id', 'v2_status', 'status']) as $o) {
    $v2 = ($o['legacy_id'] ?? '') === '' ? 'not in v2' : (($o['v2_status'] ?? '') !== '' ? $o['v2_status'] : 'not recorded');
    $cross[$o['species']][$v2][$o['status']] = ($cross[$o['species']][$v2][$o['status']] ?? 0) + 1;
    $v2States[$v2] = true;
    $v3Tiers[$o['status']] = true;
}
$tierOrder = array_keys(tier_definitions());
$v3Tiers = array_values(array_filter($tierOrder, static fn (string $t): bool => isset($v3Tiers[$t])));

$title = 'Release notes';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>Release notes</h1>
<p class="lede">
  Release <strong><?= h($release['release']) ?></strong>, generated <?= h($release['generated']) ?>.
  This is a trial: tiers, wording and URLs may change, and the website is published so that it can be
  checked and argued with.
</p>

<nav class="toc" aria-label="Contents of this page">
  <ol>
    <li><a href="#scope">What this release contains</a></li>
    <li><a href="#known-issues">Known issues</a></li>
    <li><a href="#changes">Changes since OriDB v2</a></li>
    <li><a href="#retired">Withdrawn accessions</a></li>
    <li><a href="#corrections">Sending a correction</a></li>
  </ol>
</nav>

<h2 id="scope">What this release contains</h2>
<ul>
  <li><?= h($release['description']) ?></li>
  <?php if ($scored !== []): ?>
  <li>Origins of <?= species_list_html($scored) ?> are tiered against registered genome-wide
      datasets.</li>
  <?php endif; ?>
  <?php if ($unscored !== []): ?>
  <li>No genome-wide call set is yet scored for <?= species_list_html($unscored) ?>, so its origins
      are either Confirmed by an assay or Not assessed. Profiles for that species are served in the
      <a href="datahub.php">data hub</a> but are not yet converted into scored calls.</li>
  <?php endif; ?>
  <li>How the tiers and values are derived is on <a href="methods.php">Methods</a>.</li>
</ul>

<h2 id="known-issues">Known issues</h2>
<p>
  Each entry is a question a curator still has to answer. Where an entry affects named records,
  they are listed under it and the origins are linked.
</p>
<ol class="issues">
<?php foreach ($release['known_issues'] as $i => $issue): ?>
  <?php
  $text = is_array($issue) ? ($issue['text'] ?? '') : (string) $issue;
  $accessions = is_array($issue) ? ($issue['accessions'] ?? []) : [];
  $id = is_array($issue) && isset($issue['id']) ? (string) $issue['id'] : 'issue-' . ($i + 1);
  ?>
  <li id="<?= h($id) ?>">
    <?= h($text) ?>
    <?php $fragments = is_array($issue) ? ($issue['fragments'] ?? []) : []; ?>
    <?php if ($fragments !== []): ?>
      <details class="more">
        <summary>Show the <?= h(n_of(count($fragments), 'ARS-negative fragment record')) ?></summary>
        <p class="idlist mono"><?= h(implode(', ', $fragments)) ?></p>
      </details>
    <?php endif; ?>
    <?php if ($accessions !== []): ?>
      <details class="more">
        <summary>Show the <?= h(n_of(count($accessions), 'identifier')) ?> listed</summary>
        <p class="idlist">
        <?php foreach ($accessions as $j => $acc):
            // Not every affected record is an origin: a lift or fragment issue names
            // the v2 source record, which has no page. Only an origin is a link.
            $o = Data::origin($acc);
            if ($o !== null) {
                echo '<a class="mono" href="' . h(u('origin.php', ['id' => $acc])) . '">' . h($acc) . '</a>';
                if ($o['name'] !== '') {
                    echo ' (' . h($o['name']) . ')';
                }
            } else {
                echo '<span class="mono">' . h($acc) . '</span>';
            }
            echo $j < count($accessions) - 1 ? ', ' : '';
        endforeach; ?>
        </p>
      </details>
    <?php endif; ?>
  </li>
<?php endforeach; ?>
</ol>

<h2 id="changes">Changes since OriDB v2</h2>
<ul>
  <li><strong>Since 3.0.0-trial.3 the <em>S.&nbsp;cerevisiae</em> catalogue is built v3-first.</strong>
      Origins are made from genome-wide calls (MCM ChEC of Foss <em>et al.</em> 2024 and Ok-seq of
      McGuffee <em>et al.</em> 2013) and from positive assays, and each OriDB v2 record is then
      linked to the origin it matches. Tiers are Confirmed, Likely and Dubious, computed as
      described on <a href="methods.php#tier-rule">Methods</a>; a v2 record that no origin
      matches keeps its accession as &ldquo;v2 record: not supported by v3 data&rdquo;, with its
      v2 tier shown as history. The Reuter <em>et al.</em> 2024 sets corroborate only. The
      CHANGELOG gives the counts and the v2-to-v3 crosswalk is
      <span class="mono">v2_associations.tsv</span>.</li>
  <?php $cal = $release['calibration']['sensitivity_on_confirmed'] ?? null; ?>
  <?php if ($cal !== null): ?>
  <li>Calibration: <?= h(bp((int) $cal['meet_likely'])) ?> of the
      <?= h(bp((int) $cal['n_confirmed_sites'])) ?> Confirmed <em>S.&nbsp;cerevisiae</em> origins
      meet the test for Likely (<?= h((string) $cal['pct']) ?>%), so a Dubious origin or an
      unsupported v2 record is not shown to be absent. The rank cut was tuned on Confirmed
      origins. <a href="methods.php#calibration">Calibration</a>.</li>
  <?php endif; ?>
  <li>Confirmed origins carry a qualifier (chromosomal activity observed, or plasmid assay only)
      and may carry the flags <em>contested</em>, <em>weak assay only</em> or
      <em>needs-curation</em>; they are never demoted. <a href="guide.php#flags">Labels and flags</a>.</li>
  <li><?= h(n_of((int) ($release['tiers']['novel_sites']['n'] ?? 0), 'origin')) ?> with no OriDB v2 record:
      <?php foreach ($release['tiers']['novel_sites']['accessions'] ?? [] as $i => $acc): ?><?= $i > 0 ? ', ' : '' ?><a class="mono" href="<?= h(u('origin.php', ['id' => $acc])) ?>"><?= h($acc) ?></a><?php endforeach; ?>.</li>
  <li>ARS assays published since OriDB v2 were curated:
      <?= h(n_of((int) ($release['curated_assays']['n'] ?? 0), 'record')) ?>
      (<?= h(bp((int) ($release['curated_assays']['n_positive'] ?? 0))) ?> positive,
      <?= h(bp((int) ($release['curated_assays']['n_negative'] ?? 0))) ?> negative).</li>
  <li><em>S.&nbsp;cerevisiae</em> coordinates were lifted to the current assembly and checked
      against the sequence; each record keeps its original coordinates.</li>
  <li>Origin elements are placed by their sequence rather than by the coordinates v2 stored.</li>
</ul>
<p>How the OriDB v2 status of each record maps to the tier or class of the row that carries its accession in this release (records merged into another origin are listed under <a href="#retired">Withdrawn accessions</a>):</p>
<?php foreach ($cross as $sp => $rows):
    $v2Order = ['Confirmed' => 0, 'Likely' => 1, 'Dubious' => 2, 'not recorded' => 3, 'not in v2' => 4];
    uksort($rows, static fn (string $a, string $b): int => ($v2Order[$a] ?? 5) <=> ($v2Order[$b] ?? 5)); ?>
<div class="tablewrap">
<table>
  <caption><em><?= h($sp) ?></em></caption>
  <thead><tr><th scope="col">OriDB v2 status</th>
    <?php foreach ($v3Tiers as $t): ?><th scope="col" class="num"><?= h($t) ?></th><?php endforeach; ?></tr></thead>
  <tbody>
  <?php foreach ($rows as $v2 => $counts): ?>
    <tr><th scope="row"><?= h($v2) ?></th>
      <?php foreach ($v3Tiers as $t): ?><td class="num"><?= h(bp($counts[$t] ?? 0)) ?></td><?php endforeach; ?></tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<?php endforeach; ?>

<h2 id="retired">Withdrawn accessions</h2>
<?php $retired = Data::retiredAll(); ?>
<p>
  An accession is never reused. A withdrawn one still resolves: where the origin was merged into
  another, its address redirects to that origin, which says why; otherwise its page answers
  <em>410 Gone</em> with the reason. <?= h(ucfirst(n_of(count($retired), 'accession'))) ?> <?= count($retired) === 1 ? 'is' : 'are' ?>
  withdrawn; the list is also published as <span class="mono">retired.tsv</span> on
  <a href="downloads.php">Downloads</a>.
</p>
<?php if ($retired !== []): ?>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Accession</th><th scope="col">Withdrawn in</th><th scope="col">Reason</th><th scope="col">Merged into</th></tr></thead>
  <tbody>
  <?php foreach ($retired as $r): ?>
    <tr><td><a class="mono" href="<?= h(u('origin.php', ['id' => $r['accession']])) ?>"><?= h($r['accession']) ?></a></td>
        <td><?= h($r['retired_in']) ?></td>
        <td><?= h($r['reason']) ?></td>
        <td><?= $r['merged_into'] !== '' ? '<a class="mono" href="' . h(u('origin.php', ['id' => $r['merged_into']])) . '">' . h($r['merged_into']) . '</a>' : empty_mark('none') ?></td></tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<?php endif; ?>

<h2 id="corrections">Sending a correction</h2>
<p>
  Corrections to records and arguments about tiers are the most useful thing a reader can send.
  Post them in <a href="https://github.com/DNAReplicationLab/oridb-v3/discussions">GitHub
  Discussions</a>, quoting the accession.
</p>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

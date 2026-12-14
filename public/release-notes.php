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

// The flagged origins (checklist audit, 14 Dec 2026): every origin each flag marks, read
// from origins.tsv, so the list moves with the data.
$flagDefs = (array) ($release['tiers']['labels']['flags'] ?? []);
$flagged = array_fill_keys(array_keys($flagDefs), []);
foreach (Data::each('origins', ['accession', 'species', 'name', 'systematic', 'status', 'flags'], [['flags', '!=', '']]) as $o) {
    foreach (array_filter(explode(';', $o['flags'])) as $f) {
        $flagged[$f][] = $o;
    }
}
$changelog = 'https://github.com/DNAReplicationLab/oridb-v3/blob/main/CHANGELOG.md';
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
    <li><a href="#new">What is new</a></li>
    <li><a href="#known-issues">Known issues</a></li>
    <li><a href="#flagged">Flagged origins</a></li>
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

<h2 id="new">What is new</h2>
<p>The <a href="<?= h($changelog) ?>">CHANGELOG</a> has every release, with the counts and a
  table-by-table comparison.</p>
<h3 id="new-3-2">3.0.0-trial.3.2: one distance per pairing, names, the API and downloads</h3>
<p>Each pairing of datasets now has its own merge or join distance, set from the positional
  error of each call set and a test against chance (see <a href="methods.php#parameters">Methods</a>):</p>
<ul>
  <li>A Foss MCM call joins an assay-defined origin only within 750&nbsp;bp of its fragment, by its
      own distance (it no longer joins through another call); Foss calls that join no assay are
      still linked at 1,160&nbsp;bp.</li>
  <li>An Ok-seq peak joins the nearest origin within 1,000&nbsp;bp (was 1,160&nbsp;bp); an Ok-seq-only
      origin is its peak &plusmn;&nbsp;500&nbsp;bp (was &plusmn;&nbsp;1,160&nbsp;bp), and peaks are never merged.</li>
  <li>No Confirmed origin changes tier and Likely is unchanged (13). Dubious goes from 181 to 187:
      <a class="mono" href="<?= h(u('origin.php', ['id' => 'ODB-SC-0353'])) ?>">ODB-SC-0353</a> takes
      the strong MCM call that ARS810 held only through a chain; three flanking calls of ARS224,
      ARS600.1 and ARS714 become their own origins
      (<a class="mono" href="<?= h(u('origin.php', ['id' => 'ODB-SC-0952'])) ?>">ODB-SC-0952</a>,
      <a class="mono" href="<?= h(u('origin.php', ['id' => 'ODB-SC-0953'])) ?>">-0953</a> and
      <a class="mono" href="<?= h(u('origin.php', ['id' => 'ODB-SC-0874'])) ?>">-0874</a>); and two
      Ok-seq peaks leave ARS1205 and ARS605
      (<a class="mono" href="<?= h(u('origin.php', ['id' => 'ODB-SC-0907'])) ?>">ODB-SC-0907</a>,
      <a class="mono" href="<?= h(u('origin.php', ['id' => 'ODB-SC-0954'])) ?>">-0954</a>). ARS1205 is
      now &ldquo;plasmid assay only&rdquo;. ODB-SC-0874 and -0907, merged in 3.0.0-trial.3.1, have
      their own accessions again.</li>
</ul>
<p>Some names in the files changed too. <strong>These changes can break a script that reads the
  files</strong>, and they are made once, together (the
  <a href="<?= h($changelog) ?>">CHANGELOG</a> lists every old and new name):</p>
<ul>
  <li><span class="mono">refuted_fragments.tsv</span> is now
      <span class="mono">ars_negative_fragments.tsv</span>, with the same rows. In
      <span class="mono">release.json</span>, <span class="mono">tiers.refuted</span> is now
      <span class="mono">tiers.ars_negative</span> (its counts are
      <span class="mono">n_fragments_without_an_origin</span> and
      <span class="mono">n_origins_flagged</span>), and <span class="mono">tiers.refutation</span>
      is <span class="mono">tiers.ars_negative_rule</span>. The Browse filter and the download are
      named <span class="mono">ars_negative</span>; old links still work.</li>
  <li>In <span class="mono">elements.tsv</span>, an element defined by experiment is now
      <span class="mono">experimentally_defined</span> (it was <span class="mono">confirmed</span>,
      which is a tier of origins), and the column <span class="mono">motif_score_pct</span> is gone:
      it gave the score&rsquo;s place in the matrix&rsquo;s range, which read as match quality.</li>
  <li>Names say <em>origin</em> for a catalogued origin: <span class="mono">site_basis</span> is
      <span class="mono">origin_basis</span> in <span class="mono">origins.tsv</span>, the
      <span class="mono">site</span> column of <span class="mono">calls.tsv</span> is
      <span class="mono">origin</span>, <span class="mono">linked_sites</span> is
      <span class="mono">linked_origins</span> and the outcomes read &ldquo;on a v3 origin&rdquo; and
      &ldquo;merged into a v3 origin&rdquo; in <span class="mono">v2_associations.tsv</span>, and the
      keys of <span class="mono">release.json</span> follow (for example
      <span class="mono">tiers.origin_construction</span>). Text in the files says
      <em>origin</em> for a catalogued origin and <em>website</em> for the website; the
      <span class="mono">detail</span> of partial negative assays reads &ldquo;a fragment
      overlapping part of this origin failed&rdquo;.</li>
  <li>In the data hub, the ARS-negative track is <span class="mono">oridb_v3_ars_negative</span>,
      drawn from <span class="mono">ars_negative_fragments.bb</span>; the element tracks name
      their evidence the same way as <span class="mono">elements.tsv</span>.</li>
</ul>
<p>New, and not breaking: <a href="downloads.php#api">API version 1</a> (typed values, paging,
  the whole record of an origin; the unversioned API still answers as before, with its old
  names), every release file
  and <span class="mono">release.json</span> downloadable, with an archive of all of them, and the
  <a href="downloads.php#dictionary">data dictionary</a> on Downloads.</p>
<h3 id="new-3-1">3.0.0-trial.3.1: origins defined by their assays, functional intervals</h3>
<ul>
  <li><em>S.&nbsp;cerevisiae</em> origins are defined first by positive plasmid ARS assays and 2D gels,
      then by genome-wide calls: an assay-defined origin is its smallest positive fragment, and a
      Foss MCM call or an Ok-seq peak joins it rather than making an origin of its own.</li>
  <li><span class="mono">start</span> and <span class="mono">end</span> in
      <span class="mono">origins.tsv</span> are now the origin&rsquo;s functional interval: no origin
      is one base wide any more (414 were). Two new columns say how each row was set:
      <span class="mono">interval_basis</span> and <span class="mono">position_basis</span>.</li>
  <li><a class="mono" href="<?= h(u('origin.php', ['id' => 'ODB-SC-0951'])) ?>">ODB-SC-0951</a> is new
      (an Ok-seq-only origin); <a class="mono" href="<?= h(u('origin.php', ['id' => 'ODB-SC-0347'])) ?>">ODB-SC-0347</a>
      has its own accession again; ODB-SC-0849, -0874 and -0907 were merged, with redirects
      (see <a href="#retired">Withdrawn accessions</a>).</li>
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

<h2 id="flagged">Flagged origins</h2>
<p>A flag marks an origin a curator should look at again; it never changes the tier.
  <a href="guide.php#flags">Labels and flags</a>.</p>
<?php foreach ($flagged as $flag => $rows): ?>
<h3 id="flag-<?= h(preg_replace('/[^a-z0-9]+/', '-', (string) $flag)) ?>"><?= h(ucfirst((string) $flag)) ?>: <?= h(n_of(count($rows), 'origin')) ?></h3>
<p class="small"><?= h(ucfirst((string) ($flagDefs[$flag] ?? ''))) ?>.<?php if ($rows !== [] && !defined('ORIDB_STATIC')): ?>
  <a href="<?= h(u('browse.php', ['species' => $rows[0]['species'], 'flag' => $flag])) ?>">Browse them</a>.<?php endif; ?></p>
<?php if ($rows !== []): ?>
<p class="idlist">
  <?php foreach ($rows as $j => $o): ?><a class="mono" href="<?= h(u('origin.php', ['id' => $o['accession']])) ?>"><?= h($o['accession']) ?></a><?=
    $o['name'] !== '' ? ' (' . h($o['name']) . ', ' . h($o['status']) . ')' : ' (' . h($o['status']) . ')' ?><?= $j < count($rows) - 1 ? ', ' : '' ?>
  <?php endforeach; ?>
</p>
<?php endif; ?>
<?php endforeach; ?>

<h2 id="changes">Changes since OriDB v2</h2>
<ul>
  <li><strong>Since 3.0.0-trial.3 the <em>S.&nbsp;cerevisiae</em> catalogue is built v3-first</strong>,
      and since 3.0.0-trial.3.1 its origins are defined first by their assays: positive ARS assays
      and 2D gels define origins, and genome-wide calls (MCM ChEC of Foss <em>et al.</em> 2024 and
      Ok-seq of McGuffee <em>et al.</em> 2013) join them or make origins of their own. Each OriDB v2
      record is then linked to the origin it matches. Tiers are Confirmed, Likely and Dubious, computed as
      described on <a href="methods.php#tier-rule">Methods</a>; a v2 record that no origin
      matches keeps its accession as &ldquo;v2 record: not supported by v3 data&rdquo;, with its
      v2 tier shown as history. The Reuter <em>et al.</em> 2024 sets corroborate only. The
      CHANGELOG gives the counts and the v2-to-v3 crosswalk is
      <span class="mono">v2_associations.tsv</span>.</li>
  <?php $cal = $release['calibration']['sensitivity_on_confirmed'] ?? null; ?>
  <?php if ($cal !== null): ?>
  <li>Calibration: <?= h(bp((int) $cal['meet_likely'])) ?> of the
      <?= h(bp((int) $cal['n_confirmed_origins'])) ?> Confirmed <em>S.&nbsp;cerevisiae</em> origins
      meet the test for Likely (<?= h((string) $cal['pct']) ?>%), so a Dubious origin or an
      unsupported v2 record is not shown to be absent. The rank cut was tuned on Confirmed
      origins. <a href="methods.php#calibration">Calibration</a>.</li>
  <?php endif; ?>
  <li>Confirmed origins carry a qualifier (chromosomal activity observed, or plasmid assay only)
      and may carry the flags <em>contested</em>, <em>weak assay only</em> or
      <em>needs-curation</em>; they are never demoted. <a href="guide.php#flags">Labels and flags</a>.</li>
  <li><?= h(n_of((int) ($release['tiers']['novel_origins']['n'] ?? 0), 'origin')) ?> with no OriDB v2 record:
      <?php foreach ($release['tiers']['novel_origins']['accessions'] ?? [] as $i => $acc): ?><?= $i > 0 ? ', ' : '' ?><a class="mono" href="<?= h(u('origin.php', ['id' => $acc])) ?>"><?= h($acc) ?></a><?php endforeach; ?>.</li>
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

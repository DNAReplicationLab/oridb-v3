<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';
require_once ORIDB_APP_DIR . '/elements_view.php';

$accession = isset($_GET['id']) ? (string) $_GET['id'] : '';
$origin = $accession !== '' ? Data::origin($accession) : null;
if ($origin === null) {
    $withdrawn = $accession !== '' ? Data::retired($accession) : null;
    if ($withdrawn !== null) {
        send_410($withdrawn);
    }
    send_404('No origin with accession "' . $accession . '".');
}

$evidence = Data::evidenceFor($accession);
$width = (int) $origin['end'] - (int) $origin['start'] + 1;
$species = $origin['species'];
$abbrev = species_abbrev($species);
$status = $origin['status'];
$isNew = ($origin['legacy_id'] ?? '') === '';
$flagged = ($origin['ars_negative'] ?? 'no') === 'yes';
$qualifier = (string) ($origin['confirmed_qualifier'] ?? '');
$flags = array_values(array_filter(explode(';', (string) ($origin['flags'] ?? ''))));
$v2links = Data::v2AssociationsFor($accession);
$builtFromCalls = in_array($origin['site_basis'] ?? '', ['mcm_locus', 'okseq_only'], true);

// Read once, at the top: the summary block states what each section holds, so
// the records have to exist before the first section is rendered.
$support = Data::supportFor($accession);
$elements = Data::elementsFor($accession);
$v2sources = Data::v2SourcesFor($accession);
$negatives = Data::negativeAssaysFor($origin);
$positives = array_values(array_filter($evidence, static fn (array $e): bool => !Data::isNegativeAssay($e)));
$nArs = count(array_filter($positives, static fn (array $e): bool => !str_contains($e['method'], '2D gel')));
$nGel = count($positives) - $nArs;
$scored = $support !== [];
$hasElementLayer = Data::speciesHasElements($species);
// Per-origin values exist only where the release carries them for this species.
$valueSpecies = array_keys(Data::release()['per_origin_values']['ranks']['population_sizes']['okseq_activity'] ?? []);
$showDynamics = in_array($species, $valueSpecies, true);

$counted = array_values(array_filter($support, static fn (array $r): bool => $r['counts_towards_tier'] === 'yes'));
$yes = array_values(array_filter($counted, static fn (array $r): bool => $r['supported'] === 'yes'));
$firingRows = array_values(array_filter($counted, static fn (array $r): bool => $r['measures'] === 'firing'));
$firingYes = array_values(array_filter($firingRows, static fn (array $r): bool => $r['supported'] === 'yes'));
// The ORC-without-MCM set records sites its authors annotate as NON-origins. It is
// examined but never counts, so it is not shown as "supporting" anything: a
// footprint close to this origin is a caution, printed as one line.
$orcNonOrigin = array_values(array_filter($support,
    static fn (array $r): bool => $r['measures'] === 'orc-without-mcm' && $r['supported'] === 'yes'));
$tableRows = array_values(array_filter($support, static fn (array $r): bool => $r['measures'] !== 'orc-without-mcm'));
// Datasets that count towards the tier first, in registry order; the rest after.
usort($tableRows, static fn (array $a, array $b): int
    => ($a['counts_towards_tier'] === 'yes' ? 0 : 1) <=> ($b['counts_towards_tier'] === 'yes' ? 0 : 1));

// The browser panel is drawn only for an assembly the hub serves a sequence for;
// bin/build_jbrowse.php lists exactly those. The window is the origin plus a flank
// of its own width, and never less than 2 kb.
$jb = Data::jbrowse();
$jbAssembly = isset($jb['assemblies'][$origin['assembly']]) ? $origin['assembly'] : null;
$jbPad = max(2000, $width);
$jbLoc = sprintf('%s:%d..%d', $origin['chromosome'],
                 max(1, (int) $origin['start'] - $jbPad), (int) $origin['end'] + $jbPad);
$jbHighlight = sprintf('%s:%d..%d', $origin['chromosome'], (int) $origin['start'], (int) $origin['end']);
$jbDefaults = $jbAssembly !== null ? ($jb['defaults'][$jbAssembly] ?? []) : [];
$jbDefaultTracks = array_values(array_filter(
    $jb['tracks'][$jbAssembly] ?? [],
    static fn (array $t): bool => in_array($t['trackId'], $jbDefaults, true)
));
$jbNames = array_column($jbDefaultTracks, 'name');
$jbHasSignal = array_filter($jbDefaultTracks,
    static fn (array $t): bool => $t['type'] === 'QuantitativeTrack') !== [];

$links = Data::browserLinks($origin);
$hubLink = null;
foreach ($links as $l) {
    if ($l['hub']) {
        $hubLink = $l;
        break;
    }
}

$fmt = static fn (string $v, int $dp): string => $v !== '' ? number_format((float) $v, $dp) : '';
$oem  = $fmt((string) ($origin['okseq_activity_oem'] ?? ''), 2);
$trep = $fmt((string) ($origin['median_replication_time_composite_min'] ?? ''), 1);

$name = $origin['name'] !== '' ? $origin['name'] : $origin['accession'];
$title = $name . ($origin['name'] !== '' ? ' (' . $origin['accession'] . ')' : '');
require ORIDB_APP_DIR . '/header.php';
?>
<h1><?= h($name) ?>
    <span class="tag <?= h(tier_class($status)) ?>"><?= h($status) ?></span>
    <?php if ($qualifier !== ''): ?>
      <a class="tag note" href="guide.php#tiers" title="Confirmed qualifier"><?= h($qualifier) ?></a>
    <?php endif; ?>
    <?php foreach ($flags as $f): ?>
      <a class="tag warn" href="guide.php#flags"><?= h($f) ?></a>
    <?php endforeach; ?>
    <?php if ($flagged): ?>
      <a class="tag warn" href="guide.php#ars-negative" title="<?= h(strip_tags(ars_negative_definition())) ?>">ARS-negative</a>
    <?php endif; ?></h1>

<dl class="facts summary">
  <dt>Position</dt>
  <dd><span class="mono"><?= h($origin['chromosome']) ?>:<?= h(bp($origin['position'])) ?></span>;
      interval <span class="mono"><?= h(bp($origin['start'])) ?>&ndash;<?= h(bp($origin['end'])) ?></span>
      (<?= h(bp($width)) ?>&nbsp;bp), <em><?= h($species) ?></em>, <span class="mono"><?= h($origin['assembly']) ?></span></dd>
  <dt>Site</dt>
  <dd><?= site_basis_sentence($origin) ?></dd>
  <dt>Tier</dt>
  <dd class="reason"><span class="tag <?= h(tier_class($status)) ?>"><?= h($status) ?></span>
      <?= tier_reason($origin, $evidence, $support) ?>
      <a href="guide.php#tiers">What the tiers mean</a>.</dd>
  <?php if ($showDynamics): ?>
    <?php if ($oem === '' && $trep === ''): ?>
  <dt>Activity and timing</dt>
  <dd>none available for this origin (<a href="#dynamics">why</a>)</dd>
    <?php else: ?>
  <dt>Firing efficiency</dt>
  <dd><?= $oem !== '' ? '<strong>' . h($oem) . '</strong> <span class="unit">Ok-seq OEM, 0 to 1</span>'
        : empty_mark('none') ?></dd>
  <dt>Replication time</dt>
  <dd><?= $trep !== '' ? '<strong>' . h($trep) . '</strong> <span class="unit">min after release from G1 arrest, median</span>'
        : empty_mark('none') ?></dd>
    <?php endif; ?>
  <?php endif; ?>
  <?php if ($origin['other_names'] !== ''): ?>
  <dt>Also known as</dt>
  <dd><?= h(implode(', ', array_filter(array_map('trim', explode(',', $origin['other_names']))))) ?></dd>
  <?php endif; ?>
  <?php if ($hasElementLayer): ?>
  <dt>Elements</dt>
  <dd><?= $elements === [] ? 'none recorded within this origin'
        : '<a href="#elements">' . h(n_of(count($elements), 'element record')) . '</a>' ?></dd>
  <?php endif; ?>
  <dt>Genome browser</dt>
  <dd><?php foreach ($links as $i => $l): ?><?= $i > 0 ? '; ' : '' ?><a href="<?= h($l['url']) ?>"><?= h($l['label']) ?></a><?php endforeach; ?></dd>
  <dt>Accession</dt><dd class="mono"><?= h($origin['accession']) ?></dd>
  <?php if ($v2links !== [] && ($origin['site_basis'] ?? '') !== 'v2_record'): ?>
  <dt>OriDB v2</dt>
  <dd><?php foreach ($v2links as $i => $v): ?><?= $i > 0 ? '; ' : '' ?><?php
      if ($v['v2_accession'] === $accession): ?>carries the accession of v2 record <span class="mono"><?= h($v['legacy_id']) ?></span><?= $v['name'] !== '' ? ' (' . h($v['name']) . ')' : '' ?>, v2 tier <?= h($v['v2_status']) ?><?php
      elseif ($v['outcome'] === 'merged into a v3 site' && $v['accession'] === $accession): ?><span class="mono"><?= h($v['v2_accession']) ?></span><?= $v['name'] !== '' ? ' (' . h($v['name']) . ')' : '' ?> was merged into this site<?php
      else: ?>v2 record <a href="<?= h(u('origin.php', ['id' => $v['accession']])) ?>"><?= h($v['v2_accession']) ?></a><?= $v['name'] !== '' ? ' (' . h($v['name']) . ')' : '' ?> also links here; its accession is on <?= h($v['accession']) ?><?php
      endif; ?><?php endforeach; ?>.
      <?php if (in_array('needs-curation', $flags, true)): ?>The link needs curation.<?php endif; ?></dd>
  <?php endif; ?>
</dl>

<nav class="sectionnav" aria-label="Sections of this page">
  <a href="#evidence">Evidence</a>
  <?php if ($showDynamics): ?><a href="#dynamics">Activity and timing</a><?php endif; ?>
  <?php if ($jbAssembly !== null): ?><a href="#genome">Genome view</a><?php endif; ?>
  <?php if ($hasElementLayer): ?><a href="#elements">Elements</a><?php endif; ?>
  <a href="#identifiers">Identifiers</a>
  <a href="#data">Data</a>
  <a class="top" href="#main">Top</a>
</nav>

<h2 id="evidence">Evidence</h2>
<?php
// The block that decides the tier comes first: the assay records on a Confirmed
// page, the genome-wide datasets on any other.
ob_start();
?>
<h3 id="assays">Assay records</h3>
<?php if ($evidence === []): ?>
  <?php if ($isNew): ?>
  <p>
    <strong>New in OriDB v3.</strong> This origin was not in OriDB v2. It was defined by the
    rule for new origins: <?= h(Data::release()['tiers']['novel_sites']['rule'] ?? '') ?>.
    No ARS (plasmid) assay or 2D gel is recorded for it.
  </p>
  <?php else: ?>
  <p>
    No ARS (plasmid) assay or 2D gel is recorded for this origin. It is carried forward from
    OriDB v2<?php if ($v2sources !== []): ?>, which listed it from the genome-wide mapping
    studies under <a href="#earlier-evidence">Earlier evidence</a> without recording which
    study called it<?php endif; ?>.
    <?php if ($scored): ?>Its tier comes from the genome-wide datasets above.<?php endif; ?>
  </p>
  <?php endif; ?>
<?php else: ?>
  <?php
  $kindsShown = [];
  if ($nArs > 0) { $kindsShown[] = n_of($nArs, 'positive ARS (plasmid) assay'); }
  if ($nGel > 0) { $kindsShown[] = n_of($nGel, '2D gel'); }
  if ($negatives !== []) { $kindsShown[] = n_of(count($negatives), 'negative ARS assay'); }
  ?>
  <p>
    <?= h(ucfirst(n_of(count($evidence), 'record'))) ?>: <?= h(implode(', ', $kindsShown)) ?>.
    Each is an individual assay reported by the cited study.
    <?php if ($status === 'Confirmed' && $nArs > 0 && $nGel === 0): ?>
      <strong>Plasmid assay only.</strong>
      An ARS assay shows that the cloned fragment can act as an origin on a plasmid; it does not
      show that the origin fires in its normal chromosomal context.
    <?php elseif ($status === 'Confirmed' && $nGel > 0): ?>
      <strong>Chromosomal activity observed.</strong>
      A 2D gel examines replication intermediates at the chromosomal locus itself, and every 2D gel
      record carried from OriDB v2 is a positive result: the v2 table records only loci that showed
      origin activity in the chromosome. No measure of efficiency was recorded; where the
      restriction digest is known, it is shown beside the result.
    <?php endif; ?>
    <?php if ($status === 'Confirmed' && $firingYes !== []): ?>
      Genome-wide firing data also detect this origin
      (<?= h(implode('; ', array_map(static fn (array $r): string => dataset_title(dataset_by_id($r['dataset_id']) ?? $r) . ', ' . study_short($r['study_pmid']), $firingYes))) ?>),
      which indicates that it does fire in the chromosome.
    <?php elseif ($status === 'Confirmed' && $firingRows !== []): ?>
      The genome-wide firing dataset
      (<?= h(implode('; ', array_map(static fn (array $r): string => dataset_title(dataset_by_id($r['dataset_id']) ?? $r) . ', ' . study_short($r['study_pmid']), $firingRows))) ?>)
      does not detect it; firing data can miss an origin that fires in few cells.
    <?php endif; ?>
  </p>
  <?php if ($negatives !== []):
      $spanning = count(array_filter($negatives, static fn (array $n): bool => $n['spans']));
      $partial = count($negatives) - $spanning; ?>
  <p>
    <?php if ($spanning > 0 && $partial > 0): ?>
      Of the negative ARS assays, <?= h((string) $spanning) ?> tested a fragment containing the
      whole origin and <?= h((string) $partial) ?> a fragment covering only part of it.
    <?php elseif ($spanning > 0): ?>
      The negative ARS assay<?= $spanning === 1 ? '' : 's' ?> tested a fragment containing the whole origin.
    <?php else: ?>
      The negative ARS assay<?= $partial === 1 ? '' : 's' ?> tested a fragment that overlaps only
      part of this origin, so <?= $partial === 1 ? 'it does' : 'they do' ?> not show that the origin itself lacks activity.
    <?php endif; ?>
    <?php if ($flagged): ?>
      The origin carries the <a href="guide.php#ars-negative">ARS-negative flag</a>, which
      describes the fragment tested and does not change the tier.
    <?php endif; ?>
    <?php if ($status === 'Confirmed' && $spanning > 0): ?>
      Both results are recorded and the tier is unchanged; whether an origin in this position
      should remain Confirmed is an open curation question (see the
      <a href="release-notes.php#known-issues">known issues</a>).
    <?php endif; ?>
  </p>
  <?php endif; ?>
  <div class="tablewrap">
  <table>
    <thead><tr><th scope="col">Method</th><th scope="col">Assayed interval</th><th scope="col" class="num">Width</th>
               <th scope="col">Result</th><th scope="col">Strength</th><th scope="col">Reference</th></tr></thead>
    <tbody>
    <?php foreach ($evidence as $e):
        $neg = Data::isNegativeAssay($e);
        $cover = null;
        foreach ($negatives as $n) {
            if ($n['record'] === $e) {
                $cover = $n;
            }
        } ?>
      <tr>
        <td><?= h($e['method']) ?></td>
        <td class="mono"><?= h($e['chromosome']) ?>:<?= h(bp($e['start'])) ?>&ndash;<?= h(bp($e['end'])) ?></td>
        <td class="num"><?= h(bp((int) $e['end'] - (int) $e['start'] + 1)) ?>&nbsp;bp</td>
        <td><?php
          if ($neg) {
              echo 'no autonomous replication';
              if ($cover !== null) {
                  echo $cover['spans'] ? '; fragment contains the whole origin'
                      : '; fragment covers ' . h((string) $cover['covered_pct']) . '% of the origin';
              }
          } elseif (($e['result'] ?? '') === 'positive' || $e['detail'] === '+') {
              echo 'positive';
              if (str_contains($e['method'], '2D gel') && !is_unrecorded($e['detail'])) {
                  echo ' <span class="small">(' . h($e['detail']) . ' digest)</span>';
              }
          } else {
              echo is_unrecorded($e['detail']) ? empty_mark('not recorded') : h($e['detail']);
          }
        ?></td>
        <td><?= $neg || str_contains($e['method'], '2D gel') ? empty_mark('n/a')
              : (is_unrecorded($e['strength'] ?? '') ? empty_mark('not recorded') : h($e['strength'])) ?></td>
        <td><?= cite_pmid((string) $e['pmid']) ?></td>
      </tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
  <?php if ($nArs > 0): ?>
  <p class="note-line">
    Strength is the growth grade OriDB records for a positive ARS assay (strong, weak or very
    weak). <em>not recorded</em> means no grade was given, which is not the same as a weak
    assay. Empty values are explained in the <a href="guide.php#empty-values">Guide</a>.
  </p>
  <?php endif; ?>
<?php endif; ?>
<?php
$assayBlock = (string) ob_get_clean();
ob_start();
?>
<?php if ($scored): ?>
<h3 id="datasets">Genome-wide datasets</h3>
<p>
  The genome-wide datasets below are scored against every <em><?= h($abbrev) ?></em> origin;
  all but those marked &ldquo;not used for the tier&rdquo; count towards it. The MCM and Ok-seq
  calls build the sites: each belongs to the one site it created or joined. Any other dataset
  detects this origin when one of its calls lies within the limit shown. Distance is measured
  from the site&rsquo;s position.
  <a href="methods.php#support-rule">How the limit is set</a>.
</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Dataset</th><th scope="col">Measures</th><th scope="col">Detects this origin</th>
             <th scope="col" class="num">Nearest call (limit)</th></tr></thead>
  <tbody>
  <?php foreach ($tableRows as $r):
      $d = dataset_by_id($r['dataset_id']) ?? $r;
      $limit = support_limit($d, $origin); ?>
    <tr>
      <td><?= h(ucfirst(dataset_title($d))) ?><br><span class="cite"><?= cite_pmid($r['study_pmid']) ?></span></td>
      <td><?= h(measures_label($r['measures'])) ?><?= $r['counts_towards_tier'] === 'no'
            ? '<br><span class="unit">not used for the tier</span>' : '' ?></td>
      <td><?php
        if ($r['supported'] === 'yes' && $r['counts_towards_tier'] === 'yes' && $builtFromCalls) {
            echo '<strong>yes</strong>: its call built this site';
        } elseif ($r['supported'] === 'yes') {
            echo '<strong>yes</strong>';
        } elseif (($r['held_by'] ?? '') !== '') {
            $holder = Data::origin($r['held_by']);
            $holderName = $holder !== null && $holder['name'] !== '' ? $holder['name'] : $r['held_by'];
            echo 'no: the nearest call belongs to <a href="' . h(u('origin.php', ['id' => $r['held_by']])) . '">'
               . h($holderName) . '</a> and is counted there';
        } else {
            echo 'no';
        }
      ?></td>
      <td class="num"><?= $r['distance_bp'] !== ''
            ? h(bp((int) $r['distance_bp'])) . '&nbsp;bp' . (($r['supported'] === 'yes' && $r['counts_towards_tier'] === 'yes' && $builtFromCalls)
                ? '' : ' <span class="unit">(limit ' . h(bp($limit)) . '&nbsp;bp)</span>')
            : empty_mark('none') ?></td>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<p>
  <?= h(count($yes) . ' of ' . count($counted)) ?> datasets that count towards the tier detect this origin<?=
    $yes !== [] ? ' (' . h(implode(', ', array_map(static fn (array $r): string => dataset_title(dataset_by_id($r['dataset_id']) ?? $r), $yes))) . ')' : '' ?>.
  <?php foreach ($orcNonOrigin as $r): ?>
    <span class="caution">An ORC footprint without MCM (<?= h(study_short($r['study_pmid'])) ?>) lies
    <?= h(bp((int) $r['distance_bp'])) ?>&nbsp;bp away; its authors annotate such sites as
    non-origins. It is not counted towards the tier.</span>
  <?php endforeach; ?>
</p>
<details class="more">
  <summary>Call identifiers</summary>
  <div class="tablewrap">
  <table>
    <thead><tr><th scope="col">Dataset id</th><th scope="col">Nearest call</th><th scope="col" class="num">Distance</th></tr></thead>
    <tbody>
    <?php foreach ($support as $r): ?>
      <tr><td class="mono"><?= h($r['dataset_id']) ?></td>
          <td class="mono"><?= $r['call'] !== '' ? h($r['call']) : empty_mark('none') ?></td>
          <td class="num"><?= $r['distance_bp'] !== '' ? h(bp((int) $r['distance_bp'])) . '&nbsp;bp' : empty_mark('none') ?></td></tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
</details>
<?php else: ?>
  <?php if ($status === 'Confirmed'): ?>
  <p>
    This origin is Confirmed by the assay record<?= count($positives) === 1 ? '' : 's' ?> above.
    Genome-wide datasets have not yet been scored for <em><?= h($abbrev) ?></em>.
  </p>
  <?php else: ?>
  <p>
    <strong>Not assessed:</strong> OriDB has not yet scored <em><?= h($abbrev) ?></em> origins
    against genome-wide data.<?php if ($jbAssembly !== null && $jbHasSignal): ?> Profiles for this
    region are in the <a href="#genome">genome view</a>, but they have not been converted into
    calls, so they do not yet count for or against this origin.<?php endif; ?>
  </p>
  <?php endif; ?>
<?php endif; ?>
<?php
$datasetBlock = (string) ob_get_clean();
echo $status === 'Confirmed' ? $assayBlock . $datasetBlock : $datasetBlock . $assayBlock;
?>

<?php if ($v2sources !== []):
    $maxRes = max(array_map(static fn (array $v): int => (int) $v['measured_resolution_bp'], $v2sources)); ?>
<details class="more" id="earlier-evidence">
  <summary><strong>Earlier evidence:</strong> OriDB v2 listed this origin from
    <?= h(n_of(count($v2sources), 'genome-wide mapping study', 'genome-wide mapping studies')) ?></summary>
  <p>
    OriDB v2 did not record which study called which origin; this release recomputes that link
    by overlap in the coordinates v2 published, so it is an attribution rather than a record v2
    kept. These studies do not count towards the tier, which is set from the current genome-wide
    datasets alone.
    <a href="methods.php#v2-studies">Why</a>.
  </p>
  <div class="tablewrap">
  <table>
    <thead><tr><th scope="col">Study</th><th scope="col">Method, as OriDB v2 described it</th>
               <th scope="col" class="num">Positional error</th><th scope="col" class="num">Calls here</th></tr></thead>
    <tbody>
    <?php foreach ($v2sources as $v): ?>
      <tr>
        <td><?= $v['pmid'] !== '' ? cite_pmid($v['pmid']) : h($v['study']) ?></td>
        <td><?= h(str_replace('`', '', $v['description'])) ?></td>
        <td class="num"><?= $v['measured_resolution_bp'] !== ''
              ? h(bp((int) $v['measured_resolution_bp'])) . '&nbsp;bp' : empty_mark('not recorded') ?></td>
        <td class="num"><?= h($v['n_calls']) ?></td>
      </tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
  <p class="note-line">Positional error is the 75th-percentile distance from each study&rsquo;s
    calls to curated confirmed origins, re-measured for this release.</p>
</details>
<?php endif; ?>

<?php
// Per-origin values. The call that sets the tier is the call that supplies the
// value: one pairing, described in release.json per_origin_values.assignment_rule.
$pov = Data::release()['per_origin_values'] ?? [];
// Which registered dataset supplies each value is the registry's, not this page's.
$valueSet = static fn (string $key): string => (string) ($pov['datasets'][$key]['registry_dataset'] ?? '');
$dyn = [
    [
        'label'   => 'Firing efficiency',
        'value'   => $origin['okseq_activity_oem'] ?? '',
        'shown'   => $oem,
        'unit'    => 'Ok-seq OEM, 0 to 1',
        'call'    => $origin['okseq_call'] ?? '',
        'dist'    => $origin['okseq_distance_bp'] ?? '',
        'dataset' => $valueSet('okseq'),
        'prefix'  => 'okseq_activity',
        'better'  => 'most efficient',
        'assay'   => 'Ok-seq',
        'gloss'   => 'Ok-seq origin efficiency metric (OEM): the difference in Okazaki-fragment strand '
                   . 'bias between the two sides of the origin, from 0 to 1. Higher means the origin '
                   . 'fires in more cells. This is the raw metric, without the correction the '
                   . 'original study applied, so values close to a termination zone are under-estimates.',
    ],
    [
        'label'   => 'Replication time',
        'value'   => $origin['median_replication_time_composite_min'] ?? '',
        'shown'   => $trep,
        'unit'    => 'min, median',
        'call'    => $origin['replication_time_call'] ?? '',
        'dist'    => $origin['replication_time_distance_bp'] ?? '',
        'dataset' => $valueSet('replication_time'),
        'prefix'  => 'replication_time',
        'better'  => 'earliest',
        'assay'   => 'replication-timing',
        'gloss'   => 'Median replication time: '
                   . (string) ($pov['columns']['median_replication_time_composite_min']['units'] ?? 'minutes')
                   . ', at which half the cells have replicated the DNA at the timing peak assigned to '
                   . 'this origin. It is a composite: the DNA may be replicated by this origin or by a '
                   . 'fork from a neighbour, so it is not a firing time.',
    ],
];
foreach ($dyn as $i => $d) {
    $dyn[$i]['row'] = null;
    foreach ($support as $r) {
        if ($r['dataset_id'] === $d['dataset']) {
            $dyn[$i]['row'] = $r;
        }
    }
}
$ordinal = static function (int $n): string {
    $s = ($n % 100 >= 11 && $n % 100 <= 13) ? 'th' : (['th', 'st', 'nd', 'rd'][$n % 10] ?? 'th');
    return bp($n) . $s;
};
?>
<?php if ($showDynamics): ?>
<h2 id="dynamics">Activity and timing</h2>
<?php if ($oem === '' && $trep === ''): ?>
  <p>
    No firing efficiency or replication time is available for this origin: neither dataset
    assigns a call to it.
    <?php foreach ($dyn as $d):
        if (($d['row']['held_by'] ?? '') !== ''):
            $holder = Data::origin($d['row']['held_by']); ?>
      The nearest <?= h($d['assay']) ?> call lies within range but is closer to
      <a href="<?= h(u('origin.php', ['id' => $d['row']['held_by']])) ?>"><?= h($holder !== null && $holder['name'] !== '' ? $holder['name'] : $d['row']['held_by']) ?></a>,
      which takes its value.
    <?php endif; endforeach; ?>
    That is an absence of measurement, not evidence of inactivity.
    <a href="methods.php#values">How values are assigned</a>.
  </p>
<?php else: ?>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Measurement</th><th scope="col" class="num">Value</th><th scope="col">Rank</th>
             <th scope="col" class="num">Distance to call</th><th scope="col">Source</th></tr></thead>
  <tbody>
  <?php foreach ($dyn as $d):
      $rank   = (string) ($origin[$d['prefix'] . '_rank'] ?? '');
      $rankOf = (string) ($origin[$d['prefix'] . '_rank_of'] ?? '');
      $row = $d['row']; ?>
    <tr>
      <td><?= h($d['label']) ?><br><span class="unit"><?= h($d['unit']) ?></span></td>
      <td class="num"><?php
        if ($d['value'] !== '') {
            echo '<strong>' . h($d['shown']) . '</strong>';
        } elseif (($row['held_by'] ?? '') !== '') {
            echo 'none: the call is assigned to <a href="' . h(u('origin.php', ['id' => $row['held_by']])) . '">'
               . h($row['held_by']) . '</a>';
        } else {
            echo empty_mark('none');
        }
      ?></td>
      <td><?= $rank !== '' && $rankOf !== ''
            ? h($ordinal((int) $rank)) . ' of ' . h(bp((int) $rankOf)) . ' origins with a value <span class="unit">(1 = ' . h($d['better']) . ')</span>'
            : empty_mark('n/a') ?></td>
      <td class="num"><?= $d['dist'] !== '' ? h(bp((int) $d['dist'])) . '&nbsp;bp' : empty_mark('n/a') ?></td>
      <td><?= cite_pmid((string) ($row['study_pmid'] ?? (dataset_by_id($d['dataset'])['study_pmid'] ?? ''))) ?></td>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<?php endif; ?>
<details class="more">
  <summary>What these values mean, and how they are assigned</summary>
  <ul>
    <?php foreach ($dyn as $d): ?><li><?= h($d['gloss']) ?></li><?php endforeach; ?>
    <li>An origin takes the value of the call that the tier assigned to it, and carries no value
        when the tier assigned it none. A call is assigned to the nearest origin within the limit,
        and to no other. <em>none</em> means no call was assigned; it is not a zero.</li>
    <li>Rank is among the origins that carry the same measurement, not among all origins; ties
        share a rank.</li>
  </ul>
  <p><a href="methods.php#values">Methods: firing efficiency and replication time</a>.</p>
</details>
<?php endif; ?>

<?php if ($jbAssembly !== null): ?>
<h2 id="genome">Genome view</h2>
<figure id="oridb-browser" class="jbpanel"
        data-config="<?= h(Data::asset('assets/jbrowse.json')) ?>"
        data-bundle="<?= h(Data::asset('assets/vendor/jbrowse-lgv-4.3.0.umd.min.js')) ?>"
        data-assembly="<?= h($jbAssembly) ?>"
        data-accession="<?= h($origin['accession']) ?>"
        data-loc="<?= h($jbLoc) ?>"
        data-highlight="<?= h($jbHighlight) ?>">
  <div class="jb-slot" hidden></div>
  <div class="jb-placeholder">
    <p>
      <?= h(n_of(count($jbDefaults), 'track')) ?> around this origin<?= $jbNames !== [] ? ': ' . h(implode(', ', $jbNames)) : '' ?><?= $jbHasSignal ? '' :
          ' (OriDB records only: no genome-wide profile is served on this assembly yet)' ?>.
      The viewer loads only when you ask for it.
    </p>
    <button type="button" class="jb-load" hidden>Show the genome view</button>
    <noscript><p>The genome view needs JavaScript.
      <?php if ($hubLink !== null): ?>The same tracks open in the
      <a href="<?= h($hubLink['url']) ?>">UCSC Genome Browser with the OriDB data hub</a>.<?php endif; ?></p></noscript>
    <p class="jb-note small"></p>
  </div>
  <figcaption class="note-line">
    Drawn from the <a href="datahub.php">OriDB data hub</a><?php if ($hubLink !== null): ?>, the same
    files the <a href="<?= h($hubLink['url']) ?>">UCSC link</a> loads<?php endif; ?>. For sessions,
    more tracks and your own files, use a full genome browser.
  </figcaption>
</figure>
<script src="<?= h(Data::asset('assets/origin-browser.js')) ?>" defer></script>
<?php endif; ?>

<?php if ($hasElementLayer): ?>
<h2 id="elements">Origin elements</h2>
<?php
$byClass = ['A' => [], 'B2' => []];
$classCounts = [];
foreach ($elements as $e) {
    $class = (string) ($e['element_class'] ?? 'A');
    $classCounts[$class] = ($classCounts[$class] ?? 0) + 1;
    if (isset($byClass[$class]) && $e['motif_window'] !== '' && $e['start'] !== '') {
        $byClass[$class][] = $e;
    }
}
ksort($classCounts);
$unplaced = array_filter($elements, static fn (array $e): bool => $e['start'] === '');
$notAligned = array_values(array_filter(
    $elements,
    static fn (array $e): bool => $e['start'] !== '' && $e['motif_window'] === ''
));
$motifs = [
    'A' => Data::release()['acs_motif'] ?? null,
    'B2' => Data::release()['b2_motif'] ?? null,
];
?>
<?php if ($elements === []): ?>
  <p>No element record from the element studies lies within this origin.
    <a href="guide.php#elements">What origin elements are</a>.</p>
<?php else: ?>
  <p>
    <?= h(ucfirst(n_of(count($elements), 'element record'))) ?> at this origin:
    <?= h(implode(', ', array_map(
        static fn (string $c, int $n): string => $n . ' ' . $c,
        array_keys($classCounts),
        $classCounts
    ))) ?>. The same element reported by two studies is two records.
    <a href="guide.php#elements">What A and B elements are</a>.
  </p>

  <?php
  $figure = element_overview_svg($origin, $elements, 'elfig-' . $accession);
  $unplacedCount = count($unplaced);
  ?>
  <?php if ($figure !== ''): ?>
    <figure class="elfig-wrap">
      <div class="figscroll"><?= $figure ?></div>
      <figcaption class="note-line">
        Elements drawn to scale across the origin: A elements above the line, B elements below.
        Dashed rules mark the ends of the origin. Exact coordinates are in the records table.
        <a href="methods.php#element-figure">How the figure is drawn</a>.
      </figcaption>
    </figure>
  <?php endif; ?>
  <?php if ($unplacedCount > 0): ?>
    <p><?= h((string) $unplacedCount) ?> of these records could not be placed
    in the assembly from their sequence, so they are listed below but not drawn or aligned.</p>
  <?php endif; ?>

  <?php if ($motifs['A'] !== null && $byClass['A'] !== []):
      $motifA = $motifs['A'];
      $b1A = motif_region(motif_regions($motifA), 'b1'); ?>
    <details class="more">
      <summary><strong>A element alignment</strong> (<?= h(n_of(count($byClass['A']), 'element')) ?>,
        aligned under the ACS motif<?= $b1A !== null ? ', with the B1 region' : '' ?>)</summary>
      <p class="note-line">
        Each row is one element in the <?= h((string) $motifA['width']) ?>&nbsp;bp motif window;
        confirmed elements are in bold. The score measures match to the motif and nothing else.
        <a href="methods.php#motifs">How to read the panel and the score</a>.
      </p>
      <?php motif_panel(
          $motifA,
          $byClass['A'],
          (int) $motifA['logo_column_width'],
          (int) $motifA['logo_left_pad'],
          'Sequence logo of the OriDB A-element (ACS) motif'
      ); ?>
    </details>
  <?php endif; ?>

  <?php if ($motifs['B2'] !== null && $byClass['B2'] !== []):
      $motifB = $motifs['B2']; ?>
    <details class="more">
      <summary><strong>B2 element alignment</strong> (<?= h(n_of(count($byClass['B2']), 'element')) ?>)</summary>
      <p class="note-line">
        Scored against the B2 matrix, which is a different motif from the ACS: B2 and A scores are
        not comparable. <a href="methods.php#motifs">How to read the panel</a>.
      </p>
      <?php motif_panel(
          $motifB,
          $byClass['B2'],
          (int) $motifB['logo_column_width'],
          (int) $motifB['logo_left_pad'],
          'Sequence logo of the OriDB B2-element motif'
      ); ?>
    </details>
  <?php endif; ?>

  <?php if ($notAligned !== []): ?>
    <p class="note-line">
      <?= h(implode(', ', array_column($notAligned, 'accession'))) ?>
      <?= count($notAligned) === 1 ? 'is' : 'are' ?> drawn and listed but not aligned: a confirmed
      B2 element is a footprint read from the literature with no fixed frame in the motif window,
      and a B3 element has no matrix. <a href="methods.php#motifs">More</a>.
    </p>
  <?php endif; ?>

  <details class="longtail"<?= count($elements) <= 3 ? ' open' : '' ?>>
  <summary><strong>Element records</strong>
    (<?= h(n_of(count($elements), 'record')) ?>, with coordinates, strand, study and placement)</summary>
  <div class="tablewrap">
  <table>
    <thead><tr><th scope="col">Element</th><th scope="col">Position</th><th scope="col" class="num">Length</th><th scope="col">Strand</th>
               <th scope="col">Class</th><th scope="col">Basis</th><th scope="col">Study</th><th scope="col">Placement</th></tr></thead>
    <tbody>
    <?php foreach ($elements as $e): ?>
      <tr<?= $e['element_type'] === 'confirmed' ? ' class="conf"' : '' ?>>
        <td class="mono"><?= h($e['accession']) ?></td>
        <td class="mono"><?= $e['start'] !== ''
            ? h($e['chromosome']) . ':' . h(bp($e['start'])) . '&ndash;' . h(bp($e['end']))
            : empty_mark('not recorded') ?></td>
        <td class="num"><?= h($e['length']) ?>&nbsp;bp</td>
        <td class="mono"><?= h($e['strand']) ?></td>
        <td><?= h($e['element_class']) ?></td>
        <td><?= h($e['element_type']) ?></td>
        <td><?= cite_pmid((string) $e['study_pmid'], (string) $e['source_table']) ?></td>
        <td>
          <?= h($e['relation']) ?><?= $e['anchor_status'] !== 'unique' ? ', ' . h($e['anchor_status']) : '' ?>
        </td>
      </tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
  </details>
<?php endif; ?>
<?php endif; ?>

<h2 id="identifiers">Identifiers and provenance</h2>
<dl class="facts">
  <dt>Accession</dt><dd class="mono"><?= h($origin['accession']) ?></dd>
  <dt>Systematic name</dt><dd class="mono"><?= h($origin['systematic']) ?></dd>
  <?php if ($origin['other_names'] !== ''): ?>
    <dt>Other names</dt><dd><?= h(implode(', ', array_filter(array_map('trim', explode(',', $origin['other_names']))))) ?></dd>
  <?php endif; ?>
  <?php if ($isNew): ?>
    <dt>OriDB v2</dt><dd>not in OriDB v2 (new in v3)</dd>
  <?php else: ?>
    <dt>OriDB v2 record</dt><dd><span class="mono"><?= h($origin['legacy_id']) ?></span><?php
      if (($origin['v2_status'] ?? '') !== ''): ?>, v2 status <strong><?= h($origin['v2_status']) ?></strong><?php
      endif; ?></dd>
  <?php endif; ?>
  <?php if (($origin['lift_status'] ?? '') !== '' && $origin['lift_status'] !== 'not-required'): ?>
    <dt>Original position</dt>
    <dd><span class="mono"><?= h($origin['source_chromosome']) ?>:<?= h(bp($origin['source_start'])) ?>&ndash;<?= h(bp($origin['source_end'])) ?></span>
        (<span class="mono"><?= h($origin['source_assembly']) ?></span>, as recorded in OriDB v2)</dd>
    <dt>Lift check</dt>
    <dd>
      <?php
      $msg = [
          'identical' => 'sequence identical in both assemblies',
          'same-length-mismatch' => 'same length, but the assembly sequence was revised',
          'length-changed' => 'an insertion or deletion falls inside this interval, so its length changed',
          'unmapped' => 'no alignment in the chain file',
          'unverified' => 'lifted, but not checked against the sequence',
      ][$origin['lift_status']] ?? $origin['lift_status'];
      ?>
      <?= h($msg) ?>
      <?php if ($origin['lift_status'] === 'length-changed'): ?>
        (<?= h(bp((int) $origin['source_end'] - (int) $origin['source_start'] + 1)) ?>&nbsp;bp
        &rarr; <?= h(bp($width)) ?>&nbsp;bp)
      <?php endif; ?>
    </dd>
  <?php endif; ?>
  <dt>Coordinates</dt>
  <dd><?= h(Data::release()['coordinate_convention']) ?>.
      <a href="guide.php#identifiers">Identifiers and coordinates</a>.</dd>
</dl>

<h2 id="data">Data for this origin</h2>
<p>
  <a href="<?= h(u('api/origin.php', ['id' => $accession])) ?>">JSON record</a> for this origin:
  its row in <span class="mono">origins.tsv</span>, its assay records, its element records and the
  publications its assay records cite. The genome-wide dataset rows and the v2 mapping studies are in the
  files on the <a href="downloads.php">Downloads</a> page.
</p>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

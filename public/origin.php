<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';
require_once ORIDB_APP_DIR . '/elements_view.php';

/*
 * One origin, in panels (Phase 12; Dec_26/origin_page_redesign/origin_page_brief.md,
 * decisions D1-D10 of 10 December 2026).
 *
 * Order, fixed: header (name, badges, verdict), caveats (never folded), at a glance,
 * the on-page index, then numbered panels: Evidence, Activity and timing, Genome view,
 * Origin elements, OriDB v2 history, Identifiers and data. On a v2-record page the v2
 * panel comes first and Evidence becomes "Calls nearby". A panel with nothing to say
 * for this origin is left out and the reason is given in one line elsewhere (D7).
 *
 * Panels, not tabs: every section stays in the document, so find-in-page, printing and
 * deep links keep working. Longer text is in native <details>; short definitions are
 * popover tips (explain.php term()), which need no script. Nothing is reached by
 * hovering alone.
 */

$accession = isset($_GET['id']) ? (string) $_GET['id'] : '';
$origin = $accession !== '' ? Data::origin($accession) : null;
if ($origin === null) {
    $withdrawn = $accession !== '' ? Data::retired($accession) : null;
    if ($withdrawn !== null) {
        // D5: a merged accession redirects to the origin that holds its records, which
        // says why; a plain withdrawal keeps its 410 page.
        if (($withdrawn['merged_into'] ?? '') !== '' && Data::origin($withdrawn['merged_into']) !== null) {
            send_merged($withdrawn);
        }
        send_410($withdrawn);
    }
    send_404('No origin with accession "' . $accession . '".');
}

$evidence = Data::evidenceFor($accession);
$width = (int) $origin['end'] - (int) $origin['start'] + 1;
$species = $origin['species'];
$abbrev = species_abbrev($species);
$status = $origin['status'];
$isV2Class = $status === 'v2 record: not supported by v3 data';
$isNew = ($origin['legacy_id'] ?? '') === '';
$qualifier = (string) ($origin['confirmed_qualifier'] ?? '');
$flags = array_values(array_filter(explode(';', (string) ($origin['flags'] ?? ''))));
$arsNegative = ($origin['ars_negative'] ?? 'no') === 'yes';
$scored = Data::speciesIsScored($species);

$support = Data::supportFor($accession);
$calls = Data::callsFor($accession);
$elements = Data::elementsFor($accession);
$v2sources = Data::v2SourcesFor($accession);
$v2links = Data::v2AssociationsFor($accession);
$negatives = Data::negativeAssaysFor($origin);
$positives = array_values(array_filter($evidence, static fn (array $e): bool => !Data::isNegativeAssay($e)));
$hasElementLayer = Data::speciesHasElements($species);
$valueSpecies = array_keys(Data::release()['per_origin_values']['ranks']['population_sizes']['okseq_activity'] ?? []);
$showDynamics = in_array($species, $valueSpecies, true);

$fmt = static fn (string $v, int $dp): string => $v !== '' ? number_format((float) $v, $dp) : '';
// The call sets behind the per-origin values, from release.json rather than named here
// (code review A9): a new registry entry or a renamed dataset changes no page code.
$valueDatasets = (array) (Data::release()['per_origin_values']['datasets'] ?? []);
$okseqDataset = (string) ($valueDatasets['okseq']['registry_dataset'] ?? '');
$timingDataset = (string) ($valueDatasets['replication_time']['registry_dataset'] ?? '');
$oem  = $fmt((string) ($origin['okseq_activity_oem'] ?? ''), 2);
$trep = $fmt((string) ($origin['median_replication_time_composite_min'] ?? ''), 1);
$hasValues = $oem !== '' || $trep !== '';

// The browser panel is drawn only for an assembly the hub serves a sequence for. The
// window is the origin plus a flank of its own width, never less than 2 kb; the
// highlight is the origin's functional interval, or the v2 interval on a v2-record
// page, which is the row's own interval.
$jb = Data::jbrowse();
$jbAssembly = isset($jb['assemblies'][$origin['assembly']]) ? $origin['assembly'] : null;
$jbPad = max(2000, $width);
$jbFrom = max(1, (int) $origin['start'] - $jbPad);
$jbTo = (int) $origin['end'] + $jbPad;
$jbLoc = sprintf('%s:%d..%d', $origin['chromosome'], $jbFrom, $jbTo);
$jbHighlight = sprintf('%s:%d..%d', $origin['chromosome'], (int) $origin['start'], (int) $origin['end']);
$jbDefaults = $jbAssembly !== null ? ($jb['defaults'][$jbAssembly] ?? []) : [];
$jbDefaultTracks = array_values(array_filter($jb['tracks'][$jbAssembly] ?? [],
    static fn (array $t): bool => in_array($t['trackId'], $jbDefaults, true)));
$jbNames = array_column($jbDefaultTracks, 'name');
$jbHasSignal = array_filter($jbDefaultTracks, static fn (array $t): bool => $t['type'] === 'QuantitativeTrack') !== [];

$links = Data::browserLinks($origin);
$hubLink = null;
foreach ($links as $l) {
    if ($l['hub']) {
        $hubLink = $l;
        break;
    }
}

$name = origin_display_name($origin);
$aliases = array_values(array_filter(array_map('trim', explode(',', (string) $origin['other_names']))));
// R022: a reader who searched for an alias sees it in the tab title and under the name.
$title = $name . ($aliases !== [] ? ', also ' . $aliases[0] : '')
    . ($origin['name'] !== '' ? ' (' . $origin['accession'] . ')' : '');

// Arrived by a merged accession's redirect (D5)? Only a real merge into THIS origin is
// believed; anything else in the parameter is ignored.
$from = isset($_GET['from']) && is_string($_GET['from']) ? Data::retired($_GET['from']) : null;
if ($from !== null && ($from['merged_into'] ?? '') !== $accession) {
    $from = null;
}

require ORIDB_APP_DIR . '/header.php';

/* ------------------------------------------------------------------ header -- */
$badges = [];
$badges[] = ['b-tier ' . tier_class($status), term($status, h($status))];
if ($qualifier !== '') {
    $badges[] = ['b-label', term($qualifier === 'plasmid assay only' ? 'plasmid' : 'chromo', h($qualifier))];
}
foreach (['contested' => 'contested', 'weak assay only' => 'weak', 'needs-curation' => 'curation'] as $f => $key) {
    if (in_array($f, $flags, true)) {
        $badges[] = ['b-flag', term($key, h($f))];
    }
}
if ($arsNegative) {
    $badges[] = ['b-flag', term('arsneg', 'ARS-negative')];
}
$akaBits = [];
if ($aliases !== []) {
    $akaBits[] = 'Also ' . h(implode(', ', $aliases));
}
if ($origin['systematic'] !== '' && $origin['systematic'] !== $name) {
    $akaBits[] = 'systematic <span class="mono">' . h($origin['systematic']) . '</span>';
}
$akaBits[] = '<em>' . h($abbrev) . '</em>';
?>
<?php if ($from !== null): ?>
<div class="redirnote" role="note">
  <strong>You followed <?= h($from['accession']) ?>.</strong> It was withdrawn in release
  <?= h($from['retired_in']) ?> and merged into this origin, which holds its records:
  <?= h($from['reason']) ?>. <a href="release-notes.php#retired">Withdrawn accessions</a>.
</div>
<?php endif; ?>
<div class="ohead">
  <h1><?= h($name) ?><?php if ($origin['name'] !== ''): ?> <span class="acc"><?= h($origin['accession']) ?></span><?php endif; ?></h1>
  <p class="aka"><?= implode(' &middot; ', $akaBits) ?></p>
  <ul class="badges" aria-label="Tier, labels and flags">
    <?php foreach ($badges as [$cls, $html]): ?><li class="<?= h($cls) ?>"><?= $html ?></li><?php endforeach; ?>
  </ul>
  <p class="verdict"><?= origin_verdict($origin, $evidence, $support) ?></p>
</div>
<?php
/* ---------------------------------------------------------------- caveats -- */
$cav = origin_caveats($origin, $evidence);
if ($cav['warn'] !== []): ?>
<aside class="caveats" aria-labelledby="cav-h">
  <h2 id="cav-h">Read before using this origin</h2>
  <ul><?php foreach (array_merge($cav['warn'], $cav['note']) as $c): ?><li><?= $c ?></li><?php endforeach; ?></ul>
</aside>
<?php elseif ($cav['note'] !== []): ?>
<aside class="caveats neutral" aria-labelledby="cav-h">
  <h2 id="cav-h">Note</h2>
  <ul><?php foreach ($cav['note'] as $c): ?><li><?= $c ?></li><?php endforeach; ?></ul>
</aside>
<?php endif;

/* ------------------------------------------------------------- at a glance -- */
$pos = '<span class="mono">' . h($origin['chromosome']) . ':' . h(bp($origin['position'])) . '</span>';
// The origin's own MCM calls, best-ranked first: what positions it, or lies outside its
// fragment. position_basis and interval_basis say how position, start and end were set.
$mcmBest = null;
foreach ($calls as $c) {
    $rk = mcm_rank($c['call']);
    if ($rk !== null && ($mcmBest === null || $rk < mcm_rank($mcmBest['call']))) {
        $mcmBest = $c;
    }
}
$posBasis = (string) ($origin['position_basis'] ?? '');
$ivBasis = (string) ($origin['interval_basis'] ?? '');
$params = Data::release()['tiers']['origin_construction']['parameters'] ?? [];
$fragmentWord = $ivBasis === '2d_gel_fragment' ? '2D-gel fragment' : 'ARS fragment';
$bestRank = $mcmBest !== null ? ' (Foss rank ' . h(bp((int) mcm_rank($mcmBest['call']))) . ')' : '';
$positionedBy = match ($posBasis) {
    'mcm_call' => 'best-ranked MCM call' . $bestRank
        . (in_array($ivBasis, ['ars_fragment', '2d_gel_fragment'], true) ? ', inside the ' . $fragmentWord : ''),
    'okseq_peak' => 'Ok-seq peak; no MCM call within reach',
    'interval_midpoint' => 'midpoint of the ' . $fragmentWord . '; '
        . ($mcmBest !== null ? 'its best-ranked MCM call' . $bestRank . ' lies '
            . h(bp(max((int) $origin['start'] - (int) $mcmBest['anchor'], (int) $mcmBest['anchor'] - (int) $origin['end'])))
            . '&nbsp;bp outside it' : 'no MCM call within reach'),
    'v2_interval_midpoint' => $isV2Class ? 'middle of the OriDB v2 record' : ($width === 1 ? 'a single base, as OriDB v2 recorded it' : 'as OriDB v2 recorded it'),
    default => '',
};
$cards = [];
$cards[] = ['pos', $isV2Class ? 'v2 interval' : 'Position',
    $isV2Class
        ? '<span class="mono big">' . h($origin['chromosome']) . ':' . h(bp($origin['start'])) . '&ndash;' . h(bp($origin['end']))
          . '</span><span class="sub">' . h($origin['assembly']) . ' &middot; ' . h(bp($width)) . '&nbsp;bp &middot; '
          . h($origin['v2_status'] !== '' ? $origin['v2_status'] : 'status not recorded') . ' in OriDB v2</span>'
        : '<span class="big">' . $pos . '</span><span class="sub">' . h($origin['assembly']) . ' &middot; ' . $positionedBy . '</span>'];
if (!$isV2Class && $width > 1) {
    $intervalNote = match ($ivBasis) {
        'ars_fragment' => 'the smallest positive ARS fragment',
        '2d_gel_fragment' => 'the smallest positive 2D-gel fragment (no ARS assay is recorded)',
        'mcm_call_pm' => 'the MCM calls &plusmn;&nbsp;' . h(bp((int) ($params['mcm_half_width_bp'] ?? 0))) . '&nbsp;bp',
        'okseq_peak_pm' => 'the peak &plusmn;&nbsp;' . h(bp((int) ($params['okseq_half_width_bp'] ?? 0))) . '&nbsp;bp (the 75th percentile of the peak-to-ACS distance)',
        default => 'as OriDB v2 recorded it',
    };
    $cards[] = ['', 'Interval', '<span class="mono">' . h($origin['chromosome']) . ':' . h(bp($origin['start'])) . '&ndash;'
        . h(bp($origin['end'])) . '</span><span class="sub">' . h(bp($width)) . '&nbsp;bp, ' . $intervalNote . '</span>'];
}
if ($positives !== [] && !in_array($ivBasis, ['ars_fragment', '2d_gel_fragment'], true)) {
    // R044: the smallest positive fragment, which bounds where the origin can be.
    $small = $positives[0];
    foreach ($positives as $p) {
        if ((int) $p['end'] - (int) $p['start'] < (int) $small['end'] - (int) $small['start']) {
            $small = $p;
        }
    }
    $sw = (int) $small['end'] - (int) $small['start'] + 1;
    $cards[] = ['', 'Smallest positive fragment', $sw > 1
        ? '<span class="mono">' . h($small['chromosome']) . ':' . h(bp($small['start'])) . '&ndash;' . h(bp($small['end']))
          . '</span><span class="sub">' . h(str_contains($small['method'], '2D gel') ? '2D gel' : 'ARS assay') . ', ' . h(bp($sw)) . '&nbsp;bp</span>'
        : empty_mark('not recorded') . '<span class="sub">OriDB v2 stored only a position for this assay</span>'];
}
if ($showDynamics && !$isV2Class) {
    $heldNotes = [];
    foreach ([$okseqDataset => 'Ok-seq', $timingDataset => 'timing'] as $ds => $what) {
        foreach ($support as $r) {
            if ($r['dataset_id'] === $ds && ($r['held_by'] ?? '') !== '') {
                $holder = Data::origin($r['held_by']);
                $heldNotes[$ds] = 'the nearest ' . $what . ' call is closer to <a href="' . h(u('origin.php', ['id' => $r['held_by']])) . '">'
                    . h($holder !== null ? origin_display_name($holder) : $r['held_by']) . '</a>, which takes its value';
            }
        }
    }
    $rankText = static function (string $prefix, string $better) use ($origin): string {
        $rank = (string) ($origin[$prefix . '_rank'] ?? '');
        $of = (string) ($origin[$prefix . '_rank_of'] ?? '');

        return $rank !== '' && $of !== '' ? 'rank ' . h(bp((int) $rank)) . ' of ' . h(bp((int) $of)) . ' (1 = ' . $better . ')' : '';
    };
    if (!$hasValues) {
        $cards[] = ['', 'Activity and timing', 'none assigned<span class="sub">No Ok-seq or timing call is assigned to this '
            . 'origin; that is an absence of measurement, not evidence of inactivity'
            . ($heldNotes !== [] ? '. ' . ucfirst(implode('; ', $heldNotes)) : '') . '.</span>'];
    } else {
        $cards[] = ['', 'Firing efficiency', $oem !== ''
            ? '<span class="big">' . h($oem) . '</span> <span class="unit">' . term('oem', 'raw OEM') . '</span><span class="sub">'
              . $rankText('okseq_activity', 'most efficient') . '</span>'
            : 'none assigned<span class="sub">' . ($heldNotes[$okseqDataset] ?? 'no Ok-seq peak is assigned') . '</span>'];
        $cards[] = ['', 'Replication time', $trep !== ''
            ? '<span class="big">' . h($trep) . '</span> <span class="unit">' . term('trep', 'min, median') . '</span><span class="sub">'
              . $rankText('replication_time', 'earliest') . '</span>'
            : 'none assigned<span class="sub">' . ($heldNotes[$timingDataset] ?? 'no timing peak is assigned') . '</span>'];
    }
}
$nb = Data::neighbours($origin);
$nbLine = static function (?array $n, string $side): string {
    if ($n === null) {
        return 'none ' . $side . ' on this chromosome';
    }
    $o = $n['origin'];

    return '<a href="' . h(u('origin.php', ['id' => $o['accession']])) . '">' . h(origin_display_name($o)) . '</a> ('
        . h($o['status']) . ') ' . ($n['distance'] === 0 ? 'overlaps, ' . $side : distance_label($n['distance']) . ' ' . $side);
};
$cards[] = [$isV2Class ? 'wide' : '', $isV2Class ? 'Nearest v3 origins' : 'Neighbours',
    $nbLine($nb['left'], 'left') . '<br>' . $nbLine($nb['right'], 'right')
    . '<span class="sub">edge to edge' . ($isV2Class ? ' from this record' : '') . '</span>'];
$open = [];
if ($jbAssembly !== null) {
    $open[] = '<a href="#genome">Genome view</a>';
}
foreach ($links as $l) {
    $open[] = '<a href="' . h($l['url']) . '">' . h($l['hub'] ? 'UCSC with the OriDB hub' : $l['label']) . '</a>';
}
$open[] = '<a href="' . h(u('api/v1/origin.php', ['id' => $accession])) . '">JSON record</a>';
$cards[] = ['', 'Open in', '<span class="linkrow">' . implode('', $open) . '</span>'];
?>
<dl class="glance">
  <?php foreach ($cards as [$cls, $k, $v]): ?><div<?= $cls !== '' ? ' class="' . h($cls) . '"' : '' ?>><dt><?= h($k) ?></dt><dd><?= $v ?></dd></div><?php endforeach; ?>
</dl>
<?php

/* ------------------------------------------------------------------ panels -- */
$panels = [];   // id => [title, result line, body html]

// ---- Evidence: direct assays ------------------------------------------------
ob_start();
?>
<h3 id="assays">Direct assays</h3>
<?php if ($evidence === []): ?>
  <p class="lead">No ARS (plasmid) assay or 2D gel is recorded for this origin.</p>
<?php else:
    $groups = assay_groups($evidence);
    $contestKeys = [];
    foreach (contesting_negatives($evidence) as $c) {
        $contestKeys[$c['chromosome'] . ':' . $c['start'] . '-' . $c['end']] = true;
    } ?>
  <div class="tablewrap" tabindex="0" role="region" aria-label="Assay records">
  <table>
    <caption class="vh">Assay records for <?= h($name) ?></caption>
    <thead><tr><th scope="col">Assay</th><th scope="col">Fragment</th><th scope="col" class="num">Width</th>
               <th scope="col">Result</th><th scope="col">Reference</th></tr></thead>
    <tbody>
    <?php foreach ($groups as $g):
        $e = $g['records'][0];
        $n = count($g['records']);
        $fw = (int) $e['end'] - (int) $e['start'] + 1;
        $cover = null;
        foreach ($negatives as $neg) {
            if ($neg['record'] === $e) {
                $cover = $neg;
            }
        } ?>
      <tr>
        <th scope="row"><?= $g['gel'] ? term('gel', '2D gel') : ($g['negative'] ? 'ARS assay, negative' : term('ars', 'ARS assay')) ?><?= $n > 1 ? ' &times;' . h((string) $n) : '' ?></th>
        <td class="mono"><?= $fw > 1 ? h($e['chromosome']) . ':' . h(bp($e['start'])) . '&ndash;' . h(bp($e['end'])) : empty_mark('not recorded') ?></td>
        <td class="num"><?= $fw > 1 ? h(bp($fw)) . '&nbsp;bp' : empty_mark('n/a') ?></td>
        <td><?php
          if ($g['negative']) {
              echo 'no autonomous replication';
              if (isset($contestKeys[$e['chromosome'] . ':' . $e['start'] . '-' . $e['end']])) {
                  echo ' &middot; <strong>same fragment</strong> as a positive record';
              }
              if ($cover !== null) {
                  echo $cover['spans'] ? '; spans the whole origin'
                      : '; covers ' . h((string) $cover['covered_pct']) . '% of the origin';
              }
          } elseif ($g['gel']) {
              echo 'positive &middot; ' . (is_unrecorded($e['detail']) ? 'digest not recorded' : h($e['detail']) . ' digest');
          } else {
              $grade = strength_as_reported($e);
              echo 'positive &middot; ' . ($e['strength'] === 'very weak' ? '<strong>' . $grade . '</strong>' : $grade);
          }
        ?></td>
        <td><?= implode('; ', array_map(static fn (array $r): string => cite_pmid((string) $r['pmid']), $g['records'])) ?></td>
      </tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
  <details class="more">
    <summary>About these assay records</summary>
    <p>Each row is one assay result reported by the cited study; records of the same assay on an
      identical fragment share a row and list every reference. The JSON record and
      <span class="mono">evidence.tsv</span> keep one line per record.</p>
    <?php if (array_filter($groups, static fn (array $g): bool => $g['gel']) !== []): ?>
    <p>A 2D gel examines replication intermediates at the chromosomal locus. Every 2D-gel record
      carried from OriDB v2 is positive, because the v2 table records only loci that showed origin
      activity in the chromosome; no measure of efficiency was recorded. Where the restriction digest
      is known, it is shown with the result.</p>
    <?php endif; ?>
    <?php if (array_filter($positives, static fn (array $e): bool => !str_contains($e['method'], '2D gel')) !== []): ?>
    <p>The grade of a positive ARS assay is the growth grade the study gave (strong, weak or very weak).
      <em>Grade not recorded</em> means the source gave none, which is not the same as a weak assay.
      Empty values are explained in the <a href="guide.php#empty-values">Guide</a>.</p>
    <?php endif; ?>
    <?php if (in_array('contested', $flags, true)): ?>
    <p><strong>Why two assays of one fragment can disagree.</strong> The 2013 re-test (Liachko
      <em>et al.</em>) used a different plasmid, host strain and scoring time, so a weak ARS can
      score positive in one assay and negative in the other. OriDB records both results and keeps the
      origin Confirmed with the <a href="guide.php#g-contested">contested</a> flag.</p>
    <?php endif; ?>
  </details>
<?php endif; ?>
<?php
$assayHtml = (string) ob_get_clean();

// ---- Evidence: genome-wide calls --------------------------------------------
ob_start();
if ($scored):
    $roleOf = static fn (array $r): string => (string) ((dataset_by_id($r['dataset_id']) ?? [])['tier_use'] ?? ($r['counts_towards_tier'] === 'yes' ? 'counts' : 'context'));
    $callsByDs = [];
    foreach ($calls as $c) {
        $callsByDs[$c['dataset_id']][] = $c;
    }
    $groupsC = ['counts' => [], 'corroborates' => [], 'context' => []];
    foreach ($support as $r) {
        if ($r['measures'] === 'orc-without-mcm') {
            continue;   // never a row: a footprint within the limit is a caution line below (R005)
        }
        $groupsC[$roleOf($r)][] = $r;
    }
    $trepDataset = (string) (Data::release()['per_origin_values']['datasets']['replication_time']['registry_dataset'] ?? '');
    $heads = [
        'counts' => [$isV2Class ? 'Call sets that build origins' : 'Build origins and set the tier', ''],
        'corroborates' => [term('corr', 'Corroboration only'), '(never create or promote an origin)'],
        'context' => ['Context', '(not used for the tier)'],
    ];
?>
<h3 id="calls"><?= $isV2Class ? 'Nearest calls' : 'Genome-wide calls' ?></h3>
<div class="tablewrap" tabindex="0" role="region" aria-label="Genome-wide calls">
<table class="calls">
  <caption class="vh">Genome-wide call sets at <?= h($name) ?></caption>
  <thead><tr><th scope="col">Call set</th><th scope="col">Measures</th><th scope="col"><?= $isV2Class ? 'At this record' : 'At this origin' ?></th>
             <th scope="col" class="num">Call and distance</th></tr></thead>
  <?php foreach ($groupsC as $role => $rows): if ($rows === []) { continue; } ?>
  <tbody>
    <tr><th scope="rowgroup" colspan="4"><?= $heads[$role][0] ?> <span class="rg-note"><?= h($heads[$role][1]) ?></span></th></tr>
    <?php foreach ($rows as $r):
        $d = dataset_by_id($r['dataset_id']) ?? $r;
        $limit = support_limit($d, $origin);
        $own = $callsByDs[$r['dataset_id']] ?? [];
        // The tip for a call set that builds origins, by what it measures (A9).
        $tip = ($d['counts_towards_tier'] ?? '') === 'yes'
            ? (['licensing' => 'mcm', 'firing' => 'okseq'][$d['measures'] ?? ''] ?? null) : null;
        $label = ucfirst(dataset_title($d));
        $at = '';
        $dist = '';
        if ($role === 'counts' && $own !== []) {
            $places = array_filter($own, static fn (array $c): bool => (int) $c['anchor'] === (int) $origin['position']
                && in_array($origin['position_basis'] ?? '', ['mcm_call', 'okseq_peak'], true));
            $at = '<span class="yes">' . ($places !== [] ? 'places the origin' : 'assigned') . '</span>'
                . (count($own) > 1 ? ' <span class="unit">(' . h((string) count($own)) . ' calls)</span>' : '');
            $dist = implode('<br>', array_map(static function (array $c): string {
                $rk = mcm_rank($c['call']);
                return ($rk !== null ? 'rank ' . h(bp($rk)) : 'peak at ' . h(bp($c['anchor']))) . ' &middot; ' . h(bp((int) $c['distance_bp'])) . '&nbsp;bp';
            }, $own));
        } elseif ($r['supported'] === 'yes') {
            $assignedTrep = $r['dataset_id'] === $trepDataset
                && ($origin['replication_time_call'] ?? '') === $r['call'];
            $at = '<span class="yes">' . ($assignedTrep ? 'assigned' : 'present') . '</span>'
                  . ($assignedTrep ? ' <span class="unit">(gives the replication time)</span>' : '');
            $dist = h(bp((int) $r['distance_bp'])) . '&nbsp;bp';
        } else {
            if (($r['held_by'] ?? '') !== '') {
                $holder = Data::origin($r['held_by']);
                $at = '<span class="no">not assigned</span>: the nearest call belongs to <a href="'
                    . h(u('origin.php', ['id' => $r['held_by']])) . '">' . h($holder !== null ? origin_display_name($holder) : $r['held_by'])
                    . '</a> and is counted there';
            } else {
                $at = '<span class="no">' . ($role === 'counts' ? 'not assigned' : 'none within the limit') . '</span>';
            }
            if (($d['coverage_note'] ?? '') !== '') {
                $at .= '<br><span class="unit wrap">' . h((string) $d['coverage_note']) . '</span>';
            }
            $dist = $r['distance_bp'] !== ''
                ? 'nearest ' . h(bp((int) $r['distance_bp'])) . '&nbsp;bp <span class="unit">(limit ' . h(bp($limit)) . '&nbsp;bp)</span>'
                : empty_mark('none');
        } ?>
    <tr>
      <th scope="row"><?= $tip !== null ? term($tip, h($label)) : h($label) ?><br><span class="cite"><?= cite_pmid((string) $r['study_pmid']) ?></span></th>
      <td><?= h(measures_label($r['measures'])) ?></td>
      <td><?= $at ?></td>
      <td class="num"><?= $dist ?></td>
    </tr>
    <?php endforeach; ?>
  </tbody>
  <?php endforeach; ?>
</table>
</div>
<?php foreach ($support as $r):
    if ($r['measures'] === 'orc-without-mcm' && $r['supported'] === 'yes'): ?>
  <p class="caution">An ORC footprint without MCM (<?= h(study_short($r['study_pmid'])) ?>) lies
    <?= h(bp((int) $r['distance_bp'])) ?>&nbsp;bp away; its authors annotate such sites as non-origins.
    It is not used for the tier.</p>
<?php endif; endforeach; ?>
<details class="more">
  <summary>How calls are assigned to origins</summary>
  <p><?= rule_html((string) (Data::release()['support_rule']['one_call_one_origin'] ?? '')) ?></p>
  <p><?= rule_html((string) (Data::release()['support_rule']['limit'] ?? '')) ?>
    <a href="methods.php#support-rule">Methods: the support rule</a>.</p>
  <?php if ($isV2Class): ?>
  <p>A v2 record links to a v3 origin when the origin&rsquo;s position lies inside the v2 interval or
    within the support limit; this record links to none, so it keeps its accession in the class
    &ldquo;v2 record: not supported by v3 data&rdquo;. <a href="methods.php#v2-studies">Methods</a>.</p>
  <?php endif; ?>
</details>
<details class="more">
  <summary>Call identifiers (<?= h((string) count($support)) ?> call sets)</summary>
  <div class="tablewrap" tabindex="0" role="region" aria-label="Call identifiers">
  <table>
    <caption class="vh">Registered call sets and the nearest call of each</caption>
    <thead><tr><th scope="col">Call set id</th><th scope="col">Nearest call</th><th scope="col" class="num">Distance</th></tr></thead>
    <tbody>
    <?php foreach ($support as $r): ?>
      <tr><th scope="row" class="mono"><?= h($r['dataset_id']) ?></th>
          <td class="mono"><?= $r['call'] !== '' ? h($r['call']) : empty_mark('none') ?></td>
          <td class="num"><?= $r['distance_bp'] !== '' ? h(bp((int) $r['distance_bp'])) . '&nbsp;bp' : empty_mark('none') ?></td></tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
</details>
<?php else: ?>
<h3 id="calls">Genome-wide calls</h3>
<p class="lead">Not yet scored for <em><?= h($abbrev) ?></em>: no genome-wide call set counts for or
  against this origin.<?php if ($jbAssembly !== null && $jbHasSignal): ?> Profiles for this region
  are in the <a href="#genome">genome view</a>, but they have not been converted into calls.<?php endif; ?></p>
<?php endif;
$callsHtml = (string) ob_get_clean();

// The block that decides the tier comes first (R012): assays on a Confirmed page,
// the calls on any other.
$counted = array_filter($support, static fn (array $r): bool => $r['counts_towards_tier'] === 'yes' && $r['supported'] === 'yes');
$kinds = array_unique(array_map(static fn (array $r): string => $r['measures'], $counted));
sort($kinds);
$callResult = !$scored ? 'genome-wide calls not yet scored'
    : match (implode('+', $kinds)) {
        'firing+licensing' => 'MCM and Ok-seq calls at the origin',
        'licensing' => 'an MCM call at the origin',
        'firing' => 'an Ok-seq peak at the origin',
        default => $isV2Class ? 'no call within this record&rsquo;s limit' : 'no MCM call or Ok-seq peak at the origin',
    };
$nNeg = count($evidence) - count($positives);
$assayResult = $positives !== []
    ? n_of(count($positives), 'positive assay record') . ($nNeg > 0 ? ', ' . n_of($nNeg, 'negative') : '')
    : ($nNeg > 0 ? n_of($nNeg, 'negative ARS assay') : 'no assay recorded');
$panels['evidence'] = [
    $isV2Class ? 'Calls nearby' : 'Evidence',
    $status === 'Confirmed' ? h($assayResult) . ' &middot; ' . $callResult : $callResult . ' &middot; ' . h($assayResult),
    $status === 'Confirmed' ? $assayHtml . $callsHtml : $callsHtml . $assayHtml,
];

// ---- Activity and timing ----------------------------------------------------
if ($showDynamics && $hasValues) {
    $pov = Data::release()['per_origin_values'] ?? [];
    $ordinal = static function (int $n): string {
        $s = ($n % 100 >= 11 && $n % 100 <= 13) ? 'th' : (['th', 'st', 'nd', 'rd'][$n % 10] ?? 'th');
        return bp($n) . $s;
    };
    $dyn = [
        ['Firing efficiency', term('oem', 'raw Ok-seq OEM, 0 to 1'), $oem, 'okseq_activity', 'most efficient',
         $origin['okseq_distance_bp'] ?? '', $okseqDataset],
        ['Replication time', term('trep', 'min, median'), $trep, 'replication_time', 'earliest',
         $origin['replication_time_distance_bp'] ?? '', $timingDataset],
    ];
    ob_start(); ?>
<div class="tablewrap" tabindex="0" role="region" aria-label="Activity and timing">
<table>
  <caption class="vh">Firing efficiency and replication time of <?= h($name) ?></caption>
  <thead><tr><th scope="col">Measurement</th><th scope="col" class="num">Value</th><th scope="col">Rank</th><th scope="col">From</th></tr></thead>
  <tbody>
  <?php foreach ($dyn as [$label, $unit, $shown, $prefix, $better, $dist, $ds]):
      $rank = (string) ($origin[$prefix . '_rank'] ?? '');
      $rankOf = (string) ($origin[$prefix . '_rank_of'] ?? ''); ?>
    <tr>
      <th scope="row"><?= h($label) ?> <span class="unit"><?= $unit ?></span></th>
      <td class="num"><?= $shown !== '' ? '<strong>' . h($shown) . '</strong>' : 'none assigned' ?></td>
      <td><?= $rank !== '' && $rankOf !== '' ? h($ordinal((int) $rank)) . ' of ' . h(bp((int) $rankOf))
            . ' <span class="unit">(1 = ' . h($better) . ')</span>' : empty_mark('n/a') ?></td>
      <td><?= cite_pmid((string) ((dataset_by_id($ds) ?? [])['study_pmid'] ?? '')) ?><?= $shown !== '' && $dist !== ''
            ? ', call ' . h(bp((int) $dist)) . '&nbsp;bp away' : '' ?></td>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<details class="more">
  <summary>How values are assigned and ranked</summary>
  <p>An origin takes the value of the call that the tier assigned to it, and carries no value when
    none was assigned; a missing value is an absence of measurement, not a zero. A call is
    assigned to the nearest origin within the limit, and to no other. Rank is among the origins that
    carry the same measurement, not among all origins; ties share a rank.
    <a href="methods.php#values">Methods: firing efficiency and replication time</a>.</p>
</details>
<?php
    $panels['activity'] = ['Activity and timing',
        ($oem !== '' ? 'firing efficiency ' . h($oem) . ' (raw OEM)' : 'no firing efficiency')
        . ' &middot; ' . ($trep !== '' ? 'median replication time ' . h($trep) . '&nbsp;min' : 'no replication time'),
        (string) ob_get_clean()];
}

// ---- Genome view ------------------------------------------------------------
if ($jbAssembly !== null) {
    ob_start(); ?>
<figure id="oridb-browser" class="jbpanel"
        data-config="<?= h(Data::asset('assets/jbrowse.json')) ?>"
        data-bundle="<?= h(Data::asset('assets/vendor/jbrowse-lgv-4.3.0.umd.min.js')) ?>"
        data-assembly="<?= h($jbAssembly) ?>"
        data-accession="<?= h($origin['accession']) ?>"
        data-loc="<?= h($jbLoc) ?>"
        data-highlight="<?= h($jbHighlight) ?>">
  <div class="jb-slot" hidden></div>
  <div class="jb-placeholder">
    <div class="jb">
      <button type="button" class="jb-load" hidden>Show the genome view</button>
      <?php if ($hubLink !== null): ?><span>Open the same tracks in the
        <a href="<?= h($hubLink['url']) ?>">UCSC Genome Browser with the OriDB data hub</a></span><?php endif; ?>
    </div>
    <noscript><p>The genome view needs JavaScript<?= $hubLink !== null ? '; the UCSC link shows the same tracks' : '' ?>.</p></noscript>
    <p class="jb-note small"></p>
  </div>
  <figcaption>
    <details class="more">
      <summary>Tracks in this view (<?= h((string) count($jbDefaults)) ?>)</summary>
      <p><?= $jbNames !== [] ? h(implode(', ', $jbNames)) . '.' : '' ?><?= $jbHasSignal ? ''
          : ' OriDB records only: no genome-wide profile is served on this assembly yet.' ?>
        Drawn from the <a href="datahub.php">OriDB data hub</a>, the same files the UCSC link loads.
        The viewer code (5.7&nbsp;MB) loads only when you ask for it. For sessions, more tracks and
        your own files, use a full genome browser.</p>
    </details>
  </figcaption>
</figure>
<script src="<?= h(Data::asset('assets/origin-browser.js')) ?>" defer></script>
<?php
    $panels['genome'] = ['Genome view',
        h(n_of(count($jbDefaults), 'track')) . ', <span class="mono">' . h($origin['chromosome']) . ':' . h(bp($jbFrom)) . '&ndash;' . h(bp($jbTo)) . '</span>',
        (string) ob_get_clean()];
}

// ---- Origin elements --------------------------------------------------------
if ($elements !== []) {
    $byClass = ['A' => [], 'B2' => []];
    foreach ($elements as $e) {
        $class = (string) ($e['element_class'] ?? 'A');
        if (isset($byClass[$class]) && $e['motif_window'] !== '' && $e['start'] !== '') {
            $byClass[$class][] = $e;
        }
    }
    $loci = element_loci($elements);
    $unplaced = array_values(array_filter($elements, static fn (array $e): bool => $e['start'] === ''));
    $notAligned = array_values(array_filter($elements, static fn (array $e): bool => $e['start'] !== '' && $e['motif_window'] === ''));
    $motifs = ['A' => Data::release()['acs_motif'] ?? null, 'B2' => Data::release()['b2_motif'] ?? null];
    $perClass = [];
    foreach ($loci as $l) {
        $perClass[$l['class']] ??= ['loci' => 0, 'records' => 0];
        $perClass[$l['class']]['loci']++;
        $perClass[$l['class']]['records'] += count($l['records']);
    }
    ksort($perClass);
    ob_start();
    $figure = element_overview_svg($origin, $elements, 'elfig-' . $accession); ?>
<p>
  <?= h(ucfirst(n_of(count($elements), 'element record'))) ?> at
  <?= h(n_of(count($loci), 'locus', 'loci')) ?>: <?= h(implode('; ', array_map(
      static fn (string $c, array $n): string => $c . ' ' . n_of($n['loci'], 'locus', 'loci') . ' (' . n_of($n['records'], 'record') . ')',
      array_keys($perClass), $perClass))) ?>. One study&rsquo;s report of one element is one record;
  records of one class that overlap are one locus. <a href="guide.php#elements">What A and B elements are</a>.
</p>
<?php if ($figure !== ''): ?>
  <figure class="elfig-wrap">
    <div class="figscroll"><?= $figure ?></div>
    <figcaption class="note-line">
      Element records drawn to scale across the origin: A elements above the line, B elements below.
      Dashed rules mark the ends of the origin. <a href="methods.php#element-figure">How the figure is drawn</a>.
    </figcaption>
  </figure>
<?php endif; ?>
<div class="tablewrap" tabindex="0" role="region" aria-label="Element loci">
<table>
  <caption class="vh">Element loci at <?= h($name) ?></caption>
  <thead><tr><th scope="col">Class</th><th scope="col">Locus</th><th scope="col">Basis</th><th scope="col">Records and studies</th></tr></thead>
  <tbody>
  <?php foreach ($loci as $l):
      $defined = array_filter($l['records'], static fn (array $e): bool => $e['element_type'] === 'experimentally_defined'); ?>
    <tr<?= $defined !== [] ? ' class="conf"' : '' ?>>
      <th scope="row"><?= h($l['class']) ?></th>
      <td class="mono"><?= h($l['chromosome']) ?>:<?= h(bp($l['start'])) ?>&ndash;<?= h(bp($l['end'])) ?></td>
      <td><?= $defined !== [] ? 'experimentally defined' . (count($defined) < count($l['records']) ? '; also predicted' : '') : 'predicted' ?></td>
      <td><?= implode('; ', array_map(static fn (array $e): string
          => '<span class="mono">' . h($e['accession']) . '</span> ' . cite_pmid((string) $e['study_pmid'], (string) $e['source_table']), $l['records'])) ?></td>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<?php if ($unplaced !== []): ?>
  <p><?= h(n_of(count($unplaced), 'record')) ?> could not be placed in the assembly from
    <?= count($unplaced) === 1 ? 'its' : 'their' ?> sequence, so <?= count($unplaced) === 1 ? 'it is' : 'they are' ?>
    listed in the records but not drawn or aligned.</p>
<?php endif; ?>
<?php if ($motifs['A'] !== null && $byClass['A'] !== []):
    $motifA = $motifs['A'];
    $b1A = motif_region(motif_regions($motifA), 'b1'); ?>
  <details class="more">
    <summary><strong>A element alignment</strong> (<?= h(n_of(count($byClass['A']), 'record')) ?>,
      aligned under the ACS motif<?= $b1A !== null ? ', with the B1 region' : '' ?>)</summary>
    <p class="note-line">
      Each row is one record in the <?= h((string) $motifA['width']) ?>&nbsp;bp motif window.
      Experimentally defined elements are in bold; a base that differs from the consensus is in
      lower case. The score measures match to the motif and nothing else.
      <a href="methods.php#motifs">How to read the panel and the score</a>.
    </p>
    <?php motif_panel($motifA, $byClass['A'], (int) $motifA['logo_column_width'], (int) $motifA['logo_left_pad'],
        'Sequence logo of the OriDB A-element (ACS) motif'); ?>
  </details>
<?php endif; ?>
<?php if ($motifs['B2'] !== null && $byClass['B2'] !== []):
    $motifB = $motifs['B2']; ?>
  <details class="more">
    <summary><strong>B2 element alignment</strong> (<?= h(n_of(count($byClass['B2']), 'record')) ?>)</summary>
    <p class="note-line">
      Scored against the B2 matrix, which is a different motif from the ACS: B2 and A scores are not
      comparable. A base that differs from the consensus is in lower case.
      <a href="methods.php#motifs">How to read the panel</a>.
    </p>
    <?php motif_panel($motifB, $byClass['B2'], (int) $motifB['logo_column_width'], (int) $motifB['logo_left_pad'],
        'Sequence logo of the OriDB B2-element motif'); ?>
  </details>
<?php endif; ?>
<?php if ($notAligned !== []): ?>
  <p class="note-line">
    <?= h(implode(', ', array_column($notAligned, 'accession'))) ?>
    <?= count($notAligned) === 1 ? 'is' : 'are' ?> drawn and listed but not aligned: an experimentally
    defined B2 element is a footprint read from the literature with no fixed frame in the motif window,
    and a B3 element has no matrix. <a href="methods.php#motifs">More</a>.
  </p>
<?php endif; ?>
<details class="longtail">
  <summary><strong>Element records</strong> (<?= h(n_of(count($elements), 'record')) ?>, with coordinates,
    sequence, strand, study and placement)</summary>
  <div class="tablewrap" tabindex="0" role="region" aria-label="Element records">
  <table>
    <caption class="vh">Element records at <?= h($name) ?></caption>
    <thead><tr><th scope="col">Element</th><th scope="col">Position</th><th scope="col" class="num">Length</th><th scope="col">Strand</th>
               <th scope="col">Class</th><th scope="col">Basis</th><th scope="col">Sequence</th><th scope="col">Study</th><th scope="col">Placement</th></tr></thead>
    <tbody>
    <?php foreach ($elements as $e): ?>
      <tr<?= $e['element_type'] === 'experimentally_defined' ? ' class="conf"' : '' ?>>
        <th scope="row" class="mono"><?= h($e['accession']) ?></th>
        <td class="mono"><?= $e['start'] !== '' ? h($e['chromosome']) . ':' . h(bp($e['start'])) . '&ndash;' . h(bp($e['end'])) : empty_mark('not recorded') ?></td>
        <td class="num"><?= h($e['length']) ?>&nbsp;bp</td>
        <td class="mono"><?= h($e['strand']) ?></td>
        <td><?= h($e['element_class']) ?></td>
        <td><?= h(element_basis($e['element_type'])) ?></td>
        <td class="mono seq"><?= $e['sequence'] !== '' ? h($e['sequence']) : empty_mark('not recorded') ?></td>
        <td><?= cite_pmid((string) $e['study_pmid'], (string) $e['source_table']) ?></td>
        <td><?= h($e['relation']) ?><?= $e['anchor_status'] !== 'unique' ? ', ' . h($e['anchor_status']) : '' ?></td>
      </tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
</details>
<?php
    $panels['elements'] = ['Origin elements',
        h(n_of(count($elements), 'element record')) . ' at ' . h(n_of(count($loci), 'locus', 'loci')),
        (string) ob_get_clean()];
}

// ---- OriDB v2 history -------------------------------------------------------
$own = null;
foreach ($v2links as $v) {
    if ($v['v2_accession'] === $accession) {
        $own = $v;
    }
}
if (!$isNew || $v2links !== []) {
    ob_start(); ?>
<dl class="glance">
  <?php if (!$isNew): ?>
  <div><dt>v2 record</dt><dd class="mono"><?= h($origin['legacy_id']) ?></dd></div>
  <div><dt>Status in OriDB v2</dt><dd class="big"><?= $origin['v2_status'] !== '' ? h($origin['v2_status']) : empty_mark('not recorded') ?></dd></div>
  <?php if ($own !== null): ?>
  <div class="pos"><dt>v2 interval</dt><dd><span class="mono"><?= h($own['chromosome']) ?>:<?= h(bp($own['start'])) ?>&ndash;<?= h(bp($own['end'])) ?></span>
    <span class="sub"><?= h($origin['assembly']) ?><?php
      if (($origin['lift_status'] ?? '') !== '' && $origin['lift_status'] !== 'not-required' && $origin['source_start'] !== ''): ?>;
      lifted from <span class="mono"><?= h($origin['source_assembly']) ?> <?= h($origin['source_chromosome']) ?>:<?= h(bp($origin['source_start'])) ?>&ndash;<?= h(bp($origin['source_end'])) ?></span>,
      <?= h([
          'identical' => 'sequence identical in both assemblies',
          'same-length-mismatch' => 'same length, but the assembly sequence was revised',
          'length-changed' => 'an insertion or deletion changed its length',
          'unmapped' => 'no alignment in the chain file',
          'unverified' => 'not checked against the sequence',
      ][$origin['lift_status']] ?? $origin['lift_status']) ?><?php endif; ?><?php
      if ($own['link'] !== ''): ?>. Link to this origin: <?= h($own['link']) ?><?= $own['distance_bp'] !== '' ? ' (' . h(bp((int) $own['distance_bp'])) . '&nbsp;bp from the v2 interval&rsquo;s middle)' : '' ?><?php
      endif; ?></span></dd></div>
  <?php endif; ?>
  <?php endif; ?>
</dl>
<?php
    $others = array_values(array_filter($v2links, static fn (array $v): bool => $v['v2_accession'] !== $accession));
    if ($others !== []): ?>
<ul class="v2links">
  <?php foreach ($others as $v): ?>
  <li><?php if ($v['outcome'] === 'merged into a v3 origin' && $v['accession'] === $accession): ?>v2 record
    <span class="mono"><?= h($v['legacy_id']) ?></span><?= $v['name'] !== '' ? ' (' . h($v['name']) . ')' : '' ?>,
    <?= h($v['v2_status']) ?> in v2, was merged into this origin; its accession
    <a class="mono" href="<?= h(u('origin.php', ['id' => $v['v2_accession']])) ?>"><?= h($v['v2_accession']) ?></a> now leads here.
    <?php else: ?>v2 record <span class="mono"><?= h($v['legacy_id']) ?></span><?= $v['name'] !== '' ? ' (' . h($v['name']) . ')' : '' ?>,
    <?= h($v['v2_status']) ?> in v2, also links here; its accession is on
    <a class="mono" href="<?= h(u('origin.php', ['id' => $v['accession']])) ?>"><?= h($v['accession']) ?></a>.<?php endif; ?></li>
  <?php endforeach; ?>
</ul>
<?php endif; ?>
<?php if (in_array('needs-curation', $flags, true)): ?><p>The link between this origin and its v2 records needs curation.</p><?php endif; ?>
<?php if ($v2sources !== []):
    $independent = array_filter($v2sources, static fn (array $v): bool => v2_study_kind($v['study']) === 'independent measurement'); ?>
<details class="more"<?= $isV2Class ? ' open' : '' ?> id="v2-studies">
  <summary>Genome-wide mapping studies that listed it in OriDB v2 (<?= h((string) count($v2sources)) ?>;
    <?= h(n_of(count($independent), 'independent measurement')) ?>)</summary>
  <p>OriDB v2 did not record which study called which origin; this release recomputes that link by
    overlap in the coordinates v2 published, so it is an attribution rather than a record v2 kept.
    These studies do not count towards the tier. <a href="methods.php#v2-studies">Why</a>.</p>
  <div class="tablewrap" tabindex="0" role="region" aria-label="OriDB v2 mapping studies">
  <table>
    <caption class="vh">OriDB v2 mapping studies that listed this origin</caption>
    <thead><tr><th scope="col">Study</th><th scope="col">How origins were called (OriDB v2&rsquo;s description)</th>
               <th scope="col">Kind</th><th scope="col" class="num">Positional error</th></tr></thead>
    <tbody>
    <?php foreach ($v2sources as $v): ?>
      <tr>
        <th scope="row"><?= $v['pmid'] !== '' ? cite_pmid($v['pmid']) : h($v['study']) ?></th>
        <td><?= h(str_replace('`', '', $v['description'])) ?></td>
        <td><?= h(v2_study_kind($v['study'])) ?></td>
        <td class="num"><?= $v['measured_resolution_bp'] !== '' ? h(bp((int) $v['measured_resolution_bp'])) . '&nbsp;bp' : 'not measurable' ?></td>
      </tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  </div>
  <p class="note-line">Positional error is the 75th-percentile distance from each study&rsquo;s calls
    to curated Confirmed origins, re-measured for this release; it cannot be measured for a study
    whose coordinates were curated onto the OriDB list.</p>
</details>
<?php endif;
    $panels['v2'] = ['OriDB v2 history',
        $isNew ? 'not in OriDB v2; v2 records link here'
            : '<span class="mono">' . h($origin['legacy_id']) . '</span>, ' . h($origin['v2_status'] !== '' ? $origin['v2_status'] : 'status not recorded') . ' in v2',
        (string) ob_get_clean()];
}

// ---- Identifiers and data ---------------------------------------------------
ob_start(); ?>
<dl class="glance">
  <div><dt>Accession</dt><dd class="mono"><?= h($origin['accession']) ?></dd></div>
  <div><dt>Systematic name</dt><dd class="mono"><?= h($origin['systematic']) ?></dd></div>
  <?php if ($aliases !== []): ?><div><dt>Other names</dt><dd><?= h(implode(', ', $aliases)) ?></dd></div><?php endif; ?>
  <?php if ($isNew): ?><div><dt>OriDB v2</dt><dd>not in OriDB v2 (new in v3)</dd></div><?php endif; ?>
  <div><dt>Coordinates</dt><dd><?= h(Data::release()['coordinate_convention']) ?>.
    <a href="guide.php#identifiers">Identifiers and coordinates</a></dd></div>
  <div><dt>Download</dt><dd class="linkrow"><a href="<?= h(u('api/v1/origin.php', ['id' => $accession])) ?>">JSON record</a><a href="downloads.php#release-files">All release files</a><a href="downloads.php#api">Programmatic access</a></dd></div>
</dl>
<p class="small">The JSON record (API version 1) holds everything this page is drawn from: the
  origin&rsquo;s row of <span class="mono">origins.tsv</span>, its assay and element records, its
  call-set support (its rows of the evidence matrix), its calls, its OriDB v2 records and v2 mapping
  studies, and the publications they cite, with typed values.</p>
<?php if (!$hasElementLayer): ?>
  <p class="small">OriDB records no origin elements for <em><?= h($abbrev) ?></em>, so there is no Elements section.</p>
<?php elseif ($elements === []): ?>
  <p class="small">No origin-element record lies within this origin, so there is no Elements section.</p>
<?php endif; ?>
<?php if ($showDynamics && !$hasValues && !$isV2Class): ?>
  <p class="small">No firing efficiency or replication time is assigned to this origin, so there is no
    Activity and timing section.</p>
<?php endif; ?>
<?php
$panels['ids'] = ['Identifiers and data', '', (string) ob_get_clean()];

// Fixed order; the v2 history first on a v2-record page (D1).
$order = $isV2Class ? ['v2', 'evidence', 'activity', 'genome', 'elements', 'ids']
    : ['evidence', 'activity', 'genome', 'elements', 'v2', 'ids'];
$order = array_values(array_filter($order, static fn (string $k): bool => isset($panels[$k])));
?>
<nav class="onpage" aria-label="Sections of this page">
  <ol>
    <?php foreach ($order as $i => $k): ?><li><a href="#<?= h($k) ?>"><span class="n" aria-hidden="true"><?= $i + 1 ?></span> <?= h($panels[$k][0]) ?></a></li><?php endforeach; ?>
  </ol>
</nav>
<?php foreach ($order as $i => $k):
    [$ptitle, $presult, $pbody] = $panels[$k]; ?>
<section class="panel" id="<?= h($k) ?>" aria-labelledby="<?= h($k) ?>-h">
  <header>
    <h2 id="<?= h($k) ?>-h"><span class="n" aria-hidden="true"><?= $i + 1 ?></span> <?= h($ptitle) ?></h2>
    <?php if ($presult !== ''): ?><p class="result"><?= $presult ?></p><?php endif; ?>
  </header>
  <div class="body">
<?= $pbody ?>
  </div>
</section>
<?php endforeach; ?>
<?= tip_popovers() ?>
<script>
/* Print the folded text: Chromium prints closed <details> through CSS; this opens them
   for other browsers while printing, and closes them again afterwards. */
addEventListener('beforeprint', function () {
  document.querySelectorAll('main details:not([open])').forEach(function (d) { d.open = true; d.dataset.printOpened = '1'; });
});
addEventListener('afterprint', function () {
  document.querySelectorAll('main details[data-print-opened]').forEach(function (d) { d.open = false; delete d.dataset.printOpened; });
});
</script>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

/**
 * Everything on this page about the hub comes from public/data/datahub.json, which
 * bin/build_datahub.php generates from the hub repository's own hub.txt, trackDb chain and
 * dataset.json, and from public/assets/jbrowse.json, which bin/build_jbrowse.php derives
 * from it for the origin-page panel. Nothing about what the hub serves is written here by
 * hand: a track added to the hub appears here on the next build, and one removed
 * disappears.
 *
 * The page explains before it lists (site review R108): what the hub is and how to load
 * it, what is drawn by default in each browser, how to read the tracks, and only then one
 * folded block per dataset with its provenance and files. Counts are of distinct files
 * and of published studies, not of trackDb entries (R111), and how a dataset's files were
 * made is left to its title and its description page, which the hub generates from
 * dataset.json, rather than asserted here (R112).
 */
$hub = Data::hub();
$title = 'Data hub';
require ORIDB_APP_DIR . '/header.php';

if ($hub === []):
    ?>
<h1>Data hub</h1>
<p class="lede">The hub description has not been built in this checkout.</p>
<p>The hub lives in its own repository. Run
  <span class="mono">php bin/build_datahub.php --hub-root /path/to/oridb-data-hub</span>
  to generate <span class="mono">public/data/datahub.json</span>, and this page will
  describe whatever the hub currently serves.</p>
<?php
else:
$meta = $hub['hub'];
$panel = Data::jbrowse();
$plural = static fn (int $n, string $one, ?string $many = null): string => $n . ' ' . ($n === 1 ? $one : ($many ?? $one . 's'));
$bytes = static function (int $n): string {
    return $n >= 1048576 ? number_format($n / 1048576, 1) . ' MB' : number_format(max(1, (int) round($n / 1024))) . ' kB';
};
$base = rtrim((string) ($meta['base_url'] ?? ''), '/') . '/';
// Every stanza in the hub names a description page generated from its dataset.json, at
// descriptions/<genome>/<track>.html (the hub's bin/make_trackhub.py writes the setting by
// that rule, and bin/make_descriptions.py the page).
$describe = static fn (string $genome, string $track): string => $base === '/' ? ''
    : $base . 'descriptions/' . rawurlencode($genome) . '/' . rawurlencode($track) . '.html';
$anchor = static fn (string $genome, string $id): string => 'ds-' . preg_replace('/[^A-Za-z0-9_-]/', '-', $genome . '-' . $id);

// Distinct files, published studies and the rest, counted from the description itself.
$urls = [];
$studies = [];
$records = [];
$annotation = [];
foreach ($hub['genomes'] as $g) {
    foreach ($g['datasets'] as $d) {
        foreach ($d['groups'] as $grp) {
            foreach ($grp['tracks'] as $t) {
                $urls[$t['url'] !== '' ? $t['url'] : $g['genome'] . '/' . $t['file']] = true;
            }
        }
        // A dataset directory is one study, unless it is OriDB's own records or reference
        // annotation, which the hub's dataset.json says of itself in `measurement`.
        if ($d['id'] === 'oridb_v3') {
            $records['oridb'] = 'OriDB\'s own origin records';
        } elseif (str_contains((string) $d['measurement'], 'annotation')) {
            $annotation[preg_match('/from (?:the )?(.+?)(?:\s*\(|$)/', (string) $d['title'], $m)
                ? $m[1] : $d['id']] = true;
        } else {
            $studies[$d['id']] = true;
        }
    }
}
if ($annotation !== []) {
    $names = array_keys($annotation);
    $last = array_pop($names);
    $records['genes'] = 'gene annotation from ' . ($names === [] ? $last : implode(', ', $names) . ' and ' . $last);
}
$species = static fn (array $g): string => (string) ($g['datasets'][0]['organism'] ?? $g['genome']);

/**
 * A dataset's tracks as rows a reader can use: a container is one row (its files are
 * overlaid), and a stand-alone track is a row of its own, under its own label. The hub
 * description groups a stand-alone track under the SECTION it sits in, so that group is
 * split back into its tracks here; using the group's label printed the section's name
 * ("Initiation mapping") for three different call sets.
 *
 * @return list<array{track:string,shortLabel:string,longLabel:string,overlay:bool,tracks:list<array>}>
 */
$rows = static function (array $d): array {
    $out = [];
    foreach ($d['groups'] as $grp) {
        $isSection = ($grp['section'] ?? '') === $grp['track'] && str_starts_with((string) $grp['track'], 'oridb_');
        if ($isSection || ($grp['container'] ?? '') === '') {
            foreach ($grp['tracks'] as $t) {
                $out[] = ['track' => $t['track'], 'shortLabel' => $t['shortLabel'],
                          'longLabel' => $t['longLabel'], 'overlay' => false, 'tracks' => [$t],
                          'overview' => $grp['section'] === 'oridb_overview'];
            }
            continue;
        }
        $out[] = ['track' => $grp['track'], 'shortLabel' => $grp['shortLabel'],
                  'longLabel' => $grp['longLabel'], 'overlay' => count($grp['tracks']) > 1,
                  'tracks' => $grp['tracks'], 'overview' => $grp['section'] === 'oridb_overview'];
    }
    return $out;
};
?>
<h1>Data hub</h1>
<p class="lede">
  Genome-wide DNA replication data shown beside OriDB&rsquo;s origins, as a UCSC track hub:
  <?= h($plural(count($urls), 'data file')) ?> from
  <?= h($plural(count($studies), 'published study', 'published studies')) ?><?php
  if ($records !== []): ?>, plus <?= h(implode(' and ', $records)) ?><?php endif; ?>,
  on <?= h($plural(count($hub['genomes']), 'genome assembly', 'genome assemblies')) ?>.
  The hub lets a reader look at the profiles and calls around an origin rather than at the
  origin record alone. Where OriDB uses a study&rsquo;s calls to assess origins, the calls are
  served beside the profile; the call sets OriDB registers, and how each is used, are listed
  on <a href="methods.php#datasets">Methods</a>.
</p>

<nav class="toc" aria-label="On this page">
  <ol>
    <li><a href="#load">Load it in the UCSC browser</a></li>
    <li><a href="#default">What is drawn by default</a></li>
    <li><a href="#read">How to read the tracks</a></li>
    <?php foreach ($hub['genomes'] as $g): ?>
    <li><a href="#tracks-<?= h($g['genome']) ?>">Collections: <em><?= h($species($g)) ?></em></a></li>
    <?php endforeach; ?>
    <li><a href="#reuse">Reuse</a></li>
  </ol>
</nav>

<h2 id="load">Load it in the UCSC browser</h2>
<p>Paste this URL into the
  <a href="https://genome.ucsc.edu/cgi-bin/hgHubConnect">Track Hubs</a> page
  (<em>My Hubs</em> tab, then <em>Add Hub</em>):</p>
<p class="mono"><?= h($meta['url']) ?></p>
<p>Or open an assembly directly, which adds the hub and takes you straight to the tracks:</p>
<ul>
  <?php foreach ($hub['genomes'] as $g): ?>
  <?php
  // Which parameter opens the assembly is decided in bin/build_datahub.php, from the
  // hub's own genomes.txt: db= for a UCSC database, genome= for a GenArk assembly or
  // one the hub supplies itself. Sending the wrong one loads no assembly and draws no
  // tracks, with no error anywhere.
  $param = ($g['ucsc_param'] ?? 'db') . '=';
  $curated = $g['assembly'] ?? $g['genome'];
  ?>
  <li><em><?= h($species($g)) ?></em>:
      <a href="<?= h('https://genome.ucsc.edu/cgi-bin/hgTracks?' . $param . rawurlencode($g['genome'])
        . '&hubUrl=' . rawurlencode($meta['url'])) ?>"><?= h($g['genome']) ?> with the hub loaded</a><?php
      if ($curated !== $g['genome']): ?> <span class="small">&mdash; UCSC&rsquo;s copy of
      <span class="mono"><?= h($curated) ?></span>, the assembly these records are curated
      on</span><?php endif; ?></li>
  <?php endforeach; ?>
</ul>
<p class="small">
  Clicking a track&rsquo;s name in UCSC opens its description: what it shows, how to read it,
  how its files were made and whom to cite. UCSC fetches the files itself, re-reading them
  only when they change, so a track may take a few minutes to update after the hub does.
</p>

<h2 id="default">What is drawn by default</h2>
<p>
  The hub opens one section, the overview: OriDB&rsquo;s own records and one reference track
  per kind of measurement. Every other track is in a closed section, opened from UCSC&rsquo;s
  track controls. The genome panel on each origin page draws the same overview, with gene
  annotation added above it, because the panel has no annotation of its own while UCSC
  supplies its own for both assemblies. A track the table marks &lsquo;no&rsquo; for the
  origin page is still in the panel&rsquo;s track selector, ready to switch on.
</p>
<?php foreach ($hub['genomes'] as $g): ?>
<?php
$curated = (string) ($g['assembly'] ?? $g['genome']);
$panelIds = array_flip($panel['defaults'][$curated] ?? []);
$shown = [];
foreach ($g['datasets'] as $d) {
    foreach ($rows($d) as $r) {
        $id = $curated . '-' . $r['track'];
        $inPanel = isset($panelIds[$id]) || array_reduce($r['tracks'],
            static fn (bool $c, array $t): bool => $c || isset($panelIds[$curated . '-' . $t['track']]), false);
        if ($r['overview'] || $inPanel) {
            $shown[] = $r + ['dataset' => $d, 'ucsc' => $r['overview'], 'panel' => $inPanel,
                             'priority' => (float) ($r['tracks'][0]['priority'] ?? 99)];
        }
    }
}
usort($shown, static fn (array $a, array $b): int => $a['priority'] <=> $b['priority']);
?>
<table>
  <caption><em><?= h($species($g)) ?></em>, <?= h($curated) ?></caption>
  <thead><tr><th>Track</th><th>What it shows</th><th>UCSC</th><th>Origin page</th></tr></thead>
  <tbody>
  <?php foreach ($shown as $r): ?>
    <tr>
      <td><?php $u = $describe($g['genome'], $r['track']); ?><?php if ($u !== ''): ?><a href="<?= h($u) ?>"><?= h($r['shortLabel']) ?></a><?php else: ?><?= h($r['shortLabel']) ?><?php endif; ?></td>
      <td class="small"><?= h($r['longLabel']) ?>
        <br><a class="small" href="#<?= h($anchor($g['genome'], (string) $r['dataset']['id'])) ?>">about the collection</a></td>
      <td><?= $r['ucsc'] ? 'yes' : 'no: UCSC draws its own' ?></td>
      <td><?= $r['panel'] ? 'yes' : 'no' ?></td>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
<?php endforeach; ?>

<h2 id="read">How to read the tracks</h2>
<ul>
  <li><strong>OriDB origins</strong> are coloured by evidence tier, as everywhere on this website;
    the tiers are defined on <a href="methods.php">Methods</a>. Their names link back to the
    origin&rsquo;s page.</li>
  <li><strong>Fork direction</strong> is drawn the same way in both species: replication fork
    directionality, rightward minus leftward forks over all forks, from +1 (every fork moving
    rightward) to &minus;1 (every fork moving leftward). An origin is where the profile rises
    through zero, and a termination zone where it falls through it. A study that published
    another quantity was converted, not relabelled.</li>
  <li><strong>Replication time</strong> is drawn with the axis turned over, so that early
    replication plots high, as an origin does in a copy-number profile. A timing profile
    calculated from fork directions is a model, not a measured time course, and says so in its
    label.</li>
  <li><strong>Copy number</strong> runs from 1 (unreplicated) to 2 (fully replicated).</li>
  <li><strong>Occupancy</strong> (ORC, MCM2-7) follows the data in view, because no fixed scale
    fits peaks hundreds of times the genome average; every other profile is drawn on the fixed
    scale its track states, in UCSC and on origin pages alike, so a value can be read off the
    axis. Where a track has a reference line in UCSC, the origin-page panel changes colour at
    that value instead.</li>
  <li><strong>Call sets</strong> (initiation zones, origins called by other studies, footprints,
    binding sites) are feature tracks. Where shaded, a darker feature has a higher score; each
    track&rsquo;s description says what the score is. A call set indexed on OriDB&rsquo;s own
    origin list cannot show an absence of evidence: a missing call there is not a negative
    result.</li>
</ul>

<?php foreach ($hub['genomes'] as $g): ?>
<h2 id="tracks-<?= h($g['genome']) ?>">Collections: <em><?= h($species($g)) ?></em>, <?= h($g['assembly'] ?? $g['genome']) ?></h2>
<?php foreach ($g['datasets'] as $d): ?>
<?php
$drows = $rows($d);
$nFiles = count(array_unique(array_merge(...array_map(
    static fn (array $r): array => array_column($r['tracks'], 'url'), $drows))));
$nRuns = (int) ($d['source']['n_runs'] ?? 0);
$nUsed = (int) ($d['source']['n_samples_used'] ?? 0);
$nExcluded = (int) ($d['source']['n_samples_excluded'] ?? 0);
?>
<details class="more" id="<?= h($anchor($g['genome'], (string) $d['id'])) ?>">
  <summary><h3 style="display:inline;font-size:1rem;margin:0"><?= h($d['title']) ?></h3>
    <span class="small">&mdash; <?= h($d['measurement'] !== '' ? $d['measurement'] : 'records') ?>;
    <?= h($plural(count($drows), 'track')) ?>, <?= h($plural($nFiles, 'file')) ?></span></summary>
  <table>
    <tbody>
      <?php if ($d['scale'] !== ''): ?>
      <tr><th scope="row">Scale</th><td><?= h($d['scale']) ?></td></tr>
      <?php endif; ?>
      <?php if ($d['bin_size_bp'] !== null): ?>
      <tr><th scope="row">Bin size</th><td><?= h(bp((int) $d['bin_size_bp'])) ?>&nbsp;bp</td></tr>
      <?php endif; ?>
      <tr><th scope="row">Source</th>
          <td>
            <?php $links = []; ?>
            <?php if ($d['source']['doi'] !== ''): $links[] = '<a href="' . h('https://doi.org/' . $d['source']['doi']) . '">' . h($d['source']['doi']) . '</a>'; endif; ?>
            <?php if ($d['source']['pubmed'] !== ''): $links[] = '<a href="' . h('https://pubmed.ncbi.nlm.nih.gov/' . $d['source']['pubmed'] . '/') . '">PMID&nbsp;' . h($d['source']['pubmed']) . '</a>'; endif; ?>
            <?php foreach ($d['source']['archive_series'] as $acc): $links[] = '<a href="' . h('https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=' . rawurlencode($acc)) . '">' . h($acc) . '</a>'; endforeach; ?>
            <?= $links !== [] ? implode(' &middot; ', $links) : 'given on each track&rsquo;s description page' ?>
          </td></tr>
      <?php if ($d['n_samples'] > 0 || $nRuns > 0): ?>
      <tr><th scope="row">Input</th>
          <td><?php
          // Counts only, and only those that are not zero. How the files were made -
          // copied as deposited, rescaled, or re-analysed from the reads - differs from
          // dataset to dataset and is stated in the title and on the description page,
          // both taken from the dataset's own record.
          $parts = [];
          if ($d['n_samples'] > 0) { $parts[] = $plural((int) $d['n_samples'], 'sequencing sample'); }
          if ($nRuns > 0) { $parts[] = $plural($nRuns, 'archive run'); }
          if ($nUsed > 0 && $d['n_samples'] === 0) { $parts[] = $plural($nUsed, 'sample') . ' used'; }
          ?><?= h(implode(', ', $parts)) ?><?php if ($nExcluded > 0): ?>.
            <span class="small"><?= h($plural($nExcluded, 'item')) ?> in the deposit
            <?= $nExcluded === 1 ? 'was' : 'were' ?> left out<?= ($d['source']['exclusion_reason'] ?? '') !== ''
                ? ': ' . h($d['source']['exclusion_reason']) : '' ?>.</span>
            <?php endif; ?></td></tr>
      <?php endif; ?>
      <?php if (($d['calls'] ?? null) !== null && $d['calls']['definition'] !== ''): ?>
      <tr><th scope="row">Calls</th>
          <td><?= h($d['calls']['definition']) ?>
            <?php if ($d['calls']['caveat'] !== ''): ?>
              <br><span class="small">Caveat: <?= h($d['calls']['caveat']) ?></span>
            <?php endif; ?></td></tr>
      <?php endif; ?>
    </tbody>
  </table>

  <table>
    <thead><tr><th>Track</th><th>What it shows</th><th>Files</th></tr></thead>
    <tbody>
    <?php foreach ($drows as $r): ?>
      <tr>
        <td><?php $u = $describe($g['genome'], $r['track']); ?><?php if ($u !== ''): ?><a href="<?= h($u) ?>"><?= h($r['shortLabel']) ?></a><?php else: ?><?= h($r['shortLabel']) ?><?php endif; ?>
          <?php if ($r['overview']): ?><br><span class="small">drawn by default</span><?php endif; ?></td>
        <td class="small"><?= h($r['longLabel']) ?>
          <?php if ($r['overlay']): ?><br>The files are overlaid in one row.<?php endif; ?></td>
        <td class="small mono">
          <?php foreach ($r['tracks'] as $t): ?>
            <?php if ($t['url'] !== ''): ?><a href="<?= h($t['url']) ?>"><?= h($t['file']) ?></a><?php else: ?><?= h($t['file']) ?><?php endif; ?>
            <?= (int) $t['bytes'] > 0 ? h('(' . $bytes((int) $t['bytes']) . ')') : '' ?>
            <?php if (isset($t['rows'])): ?>
              &mdash; <?= h((string) $t['rows']) ?> features, also as
              <a href="<?= h($t['bed_url']) ?>"><?= h($t['bed']) ?></a>
            <?php endif; ?>
            <br>
          <?php endforeach; ?>
        </td>
      </tr>
    <?php endforeach; ?>
    </tbody>
  </table>
  <?php if ($base !== '/'): ?>
  <p class="small">The dataset&rsquo;s full record: <a href="<?= h($base . rawurlencode($g['genome']) . '/' . rawurlencode((string) $d['id']) . '/dataset.json') ?>"><span class="mono">dataset.json</span></a>.</p>
  <?php endif; ?>
</details>
<?php endforeach; ?>
<?php endforeach; ?>

<h2 id="reuse">Reuse</h2>
<p class="small">
  The files are static and may be read directly &mdash; by
  <span class="mono">pyBigWig</span>, <span class="mono">rtracklayer</span>, IGV, JBrowse
  or anything else that speaks bigWig and bigBed &mdash; using the URLs above. Each
  collection directory carries a <span class="mono">dataset.json</span> recording its source
  accessions, processing and file checksums. Please cite the study a track comes from; its
  description page gives the reference. Hub configuration and tooling:
  <a href="<?= h($meta['repo_url']) ?>"><?= h($meta['repo_url']) ?></a>.
</p>
<p class="small">
  This page is generated from the hub&rsquo;s own configuration files, so it describes what
  the hub serves rather than what someone last wrote down.
</p>
<?php endif; ?>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

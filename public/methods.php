<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';
require_once ORIDB_APP_DIR . '/elements_view.php';

/**
 * Methods: how every derived value is produced, to the standard a referee would
 * ask for. The Guide says what things mean; this page says how they were made.
 * Every count and threshold is read from the release files.
 */
$release = Data::release();
$datasets = $release['tiers']['datasets'] ?? [];
$repo = 'https://github.com/DNAReplicationLab/oridb-v3/blob/main/';

// Sites carried from v2 that rest on no positive assay, split by whether they
// carry no assay record at all or only a negative one.
$positive = [];
$anyRecord = [];
foreach (Data::origins() as $o) {
    foreach (Data::evidenceFor($o['accession']) as $e) {
        $anyRecord[$o['accession']] = true;
        if (!Data::isNegativeAssay($e)) {
            $positive[$o['accession']] = true;
        }
    }
}
$carried = 0;
$carriedConfirmed = 0;
$noRecord = 0;
$onlyNegative = 0;
foreach (Data::origins() as $o) {
    if (($o['legacy_id'] ?? '') === '') {
        continue;
    }
    $carried++;
    if (isset($positive[$o['accession']])) {
        $carriedConfirmed++;
    } elseif (isset($anyRecord[$o['accession']])) {
        $onlyNegative++;
    } else {
        $noRecord++;
    }
}
$v2Studies = [];
$errors = [];
foreach (Data::origins() as $o) {
    foreach (Data::v2SourcesFor($o['accession']) as $v) {
        $v2Studies[$v['study']] = $v + ['species' => $o['species']];
        if ($v['measured_resolution_bp'] !== '') {
            $errors[] = (int) $v['measured_resolution_bp'];
        }
    }
}
$minError = $errors === [] ? 0 : min($errors);
$maxError = $errors === [] ? 0 : max($errors);
ksort($v2Studies);
$pov = $release['per_origin_values'] ?? [];

$title = 'Methods';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>Methods</h1>
<p class="lede">
  How each derived value in this release is produced. What the tiers and values mean is
  explained in the <a href="guide.php">Guide</a>; the full method notes, with the analyses behind
  each threshold, are in the <a href="#notes">repository</a>.
</p>

<nav class="toc" aria-label="Contents of this page">
  <ol>
    <li><a href="#datasets">Registered genome-wide datasets</a></li>
    <li><a href="#support-rule">When a dataset detects an origin</a></li>
    <li><a href="#tier-rule">The tier rule in full</a></li>
    <li><a href="#v2-studies">Origins carried from OriDB v2</a></li>
    <li><a href="#values">Firing efficiency and replication time</a></li>
    <li><a href="#elements">Origin elements: placement and scoring</a></li>
    <li><a href="#sources">Data sources</a></li>
    <li><a href="#notes">Method notes in the repository</a></li>
  </ol>
</nav>

<h2 id="datasets">Registered genome-wide datasets</h2>
<p>
  Each registered dataset is a set of calls from one study, scored against every origin of its
  species. Only datasets marked as counting take part in the tier; the others are recorded so
  that a reader can see they were examined.
</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Dataset</th><th scope="col">Species</th><th scope="col">Measures</th>
             <th scope="col">Counts towards the tier</th><th scope="col" class="num">Window</th>
             <th scope="col">Calls used</th></tr></thead>
  <tbody>
  <?php foreach ($datasets as $d): ?>
    <tr>
      <td><?= h(ucfirst(dataset_title($d))) ?><br><span class="cite"><?= cite_pmid((string) $d['study_pmid']) ?></span>
          <br><span class="mono unit"><?= h($d['dataset_id']) ?></span></td>
      <td><em><?= h(species_abbrev((string) $d['species'])) ?></em></td>
      <td><?= h(measures_label((string) $d['measures'])) ?></td>
      <td><?= ($d['counts_towards_tier'] ?? '') === 'yes' ? 'yes' : 'no' ?></td>
      <td class="num"><?= h(bp((int) $d['support_window_bp'])) ?>&nbsp;bp</td>
      <td><?= ($d['rank_max'] ?? '') !== '' ? 'the ' . h(bp((int) $d['rank_max'])) . ' top-ranked sites' : 'all' ?></td>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<ul>
  <li><strong>Windows.</strong> For Ok-seq and replication timing the window is the
      dataset&rsquo;s measured positional error: the 75th-percentile distance from its calls to
      curated confirmed origins. The two MCM datasets locate origins more precisely than that,
      but are given a fixed, wider window to tolerate the imprecise coordinates of many v2
      records; the window for the MCM footprints of Reuter <em>et al.</em> 2024 is provisional.</li>
  <li><strong>Why timing does not count.</strong> A replication-timing peak locates where DNA is
      replicated early, not where replication starts, so it is recorded but excluded.</li>
  <li><strong>Why ORC alone does not count.</strong> ORC bound without MCM is not licensing, and
      the study annotates those sites as non-origins. They are recorded so that the page can
      say an ORC footprint without MCM lies near an origin, and they never support it.</li>
  <li><strong>Independence.</strong> The genome-wide datasets are not wholly independent of
      OriDB&rsquo;s own origin list. The MCM footprint table of Reuter <em>et al.</em> 2024 is
      indexed on the OriDB origin list: nearly all of its calls sit at Confirmed origins, so it can
      seldom detect an origin that is not already Confirmed. The cut on the ranked MCM sites of Foss <em>et al.</em> 2024
      was chosen by weighing how many Confirmed origins it captures against how many ARS-negative
      fragments it falls in. Both choices are documented in the
      <a href="<?= h($repo) ?>docs/tier-rebuild.md">tier note</a>.</li>
</ul>

<h2 id="support-rule">When a dataset detects an origin</h2>
<p>
  For each origin and each dataset, the build finds the dataset&rsquo;s nearest call and measures
  the distance from the middle of the origin to the call&rsquo;s anchor point. The call can
  detect the origin if that distance is within the <strong>limit</strong>: the dataset&rsquo;s
  window plus half the width of the origin, the half-width counting for at most
  <?= h(bp(ORIDB_SITE_IMPRECISION_CAP_BP)) ?>&nbsp;bp. The half-width allows for origins that
  OriDB v2 placed imprecisely; the cap stops a very wide record from collecting support by chance.
</p>
<p>
  <strong>One call, one origin.</strong> A call detects only the nearest origin it can reach. A
  neighbouring origin that also lies within range records the call as held by the nearer origin;
  its page names that origin and does not count the call. The origin pages show each distance
  beside its limit, so the decision can be checked.
</p>

<h2 id="tier-rule">The tier rule in full</h2>
<ol>
  <li><strong>Confirmed</strong> if the origin interval overlaps at least one positive ARS
      (plasmid) assay record or one 2D gel record, from OriDB v2 or from the assays curated since.
      An assay record is attached to every origin its fragment overlaps, so a fragment spanning two
      origins counts for both.</li>
  <li>Otherwise, if no counting dataset covers the species: <strong>Not assessed</strong>.</li>
  <li>Otherwise <strong>Likely</strong> if at least two counting datasets detect the origin and at
      least one of them measures MCM loading. The MCM requirement is deliberate: firing assays
      miss origins that are licensed but rarely fire, so two firing datasets agreeing would be
      weaker evidence; requiring one of each kind would make Likely mean &ldquo;active&rdquo; and
      exclude dormant origins.</li>
  <li>Otherwise <strong>Unsupported</strong>.</li>
</ol>
<p>
  A negative ARS assay never sets a tier. It sets the ARS-negative flag on the origins its
  fragment overlaps, because it describes the fragment tested, and a fragment can contain an
  origin that a positive assay confirms.
</p>
<p>
  <strong>New origins.</strong> Where the build finds
  <?= h((string) ($release['tiers']['novel_sites']['rule'] ?? '')) ?>, it mints a new origin with
  the next free accession. This release has
  <?= h((string) ($release['tiers']['novel_sites']['n'] ?? 0)) ?>:
  <?php foreach ($release['tiers']['novel_sites']['accessions'] ?? [] as $i => $acc): ?><?= $i > 0 ? ', ' : '' ?><a class="mono" href="<?= h(u('origin.php', ['id' => $acc])) ?>"><?= h($acc) ?></a><?php endforeach; ?>.
</p>
<p>
  <strong>Calibration.</strong>
  <?php foreach (Data::confirmedCalibration() as $sp => $c): ?>
    Applied to the Confirmed <em><?= h(species_abbrev($sp)) ?></em> origins, the test for Likely
    passes <?= h(bp($c['confirmed'] - $c['fail'])) ?> of <?= h(bp($c['confirmed'])) ?> and fails
    <?= h(bp($c['fail'])) ?>. An origin that fails it is therefore not shown to be absent.
  <?php endforeach; ?>
</p>

<h2 id="v2-studies">Origins carried from OriDB v2</h2>
<p>
  Of the <?= h(bp($carried)) ?> origins carried from OriDB v2, <?= h(bp($carriedConfirmed)) ?> are
  Confirmed by an individual assay. The other <?= h(bp($carried - $carriedConfirmed)) ?> have no
  positive assay: <?= h(bp($noRecord)) ?> have no assay record at all and <?= h(bp($onlyNegative)) ?>
  have only a negative ARS assay. OriDB v2 listed them from
  <?= h((string) count($v2Studies)) ?> genome-wide mapping studies but did not record which study
  called which origin. This release recomputes that link by overlap and lists the result on each
  origin page under <em>Earlier evidence</em>.
</p>
<p>
  Those studies do not count towards the tier. Their re-measured positional error ranges from
  <?= h(bp($minError)) ?> to <?= h(bp($maxError)) ?>&nbsp;bp, and the link from a study to an
  origin is recomputed here rather than recorded by v2. The studies are also of
  different kinds: most measured ORC or MCM binding, replication timing or DNA synthesis, and one
  (Segurado <em>et al.</em> 2003) identified <em>S.&nbsp;pombe</em> origins as A+T-rich islands in
  the sequence. Carried origins are tiered on the registered datasets alone.
</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Study</th><th scope="col">Species</th><th scope="col">Method, as OriDB v2 described it</th><th scope="col" class="num">Positional error</th></tr></thead>
  <tbody>
  <?php foreach ($v2Studies as $v): ?>
    <tr><td><?= $v['pmid'] !== '' ? cite_pmid($v['pmid']) : h($v['study']) ?></td>
        <td><em><?= h(species_abbrev($v['species'])) ?></em></td>
        <td><?= h(str_replace('`', '', $v['description'])) ?></td>
        <td class="num"><?= h(bp((int) $v['measured_resolution_bp'])) ?>&nbsp;bp</td></tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<p class="note-line">Positional error is the 75th-percentile distance from a study&rsquo;s calls to
  curated confirmed origins. OriDB v2&rsquo;s own declared resolutions were not used: some were
  wrong by orders of magnitude.</p>

<h2 id="values">Firing efficiency and replication time</h2>
<p>
  Two values are published for <em>S.&nbsp;cerevisiae</em> origins, each read from a registered
  dataset re-analysed on the current assembly:
</p>
<ul>
  <?php foreach ($pov['datasets'] ?? [] as $key => $d): ?>
    <li><?= h((string) ($d['title'] ?? $key)) ?>.</li>
  <?php endforeach; ?>
</ul>
<p>
  <strong>Assignment.</strong> An origin takes the value of the call that the tier rule assigned
  to it, and carries no value when it was assigned none: one pairing decides both, using the
  limit and the one-call-one-origin rule <a href="#support-rule">above</a>. The distance is
  published with each value so that a soft attribution can be judged.
</p>
<p>
  <strong>No value is not zero.</strong> An origin with no assigned call has no value. Both
  datasets detect firing, and an origin that fires late or in few cells may produce no call: it is
  unmeasured, not inactive.
</p>
<p>
  <strong>Ranks.</strong> Each value is also ranked among the origins of the same species that
  carry that value, not among all origins; rank 1 is the highest efficiency or the earliest time,
  and ties share a rank.
</p>
<p>
  <strong>Caveats.</strong>
  <?= h((string) ($pov['columns']['okseq_activity_oem']['caveat'] ?? '')) ?>
  The replication time is a composite: DNA at the origin may be replicated by the origin itself or
  by a fork from a neighbour, so an early time does not show that the origin fired.
</p>

<h2 id="elements">Origin elements: placement and scoring</h2>
<p>
  Element records come from
  <?= h(implode(', ', array_keys($release['elements']['studies'] ?? []))) ?> and Reuter
  <em>et al.</em> 2024, with B3 and confirmed B2 elements from the literature.
</p>
<h3 id="placement">How elements are located</h3>
<p>
  Every element is placed in the current assembly <strong>by its own stored sequence</strong>,
  not by the coordinates OriDB v2 recorded, because those coordinates belong to older assemblies
  and in places to a different frame. Two consequences are visible on the origin pages:
</p>
<ul>
  <li>The same element reported by two studies appears <strong>twice at the same
      position</strong>, once per study, rather than being silently merged. The study column
      says which record is whose.</li>
  <li>An element whose sequence does not occur in the assembly, or occurs several times with
      none near the position v2 recorded, is published <strong>without coordinates</strong>
      rather than placed on a guess. The placement column carries that outcome, and such a
      record is listed but not drawn or aligned.</li>
</ul>
<p>
  The placement column also gives how the element sits in the origin interval
  (<span class="mono">contained</span> or <span class="mono">overlapping</span>). An element may
  extend past the end of the interval, and the figure on the origin page draws it that way
  rather than trimming it to fit.
</p>

<h3>Confirmed or predicted</h3>
<p>
  <span class="mono">confirmed</span> elements are experimentally defined; the rest are
  <span class="mono">predicted</span> &mdash; computational calls, published under their own names
  by the studies they come from. This is evidence, not class: an element is A, B2 or B3
  <em>and</em> confirmed or predicted. Confirmed elements are set in bold in the alignment, labelled there,
  and drawn in a solid colour in the overview figure. The confirmed <em>A</em> elements are also the
  records the ACS matrix itself was built from; a confirmed B2 or B3 comes from the literature,
  trains nothing, and is not aligned under a logo either, for the reason given below.
</p>

<h3 id="motifs">What the motif panels show</h3>
<?php
$acs = $release['acs_motif'] ?? null;
if ($acs !== null):
    $acsRegions = motif_regions($acs);
    $acsCore = motif_region($acsRegions, 'core');
    $acsB1 = motif_region($acsRegions, 'b1');
    ?>
<p>
  The sequence logo is drawn from the position weight matrix, with the element rows laid out one
  logo column wide beneath it, so every base sits under its own position in the motif. The ACS
  matrix was built from the <?= h((string) $acs['training_elements']) ?> confirmed elements that
  can be placed, extended into the genome either side of the core; it is
  <?= h((string) $acs['width']) ?> columns wide (<?= h((string) $acs['window']) ?> relative to the
  core) and carries <?= h((string) $acs['information_content_bits']) ?> bits in total. Information
  is measured against the genome's own base composition rather than a uniform background, and the
  logo is drawn on the same scale.
</p>
<ul>
  <li>Columns <?= h((string) $acsCore['start']) ?>&ndash;<?= h((string) $acsCore['end']) ?> are the
      <strong>A element core</strong><?php if ($acsB1 !== null): ?>, and columns
      <?= h((string) $acsB1['start']) ?>&ndash;<?= h((string) $acsB1['end']) ?> the
      <strong>B1 region</strong><?php endif; ?>. Both spans are derived from the matrix in
      <span class="mono">release.json</span>, so a rebuilt matrix moves the marks with it.</li>
  <li>The <strong>shaded run</strong> in each row is the sequence as that study published it,
      which is between 10 bases and the full window depending on the study. Everything outside it
      is genomic context added here to fill the window, so a short published string can still be
      scored over the whole motif.</li>
  <li>Bases <strong>agreeing</strong> with the consensus are black, the rest grey. The consensus
      letters are IUPAC codes, so a <span class="mono">W</span> column counts both A and T as
      agreement, and a column with no dominant base counts everything.</li>
  <li>Elements are shown on the <strong>T-rich strand</strong>, the strand the motif is defined on.
      That is not always the genomic plus strand; the records table gives the strand each element
      was placed on.</li>
</ul>
<p>
  The <strong>score</strong> is a log-odds sum of the whole window against the matrix, in bits,
  with the percentage of the range that matrix can reach beside it. It measures match to the motif
  and nothing else: a high-scoring predicted element has not been shown to do anything, and a
  confirmed element with a weak score is still confirmed. B2 elements are scored against the B2
  matrix, so a B2 score and an A score are not comparable with each other.
  <a href="https://github.com/DNAReplicationLab/oridb-v3/blob/main/docs/acs-motif.md">How the ACS
  matrix was derived</a>.
</p>
<?php endif; ?>

<?php
$b2 = $release['b2_motif'] ?? null;
if ($b2 !== null):
    $b2Block = motif_region(motif_regions($b2), 'core');
    ?>
<h3>How the B2 motif was derived</h3>
<p>
  The B2 matrix is built by the same recipe as the ACS matrix but from different records, and
  the two are separate objects: a B2 score and an A score are not on the same scale and should
  not be compared. It was trained on the
  <?= h((string) $b2['training_elements']) ?> B2 elements of Reuter et&nbsp;al. 2024
  (PMID&nbsp;39181881) that can be placed in the current assembly. Those records are genome-wide
  motif calls of one fixed published width, 32&nbsp;bp read as a 1-based inclusive interval, so
  they already share a frame; the window here is that element plus one base of genomic context
  upstream, which puts the element in columns 2&ndash;<?= h((string) $b2['width']) ?> of a
  <?= h((string) $b2['width']) ?> column matrix, read on the element's own strand. Every column is a base frequency with a quarter-count added,
  scored as log-odds against the genome's own base composition, and the logo is drawn on that
  scale.
</p>
<ul>
  <?php if ($b2Block !== null): ?>
    <li>The matrix carries <?= h((string) $b2['information_content_bits']) ?> bits in total, most
        of it in the <strong>conserved block</strong> at columns
        <?= h((string) $b2Block['start']) ?>&ndash;<?= h((string) $b2Block['end']) ?>: an A-rich
        run that reads as a degenerate, inverted A element. Everything 5' of it is close to the
        genome's own base composition, which is why the consensus is almost all
        <span class="mono">n</span>. The block is derived from the matrix, so a rebuild moves
        it.</li>
  <?php endif; ?>
  <li>The published B2 logo of Reuter et&nbsp;al. 2024 is a WebLogo of the 58 calls at their
      class&nbsp;C1 origins. With the interval read as above, 55 of those 58 sequences are
      byte-identical to a stored element, both place the conserved T at position 27 of the
      element (0.74 of these records against 0.81 of the 58), and the two column profiles
      correlate at r&nbsp;=&nbsp;0.94. What remains between them is sample size: a set of 58
      is expected to look sharper than the full set. It is the same motif.</li>
  <li>A <strong>confirmed</strong> B2 element is <em>not</em> part of this training set and is
      not aligned under the logo. These are functionally defined footprints read from the
      literature, between 7 and 23&nbsp;bp as published, and a footprint carries no fixed
      position relative to the window above: anchoring a 7&nbsp;bp element at its own start would
      put it in the flanking columns, nowhere near the conserved block. Such an element is
      placed, drawn in the overview figure and listed in the records table, and the origin page
      names it and says why it is not in the panel. The same holds for a B3, which has no matrix
      at all.</li>
</ul>
<p class="small">
  <a href="https://github.com/DNAReplicationLab/oridb-v3/blob/main/docs/b2-motif.md">How the B2
  matrix was derived</a>, in full, with the comparison against the published figure.
</p>
<?php endif; ?>

<h3 id="element-figure">The overview figure</h3>
<p>
  The figure at the top of an origin's element section draws the origin interval as a box, with
  the A element above it and the B elements &mdash; B2, and B3 where one is defined &mdash;
  below, each class in its own colour. The two sides are separated because the elements lie close
  together: the B elements sit within about a hundred bases 3' of the A element, which at the
  scale of an origin is a few pixels. Marks that would collide are stacked onto
  further rows rather than drawn over one another. Marks are to scale, down to a floor of a few
  pixels so that a short element in a wide origin stays visible, and the pointed end of a mark is
  the 3' end of that element. Exact coordinates are always in the records table below it.
</p>

<h2 id="sources">Data sources</h2>
<p>
  Source: <?= h($release['provenance']['source']) ?>.
</p>
<ul>
  <li>OriDB v2 tables read for origins and assays:
      <span class="mono"><?= h(implode(', ', $release['provenance']['source_tables'] ?? [])) ?></span>.</li>
  <li>OriDB v2 element tables:
      <span class="mono"><?= h(implode(', ', array_keys($release['elements']['studies'] ?? []))) ?></span>.</li>
  <li>ARS assays curated since OriDB v2:
      <span class="mono"><?= h(implode(', ', $release['provenance']['curated_files'] ?? [])) ?></span>
      (<?= h(n_of((int) ($release['curated_assays']['n'] ?? 0), 'record')) ?>).</li>
  <li>Registered genome-wide datasets: the <a href="#datasets">table above</a>; their full
      citations are on <a href="studies.php">Studies</a>.</li>
</ul>

<h2 id="notes">Method notes in the repository</h2>
<p>Each note records how a layer was produced and what it does and does not claim. Each opens
  with the release it describes; where a count in a note differs from this site, the site is
  current.</p>
<ul>
  <li><a href="<?= h($repo) ?>docs/tier-rebuild.md">How origins are tiered</a>: the dataset
      registry, the rank cut and why a negative ARS assay is a flag.</li>
  <li><a href="<?= h($repo) ?>docs/site-definition-and-support.md">Site definition and support</a>:
      the limit and the one-call-one-origin rule.</li>
  <li><a href="<?= h($repo) ?>docs/origin_activity_timing.md">Firing efficiency and replication time</a>.</li>
  <li><a href="<?= h($repo) ?>docs/acs-motif.md">The ACS motif</a> and
      <a href="<?= h($repo) ?>docs/b2-motif.md">the B2 motif</a>.</li>
  <li><a href="<?= h($repo) ?>docs/liachko2013-review.md">ARS assays curated from Liachko <em>et al.</em> 2013</a>.</li>
</ul>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

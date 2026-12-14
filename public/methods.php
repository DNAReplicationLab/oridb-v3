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
foreach (Data::each('evidence', ['accession', 'method']) as $e) {
    $anyRecord[$e['accession']] = true;
    if (!Data::isNegativeAssay($e)) {
        $positive[$e['accession']] = true;
    }
}
$carried = 0;
$carriedConfirmed = 0;
$noRecord = 0;
$onlyNegative = 0;
// The OriDB v2 records that no v3 site matches (3.0.0-trial.3), by their v2 tier.
foreach (Data::each('origins', ['accession', 'species', 'origin_basis'], [['origin_basis', '=', 'v2_record']]) as $o) {
    if ($o['species'] !== 'Saccharomyces cerevisiae') {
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
$speciesOf = [];
foreach (Data::each('origins', ['accession', 'species']) as $o) {
    $speciesOf[$o['accession']] = $o['species'];
}
foreach (Data::each('v2_sources') as $v) {
    $v2Studies[$v['study']] = $v + ['species' => $speciesOf[$v['accession']] ?? ''];
    if ($v['measured_resolution_bp'] !== '') {
        $errors[] = (int) $v['measured_resolution_bp'];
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
    <li><a href="#datasets">Registered call sets</a></li>
    <li><a href="#support-rule">When a call set detects an origin</a></li>
    <li><a href="#tier-rule">The tier rule in full</a></li>
    <li><a href="#v2-studies">OriDB v2 records that no origin matches</a></li>
    <li><a href="#values">Firing efficiency and replication time</a></li>
    <li><a href="#elements">Origin elements: placement and scoring</a></li>
    <li><a href="#sources">Data sources</a></li>
    <li><a href="#notes">Method notes in the repository</a></li>
  </ol>
</nav>

<h2 id="datasets">Registered call sets</h2>
<p>
  Each registered call set (a registered dataset) is a set of calls from one study. Since release
  3.0.0-trial.3.1 <em>S.&nbsp;cerevisiae</em> origins are defined first by their positive assays,
  and the two call sets marked as counting <strong>build</strong> the rest: every MCM call within
  the rank cut and every Ok-seq peak joins an origin or creates one, and decides the tier of an
  origin without an assay; each site the build makes is published as an origin. The other call sets are recorded beside the origins, so that a reader can see they were
  examined, and never create or promote an origin. Every call and where it went is in
  <span class="mono">calls.tsv</span>.
</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Call set</th><th scope="col">Species</th><th scope="col">Measures</th>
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
      call set&rsquo;s measured positional error: the 75th-percentile distance from its calls to
      curated confirmed origins. The two MCM call sets locate origins more precisely than that,
      but are given a fixed, wider window to tolerate the imprecise coordinates of many v2
      records; the window for the MCM footprints of Reuter <em>et al.</em> 2024 is provisional.</li>
  <li><strong>Why timing does not count.</strong> A replication-timing peak locates where DNA is
      replicated early, not where replication starts, so it is recorded but excluded.</li>
  <li><strong>Why ORC alone does not count.</strong> ORC bound without MCM is not licensing, and
      the study annotates those sites as non-origins. They are recorded so that the page can
      say an ORC footprint without MCM lies near an origin, and they never support it.</li>
  <li id="independence"><strong>Independence.</strong> The genome-wide call sets are not wholly
      independent of OriDB&rsquo;s own origin list. <strong>The two Reuter <em>et al.</em> 2024
      sets are indexed on OriDB and are used only as corroboration.</strong> The MCM footprint
      table was built at the OriDB origin list, and the deposited ChExMix events for Mcm4 were
      called only inside about 350 windows the authors chose around known origins, so a missing
      call is not evidence against a site. Both are shown at every site they cover; neither counts
      towards a tier, and two licensing call sets without firing (Foss and Reuter) never make a
      site Likely. <strong>The rank cut on the MCM sites of Foss <em>et al.</em> 2024 (the top
      500) was tuned on Confirmed sites</strong>, weighing how many Confirmed origins it captures
      against how many ARS-negative fragments it falls in, so the share of Confirmed sites that
      meet the test for Likely is partly circular. Both choices are documented in the
      <a href="<?= h($repo) ?>docs/tier-rebuild.md">tier note</a>, and the calibration below
      gives the rule&rsquo;s chance rate and a sweep of the rank cut.</li>
</ul>

<h2 id="support-rule">When a call set detects an origin</h2>
<?php $sr = $release['support_rule'] ?? []; ?>
<p><?= rule_html((string) ($sr['limit'] ?? '')) ?></p>
<p><strong>One call, one origin.</strong> <?= rule_html((string) ($sr['one_call_one_origin'] ?? '')) ?>
  The origin pages show each distance beside its limit, so the decision can be checked.</p>
<p><?= rule_html((string) ($sr['anchors'] ?? '')) ?></p>

<h2 id="tier-rule">The tier rule in full</h2>
<ol>
  <?php foreach ($release['tiers']['steps'] ?? [] as $step): ?>
  <li><?= rule_html((string) $step) ?></li>
  <?php endforeach; ?>
</ol>
<?php $sp = $release['tiers']['origin_construction']['parameters'] ?? []; $spReview = $sp['under_review'] ?? []; ?>
<?php if ($sp !== []): ?>
<h3 id="parameters">Parameters</h3>
<p>
  The origins&rsquo; <span class="mono">start</span> and <span class="mono">end</span> give each
  origin&rsquo;s functional interval, and <span class="mono">position</span> one base within it;
  <span class="mono">interval_basis</span> and <span class="mono">position_basis</span> in
  <span class="mono">origins.tsv</span> say how each was set. The parameters are recorded in
  <span class="mono">release.json</span> (<span class="mono">tiers.origin_construction.parameters</span>)
  and quoted here from it. Each pairing of datasets has its own distance. A Foss call joins an
  assay-defined origin by its own distance from the fragment, never through another call, and
  Ok-seq peaks are never merged with each other.
</p>
<div class="tablewrap">
<table>
  <caption>Parameters of this release</caption>
  <thead><tr><th scope="col">Parameter</th><th scope="col" class="num">Value</th><th scope="col">Meaning</th></tr></thead>
  <tbody>
  <?php foreach (['foss_rank_max', 'mcm_half_width_bp', 'foss_merge_bp', 'foss_fragment_reach_bp', 'okseq_reach_bp', 'okseq_half_width_bp'] as $k): if (!isset($sp[$k])) { continue; } ?>
    <tr><td class="mono"><?= h($k) ?></td><td class="num"><?= h(bp((int) $sp[$k])) ?><?= str_ends_with($k, '_bp') ? '&nbsp;bp' : '' ?></td>
      <td><?= h(ucfirst((string) ($sp['description'][$k] ?? ''))) ?><?= in_array($k, $spReview, true) && !str_contains((string) ($sp['description'][$k] ?? ''), 'under review') ? ' <em>(under review)</em>' : '' ?></td></tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<?php endif; ?>
<p>
  A negative ARS assay never sets a tier. It sets the ARS-negative flag on an origin only when one
  negative fragment, or several together, span the whole origin; a fragment that covers part of an
  origin is shown on its page without the flag. It describes the fragment tested, and a fragment
  can contain an origin that a positive assay confirms.
</p>
<p>
  <strong>Accessions.</strong> An origin that an OriDB v2 record links to carries that record&rsquo;s
  accession. Where one record links to several origins, the best-ranked origin takes it; where
  several records link to one origin, one keeps it by rule and the others are merged into it, with
  a redirect (both cases carry the <em>needs-curation</em> flag). An origin that no v2 record links
  to has a new accession, frozen when it is first issued:
  <?= h((string) ($release['tiers']['novel_origins']['n'] ?? 0)) ?> in this release. Every
  accession that disappears is listed, with its reason, in <span class="mono">retired.tsv</span>,
  and every v2 record&rsquo;s fate is in <span class="mono">v2_associations.tsv</span>.
</p>
<?php $cal = $release['calibration'] ?? []; $sens = $cal['sensitivity_on_confirmed'] ?? []; $rnd = $cal['random_placement'] ?? []; ?>
<h3 id="calibration">Calibration</h3>
<p>
  <?php foreach (Data::confirmedCalibration() as $sp => $c): ?>
    Applied to the Confirmed <em><?= h(species_abbrev($sp)) ?></em> origins, the test for Likely
    passes <?= h(bp($c['confirmed'] - $c['fail'])) ?> of <?= h(bp($c['confirmed'])) ?> and fails
    <?= h(bp($c['fail'])) ?>. An origin that fails it is therefore not shown to be absent.
  <?php endforeach; ?>
  <?php if ($rnd !== []): ?>
    An interval of the same width as an OriDB v2 record that v2 did not call Confirmed, placed at
    random on the same chromosome, meets the test <?= h((string) $rnd['rate_pct']) ?>% of the
    time (<?= h(bp((int) $rnd['placements'])) ?> placements, the calls held by Confirmed sites set
    aside): <?= h((string) $rnd['expected_by_chance']) ?> of those
    <?= h(bp((int) $rnd['n_records'])) ?> records would meet it by chance, and
    <?= h((string) $rnd['observed_meeting_the_rule']) ?> do.
  <?php endif; ?>
</p>
<?php if (($cal['threshold_sweep']['cuts'] ?? []) !== []): ?>
<div class="tablewrap">
<table>
  <caption>The MCM rank cut, for creation and support at once (the release uses <?= h((string) $cal['threshold_sweep']['shipped_rank_max']) ?>)</caption>
  <thead><tr><th scope="col" class="num">Rank cut</th><th scope="col" class="num">Assay-defined</th>
    <th scope="col" class="num">MCM origins</th><th scope="col" class="num">Ok-seq-only</th>
    <th scope="col" class="num">Confirmed</th><th scope="col" class="num">Likely</th>
    <th scope="col" class="num">Dubious</th><th scope="col" class="num">New accessions</th>
    <th scope="col" class="num">v2 records not supported</th></tr></thead>
  <tbody>
  <?php foreach ($cal['threshold_sweep']['cuts'] as $c): ?>
    <tr><td class="num"><?= h(bp((int) $c['rank_max'])) ?></td><td class="num"><?= h(bp((int) $c['assay_defined_origins'])) ?></td>
      <td class="num"><?= h(bp((int) $c['mcm_origins'])) ?></td><td class="num"><?= h(bp((int) $c['okseq_only_origins'])) ?></td>
      <td class="num"><?= h(bp((int) $c['confirmed'])) ?></td><td class="num"><?= h(bp((int) $c['likely'])) ?></td>
      <td class="num"><?= h(bp((int) $c['dubious'])) ?></td><td class="num"><?= h(bp((int) $c['new_origins_without_a_v2_record'])) ?></td>
      <td class="num"><?= h(bp((int) $c['v2_records_not_supported'])) ?></td></tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<?php endif; ?>

<h2 id="v2-studies">OriDB v2 records that no origin matches</h2>
<p>
  <?= h(bp($carried)) ?> <em>S.&nbsp;cerevisiae</em> records of OriDB v2 link to no v3 origin: no origin
  positioned by an MCM call, an Ok-seq peak or a positive assay lies inside the record or within the
  support limit of it.
  Each keeps its accession, as &ldquo;v2 record: not supported by v3 data&rdquo;, so that links and
  citations still resolve. None of them has a positive assay of its own; <?= h(bp($noRecord)) ?>
  have no assay record at all and <?= h(bp($onlyNegative)) ?> have only a negative ARS assay.
  OriDB v2 listed most of them from
  <?= h((string) count($v2Studies)) ?> genome-wide mapping studies but did not record which study
  called which origin. This release recomputes that link by overlap and lists the result on each
  origin page under <em>OriDB v2 history</em>, with the kind of each study.
</p>
<p>
  Those studies do not count towards the tier. Their re-measured positional error ranges from
  <?= h(bp($minError)) ?> to <?= h(bp($maxError)) ?>&nbsp;bp, and the link from a study to an
  origin is recomputed here rather than recorded by v2. The studies are also of
  different kinds: most measured ORC or MCM binding, replication timing or DNA synthesis; two
  (Szilard <em>et al.</em> 2010 and Crabb&eacute; <em>et al.</em> 2010) took their positions from the
  OriDB list, so they are not independent of it; and one (Segurado <em>et al.</em> 2003) identified
  <em>S.&nbsp;pombe</em> origins as A+T-rich islands in the sequence. A count of studies on an origin
  page says how many are independent measurements. The v3 origins are built from the registered call sets and assays alone.
</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Study</th><th scope="col">Species</th><th scope="col">How origins were called (OriDB v2&rsquo;s description)</th><th scope="col">Kind</th><th scope="col" class="num">Positional error</th></tr></thead>
  <tbody>
  <?php foreach ($v2Studies as $v): ?>
    <tr><td><?= $v['pmid'] !== '' ? cite_pmid($v['pmid']) : h($v['study']) ?></td>
        <td><em><?= h(species_abbrev($v['species'])) ?></em></td>
        <td><?= h(str_replace('`', '', $v['description'])) ?></td>
        <td><?= h(v2_study_kind((string) $v['study'])) ?></td>
        <td class="num"><?= $v['measured_resolution_bp'] !== '' ? h(bp((int) $v['measured_resolution_bp'])) . '&nbsp;bp' : 'not measurable' ?></td></tr>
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
  call set re-analysed on the current assembly:
</p>
<ul>
  <?php foreach ($pov['datasets'] ?? [] as $key => $d): ?>
    <li><?= h((string) ($d['title'] ?? $key)) ?>.</li>
  <?php endforeach; ?>
</ul>
<p>
  <strong>Assignment.</strong> <?= rule_html((string) ($pov['assignment_rule']['summary'] ?? '')) ?>
  The pairing uses the limit and the one-call-one-origin rule <a href="#support-rule">above</a>.
  The distance is published with each value so that a soft attribution can be judged.
</p>
<p>
  <strong>No value is not zero.</strong> An origin with no assigned call has no value. Both
  call sets detect firing, and an origin that fires late or in few cells may produce no call: it is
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
  <em>et al.</em> 2024, with B3 and experimentally defined B2 elements from the literature.
</p>
<h3 id="placement">How elements are located</h3>
<p>
  Every element is placed in the current assembly <strong>by its own stored sequence</strong>,
  not by the coordinates OriDB v2 recorded, because those coordinates belong to older assemblies
  and in places to a different frame. Two consequences are visible on the origin pages:
</p>
<ul>
  <li>The same element reported by two studies is <strong>two records at one locus</strong>: the
      origin page groups records of one class whose intervals overlap into a locus and lists every
      record and study under it, and the full records stay in the folded table and in
      <span class="mono">elements.tsv</span>.</li>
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

<h3>Experimentally defined or predicted</h3>
<p>
  Experimentally defined elements (stored as <span class="mono">confirmed</span> in
  <span class="mono">elements.tsv</span>) were mapped by mutation or footprinting in a named origin;
  the rest are <span class="mono">predicted</span> &mdash; computational calls, published under their
  own names by the studies they come from. This is the basis of the record, not its class, and it is
  separate from the tier of the origin: an element is A, B2 or B3 <em>and</em> experimentally defined
  or predicted. Experimentally defined elements are set in bold in the alignment, labelled there,
  and drawn in a solid colour in the overview figure. The experimentally defined <em>A</em> elements
  are also the records the ACS matrix itself was built from; an experimentally defined B2 or B3 comes
  from the literature,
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
  matrix was built from the <?= h((string) $acs['training_elements']) ?> experimentally defined elements that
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
  <li>Bases <strong>agreeing</strong> with the consensus are black and in capitals; the rest are grey,
      in lower case and underlined, so the difference does not rest on colour. The consensus
      letters are IUPAC codes, so a <span class="mono">W</span> column counts both A and T as
      agreement, and a column with no dominant base counts everything.</li>
  <li>Elements are shown on the <strong>T-rich strand</strong>, the strand the motif is defined on.
      That is not always the genomic plus strand; the records table gives the strand each element
      was placed on.</li>
</ul>
<p>
  The <strong>score</strong> is a log-odds sum of the whole window against the matrix, in bits:
  0 bits is no better than the genome background, and a score below 0 is shown as such. Beside an
  A element&rsquo;s score is the share of the experimentally defined A elements that score lower,
  computed when the page is drawn. No such share is given for B2 elements, because no experimentally
  defined B2 element is scored. The score measures match to the motif and nothing else: a
  high-scoring predicted element has not been shown to do anything, and an experimentally defined
  element with a weak score is still experimentally defined. (Until 3.0.0-trial.3.2 the release file
  <span class="mono">elements.tsv</span> also carried <span class="mono">motif_score_pct</span>, the
  position of the score within the range the matrix can reach; it was dropped because it read as a
  measure of match quality.) B2 elements are scored against the B2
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
  Every source the release is built from, with what it contributes. The table is written by
  the build from the files it read, so a source cannot be used without appearing here.
  <?= h($release['provenance']['source']) ?>.
</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Source</th><th scope="col">Contributes</th><th scope="col" class="num">Records</th><th scope="col">Reference</th></tr></thead>
  <tbody>
  <?php foreach ($release['data_sources'] ?? [] as $src): ?>
    <tr><td class="mono"><?= h((string) $src['source']) ?></td>
        <td><?= h((string) $src['contributes']) ?></td>
        <td class="num"><?= $src['records'] === '' ? empty_mark('n/a') : h(bp((int) $src['records'])) ?></td>
        <td><?php
          $refs = array_filter(explode(';', (string) $src['pmid']));
          echo $refs === [] ? empty_mark('none') : implode('; ', array_map(static fn (string $p): string => cite_pmid($p), $refs));
        ?></td></tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>

<h2 id="notes">Method notes in the repository</h2>
<p>Each note opens with a status line. This page and the notes print the rules from the same
  release file, so they cannot state two different rules.</p>
<ul>
  <li><a href="<?= h($repo) ?>docs/tier-rebuild.md">How origins are tiered</a>: the dataset
      registry, the rank cut and why a negative ARS assay is a flag.</li>
  <li><a href="<?= h($repo) ?>docs/pipeline.md">The data build, step by step</a>.</li>
  <li><a href="<?= h($repo) ?>docs/acs-motif.md">The ACS motif</a> and
      <a href="<?= h($repo) ?>docs/b2-motif.md">the B2 motif</a>.</li>
  <li>Superseded proposals, reviews and decision logs are kept, unmaintained, in
      <a href="<?= h($repo) ?>docs/history/">docs/history</a>.</li>
</ul>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

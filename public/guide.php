<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

/**
 * The reader's guide: what a replication origin is, what the tiers mean, how to
 * read an origin page, and the vocabulary. This page OWNS those explanations;
 * every other page links to an anchor here rather than restating them. Method
 * detail (rules, thresholds, derivations) is on methods.php.
 */
$release = Data::release();
$definitions = tier_definitions(true);
$bySpecies = Data::tierCountsBySpecies();
$tiers = array_keys($definitions);
$title = 'Guide';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>Guide to OriDB</h1>
<p class="lede">
  OriDB catalogues DNA replication origins in budding yeast (<em>Saccharomyces cerevisiae</em>)
  and fission yeast (<em>Schizosaccharomyces pombe</em>), with the experiments that support each
  one. This page explains how to read it. How each value is derived is on
  <a href="methods.php">Methods</a>; what is known to be wrong with this release is in the
  <a href="release-notes.php">release notes</a>.
</p>

<nav class="toc" aria-label="Contents of this page">
  <ol>
    <li><a href="#primer">What a replication origin is</a></li>
    <li><a href="#tiers">Evidence tiers</a></li>
    <li><a href="#reading">Reading an origin page</a></li>
    <li><a href="#empty-values">Empty values</a></li>
    <li><a href="#identifiers">Identifiers and coordinates</a></li>
    <li><a href="#elements">Origin elements</a></li>
    <li><a href="#glossary">Glossary</a></li>
  </ol>
</nav>

<h2 id="primer">What a replication origin is</h2>
<p>
  A replication origin is a place on a chromosome where DNA replication starts. In G1 the
  <a href="#g-orc">origin recognition complex (ORC)</a> binds the DNA and loads the replicative
  helicase, <a href="#g-mcm">MCM</a>; an origin with MCM loaded is <a href="#g-licensing">licensed</a>.
  In S phase some licensed origins are activated and two replication forks leave them: the
  origin has <a href="#g-firing">fired</a>. Many licensed origins do not fire in a given cell,
  because a fork from a neighbouring origin replicates them first.
</p>
<p>
  Different experiments detect different steps. An <a href="#g-ars">ARS assay</a> asks whether a
  cloned piece of DNA lets a plasmid replicate in yeast (ARS: autonomously replicating
  sequence). A <a href="#g-2d-gel">2D gel</a> examines replication intermediates at one
  chromosomal locus. Genome-wide methods map loaded MCM (licensing), Okazaki fragments (firing)
  or the time at which each region is replicated (timing).
</p>
<p>
  In OriDB an <a href="#g-origin">origin</a> is an interval that the database catalogues, whatever
  the strength of the evidence for it; its <a href="#tiers">tier</a> says how strong that evidence is.
</p>

<h2 id="tiers"><span id="tiering"></span>Evidence tiers</h2>
<p>Every <em>S.&nbsp;cerevisiae</em> site is built from genome-wide calls (an MCM locus, or an Ok-seq
  peak with no MCM locus) or from a positive assay, and is in exactly one tier. An OriDB v2 record
  that no site matches keeps its accession in a class of its own, which is not a tier. The tier
  describes the evidence, not the importance of the origin.</p>
<div class="tablewrap">
<table class="defs">
  <thead><tr><th scope="col">Tier</th><th scope="col">What it means</th>
    <?php foreach ($bySpecies as $sp => $counts): ?>
      <th scope="col" class="num"><em><?= h(species_abbrev($sp)) ?></em></th>
    <?php endforeach; ?></tr></thead>
  <tbody>
  <?php foreach ($definitions as $tier => $text): ?>
    <tr>
      <th scope="row"><span class="tag <?= h(tier_class($tier)) ?>"><?= h($tier) ?></span></th>
      <td><?= $text ?></td>
      <?php foreach ($bySpecies as $sp => $counts): ?>
        <td class="num"><?php $n = $counts[$tier] ?? 0; ?><?= $n > 0
            ? '<a href="' . h(browse_url($sp, $tier)) . '">' . h(bp($n)) . '</a>'
            : '0' ?></td>
      <?php endforeach; ?>
    </tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>
<p id="ars-negative">
  <span class="tag warn">ARS-negative</span> <?= ars_negative_definition() ?>
  It can be filtered on separately in <a href="browse.php">Browse</a>.
</p>
<?php $labels = $release['tiers']['labels'] ?? []; ?>
<p id="flags">
  A Confirmed site is labelled
  <?php foreach ($labels['confirmed_qualifier'] ?? [] as $i => $q): ?><?= $i > 0 ? ' or ' : '' ?><span class="tag note"><?= h($q) ?></span><?php endforeach; ?>:
  whether an Ok-seq peak or a 2D gel shows it firing in the chromosome, or only a plasmid assay
  shows it can act as an origin. Flags sit beside the tier and never change it:
  <?php $i = 0; foreach ($labels['flags'] ?? [] as $f => $what): ?><?= $i++ > 0 ? '; ' : '' ?><span class="tag warn"><?= h($f) ?></span> <?= h($what) ?><?php endforeach; ?>.
</p>
<p>
  Tiers are computed by the build from the evidence records, not assigned by hand. The rule in
  full, with the datasets and limits it uses, is on <a href="methods.php#tier-rule">Methods</a>.
</p>

<h2 id="reading">Reading an origin page</h2>
<p>Each origin page has the same parts, in this order.</p>
<dl class="facts wide">
  <dt>Summary</dt>
  <dd>Where the origin is, its tier with the reason for it in one sentence, its firing efficiency
      and replication time where they exist, other names, and links to genome browsers.</dd>
  <dt>Evidence</dt>
  <dd>The records the tier rests on come first: the assay records on a Confirmed page, the
      genome-wide datasets on any other. The MCM and Ok-seq calls build the sites, and each
      belongs to the one site it created or joined; for every other dataset the page shows
      whether it detects the origin, the distance to its nearest call, and the limit that call
      had to fall within. A call that belongs to a neighbouring site is counted there, and the
      page names that site. <em>Earlier evidence</em> lists the OriDB v2 mapping studies that also
      placed an origin here; they do not count towards the tier.</dd>
  <dt>Activity and timing</dt>
  <dd><em>S.&nbsp;cerevisiae</em> only. <a href="#g-oem">Firing efficiency</a> from Ok-seq and
      <a href="#g-replication-time">median replication time</a> from sync-seq, each with its rank
      among the origins that have a value. When neither is available the page says so in one
      sentence.</dd>
  <dt>Genome view</dt>
  <dd>A genome-browser panel with the data hub&rsquo;s default tracks around the origin. It loads
      only on request.</dd>
  <dt>Origin elements</dt>
  <dd><em>S.&nbsp;cerevisiae</em> only. The <a href="#elements">A and B elements</a> recorded
      within the origin, drawn to scale; the motif alignments and the full records are folded away.</dd>
  <dt>Identifiers</dt>
  <dd>The accession, systematic name, other names, the OriDB v2 record and its v2 status, and the
      original coordinates where the record was lifted from an older assembly.</dd>
</dl>

<h2 id="empty-values">Empty values</h2>
<p>Each kind of empty value has its own token:</p>
<dl class="facts wide">
  <dt><?= empty_mark('none') ?></dt>
  <dd>Something looked and found nothing: for example, no dataset call was assigned to the origin.
      For firing efficiency and replication time this is an absence of measurement, not a zero.</dd>
  <dt><?= empty_mark('not recorded') ?></dt>
  <dd>The source left the field empty: OriDB v2 or the publication gave no value.</dd>
  <dt><?= empty_mark('n/a') ?></dt>
  <dd>The column does not apply to this row, such as a strength grade for a 2D gel.</dd>
  <dt>0</dt>
  <dd>A true count of zero.</dd>
</dl>

<h2 id="identifiers">Identifiers and coordinates</h2>
<p>
  Every origin carries a permanent accession: <span class="mono">ODB-SC-nnnn</span> for
  <em>S.&nbsp;cerevisiae</em> and <span class="mono">ODB-SP-nnnn</span> for <em>S.&nbsp;pombe</em>.
  The numbers were first minted over the OriDB 2012 origin set in genome order; an origin added
  later takes the next unused number, so sort on position, not on accession. An accession is
  never reused or renumbered: refined coordinates, a changed tier or a new assembly leave it
  unchanged. The OriDB v2 record id is kept on every carried origin, so links made against the
  old site can still be resolved. Element records carry their own accessions,
  <span class="mono">ODB-EL-nnnn</span>; one study&rsquo;s report of one element is one record.
</p>
<p>
  Coordinates on the site are <?= h($release['coordinate_convention']) ?>. Each record carries its
  assembly explicitly. BED files use the BED convention (0-based start, end not included), as
  stated in each file.
</p>
<div class="tablewrap">
<table>
  <thead><tr><th scope="col">Assembly</th><th scope="col">Species</th><th scope="col">Sequence names</th><th scope="col">Note</th></tr></thead>
  <tbody>
  <?php foreach ($release['assemblies'] as $name => $a): ?>
    <tr><td class="mono"><?= h($name) ?></td><td><em><?= h($a['species']) ?></em></td>
        <td><?= h($a['sequence_naming']) ?></td><td><?= h($a['note']) ?></td></tr>
  <?php endforeach; ?>
  </tbody>
</table>
</div>

<h2 id="elements">Origin elements</h2>
<p>
  Origins are intervals; the elements inside them are the short sequences that make an origin
  work. OriDB records them for <em>S.&nbsp;cerevisiae</em>.
</p>
<ul>
  <li><strong id="g-a-element">A element</strong>: the element the origin recognition complex
      binds, and the one the <a href="#g-acs">ACS</a> motif matches. The ACS names the motif; the
      A element is the piece of DNA.</li>
  <li><strong>B1 region</strong>: a second conserved signal a short distance 3&prime; of the A
      element, inside the same motif window. It is marked on the alignment, not recorded separately.</li>
  <li><strong>B2 element</strong>: a distinct element further 3&prime; of the A element, carried
      as its own record with its own motif.</li>
  <li><strong>B3 element</strong>: the Abf1-binding element, furthest from the A element where it
      has been defined. It has no motif here and is carried from the literature.</li>
</ul>
<p>
  Each element record is either <strong>confirmed</strong> (defined by experiment) or
  <strong>predicted</strong> (a computational call). This is the basis of the element record and
  is unrelated to the tier of the origin it lies in. How elements are placed and scored is on
  <a href="methods.php#elements">Methods</a>.
</p>

<h2 id="glossary">Glossary</h2>
<dl class="glossary">
  <dt id="g-2d-gel">2D gel</dt>
  <dd>Two-dimensional agarose gel electrophoresis of a restriction fragment, which separates
      replication intermediates by shape. A bubble-shaped intermediate shows that replication
      initiates within the fragment in its chromosomal context.</dd>
  <dt id="g-accession">Accession</dt>
  <dd>The permanent identifier of an origin (<span class="mono">ODB-SC-nnnn</span>,
      <span class="mono">ODB-SP-nnnn</span>) or element (<span class="mono">ODB-EL-nnnn</span>).
      See <a href="#identifiers">Identifiers</a>.</dd>
  <dt id="g-acs">ACS</dt>
  <dd>ARS consensus sequence: the motif that A elements match.</dd>
  <dt id="g-ars">ARS, ARS assay</dt>
  <dd>Autonomously replicating sequence. An ARS assay clones a DNA fragment into a plasmid that
      lacks an origin and asks whether the plasmid replicates in yeast. A positive result shows
      the fragment can act as an origin; it does not show that the same DNA fires in the chromosome.</dd>
  <dt id="g-ars-negative">ARS-negative</dt>
  <dd>A flag on an origin that overlaps a cloned fragment which failed an ARS assay (a negative
      ARS assay). See <a href="#ars-negative">above</a>.</dd>
  <dt id="g-assembly">Assembly</dt>
  <dd>The reference genome sequence that coordinates refer to. See <a href="#identifiers">Identifiers</a>.</dd>
  <dt id="g-call">Call</dt>
  <dd>One position reported by a genome-wide dataset, such as an MCM binding site or an Ok-seq
      initiation zone.</dd>
  <dt id="g-chec">ChEC-seq, ChIP-exo</dt>
  <dd>Methods that map where a protein sits on DNA genome-wide: ChEC-seq by cleavage with a
      nuclease fused to the protein, ChIP-exo by immunoprecipitation trimmed with an exonuclease.</dd>
  <dt id="g-dataset">Genome-wide dataset</dt>
  <dd>A set of calls from one published study, registered so that it is scored against every
      origin of its species. See <a href="methods.php#datasets">Methods</a>.</dd>
  <dt id="g-detects">Detects this origin</dt>
  <dd>A dataset detects an origin when one of its calls lies within the limit for that origin and
      is not closer to another origin. See <a href="methods.php#support-rule">the support rule</a>.</dd>
  <dt id="g-firing">Firing</dt>
  <dd>Activation of a licensed origin in S phase, after which two replication forks leave it.</dd>
  <dt id="g-licensing">Licensing</dt>
  <dd>Loading of the MCM helicase onto origin DNA in G1. OriDB uses MCM occupancy as the measure
      of licensing.</dd>
  <dt id="g-mcm">MCM</dt>
  <dd>The Mcm2&ndash;7 complex, the core of the replicative helicase, loaded at origins as a double
      hexamer in G1.</dd>
  <dt id="g-oem">OEM, firing efficiency</dt>
  <dd>Origin efficiency metric from Ok-seq (McGuffee <em>et al.</em> 2013): the difference in
      Okazaki-fragment strand bias between the two sides of an origin, from 0 to 1. Higher values
      mean the origin fires in more cells. OriDB shows the raw metric.</dd>
  <dt id="g-okseq">Ok-seq</dt>
  <dd>Okazaki-fragment sequencing. The strand on which Okazaki fragments are made shows the
      direction of replication forks, so origins appear where fork direction changes.</dd>
  <dt id="g-orc">ORC</dt>
  <dd>Origin recognition complex: the six-protein complex that binds origin DNA and loads MCM.</dd>
  <dt id="g-origin">Origin</dt>
  <dd>In OriDB, an interval the database catalogues as a replication origin, whatever its tier.</dd>
  <dt id="g-record">Record</dt>
  <dd>One reported result: an assay record (one ARS assay or 2D gel from one study) or an element
      record (one study&rsquo;s report of one element).</dd>
  <dt id="g-replication-time">Replication time</dt>
  <dd>The time after release from G1 arrest by which half the cells have replicated a region,
      measured by sync-seq. It is a property of the DNA, which may be replicated by this origin or
      by a fork from a neighbour, so it is not a firing time.</dd>
  <dt id="g-sync-seq">Sync-seq</dt>
  <dd>Sequencing of DNA copy number in a synchronised culture through S phase, which gives the
      replication time of every region.</dd>
  <dt id="g-tier">Tier</dt>
  <dd>The class of evidence for an origin: Confirmed, Likely, Dubious or Not assessed (and, for an OriDB v2 record that no site matches, the class &ldquo;v2 record: not supported by v3 data&rdquo;). See
      <a href="#tiers">Evidence tiers</a>.</dd>
  <dt id="g-v2">OriDB v2</dt>
  <dd>The previous release of OriDB (Siow <em>et al.</em> 2012), from which every origin except
      those new in v3 is carried.</dd>
</dl>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

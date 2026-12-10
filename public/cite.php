<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

/*
 * How to cite OriDB (site review R072). The two papers are written out in full here
 * and in CITATION.cff; both were checked against PubMed (PMIDs 17065467 and 22121216)
 * on 10 December 2026. The release identifier and date are read from release.json,
 * never written here, so this page cannot name a release other than the one served.
 */
$release = Data::release();
$id = (string) $release['release'];
$generated = (string) $release['generated'];
$repo = 'https://github.com/DNAReplicationLab/oridb-v3';

$title = 'How to cite';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>How to cite OriDB</h1>
<p class="lede">
  If you use OriDB, please cite the two OriDB papers and the release you used, and the
  studies behind the records you rely on.
</p>

<nav class="sectionnav" aria-label="Sections of this page">
  <a href="#papers">The OriDB papers</a>
  <a href="#release">This release</a>
  <a href="#studies">Primary studies</a>
  <a href="#bibtex">BibTeX</a>
  <a href="#licence">Licence</a>
  <a href="#contact">Contact</a>
  <a class="top" href="#main">Top</a>
</nav>

<h2 id="papers">The OriDB papers</h2>
<ol>
  <li id="nieduszynski2007">Nieduszynski CA, Hiraga S, Ak P, Benham CJ, Donaldson AD (2007).
      OriDB: a DNA replication origin database. <cite>Nucleic Acids Research</cite>
      35(Database issue):D40&ndash;D46.
      <a href="https://doi.org/10.1093/nar/gkl758">doi:10.1093/nar/gkl758</a>;
      PMID <a href="https://pubmed.ncbi.nlm.nih.gov/17065467/">17065467</a>.
      The first release of OriDB, for <em>S.&nbsp;cerevisiae</em>.</li>
  <li id="siow2012">Siow CC, Nieduszynska SR, M&uuml;ller CA, Nieduszynski CA (2012).
      OriDB, the DNA replication origin database updated and extended.
      <cite>Nucleic Acids Research</cite> 40(Database issue):D682&ndash;D686.
      <a href="https://doi.org/10.1093/nar/gkr1091">doi:10.1093/nar/gkr1091</a>;
      PMID <a href="https://pubmed.ncbi.nlm.nih.gov/22121216/">22121216</a>.
      OriDB v2, which added <em>S.&nbsp;pombe</em>.</li>
</ol>

<h2 id="release">This release</h2>
<p>
  Name the release you used, so that a reader can find the same data. This page is served by
  release <strong>OriDB <?= h($id) ?></strong>, generated <?= h($generated) ?>. A suggested form:
</p>
<p class="mono" id="suggested-citation">
  OriDB release <?= h($id) ?> (data generated <?= h($generated) ?>), <?= h($repo) ?>.
  Nieduszynski CA <em>et al.</em> (2007) <cite>Nucleic Acids Res</cite> 35:D40&ndash;D46;
  Siow CC <em>et al.</em> (2012) <cite>Nucleic Acids Res</cite> 40:D682&ndash;D686.
</p>
<p>
  Every download is named with the release identifier, and <span class="mono">release.json</span>
  records the checksum of each file, so a cited release can be checked byte for byte. A DOI for
  the release will be minted when it is deposited. The repository carries the same information
  in machine-readable form in
  <a href="<?= h($repo) ?>/blob/main/CITATION.cff"><span class="mono">CITATION.cff</span></a>.
  Earlier releases and what changed between them are in the
  <a href="release-notes.php">release notes</a>.
</p>

<h2 id="studies">Primary studies</h2>
<p>
  OriDB collates published work. Please also cite the studies behind the records you use: each
  record names its source, and every study is listed, with its PubMed link, on
  <a href="studies.php">Studies</a>. The genome-wide datasets the tiers are built from are cited
  on <a href="methods.php">Methods</a>.
</p>

<h2 id="bibtex">BibTeX</h2>
<pre class="mono">@article{nieduszynski2007oridb,
  author  = {Nieduszynski, Conrad A. and Hiraga, Shin-ichiro and Ak, Prashanth and
             Benham, Craig J. and Donaldson, Anne D.},
  title   = {{OriDB}: a {DNA} replication origin database},
  journal = {Nucleic Acids Research},
  year    = {2007},
  volume  = {35},
  number  = {Database issue},
  pages   = {D40--D46},
  doi     = {10.1093/nar/gkl758},
  pmid    = {17065467}
}

@article{siow2012oridb,
  author  = {Siow, Cheuk C. and Nieduszynska, Sian R. and M{\"u}ller, Carolin A. and
             Nieduszynski, Conrad A.},
  title   = {{OriDB}, the {DNA} replication origin database updated and extended},
  journal = {Nucleic Acids Research},
  year    = {2012},
  volume  = {40},
  number  = {Database issue},
  pages   = {D682--D686},
  doi     = {10.1093/nar/gkr1091},
  pmid    = {22121216}
}

@misc{oridb_release,
  title   = {{OriDB} release <?= h($id) ?>},
  note    = {Data generated <?= h($generated) ?>},
  url     = {<?= h($repo) ?>}
}</pre>

<h2 id="licence">Licence</h2>
<p>
  OriDB&rsquo;s own curation (the released tables as compiled by OriDB, the accessions, tiers
  and flags) is released under
  <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>, which asks for the
  attribution above. Records derived from third-party publications (for example the ARS assay
  results transcribed from Liachko <em>et al.</em> 2013) remain subject to their source&rsquo;s
  terms; each record cites its source. The source and licence of every third-party input file
  are listed in <a href="<?= h($repo) ?>/blob/main/reference/LICENCES.md"><span class="mono">reference/LICENCES.md</span></a>,
  and the terms for code, data and third-party material are set out in the repository&rsquo;s
  <a href="<?= h($repo) ?>/blob/main/LICENSE"><span class="mono">LICENSE</span></a>.
  The genome-browser tracks of the <a href="datahub.php">Data hub</a> are re-analyses of
  published data; cite the study named on each track as well.
</p>

<h2 id="contact">Contact</h2>
<p>
  Comments, corrections and questions are welcome in
  <a href="https://github.com/DNAReplicationLab/oridb-v3/discussions">GitHub Discussions</a>
  (quote the accession where there is one), or by e-mail to
  <a href="mailto:conrad@oridb.org">conrad@oridb.org</a> if you do not use GitHub.
</p>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

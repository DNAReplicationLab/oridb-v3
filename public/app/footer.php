<?php
declare(strict_types=1);
if (!defined('ORIDB_ROOT')) {
    // A library, not a page: reached directly over HTTP (php -S, or a server that
    // ignores .htaccess), it answers 404 and runs nothing (code review A8).
    http_response_code(404);
    exit;
}
?>
</main>
<footer class="site">
  <div class="wrap">
    <nav class="footnav" aria-label="About this release">
      <a href="release-notes.php">Release notes and known issues</a>
      <a href="guide.php">Guide</a>
      <a href="methods.php">Methods</a>
      <a href="cite.php">How to cite</a>
      <a href="development.php">Development</a>
      <a href="https://github.com/DNAReplicationLab/oridb-v3">Source on GitHub</a>
    </nav>
    <p>
      OriDB data release <?= h(Data::release()['release']) ?>, generated
      <?= h(Data::release()['generated']) ?> (the date the data files were built, not the date
      the website last changed). Data released under
      <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>; records derived
      from third-party publications (for example the ARS assay results transcribed from
      Liachko <em>et al.</em> 2013) remain subject to their source&rsquo;s terms, and each
      record cites its source.
    </p>
    <p class="small">
      If you use OriDB, cite Nieduszynski <em>et al.</em> (2007) <cite>Nucleic Acids
      Research</cite> 35:D40&ndash;D46 (the first release) and Siow <em>et al.</em> (2012)
      <cite>Nucleic Acids Research</cite> 40:D682&ndash;D686 (OriDB v2), with this release&rsquo;s
      identifier: see <a href="cite.php">How to cite</a> for the full references. This trial is for
      evaluation; the production database remains at <a href="http://www.oridb.org/">oridb.org</a>.
    </p>
    <p class="small">
      Maintained by the OriDB curators. Contact:
      <a href="mailto:conrad@oridb.org">conrad@oridb.org</a>.
    </p>
    <p class="small">
      <strong>Comments and corrections are the point of this trial.</strong>
      Post them in
      <a href="https://github.com/DNAReplicationLab/oridb-v3/discussions">GitHub
      Discussions</a>: a correction to a record, an argument about a tier, or anything on
      the site that reads wrongly. Quote the accession where there is one; a free GitHub account
      is all it takes, or write to the address above.
    </p>
  </div>
</footer>
</body>
</html>

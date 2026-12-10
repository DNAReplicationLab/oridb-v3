<?php
declare(strict_types=1);
require_once __DIR__ . '/app/bootstrap.php';

/**
 * About was split into the Guide (for readers) and Methods (for derivations), and
 * its known-issues pointer moved to the release notes. This page stays so that
 * bookmarks and the links in earlier citations still land somewhere useful: every
 * old section anchor is kept, pointing to where that section now lives.
 */
$moved = [
    'tiering' => ['guide.php#tiers', 'How an origin is tiered', 'Guide: evidence tiers'],
    'v2-carry-forward' => ['methods.php#v2-studies', 'What an origin carried from v2 rests on', 'Methods: OriDB v2 records that no origin matches'], 'independence' => ['methods.php#independence', 'Which datasets are independent of OriDB', 'Methods: independence (the Reuter sets corroborate only; the rank cut was tuned on Confirmed sites)'],
    'dynamics' => ['methods.php#values', 'Replication dynamics values', 'Methods: firing efficiency and replication time'],
    'elements' => ['guide.php#elements', 'Origin elements', 'Guide: origin elements (placement and scoring are on Methods)'],
];
$title = 'About';
require ORIDB_APP_DIR . '/header.php';
?>
<h1>About OriDB</h1>
<p class="lede">
  The About page has been divided. How to read the database is in the
  <a href="guide.php">Guide</a>; how each value is derived is on <a href="methods.php">Methods</a>;
  known issues are in the <a href="release-notes.php">release notes</a>.
</p>
<p>Sections of the former About page are now here:</p>
<ul>
  <?php foreach ($moved as $id => [$href, $old, $new]): ?>
    <li id="<?= h($id) ?>"><?= h($old) ?>: <a href="<?= h($href) ?>"><?= h($new) ?></a></li>
  <?php endforeach; ?>
  <li>Accessions and coordinates: <a href="guide.php#identifiers">Guide: identifiers and coordinates</a></li>
  <li>Provenance: <a href="methods.php#sources">Methods: data sources</a></li>
</ul>
<script>
  // A link to a section of the old page goes straight to its new home. The target
  // is read from the list above, so the static mirror's rewritten links work too.
  (function () {
    var id = window.location.hash.replace(/^#/, '');
    var item = id && /^[a-z0-9-]+$/.test(id) ? document.getElementById(id) : null;
    var link = item && item.tagName === 'LI' ? item.querySelector('a') : null;
    if (link) {
      window.location.replace(link.href);
    }
  })();
</script>
<?php require ORIDB_APP_DIR . '/footer.php'; ?>

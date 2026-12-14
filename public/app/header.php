<?php
declare(strict_types=1);
if (!defined('ORIDB_ROOT')) {
    // A library, not a page: reached directly over HTTP (php -S, or a server that
    // ignores .htaccess), it answers 404 and runs nothing (code review A8).
    http_response_code(404);
    exit;
}
$release = Data::release();
$title = $title ?? 'OriDB';
// The page being served, so the menu can mark it. basename() of the script, never
// a value from the query string.
$currentPage = basename((string) ($_SERVER['SCRIPT_NAME'] ?? ''));
if (defined('ORIDB_CURRENT_PAGE')) {
    $currentPage = (string) constant('ORIDB_CURRENT_PAGE');
}
$menu = [
    'browse.php' => 'Browse',
    'search.php' => 'Search',
    'guide.php' => 'Guide',
    'methods.php' => 'Methods',
    'studies.php' => 'Studies',
    'datahub.php' => 'Data hub',
    'downloads.php' => 'Downloads',
];
?>
<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<?php if (str_contains((string) ($release['release'] ?? ''), 'trial')): ?>
<?php /* Not indexed while the release is a trial: accessions and URLs may still be
   retired or merged in the v3-first rebuild, and search engines should not keep
   them. In the template, so the static mirror carries it too (code review T9). */ ?>
<meta name="robots" content="noindex, nofollow">
<?php endif; ?>
<?php if (isset($metaRefresh) && defined('ORIDB_STATIC')): ?>
<?php /* A merged accession on the static mirror, which cannot send a redirect (D5). */ ?>
<meta http-equiv="refresh" content="0; url=<?= h($metaRefresh) ?>">
<?php endif; ?>
<title><?= h($title) ?> &middot; OriDB</title>
<link rel="stylesheet" href="<?= h(Data::asset('assets/style.css')) ?>">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site">
  <div class="wrap">
    <a class="brand" href="index.php">OriDB<span class="ver">v3.0 trial</span></a>
    <nav aria-label="Main menu">
      <?php foreach ($menu as $href => $label): ?>
        <a href="<?= h($href) ?>"<?= $href === $currentPage ? ' aria-current="page"' : '' ?>><?= h($label) ?></a>
      <?php endforeach; ?>
    </nav>
  </div>
</header>
<?php
// Derived from the release metadata, never asserted: a hard-coded claim about the
// assemblies went stale the moment the data was lifted.
$assembly_summary = [];
$builds = $release['assemblies'];
uasort($builds, static fn (array $a, array $b): int => strcmp($a['species'], $b['species']));
foreach ($builds as $build => $meta) {
    $assembly_summary[] = '<em>' . h(species_abbrev($meta['species'])) . '</em> on ' . h($build);
}
?>
<div class="banner wrap" role="note">
  Trial release <strong><?= h($release['release']) ?></strong>: <em>S.&nbsp;cerevisiae</em>
  origins are defined first by their assays, then by MCM and Ok-seq calls, each with a functional
  interval, and OriDB v2 records that no origin matches keep their accessions as a class of their own; <em>S.&nbsp;pombe</em> origins are not
  yet assessed against genome-wide data. Tiers, accessions of origins that are not Confirmed,
  wording and URLs may change. Coordinates: <?= implode(', ', $assembly_summary) ?>.
  <a href="release-notes.php">Release notes and known issues</a>.
</div>
<main id="main" class="wrap">

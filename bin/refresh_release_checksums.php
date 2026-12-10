<?php
declare(strict_types=1);

/**
 * Verify the checksums public/data/release.json records. Writes nothing.
 *
 *     php bin/refresh_release_checksums.php [--check]
 *
 * release.json records an md5, a sha256, a size and a row count for every released
 * table, and a sha256 and size for every input the build read and every other file
 * the site serves beside the release. This checks each against the file on disk and
 * exits non-zero on any difference.
 *
 * It used to REPAIR a stale entry as well, by rewriting release.json. That made a
 * hand-edited table pass once the refresher had been run, and it existed only
 * because one step left a checksum stale on every build (code review T4, T5, P10).
 * The checksums are now written once, by bin/write_release.py at the end of the
 * build, and a difference here means the file changed after the build: rebuild with
 * bin/build_all.sh. --check is accepted for compatibility; it is the only mode.
 */

$root = dirname(__DIR__);
$path = $root . '/public/data/release.json';
$release = json_decode((string) file_get_contents($path), true, 512, JSON_THROW_ON_ERROR);

$bad = [];
$n = 0;
foreach ($release['files'] ?? [] as $name => $meta) {
    $n++;
    $file = $root . '/public/data/' . $name;
    if (!is_readable($file)) {
        $bad[] = "public/data/{$name}: listed in release.json, not on disk";
        continue;
    }
    $rows = count(file($file)) - 1;   // the header is not a row
    foreach (['md5' => md5_file($file), 'sha256' => hash_file('sha256', $file),
              'bytes' => filesize($file), 'rows' => $rows] as $k => $have) {
        if (($meta[$k] ?? null) !== $have) {
            $bad[] = "public/data/{$name}: {$k} is {$have}, release.json says " . json_encode($meta[$k] ?? null);
        }
    }
}
foreach (['inputs', 'site_files'] as $block) {
    if (!isset($release[$block])) {
        $bad[] = "release.json has no {$block} block";
        continue;
    }
    foreach ($release[$block] as $rel => $meta) {
        $n++;
        $file = $root . '/' . $rel;
        if (!is_readable($file)) {
            $bad[] = "{$rel}: listed in release.json {$block}, not on disk";
            continue;
        }
        if (hash_file('sha256', $file) !== ($meta['sha256'] ?? '') || filesize($file) !== ($meta['bytes'] ?? -1)) {
            $bad[] = "{$rel}: sha256 or size differs from release.json {$block}";
        }
    }
}
foreach ($bad as $line) {
    fwrite(STDERR, "FAIL  {$line}\n");
}
printf("%d of %d checksummed file(s) disagree with release.json%s\n", count($bad) > 0 ? count($bad) : 0, $n,
    $bad === [] ? '' : ': rebuild with bin/build_all.sh (or, for a regenerated site file only, python3 bin/write_release.py --site-files)');
exit($bad === [] ? 0 : 1);

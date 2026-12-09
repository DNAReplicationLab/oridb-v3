<?php
declare(strict_types=1);

/**
 * The explanations the site gives in more than one place, written once.
 *
 * The tier definitions used to exist in seven places and said different things;
 * a reader moving from Home to About to an origin page met three versions of
 * Unsupported. Every page that defines a tier, glosses a dataset or explains why
 * a site holds its tier now calls one of these functions. The Guide page owns the
 * long form; other pages print the short form and link to the Guide's anchor.
 *
 * Counts and thresholds are read from the release, never written here.
 */

/** "1 record", "2 records". */
function n_of(int $n, string $one, ?string $many = null): string
{
    return bp($n) . ' ' . ($n === 1 ? $one : ($many ?? $one . 's'));
}

/**
 * A study's first author's surname. studies.tsv mostly carries "Surname, Initials"
 * but two rows carry "Surname IN" with no comma, which printed as "McGuffee SR et
 * al." beside "Foss et al." on every page.
 */
function study_surname(array $study): string
{
    $first = trim((string) ($study['first_author'] ?? ''));
    if (str_contains($first, ',')) {
        return trim(explode(',', $first)[0]);
    }

    return (string) preg_replace('/\s+[A-Z]{1,3}$/u', '', $first);
}

/** "Foss et al. 2024" as plain text, or the PMID where the study is not in the table. */
function study_short(string $pmid): string
{
    $s = Data::study($pmid);
    if ($s === null) {
        return $pmid !== '' ? 'PMID ' . $pmid : '';
    }

    return study_surname($s) . ((int) $s['n_authors'] > 1 ? ' et al.' : '') . ' ' . $s['year'];
}

/**
 * What a registered dataset is, in words a reader can use. Keyed on the dataset id
 * because the registry carries no title; an unknown id falls back to its kind, so a
 * new dataset is described rather than left as an identifier.
 */
function dataset_title(array $d): string
{
    $titles = [
        'foss2024_mcm' => 'ranked MCM binding sites',
        'reuter2024_mcm' => 'MCM2-7 double-hexamer footprints in G1',
        'mcguffee2013_okseq' => 'Ok-seq initiation zones',
        'reuter2024_orc_nonorigin' => 'ORC footprints annotated as non-origins',
        'muller2014_trep' => 'replication-timing peaks',
    ];

    return $titles[$d['dataset_id'] ?? ''] ?? measures_label((string) ($d['measures'] ?? ''));
}

/** A dataset as a reader sees it: "Ok-seq initiation zones (McGuffee et al. 2013)". */
function dataset_label(array $d): string
{
    $who = study_short((string) ($d['study_pmid'] ?? ''));

    return dataset_title($d) . ($who !== '' ? ' (' . $who . ')' : '');
}

/** The kind of evidence a dataset measures, in words. */
function measures_label(string $kind): string
{
    return [
        'licensing' => 'MCM loading',
        'firing' => 'origin firing',
        'timing' => 'replication timing',
        'orc-without-mcm' => 'ORC without MCM',
    ][$kind] ?? $kind;
}

/**
 * How far from an origin's midpoint a call may lie and still detect it: the
 * dataset's window plus half the origin's width, the half-width capped. This is
 * bin/build_tiers.py's tolerance(); the smoke test checks the cap is the same
 * number in both places and that every published "yes" lies within this limit.
 */
const ORIDB_SITE_IMPRECISION_CAP_BP = 500;

function support_limit(array $dataset, array $origin): int
{
    $window = (int) ($dataset['support_window_bp'] ?? 0);
    $half = intdiv((int) $origin['end'] - (int) $origin['start'], 2);

    return $window + min($half, ORIDB_SITE_IMPRECISION_CAP_BP);
}

/** The registry entry for a dataset id, or null. */
function dataset_by_id(string $id): ?array
{
    foreach (Data::release()['tiers']['datasets'] ?? [] as $d) {
        if (($d['dataset_id'] ?? '') === $id) {
            return $d;
        }
    }

    return null;
}

/** Species names, abbreviated and italic, joined: "<em>S. pombe</em>". */
function species_list_html(array $species): string
{
    return implode(' and ', array_map(
        static fn (string $s): string => '<em>' . h(species_abbrev($s)) . '</em>',
        $species
    ));
}

/**
 * The one definition of each tier, as HTML. $long adds the second layer: the
 * caveats the Guide gives and Home does not.
 *
 * @return array<string,string> tier => definition
 */
function tier_definitions(bool $long = false): array
{
    $scored = array_values(array_filter(Data::speciesList(), [Data::class, 'speciesIsScored']));
    $unscored = array_values(array_filter(Data::speciesList(),
        static fn (string $s): bool => !Data::speciesIsScored($s)));

    $confirmed = 'An individual experiment is recorded for this DNA: a cloned fragment let a '
        . 'plasmid replicate in yeast (an <a href="guide.php#g-ars">ARS assay</a>), or a '
        . '<a href="guide.php#g-2d-gel">2D gel</a> examined replication intermediates at the '
        . 'chromosomal locus.';
    if ($long) {
        $confirmed .= ' An ARS assay shows that the cloned fragment <em>can</em> act as an origin; '
            . 'it does not show that the origin fires in its normal chromosomal context. Where '
            . 'genome-wide firing data (Ok-seq) also detect the origin, that indicates that it '
            . 'does fire in the chromosome, and the origin page says so.';
    }

    $likely = 'No such experiment, but at least two of the genome-wide datasets scored against '
        . 'every origin detect it, and at least one of those measures '
        . '<a href="guide.php#g-licensing">MCM loading (licensing)</a>.';

    $unsupported = 'No such experiment, and the test for Likely is not met: fewer than two of the '
        . 'genome-wide datasets detect this origin, or those that do include no MCM dataset. '
        . 'This describes the evidence, not the origin: it is not a claim that no origin is here.';
    $cal = Data::confirmedCalibration();
    foreach ($cal as $sp => $c) {
        if ($c['fail'] > 0 && $c['confirmed'] > 0) {
            $oneIn = (int) round($c['confirmed'] / $c['fail']);
            $unsupported .= ' The same test fails ' . h(bp($c['fail'])) . ' of the '
                . h(bp($c['confirmed'])) . ' Confirmed <em>' . h(species_abbrev($sp))
                . '</em> origins (about one in '
                . h([2 => 'two', 3 => 'three', 4 => 'four', 5 => 'five', 6 => 'six', 7 => 'seven',
                     8 => 'eight', 9 => 'nine', 10 => 'ten'][$oneIn] ?? (string) $oneIn) . ').';
        }
    }

    $notAssessed = 'No genome-wide dataset has yet been scored against origins of this species, '
        . 'so the test for Likely cannot be applied.';
    if ($unscored !== []) {
        $notAssessed .= ' In this release that is every ' . species_list_html($unscored)
            . ' origin that is not Confirmed.';
    }
    if ($long && $unscored !== []) {
        $notAssessed .= ' Genome-wide profiles for ' . species_list_html($unscored)
            . ' are served in the <a href="datahub.php">data hub</a> and drawn on the origin pages, '
            . 'but they have not yet been turned into scored calls, so they count neither for nor '
            . 'against an origin.';
    }
    if ($scored !== [] && $long) {
        $likely .= ' Genome-wide datasets are scored for ' . species_list_html($scored) . ' only.';
    }

    return [
        'Confirmed' => $confirmed,
        'Likely' => $likely,
        'Unsupported' => $unsupported,
        'Not assessed' => $notAssessed,
    ];
}

/** The ARS-negative flag, defined once. */
function ars_negative_definition(): string
{
    return 'A cloned fragment overlapping this origin failed to replicate a plasmid (a negative '
        . 'ARS assay). The flag describes the fragment that was tested and is separate from the '
        . 'tier, so an origin can be Confirmed and flagged at once.';
}

/**
 * Why this origin holds its tier, in one paragraph built from four clauses: the
 * tier clause, a negative-assay clause, a dataset clause on Confirmed pages and a
 * no-assay clause elsewhere. Every clause is chosen by the record it describes.
 *
 * @param list<array<string,string>> $evidence evidence.tsv rows for this origin
 * @param list<array<string,string>> $support  evidence_matrix.tsv rows for this origin
 */
function tier_reason(array $origin, array $evidence, array $support): string
{
    $status = $origin['status'];
    $ars = 0;
    $gel = 0;
    foreach ($evidence as $e) {
        if (Data::isNegativeAssay($e)) {
            continue;
        }
        if (str_contains($e['method'], '2D gel')) {
            $gel++;
        } else {
            $ars++;
        }
    }
    $negatives = Data::negativeAssaysFor($origin);
    $spanning = count(array_filter($negatives, static fn (array $n): bool => $n['spans']));
    $partial = count($negatives) - $spanning;

    $counted = array_values(array_filter($support,
        static fn (array $r): bool => $r['counts_towards_tier'] === 'yes'));
    $yes = array_values(array_filter($counted, static fn (array $r): bool => $r['supported'] === 'yes'));
    $kinds = array_values(array_unique(array_map(
        static fn (array $r): string => measures_label($r['measures']), $yes)));
    $n = count($counted);
    $k = count($yes);
    $abbrev = '<em>' . h(species_abbrev($origin['species'])) . '</em>';
    $rule = 'Likely needs two, at least one of them an MCM dataset.';

    $parts = [];
    if (($origin['legacy_id'] ?? '') === '') {
        $parts[] = '<strong>New in OriDB v3.</strong>';
    }

    if ($status === 'Confirmed') {
        $how = [];
        if ($ars > 0) {
            $how[] = n_of($ars, 'positive ARS (plasmid) assay record');
        }
        if ($gel > 0) {
            $how[] = n_of($gel, '2D gel record');
        }
        $parts[] = 'Confirmed by ' . h(implode(' and ', $how)) . '.';
    } elseif ($status === 'Likely') {
        $parts[] = 'Likely: detected by ' . h($k . ' of ' . $n) . ' genome-wide datasets ('
            . h(implode(', ', $kinds)) . '). ' . $rule;
    } elseif ($status === 'Unsupported') {
        if ($k === 0) {
            $parts[] = 'Unsupported: not detected by any of the ' . h((string) $n)
                . ' genome-wide datasets. ' . $rule;
        } else {
            $parts[] = 'Unsupported: detected by ' . h($k . ' of ' . $n) . ' genome-wide datasets ('
                . h(implode(', ', $kinds)) . '). ' . $rule;
        }
    } elseif ($status === 'Not assessed') {
        $parts[] = 'Not assessed: genome-wide datasets have not yet been scored for ' . $abbrev . '.';
    } else {
        $parts[] = h($status) . '.';
    }

    if ($negatives !== []) {
        $neg = [];
        if ($spanning > 0) {
            $neg[] = n_of($spanning, 'ARS assay') . ' of a fragment containing the whole origin';
        }
        if ($partial > 0) {
            $neg[] = n_of($partial, 'ARS assay') . ' of a fragment covering part of the origin';
        }
        $sentence = ucfirst(implode(', and ', $neg)) . ' found no activity.';
        $parts[] = ($status === 'Confirmed' ? 'Conflicting result: ' . lcfirst($sentence) : $sentence);
    }

    if ($status === 'Confirmed') {
        if ($counted !== [] && $k === 0) {
            $parts[] = 'Not detected by any of the ' . h((string) $n) . ' genome-wide datasets.';
        } elseif ($counted !== []) {
            $parts[] = 'Detected by ' . h($k . ' of ' . $n) . ' genome-wide datasets.';
        } else {
            $parts[] = 'Genome-wide datasets have not yet been scored for ' . $abbrev . '.';
        }
    } elseif ($ars === 0 && $gel === 0) {
        $parts[] = $negatives === []
            ? 'No ARS (plasmid) assay or 2D gel is recorded for this origin.'
            : 'No positive ARS assay or 2D gel is recorded for it.';
    }

    return implode(' ', $parts);
}

/**
 * The tokens for an empty value, one meaning each. The Guide states the
 * convention; every page uses these rather than its own word.
 */
function empty_mark(string $kind): string
{
    return match ($kind) {
        // The source left the field empty: v2 stored nothing, or stored NULL.
        'not recorded' => '<span class="empty">not recorded</span>',
        // Something looked and found nothing.
        'none' => '<span class="empty">none</span>',
        // The column does not apply to this row.
        default => '<span class="empty" title="not applicable" aria-label="not applicable">&ndash;</span>',
    };
}

/** A stored value that means "nothing recorded": empty, or SQL NULL carried from v2. */
function is_unrecorded(?string $v): bool
{
    return $v === null || trim($v) === '' || strtoupper(trim($v)) === 'NULL';
}

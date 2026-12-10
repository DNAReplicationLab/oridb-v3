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
 * What a registered dataset is, in words a reader can use: the registry's label
 * (reference/datasets.tsv, carried in release.json). A row of the evidence matrix
 * carries only the dataset id, so it is looked up; a dataset with no label falls back
 * to its kind, so it is described rather than left as an identifier.
 */
function dataset_title(array $d): string
{
    $label = (string) ($d['label'] ?? (dataset_by_id((string) ($d['dataset_id'] ?? ''))['label'] ?? ''));

    return $label !== '' ? $label : measures_label((string) ($d['measures'] ?? ''));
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
 * How far from an origin's position a call may lie and still detect it: the
 * dataset's window plus half the origin's width, the half-width capped. This is
 * bin/oridb/support.py's tolerance(); the smoke test checks the cap is the same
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

    // The wording lives in release.json beside the rule it describes, written by
    // bin/oridb/stages/tier.py, and README.md and docs/ are stamped from the same text by
    // bin/render_docs.py, so a page and a document cannot state two rules (code
    // review D1, D2). Only the sentences computed from the data are added here.
    $text = Data::release()['tiers']['definitions'] ?? [];
    $confirmed = rule_html((string) ($text['Confirmed'] ?? ''));
    if ($long) {
        $confirmed .= ' ' . rule_html((string) (Data::release()['tiers']['confirmed_caveat'] ?? ''));
    }

    $likely = rule_html((string) ($text['Likely'] ?? ''));
    $dubious = rule_html((string) ($text['Dubious'] ?? ''));
    $v2class = rule_html((string) ($text['v2 record: not supported by v3 data'] ?? ''));

    // The calibration, from the data: how many Confirmed sites would fail the test for
    // Likely. It is what a reader needs to weigh Dubious and the v2-record class.
    $cal = Data::confirmedCalibration();
    $calibration = '';
    foreach ($cal as $sp => $c) {
        if ($c['fail'] > 0 && $c['confirmed'] > 0) {
            $calibration .= ' The same test fails ' . h(bp($c['fail'])) . ' of the '
                . h(bp($c['confirmed'])) . ' Confirmed <em>' . h(species_abbrev($sp))
                . '</em> sites (' . h((string) round(100 * $c['fail'] / $c['confirmed'])) . '%).';
        }
    }
    $dubious .= $calibration;
    $v2class .= $calibration;

    $notAssessed = rule_html((string) ($text['Not assessed'] ?? ''));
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

    $out = [
        'Confirmed' => $confirmed,
        'Likely' => $likely,
        'Dubious' => $dubious,
        'v2 record: not supported by v3 data' => $v2class,
        'Not assessed' => $notAssessed,
    ];
    // A tier the release still defines but no longer assigns (none in 3.0.0-trial.3).
    foreach ($text as $tier => $def) {
        if (!isset($out[$tier])) {
            $out[$tier] = rule_html((string) $def);
        }
    }

    return $out;
}

/** The ARS-negative flag, defined once, in release.json. */
function ars_negative_definition(): string
{
    return rule_html((string) (Data::release()['ars_negative_definition'] ?? ''));
}

/**
 * Rule text from release.json as HTML: escaped, with [text](page.php#anchor) as a
 * link, **text** as strong and *text* as emphasis. Only site-relative links are made
 * into links, so the text cannot point a reader off the site.
 */
function rule_html(string $s): string
{
    $out = h($s);
    $out = (string) preg_replace_callback('/\[([^\]]+)\]\(([a-z0-9_\-]+\.php(?:#[A-Za-z0-9_\-]+)?)\)/',
        static fn (array $m): string => '<a href="' . $m[2] . '">' . $m[1] . '</a>', $out);
    $out = (string) preg_replace('/\*\*([^*]+)\*\*/', '<strong>$1</strong>', $out);

    return (string) preg_replace('/\*([^*]+)\*/', '<em>$1</em>', $out);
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
    $flagged = ($origin['ars_negative'] ?? 'no') === 'yes';

    $counted = array_values(array_filter($support,
        static fn (array $r): bool => $r['counts_towards_tier'] === 'yes'));
    $yes = array_values(array_filter($counted, static fn (array $r): bool => $r['supported'] === 'yes'));
    $kinds = array_values(array_unique(array_map(
        static fn (array $r): string => measures_label($r['measures']), $yes)));
    $n = count($counted);
    $k = count($yes);
    $abbrev = '<em>' . h(species_abbrev($origin['species'])) . '</em>';
    $rule = 'Likely needs both an MCM call and an Ok-seq peak.';
    $which = ' genome-wide datasets that build sites';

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
        if (($origin['confirmed_qualifier'] ?? '') !== '') {
            $parts[] = h(ucfirst($origin['confirmed_qualifier'])) . '.';
        }
    } elseif ($status === 'Likely') {
        $parts[] = 'Likely: detected by ' . h($k . ' of ' . $n) . $which . ' ('
            . h(implode(', ', $kinds)) . ').';
    } elseif ($status === 'Dubious') {
        $parts[] = 'Dubious: detected by ' . h($k . ' of ' . $n) . $which . ' ('
            . h(implode(', ', $kinds)) . '). ' . $rule;
    } elseif ($status === 'v2 record: not supported by v3 data') {
        $parts[] = 'v2 record: not supported by v3 data: no v3 site lies within this OriDB v2 '
            . 'record or within the support limit of it, and it is not detected by any of the '
            . h((string) $n) . $which . '. It keeps its accession; OriDB v2 called it '
            . h($origin['v2_status'] !== '' ? $origin['v2_status'] : 'unclassified') . '.';
    } elseif ($status === 'Unsupported') {
        $parts[] = 'Unsupported: detected by ' . h($k . ' of ' . $n) . ' genome-wide datasets.';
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
        if ($flagged && $spanning === 0) {
            $sentence .= ' Together, the negative fragments span the whole site.';
        }
        $parts[] = ($status === 'Confirmed' ? 'Conflicting result: ' . lcfirst($sentence) : $sentence);
    }

    if ($status === 'Confirmed') {
        if ($counted !== [] && $k === 0) {
            $parts[] = 'Not detected by any of the ' . h((string) $n) . $which . '.';
        } elseif ($counted !== []) {
            $parts[] = 'Detected by ' . h($k . ' of ' . $n) . $which . '.';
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
 * How a row of origins.tsv was made, in one sentence (Phase 10 brief 1.2 and 1.4: an
 * assay-only site's page says that its position is its fragment's).
 */
function site_basis_sentence(array $origin): string
{
    $pos = '<span class="mono">' . h($origin['chromosome']) . ':' . h(bp($origin['position'] ?? '')) . '</span>';
    return match ($origin['site_basis'] ?? '') {
        'mcm_locus' => 'An MCM locus: Foss 2024 MCM calls merged at 1,160&nbsp;bp, positioned at '
            . 'its best-ranked call (' . $pos . '); the interval runs from its first call to its last.',
        'okseq_only' => 'An Ok-seq-only site: an Ok-seq initiation peak with no MCM locus within '
            . 'reach, positioned at the peak (' . $pos . '); the interval is the peak '
            . '&plusmn;&nbsp;1,160&nbsp;bp, the Ok-seq positional error.',
        'assay_only' => 'An assay-only site: a positive assay that lies at no MCM locus or Ok-seq '
            . 'peak. Its interval is the assayed fragment and its position (' . $pos . ') is the '
            . 'midpoint of that fragment, not a measured origin position.',
        'v2_record' => ($origin['species'] ?? '') === 'Saccharomyces cerevisiae'
            ? 'An OriDB v2 record that no v3 site matches, shown at its v2 interval.'
            : 'An OriDB v2 origin, carried at its v2 interval until the S. pombe sites are rebuilt.',
        default => '',
    };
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

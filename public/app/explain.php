<?php
declare(strict_types=1);

if (!defined('ORIDB_ROOT')) {
    // A library, not a page: reached directly over HTTP (php -S, or a server that
    // ignores .htaccess), it answers 404 and runs nothing (code review A8).
    http_response_code(404);
    exit;
}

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
        // MCM2-7 occupancy, used as an indicator of licensing (review R049).
        'licensing' => 'MCM occupancy',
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
        // The meaning is in the text, not in a title attribute that only a mouse reaches.
        default => '<span class="empty"><span aria-hidden="true">&ndash;</span><span class="vh">not applicable</span></span>',
    };
}

/** A stored value that means "nothing recorded": empty, or SQL NULL carried from v2. */
function is_unrecorded(?string $v): bool
{
    return $v === null || trim($v) === '' || strtoupper(trim($v)) === 'NULL';
}

/* ---------------------------------------------------------------------------
 * Terms, tips and the origin-page verdict (Phase 12, origin-page brief).
 *
 * A term on a page is a button that opens its definition (a popover: declarative
 * HTML, so it needs no script and opens on click, tap, Enter or Space, and Esc
 * closes it). The definitions are written here once; the Guide's glossary prints
 * the same text, so a tip and the Guide cannot disagree. A tip may DEFINE a term,
 * never qualify a result: anything that changes how a result should be read is
 * printed in visible text on the page.
 * ------------------------------------------------------------------------- */

/**
 * Every term that can carry a tip: key => [title, definition as HTML, Guide anchor].
 *
 * @return array<string, array{0:string, 1:string, 2:string}>
 */
function term_definitions(): array
{
    static $defs = null;
    if ($defs !== null) {
        return $defs;
    }
    $rel = Data::release();
    $tierText = $rel['tiers']['definitions'] ?? [];
    $flags = $rel['tiers']['labels']['flags'] ?? [];
    $foss = dataset_by_id('foss2024_mcm') ?? [];
    $okseq = dataset_by_id('mcguffee2013_okseq') ?? [];
    $rankMax = (string) ($foss['rank_max'] ?? '');
    $params = $rel['tiers']['origin_construction']['parameters'] ?? [];
    $okReach = (int) ($params['okseq_reach_bp'] ?? ($okseq['support_window_bp'] ?? 0));
    $okHalf = (int) ($params['okseq_half_width_bp'] ?? 0);
    $mcmHalf = (int) ($params['mcm_half_width_bp'] ?? 0);
    $flag = static fn (string $f): string => h(ucfirst((string) ($flags[$f] ?? $f))) . '.';
    $trepUnits = (string) ($rel['per_origin_values']['columns']['median_replication_time_composite_min']['units']
        ?? 'minutes after release from G1 arrest');

    return $defs = [
        'ars' => ['ARS (plasmid) assay',
            'A DNA fragment is cloned into a plasmid that lacks an origin; if the plasmid replicates '
            . 'autonomously in yeast, the fragment can act as an origin. A positive result does not '
            . 'show that the same DNA fires in its normal chromosomal context.', 'g-ars'],
        'gel' => ['2D gel',
            'Two-dimensional gel electrophoresis of a restriction fragment, which separates '
            . 'replication intermediates by shape. A bubble-shaped intermediate shows that '
            . 'replication initiates within the fragment at its chromosomal locus.', 'g-2d-gel'],
        'mcm' => ['MCM call (Foss et al. 2024)',
            'A ranked MCM binding site from MCM ChEC-seq. Calls of rank ' . h($rankMax !== '' ? bp((int) $rankMax) : '')
            . ' or better join the origin an assay defines nearby, or build origins of their own, each call '
            . 'counting for the call &plusmn;&nbsp;' . h(bp($mcmHalf)) . '&nbsp;bp. MCM occupancy is used as an '
            . 'indicator of licensing (helicase loading in G1), not of firing.', 'g-mcm-call'],
        'okseq' => ['Ok-seq peak (McGuffee et al. 2013)',
            'An initiation zone from Okazaki-fragment sequencing: evidence that an origin fires here '
            . 'in the chromosome. Each peak belongs to one origin: the nearest origin whose interval '
            . 'lies within ' . h(bp($okReach)) . '&nbsp;bp of the peak, otherwise an Ok-seq-only '
            . 'origin of its own, the peak &plusmn;&nbsp;' . h(bp($okHalf)) . '&nbsp;bp.', 'g-okseq-peak'],
        'oem' => ['Ok-seq OEM (raw)',
            'Origin efficiency metric from Ok-seq: the difference in Okazaki-fragment strand bias '
            . 'between the two sides of the origin, from 0 to 1. Higher means the origin fires in '
            . 'more cells, but the value is not the fraction of cells that fire it. OriDB shows the '
            . 'raw metric, without the correction the original study applied, so values close to a '
            . 'termination zone are under-estimates.', 'g-oem'],
        'trep' => ['Median replication time',
            'The time (' . h($trepUnits) . ') at which half the cells have replicated the DNA at the '
            . 'timing peak assigned to this origin. It is a composite: the DNA may be replicated by '
            . 'this origin or by a fork from a neighbour, so it is not a firing time.', 'g-replication-time'],
        'corr' => ['Corroboration only',
            'The Reuter et al. 2024 MCM sets are shown wherever they cover an origin but never create '
            . 'an origin or change its tier: the footprint table was indexed on the OriDB origin list, '
            . 'and the ChExMix calls were made only inside windows the authors selected.', 'g-corroborates'],
        'arsneg' => ['ARS-negative', ars_negative_definition(), 'g-ars-negative'],
        'contested' => ['Contested', $flag('contested')
            . ' Both results are recorded and the tier is unchanged.', 'g-contested'],
        'weak' => ['Weak assay only', $flag('weak assay only')
            . ' The flag never changes the tier.', 'g-weak'],
        'curation' => ['Needs curation', $flag('needs-curation')
            . ' The flag never changes the tier.', 'g-needs-curation'],
        'plasmid' => ['Plasmid assay only',
            'A Confirmed origin whose only positive evidence is a plasmid (ARS) assay: no 2D gel and '
            . 'no assigned Ok-seq peak shows it firing in the chromosome.', 'g-plasmid-only'],
        'chromo' => ['Chromosomal activity observed',
            'A Confirmed origin at which a 2D gel or an assigned Ok-seq peak shows origin firing in '
            . 'the chromosome.', 'g-chromosomal'],
        'Confirmed' => ['Confirmed', rule_html((string) ($tierText['Confirmed'] ?? '')), 'g-confirmed'],
        'Likely' => ['Likely', rule_html((string) ($tierText['Likely'] ?? '')), 'g-likely'],
        'Dubious' => ['Dubious', rule_html((string) ($tierText['Dubious'] ?? '')), 'g-dubious'],
        'v2 record: not supported by v3 data' => ['v2 record: not supported by v3 data',
            rule_html((string) ($tierText['v2 record: not supported by v3 data'] ?? '')), 'g-v2-record'],
        'Not assessed' => ['Not assessed', rule_html((string) ($tierText['Not assessed'] ?? '')), 'g-not-assessed'],
    ];
}

/**
 * A term that opens its definition. Registers the term so that tip_popovers() prints
 * its popover once, at the end of the page. Without popover support the attribute is
 * ignored and the definitions read as a list at the end of the page.
 */
function term(string $key, ?string $textHtml = null): string
{
    $d = term_definitions()[$key] ?? null;
    if ($d === null) {
        return $textHtml ?? h($key);
    }
    $id = tip_id($key);
    tips_used($key);

    return '<button type="button" class="term" popovertarget="' . h($id) . '" aria-describedby="'
        . h($id) . '">' . ($textHtml ?? h($d[0])) . '</button>';
}

function tip_id(string $key): string
{
    return 'tip-' . strtolower(trim((string) preg_replace('/[^A-Za-z0-9]+/', '-', $key), '-'));
}

/** @return list<string> the keys used so far (and records $add) */
function tips_used(?string $add = null): array
{
    static $used = [];
    if ($add !== null) {
        $used[$add] = true;
    }

    return array_keys($used);
}

/** The popovers for every term used on the page, once each, plus a printed list. */
function tip_popovers(): string
{
    $keys = tips_used();
    if ($keys === []) {
        return '';
    }
    $out = '';
    foreach ($keys as $k) {
        [$title, $def, $anchor] = term_definitions()[$k];
        $out .= '<span popover id="' . h(tip_id($k)) . '" class="tipbox"><strong>' . h($title) . '</strong> '
            . $def . ' <a href="guide.php#' . h($anchor) . '">More in the Guide</a></span>';
    }

    return '<section class="defs" aria-label="Definitions of the terms on this page">'
        . '<h2 class="print-only">Definitions</h2>' . $out . '</section>';
}

/** "8.5 kb" or "640 bp": a distance as a reader scans it. */
function distance_label(int $bp): string
{
    return $bp >= 1000 ? number_format($bp / 1000, 1) . '&nbsp;kb' : bp($bp) . '&nbsp;bp';
}

/** The name an origin is shown by: its name, or its accession. */
function origin_display_name(array $o): string
{
    return $o['name'] !== '' ? $o['name'] : $o['accession'];
}

/** The rank of a Foss 2024 MCM call: its number in the deposited ranking. */
function mcm_rank(string $call): ?int
{
    return preg_match('/^Foss2024_MCM_0*(\d+)$/', $call, $m) === 1 ? (int) $m[1] : null;
}

/**
 * Assay records grouped for display: records of the same method and result on an
 * identical fragment share one row, which lists every reference (decision D6). No
 * record is lost: the per-record view is in the JSON record and evidence.tsv.
 *
 * @param list<array<string,string>> $evidence
 * @return list<array{records: list<array<string,string>>, negative: bool, gel: bool}>
 */
function assay_groups(array $evidence): array
{
    $groups = [];
    foreach ($evidence as $e) {
        $neg = Data::isNegativeAssay($e);
        $key = implode('|', [$e['method'], $neg ? 'neg' : 'pos', $e['chromosome'], $e['start'], $e['end'],
            is_unrecorded($e['detail']) ? '' : $e['detail'], $e['strength'] ?? '']);
        $groups[$key] ??= ['records' => [], 'negative' => $neg, 'gel' => str_contains($e['method'], '2D gel')];
        $groups[$key]['records'][] = $e;
    }
    $out = array_values($groups);
    // Positive records first, gels before ARS assays, then by position.
    usort($out, static fn (array $a, array $b): int
        => [$a['negative'], !$a['gel'], (int) $a['records'][0]['start']]
           <=> [$b['negative'], !$b['gel'], (int) $b['records'][0]['start']]);

    return $out;
}

/**
 * The growth grade of a positive ARS assay as the study reported it (review R047).
 * Xu et al. 2006 graded positives "+", "weak" and "very weak"; OriDB stores its
 * ungraded "+" as "strong" (reference/README.md), so the page shows "+" and says so.
 */
function strength_as_reported(array $e): string
{
    $s = (string) ($e['strength'] ?? '');
    if (is_unrecorded($s)) {
        return 'grade not recorded';
    }
    if ($s === 'strong' && (string) $e['pmid'] === '17067396') {
        return '&ldquo;+&rdquo; as reported (an ungraded positive; stored as strong)';
    }

    return h($s);
}

/**
 * The negative assays that re-tested exactly the fragment of a positive assay on the
 * same row: what the "contested" flag records.
 *
 * @param list<array<string,string>> $evidence
 * @return list<array<string,string>>
 */
function contesting_negatives(array $evidence): array
{
    $pos = [];
    foreach ($evidence as $e) {
        if (!Data::isNegativeAssay($e) && !str_contains($e['method'], '2D gel')) {
            $pos[$e['chromosome'] . ':' . $e['start'] . '-' . $e['end']] = true;
        }
    }

    return array_values(array_filter($evidence, static fn (array $e): bool
        => Data::isNegativeAssay($e) && isset($pos[$e['chromosome'] . ':' . $e['start'] . '-' . $e['end']])));
}

/** "Liachko et al. 2013; Xu et al. 2006", from the records' PubMed IDs, once each. */
function studies_of(array $records): string
{
    $who = [];
    foreach ($records as $r) {
        $s = study_short((string) ($r['pmid'] ?? $r['study_pmid'] ?? ''));
        if ($s !== '') {
            $who[$s] = true;
        }
    }

    return implode('; ', array_keys($who));
}

/**
 * The one-sentence verdict under an origin's badges: why it has its tier, from the
 * same records the tier rule read. Terms carry tips.
 *
 * @param list<array<string,string>> $evidence
 * @param list<array<string,string>> $support
 */
function origin_verdict(array $origin, array $evidence, array $support): string
{
    $status = $origin['status'];
    $positives = array_values(array_filter($evidence, static fn (array $e): bool => !Data::isNegativeAssay($e)));
    $gels = count(array_filter($positives, static fn (array $e): bool => str_contains($e['method'], '2D gel')));
    $ars = count($positives) - $gels;
    $flags = array_filter(explode(';', (string) ($origin['flags'] ?? '')));
    $yes = static function (string $measures) use ($support): ?array {
        foreach ($support as $r) {
            if ($r['counts_towards_tier'] === 'yes' && $r['measures'] === $measures && $r['supported'] === 'yes') {
                return $r;
            }
        }

        return null;
    };
    $mcm = $yes('licensing');
    $fire = $yes('firing');
    $scored = Data::speciesIsScored($origin['species']);
    $abbrev = '<em>' . h(species_abbrev($origin['species'])) . '</em>';
    $rank = $mcm !== null ? mcm_rank($mcm['call']) : null;
    $mcmText = term('mcm', 'MCM call') . ($rank !== null ? ' (Foss rank ' . h(bp($rank)) . ')' : '');
    $oem = (string) ($origin['okseq_activity_oem'] ?? '');
    $fireText = term('okseq', 'Ok-seq peak') . ($oem !== '' ? ' (OEM ' . h(number_format((float) $oem, 2)) . ')' : '');
    $noAssay = $positives === []
        ? ($evidence === [] ? 'No ARS assay or 2D gel is recorded.' : 'No positive ARS assay or 2D gel is recorded.')
        : '';

    $parts = [];
    if (($origin['legacy_id'] ?? '') === '') {
        $parts[] = '<strong>New in OriDB v3.</strong>';
    }
    if ($status === 'Confirmed') {
        $how = [];
        if ($gels > 0) {
            $how[] = h(bp($gels)) . ' ' . term('gel', $gels === 1 ? '2D gel' : '2D gels');
        }
        if ($ars > 0) {
            $how[] = h(bp($ars)) . ' positive ' . term('ars', $ars === 1 ? 'ARS assay' : 'ARS assays');
        }
        $s = 'Confirmed by ' . implode(' and ', $how);
        if (in_array('weak assay only', $flags, true)) {
            $s .= ', graded very weak';
        }
        if (in_array('contested', $flags, true)) {
            $s .= '; the same fragment failed a later ARS re-test';
        }
        $parts[] = $s . '.';
        if (!$scored) {
            $parts[] = 'Genome-wide call sets have not yet been scored for ' . $abbrev . '.';
        } elseif ($mcm !== null && $fire !== null) {
            $parts[] = 'An ' . $mcmText . ' and an ' . $fireText . ' lie at the origin.';
        } elseif ($mcm !== null) {
            $parts[] = 'An ' . $mcmText . ' lies at the origin; no Ok-seq peak is assigned to it.';
        } elseif ($fire !== null) {
            $parts[] = 'An ' . $fireText . ' lies at the origin; no MCM call is assigned to it.';
        } else {
            $parts[] = 'No MCM call or Ok-seq peak is assigned to it.';
        }
    } elseif ($status === 'Likely') {
        $parts[] = 'An ' . $mcmText . ' and an ' . $fireText . ' lie at the origin. ' . $noAssay;
    } elseif ($status === 'Dubious') {
        $parts[] = $mcm !== null
            ? 'One call set only: an ' . $mcmText . '. No Ok-seq peak is assigned. ' . $noAssay
            : 'One call set only: an ' . $fireText . '. No MCM call is assigned. ' . $noAssay;
    } elseif ($status === 'v2 record: not supported by v3 data') {
        $parts[] = 'OriDB v2 listed an origin here (' . h($origin['v2_status'] !== '' ? $origin['v2_status'] : 'status not recorded')
            . ' in v2). No MCM call, Ok-seq peak or positive assay of this release places an origin inside the record '
            . 'or within its support limit.';
    } elseif ($status === 'Not assessed') {
        $parts[] = 'Not assessed: genome-wide call sets have not yet been scored for ' . $abbrev . '. ' . $noAssay;
    } else {
        $parts[] = h($status) . '.';
    }

    return trim(implode(' ', $parts));
}

/**
 * The caveats that change how an origin should be used. They are printed in a box
 * that is never folded (brief, section 5.2): plasmid assay only, contested, weak
 * assay only, ARS-negative, a failed fragment that covers part of the origin,
 * needs-curation and, as a neutral note, Dubious.
 *
 * @param list<array<string,string>> $evidence
 * @return array{warn: list<string>, note: list<string>}
 */
function origin_caveats(array $origin, array $evidence): array
{
    $status = $origin['status'];
    $flags = array_filter(explode(';', (string) ($origin['flags'] ?? '')));
    $scored = Data::speciesIsScored($origin['species']);
    $warn = [];
    $note = [];
    if ($status === 'Confirmed' && ($origin['confirmed_qualifier'] ?? '') === 'plasmid assay only') {
        $warn[] = '<strong>Plasmid assay only.</strong> The cloned fragment acted as an origin on a plasmid; '
            . 'this does not show that the origin fires in the chromosome. '
            . ($scored ? 'No Ok-seq peak is assigned here; firing data can miss an origin that fires in few cells.'
                : 'Genome-wide firing data have not yet been scored for <em>'
                  . h(species_abbrev($origin['species'])) . '</em>.');
    }
    $contesting = contesting_negatives($evidence);
    if (in_array('contested', $flags, true)) {
        $sizes = array_unique(array_map(static fn (array $e): string
            => bp((int) $e['end'] - (int) $e['start'] + 1), $contesting));
        $warn[] = '<strong>Contested.</strong> The same '
            . ($sizes !== [] ? h(implode(' and ', $sizes)) . '&nbsp;bp ' : '')
            . 'fragment failed a later ARS re-test' . ($contesting !== [] ? ' (' . h(studies_of($contesting)) . ')' : '')
            . '. Both results are recorded; the origin stays Confirmed. '
            . '<a href="guide.php#g-contested">What contested means</a>.';
    }
    if (in_array('weak assay only', $flags, true)) {
        $pos = array_values(array_filter($evidence, static fn (array $e): bool => !Data::isNegativeAssay($e)));
        $warn[] = '<strong>Weak assay only.</strong> '
            . (count($pos) === 1 ? 'The only positive assay was graded very weak'
                : 'Every positive assay recorded here was graded very weak')
            . ' (' . h(studies_of($pos)) . ').';
    }
    $negatives = Data::negativeAssaysFor($origin);
    if (($origin['ars_negative'] ?? 'no') === 'yes' && !in_array('contested', $flags, true)) {
        $warn[] = '<strong>ARS-negative.</strong> ' . ars_negative_definition();
    }
    $partial = array_filter($negatives, static fn (array $n): bool => !$n['spans']);
    if ($partial !== [] && ($origin['ars_negative'] ?? 'no') !== 'yes') {
        $warn[] = '<strong>' . (count($partial) === 1 ? 'A fragment overlapping part of this origin failed.'
            : h(bp(count($partial))) . ' fragments overlapping part of this origin failed.') . '</strong> '
            . 'A negative ARS assay of part of an origin does not show that the origin lacks activity; '
            . 'the fragments are in the assay table.';
    }
    if (in_array('needs-curation', $flags, true)) {
        $warn[] = '<strong>Needs curation.</strong> '
            . h(ucfirst((string) (Data::release()['tiers']['labels']['flags']['needs-curation'] ?? ''))) . '.';
    }
    if ($status === 'Dubious') {
        $c = Data::confirmedCalibration()[$origin['species']] ?? null;
        $share = $c !== null && $c['confirmed'] > 0
            ? h((string) round(100 * $c['fail'] / $c['confirmed'])) . '% of Confirmed origins ('
              . h(bp($c['fail'])) . ' of ' . h(bp($c['confirmed'])) . ')'
            : 'Many Confirmed origins';
        $note[] = 'Dubious describes the evidence, not the origin. ' . $share . ' would also fail the '
            . 'test for Likely, so a missing second call set is weak evidence that no origin is here.';
    }

    return ['warn' => $warn, 'note' => $note];
}

/**
 * A motif score as a reader can use it (review R026): the score in bits, and, for an
 * A element, the share of the experimentally defined A elements that score lower. A
 * score below 0 bits is no better than the genome background and is said so in
 * words. (The range percentage, motif_score_pct, was dropped from elements.tsv in 3.0.0-trial.3.2.)
 */
function motif_score_text(array $e): string
{
    $score = (string) ($e['motif_score'] ?? '');
    if ($score === '') {
        return '';
    }
    $v = (float) $score;
    if ($v < 0) {
        return 'below 0 bits: no better than background';
    }
    static $ref = null;
    if ($ref === null) {
        $ref = [];
        foreach (Data::each('elements', ['element_class', 'motif_score'],
                            [['element_type', '=', 'experimentally_defined'], ['motif_score', '!=', '']]) as $x) {
            $ref[$x['element_class']][] = (float) $x['motif_score'];
        }
    }
    $pool = $ref[$e['element_class']] ?? [];
    if (count($pool) < 10) {
        return '';
    }
    $below = count(array_filter($pool, static fn (float $s): bool => $s < $v));

    return 'higher than ' . (int) round(100 * $below / count($pool)) . '% of experimentally defined '
        . h($e['element_class']) . ' elements';
}

/** The basis of an element record in words: "experimentally defined" or "predicted" (R031). */
function element_basis(string $type): string
{
    return $type === 'experimentally_defined' ? 'experimentally defined' : ($type === '' ? 'not recorded' : $type);
}

/**
 * Element records grouped into loci (review R017): records of one class whose
 * intervals overlap are one locus, however many studies reported it.
 *
 * @param list<array<string,string>> $elements placed and unplaced element records
 * @return list<array{class:string, start:int, end:int, chromosome:string, records: list<array<string,string>>}>
 */
function element_loci(array $elements): array
{
    $placed = array_values(array_filter($elements, static fn (array $e): bool => $e['start'] !== ''));
    usort($placed, static fn (array $a, array $b): int
        => [$a['element_class'], (int) $a['start']] <=> [$b['element_class'], (int) $b['start']]);
    $loci = [];
    foreach ($placed as $e) {
        $n = count($loci) - 1;
        if ($n >= 0 && $loci[$n]['class'] === $e['element_class'] && (int) $e['start'] <= $loci[$n]['end']) {
            $loci[$n]['end'] = max($loci[$n]['end'], (int) $e['end']);
            $loci[$n]['records'][] = $e;
            continue;
        }
        $loci[] = ['class' => $e['element_class'], 'chromosome' => $e['chromosome'],
                   'start' => (int) $e['start'], 'end' => (int) $e['end'], 'records' => [$e]];
    }

    return $loci;
}

/**
 * What kind of evidence an OriDB v2 mapping study is (review R025): most are
 * independent measurements; two took their positions from the OriDB list, and one is
 * a prediction from sequence. The two "derived" readings are the site review's
 * (R025, with reference/calls/study_resolution.csv for Crabbe 2010).
 */
/**
 * The method of an OriDB v2 genome-wide mapping study, in a few words, from v2's own
 * description of it (Studies, review R102). A description this does not recognise is
 * shown as v2 gave it.
 */
function v2_method_label(string $study, string $description): string
{
    $d = strtolower($description);
    $what = match (true) {
        str_contains($d, 'at-rich') => 'A+T-rich islands (sequence prediction)',
        str_contains($d, 'immunoprecipitation') && str_contains($d, 'orc') && str_contains($d, 'mcm') => 'ORC and MCM ChIP-chip',
        str_contains($d, 'immunoprecipitation') && str_contains($d, 'orc') => 'ORC ChIP-chip',
        str_contains($d, 'immunoprecipitation') && str_contains($d, 'mcm') => 'MCM ChIP-chip',
        str_contains($d, 'brdu') => 'BrdU incorporation in HU (ChIP-chip)',
        str_contains($d, 'single stranded') => 'ssDNA in HU (microarray)',
        str_contains($d, 'copy number') && str_contains($d, 'hu') => 'copy number in HU (microarray)',
        str_contains($d, 'early replicating') || str_contains($d, 'copy number') => 'replication timing (microarray)',
        default => rtrim(str_replace('`', '', $description), '.'),
    };

    return $what . ' (OriDB v2 mapping)';
}

function v2_study_kind(string $study): string
{
    return [
        'Szilard2010_ori' => 'derived from the OriDB list: OriDB (2007) loci, positions refined by MCM ChIP-chip; not independent',
        'Crabbe2010_ori' => 'derived from the OriDB list: coordinates curated onto it; not independent',
        'Segurado2003_ori' => 'sequence prediction (A+T-rich islands), not an experiment',
    ][$study] ?? 'independent measurement';
}

/**
 * The Name cell of Browse and Search (review R087): the name where there is one, else
 * the systematic name, never a bare "unnamed"; other names in small text beneath.
 */
function origin_name_cell(array $o): string
{
    $out = $o['name'] !== '' ? h($o['name'])
        : '<span class="mono">' . h($o['systematic']) . '</span> <span class="unit">systematic</span>';
    if ($o['name'] !== '' && $o['systematic'] !== '' && $o['systematic'] !== $o['name']) {
        $out .= ' <span class="unit mono">' . h($o['systematic']) . '</span>';
    }
    $aka = array_values(array_filter(array_map('trim', explode(',', (string) $o['other_names']))));

    return $out . ($aka !== [] ? '<br><span class="small">also ' . h(implode(', ', $aka)) . '</span>' : '');
}

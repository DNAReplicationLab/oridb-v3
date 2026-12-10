"""Unit tests for the v3-first rules (Phase 10 brief, section 1): one test per rule.

cannot-link, nearest-only Ok-seq assignment, interval overlap, Ok-seq-only merging, the
v2 link, accessions (one-to-many, many-to-one), one assay record one site, assay-only
sites, union-covered negatives, tiers, and the Confirmed labels and flags.
"""
import collections
import unittest
from types import SimpleNamespace

from helpers import SC, dataset
from oridb.assays import GEL, NEGATIVE, POSITIVE, Record
from oridb.stages import associate_v2, attach_evidence, sites, tier


def call(name, anchor, rank=1, value=None, chrom='chrI'):
    return dict(chromosome=chrom, anchor=anchor, name=name, rank=rank, value=value)


def locus(key, start, end, position, chrom='chrI'):
    return dict(site_key=key, chromosome=chrom, start=start, end=end, position=position, site={})


def rec(label, start, end, named='', method=POSITIVE, strength='', chrom='chrI', result='positive'):
    table, rid = label.split(':')
    return Record(source_table=table, source_id=rid, method=method, result=result, v2_chr=1,
                  v2_start=start, v2_end=end, chromosome=chrom, start=start, end=end,
                  lift_status='identical', named=named, strength=strength)


def built(key, start, end, position, basis='mcm_locus', rank=None, oem=None):
    return dict(site_key=key, species=SC, chromosome='chrI', start=str(start), end=str(end),
                position=str(position), site_basis=basis, best_rank=rank, accession='',
                name='', legacy_id='', status='Unassigned', positives=[],
                okseq_calls=[call('p', position, value=oem)] if oem is not None else [],
                mcm_calls=[call('m', position, rank=rank)] if rank is not None else [])


class CannotLink(unittest.TestCase):
    def test_disjoint_named_origins_never_link(self):
        self.assertTrue(sites.cannot_link(frozenset({'A'}), frozenset({'B'})))
        self.assertFalse(sites.cannot_link(frozenset({'A'}), frozenset({'A', 'B'})))  # shared fragment
        self.assertFalse(sites.cannot_link(frozenset(), frozenset({'B'})))

    def test_single_linkage_within_merge_distance(self):
        calls = [call('a', 100), call('b', 1200), call('c', 2400)]
        loci = sites.mcm_loci(calls, {}, 1160)
        self.assertEqual([[c['name'] for c in L] for L in loci], [['a', 'b'], ['c']])

    def test_the_constraint_holds_through_a_chain(self):
        # a and c lie in assays naming different origins; b links to both by distance.
        calls = [call('a', 100), call('b', 700), call('c', 1300)]
        labels = {'a': frozenset({'X'}), 'c': frozenset({'Y'})}
        loci = sites.mcm_loci(calls, labels, 1160)
        self.assertEqual([[c['name'] for c in L] for L in loci], [['a', 'b'], ['c']])
        self.assertEqual(len(sites.mcm_loci(calls, {}, 1160)), 1)


class OkseqAssignment(unittest.TestCase):
    def test_nearest_locus_only(self):
        loci = [locus('L1', 1000, 1000, 1000), locus('L2', 2000, 2000, 2000)]
        out = sites.assign_peaks([call('p', 1400)], loci, 1160)
        self.assertEqual(out['p']['site_key'], 'L1')

    def test_interval_overlap_not_distance_to_position(self):
        # The peak is 1,500 bp from the locus position but 900 bp from its interval.
        loci = [locus('L1', 1000, 2600, 1000)]
        self.assertIn('p', sites.assign_peaks([call('p', 3500)], loci, 1160))
        self.assertNotIn('q', sites.assign_peaks([call('q', 3800)], loci, 1160))

    def test_peaks_with_overlapping_intervals_are_one_okseq_only_site(self):
        groups = sites.okseq_only([call('p', 5000), call('q', 7000), call('r', 20000)], 1160,
                                  {'chrI': 230218})
        self.assertEqual([[p['name'] for p in g] for g in groups], [['p', 'q'], ['r']])
        self.assertEqual(groups[0][0]['interval'], (3840, 6160))


class V2Link(unittest.TestCase):
    windows = {'mcm_locus': 500, 'okseq_only': 1160, 'assay_only': 500}

    def v2(self, start, end):
        return dict(accession='ODB-SC-0001', chromosome='chrI', start=str(start), end=str(end))

    def test_inside_or_within_tolerance(self):
        s = built('M', 5000, 5000, 5000, rank=1)
        self.assertTrue(associate_v2.link(s, self.v2(4000, 9000), self.windows)['inside'])
        # 300 bp record (half-width 150): tolerance 650 bp from its midpoint 5650
        self.assertIsNotNone(associate_v2.link(s, self.v2(5500, 5800), self.windows))
        self.assertIsNone(associate_v2.link(s, self.v2(5600, 5900), self.windows))

    def test_okseq_only_site_has_the_firing_window(self):
        s = built('K', 3840, 6160, 5000, basis='okseq_only', oem=0.3)
        self.assertIsNotNone(associate_v2.link(s, self.v2(6000, 6200), self.windows))


class Accessions(unittest.TestCase):
    def ctx(self, sites_, records, links):
        return SimpleNamespace(
            sites=sites_, v2_records=records,
            notes={'v2_links': collections.defaultdict(list, links),
                   'v2_accession': {('sc', str(i)): f'ODB-SC-{i:04d}' for i in range(1, 10)}},
            inputs=SimpleNamespace(origin_accessions=[]))

    def record(self, acc, start, end, status='Confirmed'):
        return dict(accession=acc, species=SC, chromosome='chrI', start=str(start), end=str(end),
                    name=acc, other_names='', systematic='I-1', v2_status=status,
                    legacy_id='sc_ori:' + acc[-1])

    def ln(self, acc, key, inside, d):
        return dict(accession=acc, site_key=key, inside=inside, distance_bp=d, how='')

    def test_one_to_many_best_ranked_site_takes_the_accession(self):
        s1, s2 = built('M1', 100, 100, 100, rank=50), built('M2', 900, 900, 900, rank=5)
        r = self.record('ODB-SC-0001', 1, 1000)
        out = associate_v2.assign_accessions(self.ctx(
            [s1, s2], [r], {'ODB-SC-0001': [self.ln('ODB-SC-0001', 'M1', True, 400),
                                            self.ln('ODB-SC-0001', 'M2', True, 400)]}))
        self.assertEqual(s2['accession'], 'ODB-SC-0001')
        self.assertEqual(s1['accession'], 'ODB-SC-0010')         # new, above every issued
        self.assertIn('needs-curation', s1['flags_set'])
        self.assertEqual(out['retired'], [])

    def test_many_to_one_keeps_one_and_merges_the_other(self):
        s = built('M', 500, 500, 500, rank=1)
        a, b = self.record('ODB-SC-0001', 400, 600), self.record('ODB-SC-0002', 700, 900, 'Likely')
        out = associate_v2.assign_accessions(self.ctx(
            [s], [a, b], {'ODB-SC-0001': [self.ln('ODB-SC-0001', 'M', True, 0)],
                          'ODB-SC-0002': [self.ln('ODB-SC-0002', 'M', False, 300)]}))
        self.assertEqual(s['accession'], 'ODB-SC-0001')
        self.assertEqual([(r['accession'], r['merged_into']) for r in out['retired']],
                         [('ODB-SC-0002', 'ODB-SC-0001')])

    def test_an_unmatched_record_keeps_its_accession_as_the_v2_class(self):
        out = associate_v2.assign_accessions(self.ctx([], [self.record('ODB-SC-0003', 1, 9)], {}))
        self.assertEqual([(r['accession'], r['status']) for r in out['unmatched']],
                         [('ODB-SC-0003', associate_v2.V2_CLASS)])


class AssayOneSite(unittest.TestCase):
    def test_named_record_goes_to_the_site_its_origin_links_to(self):
        a, b = built('A', 1000, 1000, 1000, rank=1), built('B', 1500, 1500, 1500, rank=2)
        links = {'X': [dict(site_key='B')]}
        placed, nowhere, _ = attach_evidence.place([rec('t:1', 900, 1600, named='X')], [a, b], links)
        self.assertEqual(placed['t:1'][0], 'B')     # names X, although it covers A as well

    def test_unnamed_record_goes_to_the_site_it_covers_most_then_nearest(self):
        a = built('A', 1000, 1400, 1000, rank=1)          # covered 50%
        b = built('B', 1700, 1700, 1700, rank=2)          # covered 100%
        c = built('C', 1900, 1900, 1900, rank=3)          # covered 100%, further from the midpoint
        placed, _, _ = attach_evidence.place([rec('t:1', 1200, 2000)], [a, b, c], {})
        self.assertEqual(placed['t:1'][0], 'B')

    def test_a_record_at_no_site_makes_an_assay_only_site_at_its_narrowest_fragment(self):
        placed, nowhere, _ = attach_evidence.place(
            [rec('t:1', 100, 400, named='X'), rec('g:2', 50, 900, named='X', method=GEL)], [], {})
        self.assertEqual(placed, {})
        out = attach_evidence.assay_only_sites(nowhere, SC, 'sacCer3')
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]['start'], out[0]['end'], out[0]['position']), ('100', '400', '250'))


class Negatives(unittest.TestCase):
    def test_union_covered(self):
        u = attach_evidence.union_covers
        self.assertTrue(u(100, 200, [(50, 150), (151, 250)]))     # two fragments together
        self.assertFalse(u(100, 200, [(50, 150), (152, 250)]))
        self.assertTrue(u(500, 500, [(400, 600)]))                # a single-call site


class Tiers(unittest.TestCase):
    def test_tier_of(self):
        t = tier.tier_of
        self.assertEqual(t(dict(status='Confirmed', site_basis='assay_only'), [], True), 'Confirmed')
        self.assertEqual(t(dict(status='Unassigned', site_basis='mcm_locus'),
                           ['licensing', 'firing'], True), 'Likely')
        self.assertEqual(t(dict(status='Unassigned', site_basis='mcm_locus'), ['licensing'], True), 'Dubious')
        self.assertEqual(t(dict(status='Unassigned', site_basis='okseq_only'), ['firing'], True), 'Dubious')
        self.assertEqual(t(dict(status='Unassigned', site_basis='v2_record'), [], True), associate_v2.V2_CLASS)
        self.assertEqual(t(dict(status='Unassigned', site_basis='v2_record'), [], False), 'Not assessed')

    def test_reuter_never_makes_likely(self):
        self.assertFalse(tier.meets_likely(['licensing', 'licensing']))

    def test_labels_and_flags(self):
        row = dict(status='Confirmed', species=SC, flags_set=set(),
                   positives=[rec('sc_cloned_ori:1', 10, 20, strength='very weak')])
        tier.label(row, [], {(1, 10, 20)})
        self.assertEqual(row['confirmed_qualifier'], 'plasmid assay only')
        self.assertEqual(row['flags'], 'contested;weak assay only')
        row = dict(status='Confirmed', species=SC, flags_set=set(),
                   positives=[rec('sc_2D_gel:1', 10, 20, method=GEL)])
        tier.label(row, [], set())
        self.assertEqual((row['confirmed_qualifier'], row['flags']),
                         ('chromosomal activity observed', ''))
        self.assertEqual(NEGATIVE, 'plasmid (ARS assay, negative)')


class Registry(unittest.TestCase):
    def test_corroborating_sets_do_not_count(self):
        d = dataset('reuter', tier_use='corroborates')
        self.assertEqual(d['counts_towards_tier'], 'no')


if __name__ == '__main__':
    unittest.main()

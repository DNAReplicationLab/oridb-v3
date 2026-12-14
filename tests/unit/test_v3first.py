"""Unit tests for the v3-first rules (Phase 10 brief, section 1, and the 3.0.0-trial.3.1
brief, section 1): one test per rule.

cannot-link, nearest-only Ok-seq assignment, the Ok-seq reach, one peak per Ok-seq-only
origin, the v2 link, accessions (one-to-many, many-to-one), assay-defined origins
(smallest fragment, ARS over call, the +/- parameters, joining a fragment within
foss_fragment_reach_bp with no chaining, nearest-only joining, the Ok-seq reach and
half-width apart), one distance per pairing (3.0.0-trial.3.2), union-covered negatives,
tiers, and the Confirmed labels and flags.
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
                position=str(position), origin_basis=basis, best_rank=rank, accession='',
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

    def test_reach_is_to_the_interval_not_the_position(self):
        # The peak is 1,500 bp from the locus position but 900 bp from its interval.
        loci = [locus('L1', 1000, 2600, 1000)]
        self.assertIn('p', sites.assign_peaks([call('p', 3500)], loci, 1000))
        self.assertIn('q', sites.assign_peaks([call('q', 3600)], loci, 1000))     # 1,000 bp
        self.assertNotIn('r', sites.assign_peaks([call('r', 3601)], loci, 1000))  # 1,001 bp

    def test_each_okseq_only_peak_is_its_own_origin(self):
        # okseq_okseq_merge none: peaks are never merged, whatever their distance.
        groups = sites.okseq_only([call('p', 5000), call('q', 6001), call('r', 20000)], 500,
                                  {'chrI': 230218})
        self.assertEqual([[p['name'] for p in g] for g in groups], [['p'], ['q'], ['r']])
        self.assertEqual(groups[0][0]['interval'], (4500, 5500))

    def test_overlapping_okseq_only_intervals_stop_the_build(self):
        with self.assertRaises(SystemExit):
            sites.okseq_only([call('p', 5000), call('q', 6000)], 500, {'chrI': 230218})


class V2Link(unittest.TestCase):
    windows = {'mcm_locus': 500, 'okseq_only': 1000, 'assay_only': 500}

    def v2(self, start, end):
        return dict(accession='ODB-SC-0001', chromosome='chrI', start=str(start), end=str(end))

    def test_inside_or_within_tolerance(self):
        s = built('M', 5000, 5000, 5000, rank=1)
        self.assertTrue(associate_v2.link(s, self.v2(4000, 9000), self.windows)['inside'])
        # 300 bp record (half-width 150): tolerance 650 bp from its midpoint 5650
        self.assertIsNotNone(associate_v2.link(s, self.v2(5500, 5800), self.windows))
        self.assertIsNone(associate_v2.link(s, self.v2(5600, 5900), self.windows))

    def test_okseq_only_site_has_the_firing_window(self):
        # okseq_reach_bp (1,000) + min(half-width 100, 500) = 1,100 bp from the midpoint 6,100
        s = built('K', 4500, 5500, 5000, basis='okseq_only', oem=0.3)
        self.assertIsNotNone(associate_v2.link(s, self.v2(6000, 6200), self.windows))
        self.assertIsNone(associate_v2.link(s, self.v2(6001, 6201), self.windows))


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

    def test_a_frozen_accession_whose_call_joined_another_origin_is_merged_into_it(self):
        s = built('A', 1000, 1200, 1100)
        s['mcm_calls'] = [call('m7', 2300, rank=7)]                 # joined the assay origin
        ctx = self.ctx([s], [], {})
        ctx.inputs.origin_accessions = [
            dict(accession='ODB-SC-0009', species=SC, chromosome='chrI', start='2300',
                 end='2300', first_release='3.0.0-trial.3', retired_in='', retired_because=''),
            dict(accession='ODB-SC-0008', species=SC, chromosome='chrI', start='90000',
                 end='90000', first_release='3.0.0-trial.3', retired_in='', retired_because='')]
        out = associate_v2.assign_accessions(ctx)
        got = {r['accession']: r['merged_into'] for r in out['retired']}
        self.assertEqual(got, {'ODB-SC-0009': s['accession'], 'ODB-SC-0008': ''})

    def test_an_unmatched_record_keeps_its_accession_as_the_v2_class(self):
        out = associate_v2.assign_accessions(self.ctx([], [self.record('ODB-SC-0003', 1, 9)], {}))
        self.assertEqual([(r['accession'], r['status']) for r in out['unmatched']],
                         [('ODB-SC-0003', associate_v2.V2_CLASS)])


class AssayDefinedOrigins(unittest.TestCase):
    """3.0.0-trial.3.1 brief, section 1: origins defined by assays first; functional
    intervals for point calls. One test per rule."""

    P = dict(foss_rank_max=500, mcm_half_width_bp=90, foss_merge_bp=1160,
             foss_fragment_reach_bp=750, okseq_reach_bp=1000, okseq_half_width_bp=500)

    def build(self, records, mcm=(), peaks=()):
        """Run sites.call_built on synthetic records and calls (chrI)."""
        from unittest import mock
        lic = dataset('foss', 'licensing', rank_max='500')
        fir = dataset('okseq', 'firing', window=self.P['okseq_reach_bp'])
        ctx = SimpleNamespace(inputs=SimpleNamespace(datasets=[lic, fir],
                                                     chrom_length={'chrI': 230218}))
        calls = {'foss': [dict(c) for c in mcm], 'okseq': [dict(p) for p in peaks]}
        with mock.patch.object(sites, 'ranked_calls', lambda spec: calls[spec['dataset_id']]), \
                mock.patch('oridb.release.SITE_PARAMETERS', self.P):
            out, book = sites.call_built(ctx, dict(species=SC, assembly='sacCer3'), list(records))
        return {s['site_key'][0] + ':' + s['start']: s for s in out}, book

    def test_smallest_positive_ars_fragment_is_the_interval(self):
        recs = [rec('a:1', 1000, 3000, named='X'), rec('a:2', 1500, 1800, named='X'),
                rec('g:3', 1600, 1700, named='X', method=GEL)]          # a gel never wins over ARS
        self.assertEqual(sites.defining_fragment(recs).label, 'a:2')
        only_gels = [rec('g:1', 100, 3700, method=GEL), rec('g:2', 50, 9000, method=GEL)]
        self.assertEqual(sites.defining_fragment(only_gels).label, 'g:1')
        out, _ = self.build(recs)
        (o,) = out.values()
        self.assertEqual((o['start'], o['end'], o['interval_basis']), ('1500', '1800', 'ars_fragment'))
        out, _ = self.build(only_gels)
        self.assertEqual(next(iter(out.values()))['interval_basis'], '2d_gel_fragment')

    def test_records_naming_one_v2_record_are_one_origin_and_unnamed_join_by_overlap(self):
        groups = sites.assay_groups([rec('a:1', 1000, 1300, named='X'), rec('a:2', 5000, 5300, named='Y'),
                                     rec('a:3', 1200, 1250), rec('a:4', 9000, 9100)])
        self.assertEqual(sorted((g['named'], sorted(r.label for r in g['records'])) for g in groups),
                         [('', ['a:4']), ('X', ['a:1', 'a:3']), ('Y', ['a:2'])])

    def test_the_ars_fragment_wins_over_a_call_outside_it(self):
        out, _ = self.build([rec('a:1', 1000, 1200, named='X')], mcm=[call('m1', 1500, rank=3)])
        (o,) = out.values()
        self.assertEqual((o['start'], o['end']), ('1000', '1200'))         # the call does not widen it
        self.assertEqual((o['position'], o['position_basis']), ('1100', 'interval_midpoint'))
        self.assertEqual([c['name'] for c in o['mcm_calls']], ['m1'])
        out, _ = self.build([rec('a:1', 1000, 1200, named='X')], mcm=[call('m1', 1150, rank=3)])
        self.assertEqual(next(iter(out.values()))['position_basis'], 'mcm_call')

    def test_the_best_ranked_call_must_lie_inside_for_the_position(self):
        out, _ = self.build([rec('a:1', 1000, 1200, named='X')],
                            mcm=[call('m1', 1100, rank=9), call('m2', 1400, rank=2)])
        (o,) = out.values()
        self.assertEqual((o['position'], o['position_basis']), ('1100', 'interval_midpoint'))

    def test_plus_minus_parameters(self):
        out, _ = self.build([], mcm=[call('m1', 5000), call('m2', 6000, rank=2)],
                            peaks=[call('p', 50000, value=0.5)])
        m, k = out['M:4910'], out['K:49500']
        self.assertEqual((m['end'], m['position'], m['interval_basis']), ('6090', '5000', 'mcm_call_pm'))
        # okseq_half_width_bp (500), not the Ok-seq reach (1,000)
        self.assertEqual((k['start'], k['end'], k['position'], k['interval_basis']),
                         ('49500', '50500', '50000', 'okseq_peak_pm'))

    def test_a_call_joins_a_fragment_within_the_fragment_reach(self):
        # foss_fragment_reach_bp: 750 bp from the fragment edge joins, 751 bp does not.
        out, _ = self.build([rec('a:1', 1000, 1200, named='X')],
                            mcm=[call('in', 1950), call('out', 5361, rank=2)])
        self.assertEqual([c['name'] for c in out['A:1000']['mcm_calls']], ['in'])     # 750 bp
        out, _ = self.build([rec('a:1', 1000, 1200, named='X')], mcm=[call('far', 1951)])
        self.assertEqual(out['A:1000']['mcm_calls'], [])                             # 751 bp
        self.assertIn('M:1861', out)                                                 # its own MCM origin
        out, _ = self.build([rec('a:1', 1000, 1200, named='X')], mcm=[call('left', 250)])
        self.assertEqual([c['name'] for c in out['A:1000']['mcm_calls']], ['left'])   # 750 bp, left side

    def test_no_chaining_through_a_joined_call(self):
        # c1 joins (700 bp from the fragment); c2 is 700 bp from c1 but 1,400 bp from the
        # fragment: it does not join through c1, and makes an MCM origin of its own.
        out, _ = self.build([rec('a:1', 1000, 1200, named='X')],
                            mcm=[call('c1', 1900), call('c2', 2600, rank=2)])
        self.assertEqual([c['name'] for c in out['A:1000']['mcm_calls']], ['c1'])
        self.assertEqual([c['name'] for c in out['M:2510']['mcm_calls']], ['c2'])
        joined = sites.join_assay_origins([call('c1', 1900), call('c2', 2600)], [
            dict(site_key='A', chromosome='chrI', start='1000', end='1200')], 750)
        self.assertEqual(sorted(joined), ['c1'])

    def test_free_calls_merge_at_foss_merge_bp_not_the_fragment_reach(self):
        # Two calls 1,160 bp apart, far from any fragment: one MCM origin (foss_merge_bp);
        # 1,161 bp apart: two.
        out, _ = self.build([], mcm=[call('a', 10000), call('b', 11160, rank=2)])
        self.assertEqual([c['name'] for c in out['M:9910']['mcm_calls']], ['a', 'b'])
        out, _ = self.build([], mcm=[call('a', 10000), call('b', 11161, rank=2)])
        self.assertEqual(sorted(k for k in out), ['M:11071', 'M:9910'])

    def test_a_call_in_reach_of_two_origins_joins_the_nearest_only(self):
        recs = [rec('a:1', 1000, 1200, named='X'), rec('a:2', 2000, 2200, named='Y')]
        out, _ = self.build(recs, mcm=[call('c', 1500), call('d', 1700, rank=2)])
        self.assertEqual([c['name'] for c in out['A:1000']['mcm_calls']], ['c'])     # 300 vs 500 bp
        self.assertEqual([c['name'] for c in out['A:2000']['mcm_calls']], ['d'])     # 500 vs 300 bp
        joined = sites.join_assay_origins([call('c', 1500)], [
            dict(site_key='A', chromosome='chrI', start='1000', end='1200'),
            dict(site_key='B', chromosome='chrI', start='2000', end='2200')], 750)
        self.assertEqual(joined['c']['site_key'], 'A')

    def test_okseq_joins_within_the_okseq_reach(self):
        # okseq_reach_bp: 1,090 bp from a lone Foss call (1,000 + 90) and 1,000 bp from a
        # fragment edge.
        out, _ = self.build([], mcm=[call('m', 10000)], peaks=[call('p', 11090, value=0.4)])
        self.assertEqual(len(out['M:9910']['okseq_calls']), 1)
        out, _ = self.build([], mcm=[call('m', 10000)], peaks=[call('p', 11091, value=0.4)])
        self.assertEqual(out['M:9910']['okseq_calls'], [])
        self.assertIn('K:10591', out)                                  # its own, +/- 500 bp
        out, _ = self.build([rec('a:1', 1000, 1200, named='X')], peaks=[call('p', 2200, value=0.4)])
        self.assertEqual(len(out['A:1000']['okseq_calls']), 1)
        self.assertEqual(out['A:1000']['position_basis'], 'interval_midpoint')
        out, _ = self.build([rec('a:1', 1000, 1200, named='X')], peaks=[call('p', 2201, value=0.4)])
        self.assertEqual(out['A:1000']['okseq_calls'], [])

    def test_no_origin_has_start_equal_to_end(self):
        out, _ = self.build([], mcm=[call('m', 1)], peaks=[call('p', 230000, value=0.1)])
        self.assertEqual(out['M:1']['start'], '1')                                  # kept on the chromosome
        self.assertEqual(out['K:229500']['end'], '230218')
        self.assertTrue(all(int(s['start']) < int(s['end']) for s in out.values()))


class Parameters(unittest.TestCase):
    """3.0.0-trial.3.2: one distance per pairing, each with its basis, and the registry
    repeating the Ok-seq reach."""

    def test_one_parameter_per_pairing_with_its_basis(self):
        from oridb.release import PARAMETER_BASIS, SITE_PARAMETERS, UNDER_REVIEW
        self.assertEqual(SITE_PARAMETERS, dict(
            foss_rank_max=500, mcm_half_width_bp=90, foss_merge_bp=1160,
            foss_fragment_reach_bp=750, okseq_reach_bp=1000, okseq_half_width_bp=500))
        self.assertEqual(set(PARAMETER_BASIS), set(SITE_PARAMETERS))
        self.assertEqual(UNDER_REVIEW, ())

    def test_the_registry_must_repeat_the_okseq_reach(self):
        from oridb.stages import inputs
        lic = dataset('foss', 'licensing', rank_max='500')
        inputs.check_parameters([lic, dataset('okseq', 'firing', window=1000)])
        for wrong in (1160, 500):           # trial.3.1's window; the half-width
            with self.assertRaises(SystemExit):
                inputs.check_parameters([lic, dataset('okseq', 'firing', window=wrong)])


class Negatives(unittest.TestCase):
    def test_union_covered(self):
        u = attach_evidence.union_covers
        self.assertTrue(u(100, 200, [(50, 150), (151, 250)]))     # two fragments together
        self.assertFalse(u(100, 200, [(50, 150), (152, 250)]))
        self.assertTrue(u(410, 590, [(400, 600)]))                # an MCM call +/- 90 bp


class Tiers(unittest.TestCase):
    def test_tier_of(self):
        t = tier.tier_of
        self.assertEqual(t(dict(status='Confirmed', origin_basis='assay_only'), [], True), 'Confirmed')
        self.assertEqual(t(dict(status='Unassigned', origin_basis='mcm_locus'),
                           ['licensing', 'firing'], True), 'Likely')
        self.assertEqual(t(dict(status='Unassigned', origin_basis='mcm_locus'), ['licensing'], True), 'Dubious')
        self.assertEqual(t(dict(status='Unassigned', origin_basis='okseq_only'), ['firing'], True), 'Dubious')
        self.assertEqual(t(dict(status='Unassigned', origin_basis='v2_record'), [], True), associate_v2.V2_CLASS)
        self.assertEqual(t(dict(status='Unassigned', origin_basis='v2_record'), [], False), 'Not assessed')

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

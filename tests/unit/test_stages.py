"""One test class per stage, on synthetic tables."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import SC, ctx_for, dataset, site
from oridb import accounting, calibration, lift, registry
from oridb.stages import STAGES, attach_evidence, elements, release, sites, tier


class Stages(unittest.TestCase):
    def test_order(self):
        self.assertEqual(STAGES[:9], ('inputs', 'calls', 'sites', 'associate_v2', 'attach_evidence',
                                      'tier', 'values', 'elements', 'release'))


class Registry(unittest.TestCase):
    def write(self, d, rows):
        p = Path(d) / 'datasets.tsv'
        p.write_text('\t'.join(registry.DATASET_COLUMNS) + '\n' + ''.join(
            '\t'.join(r.get(c, '') for c in registry.DATASET_COLUMNS) + '\n' for r in rows))
        return p

    def test_counts_towards_tier_follows_tier_use_and_pending_is_held_back(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [dataset('a', calls_file='reference/calls/a.bed'),
                    dataset('b', tier_use='corroborates', calls_file='reference/calls/b.bed'),
                    dataset('c', status='pending', calls_file='reference/calls/pending/c.bed')]
            p = self.write(d, rows)
            active = registry.load_datasets(p)
            self.assertEqual([r['dataset_id'] for r in active], ['a', 'b'])
            self.assertEqual([r['counts_towards_tier'] for r in active], ['yes', 'no'])
            self.assertEqual(len(registry.load_datasets(p, include_pending=True)), 3)

    def test_bad_value_stops(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write(d, [dataset('a', tier_use='votes', calls_file='reference/calls/a.bed')])
            with self.assertRaises(SystemExit):
                registry.load_datasets(p)

    def test_calls_manifest_detects_an_edit(self):
        with tempfile.TemporaryDirectory() as d:
            calls = Path(d)
            (calls / 'x.bed').write_text('chrI\t1\t2\tc1\n')
            facts = registry.call_file_facts(calls / 'x.bed')
            (calls / 'manifest.json').write_text(json.dumps({'files': {'x.bed': facts}}))
            with mock.patch.object(registry, 'CALLS', calls), \
                    mock.patch.object(registry, 'CALLS_MANIFEST', calls / 'manifest.json'):
                registry.verify_calls()
                (calls / 'x.bed').write_text('chrI\t1\t3\tc1\n')
                with self.assertRaises(SystemExit):
                    registry.verify_calls()


class Sites(unittest.TestCase):
    def test_free_calls_cluster_into_a_novel_site(self):
        ds = [dataset('mcm'), dataset('ok', measures='firing', window=1160)]
        calls = {'mcm': {'chrI': [(50_000, 'm1'), (100_000, 'm2')]},
                 'ok': {'chrI': [(50_400, 'o1')]}}
        ctx = ctx_for([site('ODB-SC-0001', 99_800, 100_200)], ds, calls)
        novel = sites.novel_sites(ctx, ctx.sites)
        self.assertEqual(len(novel), 1)               # m2 is inside the v2 site's limit
        self.assertEqual(novel[0]['accession'], 'ODB-SC-0002')
        self.assertEqual((novel[0]['start'], novel[0]['end']), ('49750', '50250'))

    def test_one_dataset_does_not_mint(self):
        ds = [dataset('mcm'), dataset('ok', measures='firing')]
        ctx = ctx_for([], ds, {'mcm': {'chrI': [(50_000, 'm1')]}, 'ok': {}})
        self.assertEqual(sites.novel_sites(ctx, []), [])

    def test_a_frozen_accession_is_kept(self):
        ds = [dataset('mcm'), dataset('ok', measures='firing')]
        calls = {'mcm': {'chrI': [(50_000, 'm1')]}, 'ok': {'chrI': [(50_100, 'o1')]}}
        frozen = [dict(accession='ODB-SC-0837', species=SC, chromosome='chrI', start='49700',
                       end='50300', retired_in='')]
        novel = sites.novel_sites(ctx_for([], ds, calls, frozen=frozen), [])
        self.assertEqual([n['accession'] for n in novel], ['ODB-SC-0837'])

    def test_unfrozen_is_reported_not_written(self):
        inputs = ctx_for([], [], {}).inputs
        rows = sites.unfrozen(inputs, [site('ODB-SC-0900', 1, 500, legacy=False)])
        self.assertEqual(rows[0]['accession'], 'ODB-SC-0900')


class AttachEvidence(unittest.TestCase):
    def test_v2_records_compare_on_the_v2_assembly(self):
        m = attach_evidence.Matcher(lifter=None)
        s = site('A', 5000, 6000)
        s['v2_interval'] = (1, 100, 200)
        self.assertTrue(m.overlaps(s, 'sc', 1, 150, 300))
        self.assertFalse(m.overlaps(s, 'sc', 1, 5000, 6000))
        self.assertTrue(m.covers(s, 'sc', 1, 90, 210))

    def test_union_coverage(self):
        u = attach_evidence.union_covers
        self.assertTrue(u(100, 200, [(50, 150), (151, 250)]))
        self.assertFalse(u(100, 200, [(50, 150), (152, 250)]))     # one base missing
        self.assertFalse(u(100, 200, [(120, 250)]))
        self.assertTrue(u(100, 200, [(90, 210)]))


class Lift(unittest.TestCase):
    def test_check_refuses_unlisted_unmapped_and_stale_exceptions(self):
        row = dict(accession='ODB-SC-0001', lift_status='unmapped', source_chromosome='chr1',
                   source_start='1', source_end='2')
        with mock.patch.object(lift, 'read_exceptions', return_value=set()):
            with self.assertRaises(SystemExit):
                lift.check([('origins.tsv', [row])])
        with mock.patch.object(lift, 'read_exceptions', return_value={('origins.tsv', 'ODB-SC-0001')}):
            lift.check([('origins.tsv', [row])])
            with self.assertRaises(SystemExit):
                lift.check([('origins.tsv', [])])


class Tier(unittest.TestCase):
    def test_likely_needs_two_with_licensing(self):
        self.assertTrue(tier.meets_likely(['licensing', 'firing']))
        self.assertFalse(tier.meets_likely(['firing', 'firing']))
        self.assertFalse(tier.meets_likely(['licensing']))
        self.assertIn('Dubious', tier.RESERVED_TIERS)

    def test_assign(self):
        s = [site('A', 1, 10), site('B', 20, 30), site('C', 40, 50, status='Confirmed')]
        m = [dict(accession='A', supported='yes', counts_towards_tier='yes', measures='licensing'),
             dict(accession='A', supported='yes', counts_towards_tier='yes', measures='firing'),
             dict(accession='B', supported='yes', counts_towards_tier='no', measures='licensing')]
        counts = tier.assign_tiers(s, m, {SC})
        self.assertEqual([x['status'] for x in s], ['Likely', 'Unsupported', 'Confirmed'])
        self.assertEqual(counts[(SC, 'Likely')], 1)


class Elements(unittest.TestCase):
    def test_core_score_and_window(self):
        self.assertEqual(elements.core_score('TTTTATGTTTT'), 11)
        self.assertEqual(elements.core_score('GGGGGGGGGGG'), 1)    # only R (A or G) matches
        seq = 'A' * 10 + 'TTTTATGTTTT' + 'C' * 30
        w = elements.motif_window({'chrI': seq}, 'chrI', 11, 21, '+', 0)
        self.assertEqual(w[3:14], 'TTTTATGTTTT')
        self.assertEqual(len(w), elements.MOTIF_WIDTH)


class Release(unittest.TestCase):
    def test_every_key_has_a_place(self):
        ctx = ctx_for([], [], {})
        ctx.release, ctx.issues = {'surprise': 1}, {}
        ctx.inputs.manifest = {'source_dump': {}, 'extracted': ''}
        with self.assertRaises(SystemExit):
            release.metadata(ctx)


class Accounting(unittest.TestCase):
    def test_every_call_gets_one_row(self):
        d = dataset('mcm', calls_file='x')
        s = [site('A', 1000, 1400), site('B', 5000, 5400)]
        ctx = ctx_for(s, [d], {})
        ctx.matrix = [dict(dataset_id='mcm', accession='A', supported='yes', call='c1')]
        calls = {'chrI': [(1200, 'c1'), (1500, 'c2'), (9000, 'c3')]}
        with mock.patch.object(accounting, 'load_calls', return_value=calls):
            rows = accounting.build(ctx)
        self.assertEqual([(r['call'], r['assignment'], r['site']) for r in rows],
                         [('c1', 'supports', 'A'), ('c2', 'within-limit', 'A'),
                          ('c3', 'unassigned', 'B')])
        self.assertEqual(rows[2]['distance_bp'], '3800')


class Calibration(unittest.TestCase):
    def test_sensitivity_with_and_without_dependent_datasets(self):
        ds = [dataset('ind', measures='licensing'), dataset('ok', measures='firing'),
              dataset('dep', measures='licensing', independent='no')]
        s = [site('A', 1, 10, status='Confirmed'), site('B', 1, 10, status='Confirmed')]
        ctx = ctx_for(s, ds, {})
        ctx.matrix = [dict(accession='A', dataset_id='ind', supported='yes', measures='licensing'),
                      dict(accession='A', dataset_id='ok', supported='yes', measures='firing'),
                      dict(accession='B', dataset_id='dep', supported='yes', measures='licensing'),
                      dict(accession='B', dataset_id='ok', supported='yes', measures='firing')]
        out = calibration.sensitivity(ctx, tier.meets_likely)[SC]
        self.assertEqual(out['all_counting']['meet_likely'], 2)
        self.assertEqual(out['independent_only']['meet_likely'], 1)


if __name__ == '__main__':
    unittest.main()

"""One test class per stage, on synthetic tables."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import SC, ctx_for, dataset, site
from oridb import accounting, lift, registry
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
    def test_unfrozen_is_reported_not_written(self):
        inputs = ctx_for([], [], {}).inputs
        rows = sites.unfrozen(inputs, [site('ODB-SC-0900', 1, 500, legacy=False)])
        self.assertEqual(rows[0]['accession'], 'ODB-SC-0900')

    def test_roles_need_one_licensing_and_one_firing_counting_dataset(self):
        ds = [dataset('mcm'), dataset('ok', measures='firing'),
              dataset('reuter', tier_use='corroborates')]
        lic, fir = sites.roles(ds, SC)
        self.assertEqual((lic['dataset_id'], fir['dataset_id']), ('mcm', 'ok'))
        with self.assertRaises(SystemExit):
            sites.roles(ds + [dataset('mcm2')], SC)


class AttachEvidence(unittest.TestCase):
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
    def test_likely_needs_licensing_and_firing(self):
        self.assertTrue(tier.meets_likely(['licensing', 'firing']))
        self.assertFalse(tier.meets_likely(['firing', 'firing']))
        self.assertFalse(tier.meets_likely(['licensing', 'licensing']))
        self.assertFalse(tier.meets_likely(['licensing']))
        self.assertEqual(tier.RESERVED_TIERS, ())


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
        mcm = dataset('mcm', calls_file='x')
        reuter = dataset('reuter', tier_use='corroborates', calls_file='y')
        A = dict(site('A', 1000, 1400), site_key='M:chrI:1200', position='1200',
                 origin_basis='mcm_locus',
                 mcm_calls=[dict(name='c1', anchor=1200, rank=3), dict(name='c2', anchor=1400, rank=9)],
                 okseq_calls=[], okseq_value_call=None)
        B = dict(site('B', 5000, 5000), site_key='M:chrI:5000', position='5000',
                 origin_basis='mcm_locus', mcm_calls=[dict(name='c3', anchor=5000, rank=1)],
                 okseq_calls=[], okseq_value_call=None)
        ctx = ctx_for([A, B], [mcm, reuter], {})
        ctx.notes = {'origin_construction': {'licensing': mcm, 'firing': dataset('ok', measures='firing')}}
        calls = {'mcm': {'chrI': [(1200, 'c1'), (1400, 'c2'), (5000, 'c3')]},
                 'reuter': {'chrI': [(1250, 'r1'), (9000, 'r2')]}}
        with mock.patch.object(accounting, 'load_calls', side_effect=lambda d: calls[d['dataset_id']]):
            rows = accounting.build(ctx)
        self.assertEqual([(r['call'], r['assignment'], r['origin']) for r in rows],
                         [('c1', 'created', 'A'), ('c2', 'joined', 'A'), ('c3', 'created', 'B'),
                          ('r1', 'corroborates', 'A'), ('r2', 'unassigned', 'B')])
        self.assertEqual(rows[4]['distance_bp'], '4000')

    def test_a_counting_call_with_no_site_stops_the_build(self):
        mcm = dataset('mcm', calls_file='x')
        ctx = ctx_for([], [mcm], {})
        ctx.notes = {'origin_construction': {'licensing': mcm, 'firing': dataset('ok', measures='firing')}}
        with mock.patch.object(accounting, 'load_calls', return_value={'chrI': [(10, 'c1')]}):
            with self.assertRaises(SystemExit):
                accounting.build(ctx)


if __name__ == '__main__':
    unittest.main()

"""The shared library: TSV, coordinates, support rule, ranks."""
import tempfile
import unittest
from pathlib import Path

from helpers import dataset, site  # noqa: F401  (sets sys.path)
from oridb import coords, ranks, support, tsv


class TSV(unittest.TestCase):
    def test_round_trip_and_cleaning(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 't.tsv'
            tsv.write_tsv(p, ['a', 'b'], [{'a': 'x\ty', 'b': 'line\nbreak'}, {'a': '1'}])
            self.assertEqual(p.read_text(), 'a\tb\nx y\tline break\n1\t\n')
            header, rows = tsv.read_tsv(p)
            self.assertEqual(header, ['a', 'b'])
            self.assertEqual(rows[1], {'a': '1', 'b': ''})

    def test_hash_header(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 't.bed'
            p.write_text('#chrom\tstart\nchrI\t5\n')
            self.assertEqual(tsv.read_tsv(p, hash_header=True)[0], ['chrom', 'start'])


class Coords(unittest.TestCase):
    def test_names(self):
        self.assertEqual(coords.seqname('sc', 4), 'chrIV')
        self.assertEqual(coords.seqname('sp', 3), 'III')
        self.assertEqual(coords.chrom_number('chrXVI'), 16)
        self.assertEqual(coords.chrom_number('II'), 2)

    def test_systematic_rounds_half_up(self):
        self.assertEqual(coords.systematic(1, 1000, 2000), 'I-2')   # midpoint 1.5 kb

    def test_bed_anchor_is_one_based(self):
        self.assertEqual(coords.bed_anchor(99, 100, 99, 'thickStart'), 100)
        self.assertEqual(coords.bed_anchor(99, 101, None, 'midpoint'), 100)


class SupportRule(unittest.TestCase):
    def test_tolerance_caps_half_width(self):
        self.assertEqual(support.tolerance(500, 1, 101), 550)
        self.assertEqual(support.tolerance(500, 1, 10001), 1000)
        self.assertEqual(support.tolerance(500, 1, 10001, cap_bp=2000), 2500)

    def test_nearest(self):
        calls = {'chrI': [(100, 'a'), (900, 'b')]}
        self.assertEqual(support.nearest(calls, 'chrI', 600), (300, 900, 'b'))
        self.assertIsNone(support.nearest(calls, 'chrII', 600))

    def test_site_may_carry_its_own_imprecision_cap(self):
        d = dataset('ds', window=100)
        calls = {'ds': {'chrI': [(5000, 'c')]}}
        wide = site('S', 1, 6001)                     # midpoint 3001, 1999 bp away
        self.assertFalse(support.assess(wide, [d], calls)['ds'][0])
        wide['imprecision_cap_bp'] = 3000
        self.assertTrue(support.assess(wide, [d], calls)['ds'][0])

    def test_one_call_one_site(self):
        m = [dict(dataset_id='d', accession='A', supported='yes', call='c', distance_bp='50', held_by=''),
             dict(dataset_id='d', accession='B', supported='yes', call='c', distance_bp='20', held_by='')]
        held = support.resolve_shared_calls(m)
        self.assertEqual(held['d'], 1)
        self.assertEqual((m[0]['supported'], m[0]['held_by']), ('no', 'B'))
        self.assertEqual(m[1]['supported'], 'yes')


class Ranks(unittest.TestCase):
    def test_competition_ranking_and_population(self):
        rows = [{'species': 'x', 'okseq_activity_oem': v, 'median_replication_time_composite_min': ''}
                for v in ('0.5', '0.9', '0.5', '')]
        header = ['okseq_activity_oem', 'median_replication_time_composite_min']
        ranks.apply_ranks(header, rows)
        self.assertEqual([r['okseq_activity_rank'] for r in rows], ['2', '1', '2', ''])
        self.assertEqual(rows[0]['okseq_activity_rank_of'], '3')


if __name__ == '__main__':
    unittest.main()

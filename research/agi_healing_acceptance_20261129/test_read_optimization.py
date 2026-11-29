import unittest,tempfile
from pathlib import Path
from read_optimization import BulkReadAdapter,evaluate
from adapter import FixtureProvider
class ReadOptimizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.r=evaluate()
    def test_equivalence(self): self.assertTrue(all(s['equivalent'] and s['commits_equal'] for s in self.r['scenarios']))
    def test_read_reduction(self): self.assertEqual([(s['baseline_reads'],s['candidate_reads']) for s in self.r['scenarios']],[(110,2)]*3)
    def test_crash_durability(self): self.assertEqual([(s['baseline_durable'],s['candidate_durable']) for s in self.r['crashes']],[(1,1),(27,27),(54,54)]); self.assertTrue(all(s['equivalent'] for s in self.r['crashes']))
    def test_no_promotion(self): self.assertEqual(self.r['status'],'review_required'); self.assertFalse(self.r['automatic_changes'])
    def test_key_isolation_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            a=BulkReadAdapter(Path(d)/'db',FixtureProvider())
            try:
                k=('AGI-01','synthetic_review'); a.run('first',[k]); self.assertEqual(a.run('second',[k])['results'][k],'verified_fixture'); self.assertEqual(a.run('first',[k])['results'][k],'reused')
                with self.assertRaises(ValueError): a.run('first',[k,k])
                with self.assertRaises(PermissionError): a.run('first',[('AGI-01','other')])
            finally: a.close()

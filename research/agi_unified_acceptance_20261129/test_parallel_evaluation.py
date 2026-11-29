import tempfile
import unittest
from pathlib import Path
from parallel_evaluation import run, evaluate
class ParallelTests(unittest.TestCase):
    def test_evaluation(self):
        self.assertEqual(evaluate()['status'],'review_required')
    def test_bound(self):
        with self.assertRaises(ValueError): run(':memory:',55)
    def test_no_duplicate_replay(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'db'; run(p,4); r=run(p,8)
            self.assertEqual((r['calls'],r['reused']),(0,55))
    def test_failed_roles_only(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'db'; r=run(p,8,('AGI-01',)); self.assertEqual(len(r['rows']),54)
            self.assertEqual(run(p,8)['calls'],1)
    def test_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            r=run(Path(d)/'db',8); self.assertEqual(r['integrity'],'ok'); self.assertEqual(r['unique_calls'],55)

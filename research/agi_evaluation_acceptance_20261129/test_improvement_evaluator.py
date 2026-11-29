import tempfile, unittest
from improvement_evaluator import evaluate, EvaluationGateway, BatchAdapter
from adapter import FixtureProvider

class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.g=EvaluationGateway(self.tmp.name); self.token='fixture-reader'
    def recover(self):
        self.assertEqual(self.g.submit(self.token,'a','Show me my upcoming appointments.'),'queued')
        self.assertEqual(self.g.work('a',inject_failure=True),'recoverable')
        self.assertEqual(self.g.work('a'),'fixture_verified')
    def test_measured_comparison(self):
        r=evaluate(); self.assertEqual(r['status'],'review_required'); self.assertFalse(r['automatic_changes'])
        self.assertEqual(len(r['scenarios']),3)
        for case in r['scenarios']:
            self.assertTrue(case['equivalent_fixture_results']); self.assertEqual(case['roles'],55)
            self.assertEqual(case['baseline_commits'],55); self.assertLess(case['candidate_commits'],55)
    def test_requires_retry_evidence(self):
        with self.assertRaises(PermissionError): self.g.evaluate_improvement(self.token)
    def test_persist_and_deduplicate(self):
        self.recover(); r=self.g.evaluate_improvement(self.token)
        self.g=EvaluationGateway(self.tmp.name); self.assertEqual(r,self.g.evaluate_improvement(self.token))
        with self.g.tx() as db: self.assertEqual(db.execute('SELECT count(*) FROM improvement_evidence').fetchone()[0],1)
    def test_owner_isolation(self):
        self.recover(); self.g.evaluate_improvement(self.token)
        with self.assertRaises(PermissionError): self.g.evaluate_improvement('fixture-other')
    def test_stop(self):
        self.recover(); self.g.stop('fixture-admin')
        with self.assertRaises(PermissionError): self.g.evaluate_improvement(self.token)
    def test_invalid_assignment(self):
        from pathlib import Path
        a=BatchAdapter(Path(self.tmp.name)/'invalid.db',FixtureProvider())
        try:
            with self.assertRaises(PermissionError): a.run('x',[('AGI-99','synthetic_evaluation')])
        finally: a.close()
    def test_no_strategy_promotion(self):
        self.recover(); r=self.g.evaluate_improvement(self.token)
        self.assertFalse(r['automatic_changes']); self.assertIn('crash durability',r['limitations'][0]); self.assertEqual(self.g.learning_report(self.token)['automatic_changes'],False)

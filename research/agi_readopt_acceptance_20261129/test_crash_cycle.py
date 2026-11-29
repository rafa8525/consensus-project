import tempfile, unittest
from crash_cycle import CycleGateway, evaluate_crashes
class CrashCycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.receipt=evaluate_crashes()
    def test_reject_batch(self): self.assertEqual(self.receipt['status'],'rejected')
    def test_durable_counts(self): self.assertEqual([(s['baseline_durable'],s['candidate_durable']) for s in self.receipt['scenarios']],[(1,0),(27,0),(54,0)])
    def test_recovery(self): self.assertTrue(all(s['integrity_ok'] and s['equivalent_recovered_results'] for s in self.receipt['scenarios']))
    def test_no_promotion(self): self.assertFalse(self.receipt['automatic_changes'])
    def test_owner_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            g=CycleGateway(tmp)
            with self.assertRaises(PermissionError): g.improvement_cycle('fixture-reader')
            self.assertEqual(g.submit('fixture-reader','cycle','Show me my upcoming appointments.'),'queued')
            self.assertEqual(g.work('cycle',inject_failure=True),'recoverable')
            self.assertEqual(g.work('cycle'),'fixture_verified')
            r=g.improvement_cycle('fixture-reader')
            self.assertEqual(r['status'],'rejected')
            g=CycleGateway(tmp)
            self.assertEqual(g.improvement_cycle('fixture-reader'),r)
            with self.assertRaises(PermissionError): g.improvement_cycle('fixture-other')
            g.stop('fixture-admin')
            with self.assertRaises(PermissionError): g.improvement_cycle('fixture-reader')

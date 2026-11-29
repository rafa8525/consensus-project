import tempfile, unittest
from unittest.mock import patch
from recursive_gateway import RecursiveGateway, RecursiveSDKGateway
PROMPT='Show me my upcoming appointments.'
class RecursiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.g=RecursiveGateway(self.tmp.name)
    def recover(self,key='job'):
        self.assertEqual(self.g.submit('fixture-reader',key,PROMPT),'queued')
        self.assertEqual(self.g.work(key,inject_failure=True),'recoverable')
        self.assertEqual(self.g.work(key),'fixture_verified')
    def test_real_cycle(self):
        self.recover(); r=RecursiveGateway(self.tmp.name).improvement_report('fixture-reader'); self.assertEqual(r['state'],'evaluated'); self.assertEqual(r['receipt']['decision'],{'batch':'rejected','read':'review_required'}); self.assertFalse(r['receipt']['automatic_changes']); self.assertIsNone(self.g.improvement_report('fixture-other'))
    def test_clean_not_triggered(self):
        self.g.submit('fixture-reader','clean',PROMPT)
        with patch('recursive_gateway.experiment') as f:
            self.assertEqual(self.g.work('clean'),'fixture_verified'); f.assert_not_called()
        self.assertIsNone(self.g.improvement_report('fixture-reader'))
    def test_dedup(self):
        with patch('recursive_gateway.experiment',return_value={'automatic_changes':False}) as f:
            self.recover(); self.recover('second'); self.assertEqual(f.call_count,1)
    def test_failure_preserves_task(self):
        with patch('recursive_gateway.experiment',side_effect=RuntimeError): self.recover()
        self.assertEqual(self.g.improvement_report('fixture-reader')['state'],'failed')
        self.assertEqual(self.g.status('fixture-reader','job')['state'],'fixture_verified')
    def test_stop_discard(self):
        def stop(): self.g.stop('fixture-admin'); return {'automatic_changes':False}
        with patch('recursive_gateway.experiment',side_effect=stop): self.recover()
        self.assertEqual(self.g.improvement_report('fixture-reader')['state'],'stopped'); self.assertIsNone(self.g.improvement_report('fixture-reader')['receipt'])
    def test_sdk_missing(self):
        self.g=RecursiveSDKGateway(self.tmp.name); self.g.submit('fixture-reader','job',PROMPT)
        with patch('unified_gateway.sdk_evidence',side_effect=ImportError),patch('recursive_gateway.experiment') as f:
            self.assertEqual(self.g.work('job'),'recoverable'); self.assertEqual(self.g.work('job'),'failed'); f.assert_not_called()

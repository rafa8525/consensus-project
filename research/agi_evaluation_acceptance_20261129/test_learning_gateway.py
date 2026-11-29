import tempfile, unittest
from learning_gateway import LearningGateway

class LearningTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.g=LearningGateway(self.tmp.name)
        self.token='fixture-reader'; self.goal='Show me my upcoming appointments.'
    def submit(self,key='a'):
        self.assertEqual(self.g.submit(self.token,key,self.goal),'queued')
    def test_persist_and_deduplicate(self):
        self.submit(); self.assertEqual(self.g.work('a'),'fixture_verified')
        self.g=LearningGateway(self.tmp.name)
        self.g.refresh(); self.g.refresh()
        self.assertEqual(self.g.learning_report(self.token)['goals']['track appointments']['completed'],1)
    def test_recovery(self):
        self.submit(); self.assertEqual(self.g.work('a',inject_failure=True),'recoverable')
        self.assertEqual(self.g.learning_report(self.token)['goals'],{})
        self.assertEqual(self.g.work('a'),'fixture_verified')
        r=self.g.learning_report(self.token); self.assertEqual(r['goals']['track appointments']['retries'],1)
        self.assertEqual(r['proposals'][0]['status'],'review_required'); self.assertFalse(r['automatic_changes'])
    def test_owner_scope(self):
        self.submit(); self.g.work('a'); self.assertEqual(self.g.learning_report('fixture-other')['goals'],{})
    def test_denied_not_learned(self):
        self.assertEqual(self.g.submit(self.token,'x','Pay my bills.'),'denied'); self.assertEqual(self.g.learning_report(self.token)['goals'],{})
    def test_stop(self):
        self.submit(); self.g.stop('fixture-admin'); self.assertEqual(self.g.learning_report(self.token)['goals']['track appointments']['stopped'],1)
    def test_failed(self):
        self.submit(); self.g.work('a',inject_failure=True); self.assertEqual(self.g.work('a',inject_failure=True),'failed'); self.assertEqual(self.g.learning_report(self.token)['goals']['track appointments']['failed'],1)

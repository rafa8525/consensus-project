import tempfile, unittest, json
from unittest.mock import patch
from unified_gateway import UnifiedGateway, UnifiedSDKGateway
from transport import Transport

PROMPT='Review my upcoming appointments, check which bills need attention, and give me a morning briefing.'
class UnifiedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.g=UnifiedGateway(self.tmp.name)
    def submit(self,key='job',prompt=PROMPT,actor='fixture-reader'):
        return self.g.submit(actor,key,prompt)
    def test_single_prompt(self):
        t=Transport(self.g)
        self.assertEqual(t.request('POST','/tasks','Bearer fixture-reader',json.dumps({'id':'job','objective':PROMPT}).encode())[0],200)
        self.assertEqual(self.g.work('job'),'fixture_verified')
        r=t.request('GET','/tasks/job','Bearer fixture-reader')[2]['result']
        self.assertEqual(r['plan'],['appointment','bill','briefing']); self.assertEqual(r['parallel']['calls'],55)
        self.assertEqual(r['collaboration']['messages'],110); self.assertFalse(r['live_complete']); self.assertFalse(r['automatic_changes'])
        self.assertFalse(r['underlying_obligations_confirmed'])
    def test_recovery_and_learning(self):
        self.submit(); self.assertEqual(self.g.work('job',inject_failure=True),'recoverable')
        self.g=UnifiedGateway(self.tmp.name); self.assertEqual(self.g.work('job'),'fixture_verified')
        r=self.g.status('fixture-reader','job')['result']; self.assertEqual(r['reused'],54); self.assertEqual(r['parallel']['calls'],1)
        self.assertEqual(self.g.learning_report('fixture-reader')['proposals'][0]['status'],'review_required')
        self.assertEqual(self.g.learning_report('fixture-other')['goals'],{})
    def test_message_replay_after_interruption(self):
        self.submit()
        with patch('unified_gateway.Planner.run',side_effect=RuntimeError('interrupted')):
            self.assertEqual(self.g.work('job'),'recoverable')
        self.g=UnifiedGateway(self.tmp.name); self.assertEqual(self.g.work('job'),'fixture_verified')
        r=self.g.status('fixture-reader','job')['result']; self.assertEqual(r['reused'],55); self.assertEqual(r['collaboration']['new_messages'],0)
    def test_denial(self):
        self.assertEqual(self.submit(prompt='pay my bills'),'denied'); self.assertEqual(self.submit(actor='fixture-other'),'denied')
        self.assertEqual(self.g.work('job'),'not_claimed')
    def test_stop(self):
        self.submit(); self.g.stop('fixture-admin'); self.assertEqual(self.g.work('job'),'stopped')
    def test_sdk_fail_closed(self):
        g=UnifiedSDKGateway(self.tmp.name); g.submit('fixture-reader','sdk',PROMPT)
        with patch('unified_gateway.sdk_evidence',side_effect=ImportError('missing')):
            self.assertEqual(g.work('sdk'),'recoverable'); self.assertEqual(g.work('sdk'),'failed')
        self.assertIsNone(g.status('fixture-reader','sdk')['result'])

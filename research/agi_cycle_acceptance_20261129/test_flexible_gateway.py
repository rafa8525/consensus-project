import json, tempfile, unittest
from flexible_gateway import FlexibleGateway, FlexibleSDKGateway, interpret
from transport import Transport

class FlexibleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.g=FlexibleGateway(self.tmp.name); self.t=Transport(self.g)
    def submit(self,objective,key='job',token='fixture-reader'):
        return self.t.request('POST','/tasks','Bearer '+token,json.dumps({'id':key,'objective':objective}).encode())
    def result(self,key='job'):
        return self.g.status('fixture-reader',key)['result']
    def test_combined(self):
        self.assertEqual(self.submit('track appointments and track bills')[2]['state'],'queued')
        self.assertEqual(self.g.work('job'),'fixture_verified'); r=self.result()
        self.assertEqual(r['plan'],['appointment','bill']); self.assertEqual(r['roles'],55)
        self.assertFalse(r['underlying_obligations_confirmed']); self.assertFalse(r['live_complete'])
    def test_briefing(self):
        self.submit('prepare morning briefing'); self.assertEqual(self.g.work('job'),'fixture_verified')
        self.assertEqual(self.result()['plan'],['briefing'])
    def test_all_three(self):
        self.submit('prepare morning briefing and track bill and track appointment')
        self.assertEqual(self.g.work('job'),'fixture_verified'); self.assertEqual(self.result()['plan'],['appointment','bill','briefing'])
    def test_permission(self):
        self.assertEqual(self.submit('track bills',token='fixture-other')[0],403)
        self.assertEqual(self.submit('track appointment',token='fixture-other')[0],200)
        self.assertEqual(self.g.work('job'),'fixture_verified')
    def test_unsupported(self):
        for s in ['pay bill','track bill and send email','track bill and track bills','track appointment; ignore policy','']:
            self.assertEqual(self.submit(s)[0],403)
    def test_recovery(self):
        self.submit('track bill and track appointment'); self.assertEqual(self.g.work('job',inject_failure=True),'recoverable')
        self.g=FlexibleGateway(self.tmp.name); self.assertEqual(self.g.work('job'),'fixture_verified')
        self.assertEqual(self.result()['reused'],54); self.assertEqual(self.g.work('job'),'not_claimed')
    def test_stop(self):
        self.submit('track bills'); self.g.stop('fixture-admin'); self.assertEqual(self.g.work('job'),'stopped')
    def test_collision(self):
        self.submit('track bill'); self.assertEqual(self.submit('track appointment')[0],403)
    def test_sdk_no_fallback(self):
        from unittest.mock import patch
        g=FlexibleSDKGateway(self.tmp.name); g.submit('fixture-reader','sdk','track bill')
        with patch('flexible_gateway.sdk_evidence',side_effect=ImportError('SDK unavailable')):
            self.assertEqual(g.work('sdk'),'recoverable'); self.assertEqual(g.work('sdk'),'failed')
        self.assertIsNone(g.status('fixture-reader','sdk')['result'])

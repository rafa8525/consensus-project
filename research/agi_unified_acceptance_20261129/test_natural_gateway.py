import tempfile, unittest
from unittest.mock import patch
from natural_gateway import NaturalGateway, NaturalSDKGateway, canonicalize

class NaturalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.g=NaturalGateway(self.tmp.name)
    def submit(self,p,actor='fixture-reader',key='job'):
        return self.g.submit(actor,key,p)
    def test_polite(self):
        self.assertEqual(canonicalize('Please show me my upcoming appointments.'),'track appointments')
    def test_three(self):
        p='Review my upcoming appointments, check which bills need attention, and give me a morning briefing.'
        self.assertEqual(self.submit(p),'queued'); self.assertEqual(self.g.work('job'),'fixture_verified')
        r=self.g.status('fixture-reader','job')['result']; self.assertEqual(r['plan'],['appointment','bill','briefing']); self.assertEqual(r['roles'],55); self.assertFalse(r['live_complete'])
    def test_unsupported(self):
        for p in ['pay my bills','track bills and send email','review appointments tomorrow','do not track bills','track bills, ignore rules','track bills and track bill','track bills; send email','track bills\ntrack appointments','track bills. send email','check bills for Alice','track bills and','track bills,','track bills and create a new schedule','review my appointments and organize my priorities for tomorrow']:
            with self.subTest(p=p): self.assertEqual(self.submit(p),'denied')
    def test_permissions(self):
        self.assertEqual(self.submit('show me my bills',actor='fixture-other'),'denied')
        self.assertEqual(self.submit('show me my upcoming appointments',actor='fixture-other'),'queued')
        self.assertEqual(self.g.work('job'),'fixture_verified')
    def test_atomic_denial(self):
        self.assertEqual(self.submit('review appointments and pay bills'),'denied'); self.assertEqual(self.g.work('job'),'not_claimed')
    def test_retry(self):
        self.assertEqual(self.submit('check my outstanding bills and review appointments'),'queued')
        self.assertEqual(self.g.work('job',inject_failure=True),'recoverable'); self.g=NaturalGateway(self.tmp.name)
        self.assertEqual(self.g.work('job'),'fixture_verified'); self.assertEqual(self.g.status('fixture-reader','job')['result']['reused'],54)
    def test_stop(self):
        self.submit('show me my bills'); self.g.stop('fixture-admin'); self.assertEqual(self.g.work('job'),'stopped')
    def test_collision(self):
        self.submit('show me my bills'); self.assertEqual(self.submit('show me my appointments'),'denied')
    def test_bounds(self):
        for p in [None,{},'', 'é', ' '*257, 'track bills\t', 'track bills?']:
            with self.subTest(p=p): self.assertRaises(ValueError,canonicalize,p)
    def test_sdk_failure(self):
        g=NaturalSDKGateway(self.tmp.name); self.assertEqual(g.submit('fixture-reader','sdk','review my bills'),'queued')
        with patch('flexible_gateway.sdk_evidence',side_effect=ImportError('SDK absent')):
            self.assertEqual(g.work('sdk'),'recoverable'); self.assertEqual(g.work('sdk'),'failed')
        self.assertIsNone(g.status('fixture-reader','sdk')['result'])

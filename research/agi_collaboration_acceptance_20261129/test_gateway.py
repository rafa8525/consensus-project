import unittest,tempfile
from gateway import Gateway
P=dict(roadmap_present=True,bounded_policy_present=True,single_prompt_protocol_present=True)
class TestGateway(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.g=Gateway(self.tmp.name)
 def tearDown(self):self.g.close();self.tmp.cleanup()
 def test_restart(self):
  r=self.g.next();self.g.accept(r,P);self.g.close();self.g=Gateway(self.tmp.name);self.assertEqual(self.g.next()['operation'],'calendar');self.assertFalse(self.g.accept(r,P))
 def test_policy(self):
  with self.assertRaises(PermissionError):self.g.accept(self.g.next(),{})
 def test_raw(self):
  self.g.accept(self.g.next(),P)
  with self.assertRaises(ValueError):self.g.accept(self.g.next(),dict(count=1,more=False,body='private'))
 def test_incomplete(self):
  with self.assertRaises(RuntimeError):self.g.finish('2026-11-27T20:00:00-08:00')
 def test_unknown(self):
  with self.assertRaises(PermissionError):self.g.accept({'operation':'send_email'}, {})
 def test_complete(self):
  self.g.accept(self.g.next(),P)
  while self.g.next():self.g.accept(self.g.next(),dict(count=1,more=False))
  r=self.g.finish('2026-11-27T20:00:00-08:00');self.assertTrue(r['procedure_verified']);self.assertFalse(r['underlying_obligations_confirmed'])

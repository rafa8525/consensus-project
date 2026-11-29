import unittest,tempfile,threading
from unittest.mock import patch
from execution_gateway import Gateway,OBJECTIVE
class Hardening(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.g=Gateway(t.name)
 def test_non_ascii_auth(self):
  for token in ('é','🔒','\ud800',None,42,'x'*129):
   with self.subTest(token=repr(token)),self.assertRaises(PermissionError): self.g.authenticate(token)
 def test_stop_queued_status(self):
  self.g.submit('fixture-reader','a',OBJECTIVE); self.g.stop('fixture-admin'); self.assertEqual(self.g.status('fixture-reader','a')['state'],'stopped')
 def test_stop_recoverable_status(self):
  self.g.submit('fixture-reader','a',OBJECTIVE); self.g.work('a',inject_failure=True); self.g.stop('fixture-admin'); self.assertEqual(self.g.status('fixture-reader','a')['state'],'stopped')
 def test_reconcile_requires_confirmation(self):
  self.g.submit('fixture-reader','a',OBJECTIVE); self.g.work('a',abandon=True); self.assertEqual(self.g.reconcile('fixture-admin','a'),'exit_unverified'); self.assertEqual(self.g.status('fixture-reader','a')['state'],'running')
 def test_stop_during_execution(self):
  self.g.submit('fixture-reader','a',OBJECTIVE); entered=threading.Event(); release=threading.Event(); results=[]
  def fake(*a,**k):
   entered.set(); release.wait(3); return {'status':'fixture_procedure_verified','roles':55,'live_complete':False}
  with patch('execution_gateway.run',fake):
   t=threading.Thread(target=lambda:results.append(self.g.work('a')));t.start()
   try:
    self.assertTrue(entered.wait(3)); self.g.stop('fixture-admin')
   finally: release.set();t.join(4)
  self.assertEqual(results,['stopped']); self.assertIsNone(self.g.status('fixture-reader','a')['result'])

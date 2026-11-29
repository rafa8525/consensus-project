import unittest,tempfile,sqlite3
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from execution_gateway import Gateway,OBJECTIVE
class GatewayTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.g=Gateway(self.tmp.name)
 def submit(self,key='job'): return self.g.submit('fixture-reader',key,OBJECTIVE)
 def test_auth(self):
  with self.assertRaises(PermissionError): self.g.submit('bad','job',OBJECTIVE)
 def test_scope(self): self.assertEqual(self.g.submit('fixture-reader','job','send email'),'denied')
 def test_bad_id(self):
  with self.assertRaises(ValueError): self.submit('../escape')
 def test_owner(self):
  self.submit(); self.assertEqual(self.g.submit('fixture-other','job',OBJECTIVE),'denied')
  with self.assertRaises(PermissionError): self.g.status('fixture-other','job')
 def test_duplicate(self):
  self.submit(); self.submit(); self.assertEqual(self.g.work('job'),'fixture_verified'); self.assertEqual(self.g.work('job'),'not_claimed'); self.assertEqual(self.g.status('fixture-reader','job')['attempts'],1)
 def test_recovery(self):
  self.submit(); self.assertEqual(self.g.work('job',inject_failure=True),'recoverable'); g=Gateway(self.tmp.name); self.assertEqual(g.work('job'),'fixture_verified'); r=g.status('fixture-reader','job'); self.assertEqual(r['attempts'],2); self.assertEqual(r['result']['reused'],54); self.assertFalse(r['result']['live_complete'])
 def test_exhaustion(self):
  self.submit(); self.g.work('job',inject_failure=True); self.assertEqual(self.g.work('job',inject_failure=True),'failed'); self.assertEqual(self.g.work('job'),'not_claimed')
 def test_abandon(self):
  self.submit(); self.g.work('job',abandon=True); g=Gateway(self.tmp.name); self.assertEqual(g.work('job'),'not_claimed'); self.assertEqual(g.reconcile('fixture-admin','job',worker_exit_confirmed=True),'recoverable'); self.assertEqual(g.work('job'),'fixture_verified')
 def test_kill(self):
  self.submit(); self.g.stop('fixture-admin'); g=Gateway(self.tmp.name); self.assertEqual(g.work('job'),'stopped'); self.assertEqual(g.submit('fixture-reader','new',OBJECTIVE),'stopped')
 def test_admin(self):
  with self.assertRaises(PermissionError): self.g.stop('fixture-reader')
 def test_capacity(self):
  for i in range(10): self.assertEqual(self.submit(str(i)),'queued')
  self.assertEqual(self.submit('overflow'),'capacity')
 def test_concurrent(self):
  self.submit()
  with ThreadPoolExecutor(2) as e: r=list(e.map(lambda _:self.g.work('job'),range(2)))
  self.assertCountEqual(r,['fixture_verified','not_claimed'])
 def test_audit(self):
  self.submit(); self.g.work('job'); self.g.stop('fixture-admin')
  with closing(sqlite3.connect(self.g.path)) as db: self.assertEqual([r[0] for r in db.execute('SELECT event FROM audit ORDER BY seq')],['submitted','claimed','fixture_verified','stop'])
if __name__=='__main__': unittest.main()

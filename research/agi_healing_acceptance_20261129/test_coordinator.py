import gc,tempfile,unittest,warnings
from coordinator import Coordinator
NOW='2026-12-02T23:00:00+00:00'
PLAN={'objective':'track my appointment and bill','tools':['calendar','bills']}
class Test(unittest.TestCase):
 def setUp(self): self.tmp=tempfile.TemporaryDirectory()
 def tearDown(self): self.tmp.cleanup()
 def open(self,occ='test',plan=PLAN,allowed=('calendar','bills')): return Coordinator(self.tmp.name,occurrence=occ,plan=plan,allowed=allowed,mode='synthetic',now=NOW)
 def receipt(self,count=2,observed=NOW,more=False): return dict(count=count,more=more,observed=observed,mode='synthetic')
 def fill(self,c):
  while (r:=c.next()): c.accept(r,self.receipt())
 def test_host_plan_combined(self):
  with self.open() as c:
   self.fill(c); out=c.finish();self.assertTrue(out['procedure_verified']);self.assertFalse(out['full_objective_verified']);self.assertEqual(len(out['tasks']),3);self.assertTrue(all(t['state']=='done' for t in out['tasks']))
 def test_restart_and_transient_failure(self):
  with self.open() as c:
   r=c.next();c.accept(r,self.receipt()); r=c.next();c.fail(r)
  with self.open() as c:
   self.assertEqual(c.next(),r);c.accept(r,self.receipt());out=c.finish();self.assertEqual(out,c.finish())
 def test_stale(self):
  with self.open() as c:
   with self.assertRaises(ValueError):c.accept(c.next(),self.receipt(observed='2026-11-30T00:00:00+00:00'))
 def test_future(self):
  with self.open() as c:
   with self.assertRaises(ValueError):c.accept(c.next(),self.receipt(observed='2026-12-03T00:00:00+00:00'))
 def test_permission(self):
  with self.assertRaises(PermissionError):self.open(allowed=('calendar',))
  with self.assertRaises(PermissionError):self.open(plan={'objective':'pay bill','tools':['bills']})
 def test_occurrence_binding(self):
  with self.open('a') as a,self.open('b') as b:
   with self.assertRaises(PermissionError):b.accept(a.next(),self.receipt())
 def test_immutable(self):
  with self.open():pass
  with self.assertRaises(ValueError):self.open(plan={'objective':'track bill','tools':['bills']})
 def test_retry_bound(self):
  with self.open() as c:
   for _ in range(2):c.fail(c.next())
   with self.assertRaises(RuntimeError):c.next()
 def test_replay_conflict(self):
  with self.open() as c:
   r=c.next();c.accept(r,self.receipt());self.assertFalse(c.accept(r,self.receipt()))
   with self.assertRaises(ValueError):c.accept(r,self.receipt(3))
 def test_partial_results(self):
  with self.open() as c:
   c.accept(c.next(),self.receipt(more=True));c.accept(c.next(),self.receipt());self.assertTrue(c.finish()['pagination_pending']);self.assertFalse(c.finish()['full_objective_verified'])
 def test_incomplete(self):
  with self.open() as c:
   with self.assertRaises(RuntimeError):c.finish()
 def test_unknown_trusted_permission(self):
  with self.assertRaises(PermissionError):self.open(allowed=('calendar','bills','send_email'))
 def test_historical_snapshot(self):
  with self.open() as c:
   self.fill(c);out=c.finish();self.assertEqual(out['as_of'],NOW);self.assertTrue(out['historical_snapshot'])
 def test_false_provenance(self):
  with self.open() as c:
   r=self.receipt();r['mode']='host_attested'
   with self.assertRaises(ValueError):c.accept(c.next(),r)
if __name__=='__main__':
 with warnings.catch_warnings(record=True) as caught:
  warnings.simplefilter('always',ResourceWarning)
  result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Test));gc.collect()
  leaks=sum(issubclass(w.category,ResourceWarning) for w in caught);print('COORDINATOR_TESTS',result.testsRun,'FAILURES',len(result.failures),'ERRORS',len(result.errors),'RESOURCE_WARNINGS',leaks);raise SystemExit(0 if result.wasSuccessful() and not leaks else 1)

import tempfile, unittest, time
from orchestrator import Orchestrator
D='2026-12-01T12:00:00+00:00'
class TestOrchestrator(unittest.TestCase):
 def setUp(self): self.tmp=tempfile.TemporaryDirectory();self.o=Orchestrator(self.tmp.name)
 def tearDown(self):self.o.close();self.tmp.cleanup()
 def submit(self):return self.o.submit('track my appointment and bill',['calendar','bills'],'demo',D,{'calendar':[{'title':'Synthetic appointment'}],'bills':[{'amount':20}]},D)
 def test_end_to_end(self):
  r=self.o.run(self.submit());self.assertTrue(r['result']['procedure_verified']);self.assertFalse(r['result']['objectives_confirmed']);self.assertEqual(r['messages'],3)
 def test_restart_and_lease(self):
  j=self.submit(); c=self.o.claim(j,time.time()-60); self.o.close();self.o=Orchestrator(self.tmp.name);r=self.o.run(j);self.assertTrue(r['result']['procedure_verified']);self.assertFalse(self.o.complete(j,c,{},time.time()));self.assertEqual(r['messages'],4)
 def test_no_duplicate(self):
  j=self.submit();r=self.o.run(j);self.assertEqual(j,self.submit());self.assertEqual(r,self.o.run(j))
 def test_permission(self):
  with self.assertRaises(PermissionError):self.o.submit('pay bill',['bills'],'x',D,{},D)
  with self.assertRaises(PermissionError):self.o.submit('track bill',['calendar'],'x',D,{},D)
 def test_forged_evidence(self):
  with self.assertRaises(PermissionError):self.o.submit('track bill',['bills'],'x',D,{'payment_confirmation':True},D)
 def test_retry_cap(self):
  j=self.submit();self.o.claim(j,0);self.o.claim(j,31);r=self.o.run(j);self.assertIsNone(r['result']);self.assertTrue(any(t['state']=='failed' for t in r['tasks']))
if __name__=='__main__':unittest.main()

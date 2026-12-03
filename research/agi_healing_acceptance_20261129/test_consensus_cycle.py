import tempfile, unittest
from consensus_cycle import run_cycle, TransientReadError
NOW='2026-12-02T23:00:00+00:00'
PLAN={'objective':'track my appointment and bill','tools':['calendar','bills']}
def receipt(): return dict(count=2,more=False,observed=NOW,mode='synthetic')
class Tests(unittest.TestCase):
 def setUp(self): self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
 def run_job(self,readers,allowed=('calendar','bills')):return run_cycle(self.tmp.name,occurrence='test',plan=PLAN,allowed=allowed,now=NOW,readers=readers)
 def test_cycle_replay(self):
  a=self.run_job({'calendar':receipt,'bills':receipt});self.assertTrue(a['procedure_verified']);self.assertFalse(a['full_objective_verified']);self.assertEqual(len(a['tasks']),3);self.assertEqual(a,self.run_job({}))
 def test_recovery(self):
  calls=[]
  def transient():
   calls.append(1)
   if len(calls)==1:raise TransientReadError()
   return receipt()
  self.assertTrue(self.run_job({'calendar':transient,'bills':receipt})['procedure_verified']);self.assertEqual(len(calls),2)
 def test_denial(self):
  with self.assertRaises(PermissionError):self.run_job({},('calendar',))
 def test_exhaustion(self):
  def fail():raise TransientReadError()
  with self.assertRaises(RuntimeError):self.run_job({'calendar':fail})
 def test_missing_reader(self):
  with self.assertRaises(PermissionError):self.run_job({})
 def test_invalid_receipt(self):
  with self.assertRaises(ValueError):self.run_job({'calendar':lambda:dict(count=-1,more=False,observed=NOW,mode='synthetic')})
 def test_all_three_sources_retry_once(self):
  plan={'objective':'prepare morning briefing','tools':['calendar','bills','packages']}
  calls={k:0 for k in plan['tools']}
  def reader(k):
   def read():
    calls[k]+=1
    if calls[k]==1:raise TransientReadError()
    return receipt()
   return read
  out=run_cycle(self.tmp.name,occurrence='three',plan=plan,allowed=plan['tools'],now=NOW,readers={k:reader(k) for k in calls})
  self.assertTrue(out['procedure_verified']);self.assertEqual(list(calls.values()),[2,2,2])
if __name__=='__main__':unittest.main(verbosity=2)

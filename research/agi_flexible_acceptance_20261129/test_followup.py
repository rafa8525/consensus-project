import tempfile, unittest
from followup import Followup
T='2026-11-27T12:00:00+00:00'; U='2026-11-27T13:00:00+00:00'
def snapshot(t,state='open'):
 return {'mode':'synthetic','sources':{s:{'observed':t,'items':[{'id':s+'-1','state':state}]} for s in ('calendar','bills','packages')}}
class TestFollowup(unittest.TestCase):
 def setUp(self): self.tmp=tempfile.TemporaryDirectory(); self.f=Followup(self.tmp.name)
 def tearDown(self): self.f.close(); self.tmp.cleanup()
 def test_restart_changed(self):
  a=self.f.run(snapshot(T),T); self.assertTrue(a['procedure_verified']); self.assertEqual(len(a['notices']),3)
  self.f.close();self.f=Followup(self.tmp.name); b=self.f.run(snapshot(U,'reported_complete'),U); self.assertEqual(len(b['notices']),3);self.assertFalse(b['real_world_completion_verified'])
 def test_no_duplicate(self):
  self.f.run(snapshot(T),T);self.assertEqual(self.f.run(snapshot(U),U)['notices'],[])
 def test_replay(self):
  s=snapshot(T);self.assertEqual(self.f.run(s,T),self.f.run(s,T))
 def test_missing(self):
  s=snapshot(T);del s['sources']['bills'];r=self.f.run(s,T);self.assertFalse(r['procedure_verified']);self.assertIn({'source':'bills','state':'unavailable'},r['findings'])
 def test_stale(self):
  r=self.f.run(snapshot(T),'2026-11-29T12:00:00+00:00');self.assertFalse(r['procedure_verified']);self.assertEqual(r['notices'],[])
 def test_old(self):
  self.f.run(snapshot(U,'reported_complete'),U);r=self.f.run(snapshot(T),U);self.assertEqual(r['notices'],[]);self.assertTrue(any(x['state']=='conflicting_or_older_evidence' for x in r['findings']))
 def test_live_denial(self):
  s=snapshot(T);s['mode']='live';self.assertRaises(PermissionError,self.f.run,s,T)
 def test_injected_confirmation(self):
  s=snapshot(T);s['sources']['bills']['items'][0]['state']='confirmed';self.assertRaises(ValueError,self.f.run,s,T)

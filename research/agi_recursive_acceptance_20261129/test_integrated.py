import unittest,tempfile,copy
from integrated import run,FIXTURES
class IntegratedTests(unittest.TestCase):
 def test_recovery(self):
  with tempfile.TemporaryDirectory() as p:
   self.assertEqual(run(p,failures=['AGI-25'])['status'],'incomplete')
   r=run(p);self.assertEqual(r['reused'],54);self.assertEqual(r['roles'],55);self.assertEqual(r['status'],'fixture_procedure_verified');self.assertFalse(r['live_complete']);self.assertFalse(r['underlying_obligations_confirmed']);self.assertEqual(r['sources']['bills']['query_matches'],1)
 def test_pagination(self):
  f=copy.deepcopy(FIXTURES);f['bills']['nextPageToken']='synthetic'
  with tempfile.TemporaryDirectory() as p:self.assertEqual(run(p,fixtures=f)['status'],'incomplete')
 def test_unsupported(self):
  with tempfile.TemporaryDirectory() as p:
   with self.assertRaises(PermissionError):run(p,'send email')
 def test_policy(self):
  f=copy.deepcopy(FIXTURES);f['policy']['results']=[]
  with tempfile.TemporaryDirectory() as p:
   with self.assertRaises(PermissionError):run(p,fixtures=f)
 def test_repeat(self):
  with tempfile.TemporaryDirectory() as p:
   run(p);r=run(p);self.assertEqual(r['reused'],55);self.assertEqual(r['source_reads'],[])

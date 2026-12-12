import json, unittest, tempfile
from pathlib import Path
from contextlib import closing
from adapter import ROLES, ALLOWED, Adapter, FixtureProvider
from role_gate import check

data=json.loads(Path(__file__).with_name("registry.json").read_text())["agents"]
ids=list(ROLES)
action='synthetic_plan'

def run(path, job, roster, a=action, fail=()):
    with closing(Adapter(path, FixtureProvider(fail))) as client:
        return client.run(job, [(r,a) for r in roster])

class GateTests(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(len(data),55)
        self.assertEqual([(r['id'],r['name']) for r in data],[(r,p.name) for r,p in ROLES.items()])
        self.assertTrue(all(r['source_purpose'] and r['runtime_binding'] is None and r['production_enabled'] is False for r in data))
    def test_teams(self):
        for n in (1,5,15,55):
            team=ids[:n]
            for a in sorted(ALLOWED):
                with self.subTest(n=n,a=a), tempfile.TemporaryDirectory() as d:
                    path=Path(d)/'teams.db'
                    failed=run(path,'case',team,a,team[:1])
                    with self.assertRaises(ValueError): check(team,a,failed)
                    retry=check(team,a,run(path,'case',team,a))
                    self.assertEqual((retry['fresh'],retry['reused']),(1,n-1))
                    self.assertEqual(check(team,a,run(path,'case',team,a))['reused'],n)
    def test_false_coverage(self):
        small=run(':memory:','case',ids[:1])
        self.assertTrue(small['fixture_complete'])
        with self.assertRaises(ValueError): check(ids,action,small)
        with self.assertRaises(ValueError): check(ids[:1],action,dict(small,live_complete=True))
        with self.assertRaises(ValueError): check(ids[:1]*2,action,small)
        with self.assertRaises(PermissionError): run(':memory:','case',ids,'write')
        with self.assertRaises(PermissionError): run(':memory:','case',['unknown'])

def individual(r):
    def test(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'role.db'
            for a in sorted(ALLOWED):
                failed=run(path,'case',[r],a,[r])
                self.assertEqual(failed['results'][(r,a)],'incomplete')
                self.assertEqual(check([r],a,run(path,'case',[r],a))['fresh'],1)
                self.assertEqual(check([r],a,run(path,'case',[r],a))['reused'],1)
    return test

for r in ids:
    setattr(GateTests,'test_'+r.replace('-','_'),individual(r))
if __name__=='__main__': unittest.main(verbosity=2)

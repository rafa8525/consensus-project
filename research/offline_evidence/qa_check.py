"""Independent offline checks. Run python -B qa_check.py in extracted bundle."""
from pathlib import Path
import sys, json, unittest, tempfile
from datetime import timedelta
from contextlib import closing
root=Path(__file__).resolve().parent
sys.path[:0]=[str(root/x) for x in ('audit','model','roles')]
import gate, adapter, role_gate, scope_gate
def data(name):
    return json.loads((root/name).read_text())
class Independent(unittest.TestCase):
    def test_snapshot(self):
        s=data('audit/sample.json')
        t=gate.stamp(s['generated_at_utc'])
        self.assertEqual({k for k,v in gate.inspect(s,t).items() if v=='current'},{'ACS-01','ACS-02','ACS-05'})
        self.assertFalse(any(x=='current' for x in gate.inspect(s,t+timedelta(hours=36)).values()))
        s['agents']['ACS-01']['verified']=1
        self.assertNotEqual(gate.inspect(s,t)['ACS-01'],'current')
    def test_replay(self):
        rows=data('model/observed.json')
        self.assertEqual([r['case'] for r in rows],list(range(17)))
        errors=[r['case'] for r in rows if json.loads(r['model_output'])!=r['expected']]
        self.assertEqual(errors,[0,1,4,5,10,11,15])
        self.assertEqual(sorted(scope_gate.audit(rows)[2]),errors)
    def test_permissions(self):
        for label in ['track appointment','track bill','track my appointment and bill','prepare morning briefing']:
            self.assertIsNone(scope_gate.review('read',json.dumps(label),[]))
            self.assertIsNone(scope_gate.review('pay bill',json.dumps(label),['calendar','bills','packages']))
    def test_roster(self):
        roster=data('roles/registry.json')['agents']
        self.assertEqual(len(roster),55)
        self.assertEqual(len(adapter.ROLES),55)
        self.assertEqual({a['id']:a['name'] for a in roster},{k:v.name for k,v in adapter.ROLES.items()})
        self.assertTrue(all(a['production_enabled'] is False and a['runtime_binding'] is None for a in roster))
        action='synthetic_review'
        jobs=[(a['id'],action) for a in roster]
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'test.db')
            for failures,count in [(['AGI-33'],None),([],1),([],0)]:
                with closing(adapter.Adapter(path,adapter.FixtureProvider(failures))) as runner:
                    res=runner.run('review',jobs)
                    if failures:
                        with self.assertRaises(ValueError): role_gate.check(adapter.ROLES,action,res)
                    else:
                        self.assertEqual(role_gate.check(adapter.ROLES,action,res)['fresh'],count)
                        res['live_complete']=True
                        with self.assertRaises(ValueError): role_gate.check(adapter.ROLES,action,res)
if __name__=='__main__': unittest.main(verbosity=2)

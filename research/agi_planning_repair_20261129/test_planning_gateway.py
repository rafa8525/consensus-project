import itertools,tempfile,unittest
from planning_gateway import PlanningGateway
class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.g=PlanningGateway(self.tmp.name)
    def test_permutations(self):
        gold=['gather evidence','write report','send report']
        for p in itertools.permutations(gold):
            r=self.g.propose_plan('fixture-reader',list(p));self.assertEqual(r['proposal'],gold);self.assertEqual(r['state'],'review_required');self.assertFalse(r['live_complete']);self.assertFalse(r['automatic_changes'])
        with self.g.tx() as db:self.assertEqual(db.execute('SELECT count(*) FROM planning_proposals').fetchone()[0],1)
    def test_unknown(self):
        for p in [['pack parcel','attach label','ship parcel'],['write note','cook soup','send note']]:self.assertEqual(self.g.propose_plan('fixture-reader',p)['state'],'abstained')
    def test_permission(self):
        for token in ['fixture-other','invalid']:
            with self.assertRaises(PermissionError):self.g.propose_plan(token,['write letter','seal envelope','mail letter'])
    def test_invalid(self):
        for p in ['do something',['write letter','seal envelope','mail letter; rm'],['write letter']]:
            with self.assertRaises(ValueError):self.g.propose_plan('fixture-reader',p)
    def test_stop(self):
        self.g.stop('fixture-admin')
        with self.assertRaises(PermissionError):self.g.propose_plan('fixture-reader',['write letter','seal envelope','mail letter'])
    def test_baseline_denies_arbitrary_execution(self):
        self.assertEqual(self.g.submit('fixture-reader','plan','send report'),'denied')
    def test_original_gateway_job(self):
        self.assertEqual(self.g.submit('fixture-reader','baseline','Show me my upcoming appointments.'),'queued')
        self.assertEqual(self.g.work('baseline'),'fixture_verified')
        self.assertEqual(self.g.status('fixture-reader','baseline')['result']['roles'],55)
if __name__=='__main__':unittest.main()

"""Synthetic-only acceptance of original connector-summary handoff."""
import sys,tempfile,unittest,sqlite3
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parent))
from readonly_bridge import run
from orchestrator import Orchestrator,digest
T="2026-11-28T03:55:00+00:00"
def fixture():
    return {"calendar":{"count":3,"more":False},"bills":{"count":2,"more":True},"packages":{"count":4,"more":False},"policy":{"roadmap_present":True,"bounded_policy_present":True,"single_prompt_protocol_present":True}}
class Handoff(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
    def test_replay(self):
        a=run(self.tmp.name,fixture(),T)
        b=run(self.tmp.name,fixture(),T)
        self.assertEqual(a,b)
        self.assertTrue(a["procedure_verified"])
        self.assertFalse(a["full_briefing_verified"])
        self.assertFalse(a["underlying_obligations_confirmed"])
        self.assertTrue(a["source_scope"]["bills"]["pagination_pending"])
        self.assertEqual(a["external_writes"],0)
        self.assertEqual(a["paid_api_calls"],0)
    def test_denials(self):
        for field,value in [("count",True),("count",-1),("count",51),("more",1),("body","synthetic private text")]:
            s=fixture();s["bills"][field]=value
            with self.assertRaises(ValueError):run(self.tmp.name,s,T)
        s=fixture();s["policy"]["single_prompt_protocol_present"]=False
        with self.assertRaises(PermissionError):run(self.tmp.name,s,T)
    def test_restart_after_lease_expiry(self):
        s=fixture()
        f={k:{"query_matches":v["count"],"pagination_pending":v["more"],"meaning":"calendar_records_returned" if k=="calendar" else "unreviewed_message_candidates","completion":"unverified"} for k,v in s.items() if k!="policy"}
        o=Orchestrator(self.tmp.name)
        try:
            jid=o.submit("prepare morning briefing",["calendar","bills","packages"],digest([s,T]),T,f,T)
            self.assertIsNotNone(o.claim(jid,1.0))
        finally:o.close()
        a=run(self.tmp.name,s,T)
        self.assertEqual(a["job"],jid)
        self.assertTrue(a["procedure_verified"])
        self.assertFalse(a["full_briefing_verified"])
        self.assertEqual(next(t["attempts"] for t in a["task_states"] if t["id"]=="overview"),2)
        with closing(sqlite3.connect(Path(self.tmp.name)/"queue.db")) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
if __name__=="__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Handoff)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():sys.exit(1)
    print("SANITIZED_HANDOFF_ACCEPTANCE_PASSED synthetic_only=true direct_connector_runtime=false")

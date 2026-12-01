"""Bounded host-to-gateway pull protocol, synthetic provider responses only."""
import sys,tempfile,unittest
from pathlib import Path
from datetime import date
sys.path.insert(0,str(Path(__file__).resolve().parent))
from gateway import Gateway,OPS
from standalone import compile_read,sanitize,run_fixture,FixtureTransport
T="2026-11-28T03:55:00+00:00"
DAY=date(2026,11,27)
def fixtures():
    return {"policy":{"has_more":False,"results":[{"type":"paragraph","has_children":False,"paragraph":{"rich_text":[{"plain_text":"OpenClaw functional parity. No additional spending, new schedules, production changes or independent agent activation. Single-prompt operating protocol"}]}}]},"calendar":{"items":[{"status":"confirmed","summary":"synthetic private event"},{"status":"cancelled"}]},"bills":{"messages":[{"id":"synthetic-bill"}],"nextPageToken":"fixture-next"},"packages":{"messages":[]}}
class PullAcceptance(unittest.TestCase):
    def test_restart_and_minimization(self):
        f=fixtures()
        with tempfile.TemporaryDirectory() as d:
            g=Gateway(d)
            try:
                req=g.next();self.assertEqual(req["operation"],"policy")
                self.assertTrue(g.accept(req,sanitize("policy",f["policy"])))
                self.assertFalse(g.accept(req,sanitize("policy",f["policy"])))
                req=g.next();self.assertEqual(req["operation"],"calendar")
                self.assertTrue(g.accept(req,sanitize("calendar",f["calendar"])))
                self.assertNotIn("private event",str(g.db.execute("SELECT receipt FROM requests").fetchall()))
                with self.assertRaises(RuntimeError):g.finish(T)
            finally:g.close()
            transport=FixtureTransport(f)
            result=run_fixture(d,DAY,T,transport)
            self.assertEqual(transport.calls,["bills","packages"])
            self.assertTrue(result["procedure_verified"])
            self.assertFalse(result["full_briefing_verified"])
            self.assertFalse(result["underlying_obligations_confirmed"])
            self.assertTrue(result["source_scope"]["bills"]["pagination_pending"])
            self.assertEqual(result["source_scope"]["calendar"]["query_matches"],1)
            self.assertEqual(result["external_writes"],0)
            second=FixtureTransport(f)
            self.assertEqual(result,run_fixture(d,DAY,T,second))
            self.assertEqual(second.calls,[])
    def test_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(PermissionError):run_fixture(d,DAY,T,object())
            g=Gateway(d)
            try:
                req=g.next()
                with self.assertRaises(PermissionError):g.accept(req,{"roadmap_present":True})
                with self.assertRaises(PermissionError):g.accept({"operation":"bills","request_id":"forged"},{"count":0,"more":False})
                self.assertEqual(g.next(),req)
            finally:g.close()
        with self.assertRaises(ValueError):sanitize("policy",{"has_more":True,"results":[]})
        with self.assertRaises(ValueError):sanitize("calendar",{"items":[{"status":"unknown"}]})
        for op in OPS:self.assertEqual(compile_read(op,DAY)["method"],"GET")
if __name__=="__main__":
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PullAcceptance))
    if not result.wasSuccessful():sys.exit(1)
    print("BOUNDED_PULL_ACCEPTANCE_PASSED synthetic_only=true live_transport=false")

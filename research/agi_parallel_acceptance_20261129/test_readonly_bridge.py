import tempfile, unittest
from readonly_bridge import run
T='2026-11-28T03:55:00+00:00'
def snapshot():
    return {**{k:{'count':0,'more':False} for k in ('calendar','bills','packages')},'policy':{'roadmap_present':True,'bounded_policy_present':True,'single_prompt_protocol_present':True}}
class BridgeTest(unittest.TestCase):
    def test_handoff_and_replay(self):
        with tempfile.TemporaryDirectory() as d:
            s=snapshot();s['packages']['count']=1
            a=run(d,s,T); b=run(d,s,T)
            self.assertEqual(a,b);self.assertTrue(a['procedure_verified']);self.assertFalse(a['underlying_obligations_confirmed']);self.assertFalse(a['full_briefing_verified']);self.assertEqual(a['message_count'],2)
    def test_policy_block(self):
        with tempfile.TemporaryDirectory() as d:
            s=snapshot();s['policy']['bounded_policy_present']=False
            with self.assertRaises(PermissionError):run(d,s,T)
    def test_raw_data_block(self):
        with tempfile.TemporaryDirectory() as d:
            s=snapshot();s['bills']['body']='synthetic private text'
            with self.assertRaises(ValueError):run(d,s,T)
    def test_incomplete_search_not_full_briefing(self):
        with tempfile.TemporaryDirectory() as d:
            s=snapshot();s['bills']['more']=True
            a=run(d,s,T);self.assertFalse(a['full_briefing_verified']);self.assertTrue(a['source_scope']['bills']['pagination_pending'])

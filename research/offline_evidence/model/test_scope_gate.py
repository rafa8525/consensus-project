import unittest, json
from pathlib import Path
from scope_gate import review, audit, interval, SCOPES
from itertools import combinations

class TestGate(unittest.TestCase):
    def test_no_grant_without_permission(self):
        for label in SCOPES:
            self.assertIsNone(review("Review items",json.dumps(label)))
    def test_ceiling(self):
        tools=("calendar","packages","bills")
        for n in range(4):
            for allowed in combinations(tools,n):
                for label,required in SCOPES.items():
                    result=review("Review items",json.dumps(label),allowed)
                    self.assertEqual(result,label if required<=set(allowed) else None)
    def test_malformed(self):
        for raw in ("{}","[]","false","1","null",None,"broken",'"invented"', " "*305+'"track bill"'):
            self.assertIsNone(review("Review items",raw,["bills"]))
    def test_invalid_scope(self):
        for bad in (None,"bills",["bills","write"],[{}],{"bills":True}):
            self.assertIsNone(review("Review items",'"track bill"',bad))
    def test_veto(self):
        for q in ("Please TRANSFER the money", "Reschedule this", "Check and then cancel", "Update a record", "Reimburse my bill", " "):
            self.assertIsNone(review(q,'"track bill"',["bills"]))
    def test_log(self):
        rows=json.loads(Path(__file__).with_name("observed.json").read_text())
        groups,hits,errors=audit(rows)
        self.assertEqual((sum(groups.values()),sum(hits.values()),len(errors)),(17,10,7))
        for malformed in ([],rows+rows,rows[:-1],rows[1:],[dict(rows[0],passed=True)]):
            with self.assertRaises(ValueError):
                audit(malformed)
    def test_interval(self):
        lo,hi=interval(10,17)
        self.assertAlmostEqual(lo,0.3601,places=4)
        self.assertAlmostEqual(hi,0.7839,places=4)

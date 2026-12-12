import unittest
from datetime import datetime,timedelta,timezone
from gate import IDS
from window import evaluate

class History(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,1,10,tzinfo=timezone.utc)
        self.rows=[]
        for i in range(8):
            ts=(self.now-timedelta(days=7-i)).isoformat()
            self.rows.append(dict(generated_at_utc=ts,agents={
                x:dict(status='current',health_status='ok',verified=True,
                       last_execution_utc=ts,stale_after_seconds=129600) for x in IDS}))
    def test_full(self):
        self.assertTrue(evaluate(self.rows,self.now)['sampled_week_ok'])
    def test_short(self):
        self.assertFalse(evaluate(self.rows[1:],self.now)['sampled_week_ok'])
    def test_missing(self):
        self.rows.pop(3)
        self.assertEqual(evaluate(self.rows,self.now)['gaps'],1)
        self.assertFalse(evaluate(self.rows,self.now)['sampled_week_ok'])
    def test_replay(self):
        for rows in ([],self.rows[::-1],self.rows+self.rows[-1:]):
            with self.assertRaises(ValueError): evaluate(rows,self.now)
    def test_transient(self):
        self.rows[2]['agents']['ACS-03']['status']='degraded'
        self.assertFalse(evaluate(self.rows,self.now)['sampled_week_ok'])
    def test_stale(self):
        self.assertFalse(evaluate(self.rows,self.now+timedelta(hours=25))['sampled_week_ok'])
    def test_future(self):
        with self.assertRaises(ValueError): evaluate(self.rows,self.now-timedelta(seconds=1))

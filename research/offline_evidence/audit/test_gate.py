import unittest,json,copy
from datetime import timedelta
from pathlib import Path
from gate import inspect, IDS, stamp, strict
r=json.loads(Path(__file__).with_name('sample.json').read_text())
now=stamp(r['generated_at_utc'])
class Tests(unittest.TestCase):
    def test_real(self):
        self.assertEqual([k for k,v in inspect(r,now).items() if v!='current'],['ACS-03','ACS-04'])
    def test_time(self):
        for seconds in [-1,129601]:
            with self.assertRaises(ValueError): inspect(r,now+timedelta(seconds=seconds))
    def test_mutations(self):
        clean=copy.deepcopy(r)
        for a in clean['agents'].values(): a.update(status='current',health_status='healthy')
        for mask in range(32):
            for key,value in [('verified',1),('status','degraded'),('health_status','warning'),('last_execution_utc',''),('stale_after_seconds',0),('last_execution_utc','2099-01-01T00:00:00Z'),('verified',False),('stale_after_seconds',float('nan')),('health_status',None),('status',None),('missing',None)]:
                for hours in range(0,36,4):
                    report=copy.deepcopy(clean)
                    bad={k for i,k in enumerate(IDS) if mask&(1<<i)}
                    for k in bad:
                        if key=='missing': del report['agents'][k]
                        else: report['agents'][k][key]=value
                    self.assertEqual({k for k,v in inspect(report,now+timedelta(hours=hours)).items() if v!='current'},bad)
    def test_duplicate(self):
        with self.assertRaises(ValueError): json.loads('{"a":1,"a":2}',object_pairs_hook=strict)

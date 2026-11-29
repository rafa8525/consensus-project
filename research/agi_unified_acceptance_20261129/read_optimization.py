"""Experimental bounded bulk lookup; per-result transactions remain unchanged."""
import os, sys, tempfile, subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from adapter import Adapter, FixtureProvider, ROLES, ALLOWED
from improvement_evaluator import ASSIGNMENTS, SCENARIOS

class BulkReadAdapter(Adapter):
    def run(self, job, assignments):
        if not isinstance(job,str) or not job or not assignments or len(assignments)>55: raise ValueError('invalid job')
        if len(set(assignments))!=len(assignments): raise ValueError('duplicate assignment')
        if any(r not in ROLES or a not in ALLOWED for r,a in assignments): raise PermissionError('unauthorized assignment')
        # Exact requested keys only, bounded to 55, parameterized.
        keys=','.join('(?,?)' for _ in assignments)
        saved={(r,a):e for r,a,e in self.db.execute('SELECT role,action,evidence FROM results WHERE job=? AND (role,action) IN (VALUES '+keys+')',(job,*(v for pair in assignments for v in pair)))}
        results={}; pending=[]
        for r,a in assignments:
            if saved.get((r,a))=='fixture:'+r+':'+a: results[(r,a)]='reused'
            else: pending.append((r,a))
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures={(r,a):pool.submit(self.provider.propose,ROLES[r],a) for r,a in pending}
            for (r,a),f in futures.items():
                try:
                    expected='fixture:'+r+':'+a
                    if f.result()!={'role':r,'action':a,'evidence':expected}: raise ValueError('invalid evidence')
                    with self.db: self.db.execute('INSERT OR REPLACE INTO results VALUES (?,?,?,?)',(job,r,a,expected))
                    results[(r,a)]='verified_fixture'
                except Exception: results[(r,a)]='incomplete'
        return {'fixture_complete':len(results)==len(assignments) and 'incomplete' not in results.values(),'live_complete':False,'results':results}

def compare(cls,path,failures):
    reads=commits=0; outcomes=[]
    for failures_now in (failures,()):
        a=cls(path,FixtureProvider(failures_now))
        def trace(sql):
            nonlocal reads,commits
            reads+=sql.startswith('SELECT')
            commits+=sql=='COMMIT'
        try:
            a.db.set_trace_callback(trace); outcomes.append(a.run('test',ASSIGNMENTS)); a.db.set_trace_callback(None)
            records=a.db.execute('SELECT * FROM results ORDER BY role,action').fetchall()
        finally: a.close()
    return reads,commits,outcomes,records

def crash(cls,path,boundary):
    a=cls(path,FixtureProvider()); n=0
    def interrupt(sql):
        nonlocal n
        if sql.startswith('INSERT OR REPLACE INTO results'):
            n+=1
            if n==boundary: os._exit(73)
    try: a.db.set_trace_callback(interrupt); a.run('test',ASSIGNMENTS)
    finally: a.close()
    raise RuntimeError('boundary not reached')

def recover(cls,path,boundary):
    p=subprocess.run([sys.executable,str(Path(__file__).resolve()),cls.__name__,str(path),str(boundary)],env={},capture_output=True,timeout=20)
    if p.returncode!=73: raise RuntimeError('crash experiment failed')
    a=cls(path,FixtureProvider())
    try:
        n=a.db.execute('SELECT count(*) FROM results').fetchone()[0]
        integrity=a.db.execute('PRAGMA integrity_check').fetchone()[0]
        result=a.run('test',ASSIGNMENTS)
        return n,integrity,result,a.db.execute('SELECT * FROM results ORDER BY role,action').fetchall()
    finally: a.close()

def evaluate():
    scenarios=[]; crashes=[]
    with tempfile.TemporaryDirectory() as tmp:
        for name,fail in SCENARIOS:
            b=compare(Adapter,Path(tmp)/(name+'b'),fail); c=compare(BulkReadAdapter,Path(tmp)/(name+'c'),fail)
            scenarios.append(dict(scenario=name,baseline_reads=b[0],candidate_reads=c[0],commits_equal=b[1]==c[1],equivalent=b[2:]==c[2:]))
        for n in (2,28,55):
            b=recover(Adapter,Path(tmp)/f'b{n}',n); c=recover(BulkReadAdapter,Path(tmp)/f'c{n}',n)
            crashes.append(dict(boundary=n,baseline_durable=b[0],candidate_durable=c[0],equivalent=b==c and b[1]=='ok' and b[2]['fixture_complete']))
    ok=all(s['equivalent'] and s['commits_equal'] and s['candidate_reads']<s['baseline_reads'] for s in scenarios) and all(s['equivalent'] for s in crashes)
    return dict(status='review_required' if ok else 'rejected',scenarios=scenarios,crashes=crashes,automatic_changes=False,synthetic_only=True)
if __name__=='__main__': crash({'Adapter':Adapter,'BulkReadAdapter':BulkReadAdapter}[sys.argv[1]],sys.argv[2],int(sys.argv[3]))

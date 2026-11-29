"""Offline experiment: compare fixture adapter commits, never promote a strategy."""
import hashlib
import json
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from adapter import Adapter, FixtureProvider, ROLES, ALLOWED
from learning_gateway import LearningGateway, LearningSDKGateway

VERSION = 'batch-commit-v1'
SCENARIOS = (('clean', ()), ('one_failure', ('AGI-25',)), ('two_failures', ('AGI-07','AGI-42')))
ASSIGNMENTS = tuple((r, 'synthetic_evaluation') for r in ROLES)

class BatchAdapter(Adapter):
    """Experimental only: trades per-role crash durability for fewer commits."""
    def run(self, job, assignments):
        if not isinstance(job,str) or not job or not assignments or len(assignments)>55 or len(set(assignments))!=len(assignments):
            raise ValueError('invalid assignments')
        if any(r not in ROLES or a not in ALLOWED for r,a in assignments):
            raise PermissionError('unauthorized assignment')
        results={}; pending=[]; writes=[]
        for r,a in assignments:
            expected='fixture:'+r+':'+a
            row=self.db.execute('SELECT evidence FROM results WHERE job=? AND role=? AND action=?',(job,r,a)).fetchone()
            if row and row[0]==expected: results[(r,a)]='reused'
            else: pending.append((r,a))
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures={(r,a):pool.submit(self.provider.propose,ROLES[r],a) for r,a in pending}
            for (r,a),future in futures.items():
                expected='fixture:'+r+':'+a
                try:
                    if future.result()!={'role':r,'action':a,'evidence':expected}: raise ValueError('invalid evidence')
                    writes.append((job,r,a,expected)); results[(r,a)]='verified_fixture'
                except Exception: results[(r,a)]='incomplete'
        if writes:
            with self.db: self.db.executemany('INSERT OR REPLACE INTO results VALUES (?,?,?,?)',writes)
        return {'fixture_complete':len(results)==len(assignments) and 'incomplete' not in results.values(),'live_complete':False,'results':results}

def trial(cls, path, failures):
    commits=[]; states=[]; reused=[]
    for failure_set in (failures, ()):
        a=cls(path,FixtureProvider(failure_set))
        try:
            a.db.set_trace_callback(lambda sql: commits.append(sql) if sql.strip().upper()=='COMMIT' else None)
            result=a.run('benchmark',ASSIGNMENTS)
            states.append(result['fixture_complete']); reused.append(sum(x=='reused' for x in result['results'].values()))
            records=a.db.execute('SELECT role,action,evidence FROM results ORDER BY role,action').fetchall()
        finally: a.close()
    return {'commits':len(commits),'completion':states,'reused':reused,'records':records}

def evaluate():
    results=[]
    with tempfile.TemporaryDirectory() as tmp:
        for name, failures in SCENARIOS:
            baseline=trial(Adapter,Path(tmp)/(name+'-baseline.db'),failures)
            candidate=trial(BatchAdapter,Path(tmp)/(name+'-candidate.db'),failures)
            equal=all(baseline[k]==candidate[k] for k in ('completion','reused','records'))
            results.append({'scenario':name,'baseline_commits':baseline['commits'],'candidate_commits':candidate['commits'],'equivalent_fixture_results':equal,'roles':len(candidate['records'])})
    valid=all(r['equivalent_fixture_results'] and r['roles']==55 and r['candidate_commits']<r['baseline_commits'] for r in results)
    return {'version':VERSION,'scenarios':results,'status':'review_required' if valid else 'rejected','automatic_changes':False,'synthetic_only':True,'limitations':['crash durability not equivalent; batch writes may lose completed work before commit','no latency or live model performance claim','fixed project-authored fixtures, not independent external validation']}

class EvaluationMixin:
    def __init__(self,root):
        super().__init__(root)
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS improvement_evidence (owner TEXT, version TEXT, receipt TEXT NOT NULL, PRIMARY KEY(owner,version))')
    def evaluate_improvement(self,token):
        owner=self.authenticate(token)
        with self.tx() as db:
            if db.execute('SELECT stopped FROM control').fetchone()[0]: raise PermissionError('stopped')
            row=db.execute('SELECT receipt FROM improvement_evidence WHERE owner=? AND version=?',(owner,VERSION)).fetchone()
            if row: return json.loads(row[0])
            if not db.execute("SELECT 1 FROM jobs WHERE owner=? AND state='fixture_verified' AND attempts>1",(owner,)).fetchone(): raise PermissionError('no verified retry outcome')
        receipt=evaluate()
        with self.tx() as db:
            if db.execute('SELECT stopped FROM control').fetchone()[0]: raise PermissionError('stopped')
            db.execute('INSERT OR IGNORE INTO improvement_evidence VALUES (?,?,?)',(owner,VERSION,json.dumps(receipt,sort_keys=True)))
            return json.loads(db.execute('SELECT receipt FROM improvement_evidence WHERE owner=? AND version=?',(owner,VERSION)).fetchone()[0])

class EvaluationGateway(EvaluationMixin,LearningGateway): pass
class EvaluationSDKGateway(EvaluationMixin,LearningSDKGateway): pass

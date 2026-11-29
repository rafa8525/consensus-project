"""Offline crash durability experiment; never promotes or changes runtime strategies."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from adapter import Adapter, FixtureProvider
from improvement_evaluator import BatchAdapter, ASSIGNMENTS, EvaluationGateway, EvaluationSDKGateway

VERSION = 'crash-cycle-v1'
STRATEGIES = {'baseline': Adapter, 'batch': BatchAdapter}

def worker(strategy, path, boundary):
    a = STRATEGIES[strategy](path, FixtureProvider())
    count = 0
    def interrupt(sql):
        nonlocal count
        if sql.startswith('INSERT OR REPLACE INTO results'):
            count += 1
            if count == boundary:
                os._exit(73)
    try:
        a.db.set_trace_callback(interrupt)
        a.run('crash', ASSIGNMENTS)
    finally:
        a.close()
    raise RuntimeError('crash boundary not reached')

def trial(strategy, path, boundary):
    result = subprocess.run([sys.executable, '-I', str(Path(__file__).resolve()), strategy, str(path), str(boundary)], env={'OPENAI_AGENTS_DISABLE_TRACING':'1'}, capture_output=True, timeout=20)
    if result.returncode != 73: raise RuntimeError('expected abrupt process exit missing')
    a = STRATEGIES[strategy](path, FixtureProvider())
    try:
        integrity = a.db.execute('PRAGMA integrity_check').fetchone()[0]
        durable = a.db.execute('SELECT count(*) FROM results').fetchone()[0]
        recovered = a.run('crash', ASSIGNMENTS)
        records = a.db.execute('SELECT role,action,evidence FROM results ORDER BY role,action').fetchall()
        return {'durable':durable,'integrity':integrity,'complete':recovered['fixture_complete'],'reused':sum(v=='reused' for v in recovered['results'].values()),'records':records}
    finally: a.close()

def evaluate_crashes():
    scenarios=[]
    with tempfile.TemporaryDirectory() as tmp:
        for boundary in (2, 28, 55):
            b=trial('baseline',Path(tmp)/f'b{boundary}.db',boundary)
            c=trial('batch',Path(tmp)/f'c{boundary}.db',boundary)
            scenarios.append({'boundary':boundary,'baseline_durable':b['durable'],'candidate_durable':c['durable'],'baseline_reused':b['reused'],'candidate_reused':c['reused'],'integrity_ok':b['integrity']==c['integrity']=='ok','equivalent_recovered_results':b['complete'] and c['complete'] and b['records']==c['records'] and len(b['records'])==55})
    passed=all(s['integrity_ok'] and s['equivalent_recovered_results'] and s['candidate_durable']>=s['baseline_durable'] for s in scenarios)
    return {'version':VERSION,'scenarios':scenarios,'status':'review_required' if passed else 'rejected','automatic_changes':False,'synthetic_only':True}

class CycleMixin:
    def __init__(self,root):
        super().__init__(root)
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS crash_evidence (owner TEXT, version TEXT, receipt TEXT NOT NULL, PRIMARY KEY(owner,version))')
    def improvement_cycle(self,token):
        owner=self.authenticate(token)
        prior=self.evaluate_improvement(token)
        with self.tx() as db:
            if db.execute('SELECT stopped FROM control').fetchone()[0]: raise PermissionError('stopped')
            row=db.execute('SELECT receipt FROM crash_evidence WHERE owner=? AND version=?',(owner,VERSION)).fetchone()
            if row: return json.loads(row[0])
        receipt=evaluate_crashes()
        receipt['prior_status']=prior['status']
        with self.tx() as db:
            if db.execute('SELECT stopped FROM control').fetchone()[0]: raise PermissionError('stopped')
            db.execute('INSERT OR IGNORE INTO crash_evidence VALUES (?,?,?)',(owner,VERSION,json.dumps(receipt,sort_keys=True)))
            return json.loads(db.execute('SELECT receipt FROM crash_evidence WHERE owner=? AND version=?',(owner,VERSION)).fetchone()[0])
class CycleGateway(CycleMixin,EvaluationGateway): pass
class CycleSDKGateway(CycleMixin,EvaluationSDKGateway): pass
if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    worker(sys.argv[1],sys.argv[2],int(sys.argv[3]))

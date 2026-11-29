"""Synthetic concurrency benchmark, isolated database, single committing thread."""
import sqlite3
import time
import threading
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from adapter import ROLES, FixtureProvider
from improvement_evaluator import ASSIGNMENTS


def run(path, workers, failures=(), delay=.004):
    if workers not in (1,4,8): raise ValueError('unsupported worker count')
    lock=threading.Lock(); active=peak=0; calls=[]
    provider=FixtureProvider(failures)
    def task(pair):
        nonlocal active,peak
        with lock:
            active+=1; peak=max(peak,active); calls.append(pair)
        try:
            time.sleep(delay)
            return provider.propose(ROLES[pair[0]],pair[1])
        finally:
            with lock: active-=1
    db=sqlite3.connect(path)
    start=time.perf_counter(); errors=[]
    try:
        db.execute('CREATE TABLE IF NOT EXISTS results(role TEXT, action TEXT, evidence TEXT, PRIMARY KEY(role,action))')
        saved={(r,a) for r,a,e in db.execute('SELECT * FROM results') if e=='fixture:'+r+':'+a}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures={pool.submit(task,p):p for p in ASSIGNMENTS if p not in saved}
            for f in as_completed(futures):
                r,a=futures[f]; expected='fixture:'+r+':'+a
                try: reply=f.result()
                except RuntimeError: errors.append(r); continue
                if reply!={'role':r,'action':a,'evidence':expected}: raise ValueError('invalid reply')
                with db: db.execute('INSERT INTO results VALUES (?,?,?)',(r,a,expected))
        rows=db.execute('SELECT * FROM results ORDER BY role,action').fetchall()
        integrity=db.execute('PRAGMA integrity_check').fetchone()[0]
        return dict(rows=rows,calls=len(calls),unique_calls=len(set(calls)),peak=peak,reused=len(saved),errors=sorted(errors),integrity=integrity,seconds=time.perf_counter()-start)
    finally: db.close()

def evaluate():
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp); baseline=run(p/'baseline',1); parallel=run(p/'parallel',8)
        failed=run(p/'retry',8,('AGI-01','AGI-02')); recovered=run(p/'retry',8)
        equivalent=baseline['rows']==parallel['rows']==recovered['rows']
        ok=equivalent and parallel['peak']>1 and parallel['calls']==parallel['unique_calls']==55 and recovered['calls']==2 and recovered['reused']==53 and all(x['integrity']=='ok' for x in (baseline,parallel,failed,recovered))
        return dict(status='review_required' if ok else 'rejected', equivalent=equivalent, baseline_seconds=baseline['seconds'], parallel_seconds=parallel['seconds'], peak_workers=parallel['peak'], retry_calls=recovered['calls'], reused=recovered['reused'], automatic_changes=False, synthetic_only=True)

"""Host-reasoned, bounded read-only planning interface to the original orchestrator.
Host supplies the model-generated plan and executes requests. No model/provider
credentials or network access in this module. Receipts are host-attested, not
provider-signed. An occurrence is immutable; new observations require a new one.
"""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json, sqlite3, re
from orchestrator import Orchestrator, canonical, digest, INTENTS

REQUIRED={"prepare morning briefing":("calendar","bills","packages"),
          "track appointment":("calendar",), "track bill":("bills",),
          "track my appointment and bill":("calendar","bills")}
MAX_AGE=timedelta(hours=24)

def timestamp(value):
    t=datetime.fromisoformat(value)
    if t.tzinfo is None: raise ValueError('timezone required')
    return t.astimezone(timezone.utc)

class Coordinator:
    def __init__(self, path, *, occurrence, plan, allowed, mode, now):
        if type(occurrence) is not str or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',occurrence):
            raise ValueError('invalid occurrence')
        if type(plan) is not dict or set(plan)!={'objective','tools'} or type(plan['objective']) is not str or type(plan['tools']) is not list:
            raise ValueError('invalid plan')
        objective=plan['objective']
        if objective not in REQUIRED or objective not in INTENTS: raise PermissionError('unsupported objective')
        tools=REQUIRED[objective]
        if type(allowed) not in (list,tuple,set,frozenset) or any(type(x) is not str for x in allowed): raise ValueError('invalid trusted permission scope')
        if not set(allowed)<= {'calendar','bills','packages'}: raise PermissionError('unknown trusted permission')
        if plan['tools']!=list(tools) or not set(tools)<=set(allowed): raise PermissionError('plan outside authorized tools')
        if mode not in ('synthetic','host_attested'): raise ValueError('invalid evidence mode')
        self.now=timestamp(now); self.mode=mode; self.tools=tools; self.occurrence=occurrence; self.objective=objective
        spec=canonical(dict(occurrence=occurrence,plan=plan,mode=mode,now=self.now.isoformat()))
        self.identity=digest(json.loads(spec)); self.path=Path(path)/occurrence
        self.path.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.path/'coordinator.db')
        try:
            self.db.executescript('CREATE TABLE IF NOT EXISTS spec (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT); CREATE TABLE IF NOT EXISTS requests (source TEXT PRIMARY KEY, receipt TEXT, failures INTEGER NOT NULL DEFAULT 0);')
            with self.db:
                self.db.execute('INSERT OR IGNORE INTO spec VALUES(1,?)',(spec,))
                if self.db.execute('SELECT value FROM spec WHERE id=1').fetchone()[0]!=spec: raise ValueError('occurrence conflict')
                self.db.executemany('INSERT OR IGNORE INTO requests(source) VALUES(?)',[(s,) for s in tools])
        except BaseException:
            self.db.close(); raise
    def close(self): self.db.close()
    def __enter__(self): return self
    def __exit__(self,*args): self.close()
    def request(self,source):
        return {'source':source,'request_id':digest([self.identity,source])}
    def next(self):
        for source in self.tools:
            receipt,failures=self.db.execute('SELECT receipt,failures FROM requests WHERE source=?',(source,)).fetchone()
            if receipt is None:
                if failures>=2: raise RuntimeError('read recovery budget exhausted')
                return self.request(source)
        return None
    def fail(self,request):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if request is None or request!=self.next(): raise PermissionError('unexpected failure receipt')
            self.db.execute('UPDATE requests SET failures=failures+1 WHERE source=?',(request['source'],))
    def accept(self,request,response):
        if type(request) is not dict or request.get('source') not in self.tools or request!=self.request(request['source']): raise PermissionError('invalid request identity')
        if type(response) is not dict or set(response)!={'count','more','observed','mode'}: raise ValueError('invalid receipt')
        if type(response['count']) is not int or not 0<=response['count']<=50 or type(response['more']) is not bool or response['mode']!=self.mode: raise ValueError('invalid source metadata')
        observed=timestamp(response['observed'])
        if observed>self.now or self.now-observed>MAX_AGE: raise ValueError('stale or future source')
        blob=canonical(response)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            old=self.db.execute('SELECT receipt FROM requests WHERE source=?',(request['source'],)).fetchone()[0]
            if old is not None:
                if old!=blob: raise ValueError('conflicting source receipt')
                return False
            if request!=self.next(): raise PermissionError('out-of-order receipt')
            self.db.execute('UPDATE requests SET receipt=? WHERE source=?',(blob,request['source']))
        return True
    def finish(self):
        if self.next() is not None: raise RuntimeError('incomplete tool retrieval')
        receipts={s:json.loads(v) for s,v in self.db.execute('SELECT source,receipt FROM requests')}
        fixtures={s:{'query_matches':r['count'],'pagination_pending':r['more'],'observed':r['observed'],'evidence_mode':self.mode,'completion':'unverified'} for s,r in receipts.items()}
        o=Orchestrator(self.path/'runtime')
        try:
            stamp=self.now.isoformat(); jid=o.submit(self.objective,list(self.tools),self.identity,stamp,fixtures,stamp)
            result=o.run(jid)
            verified=bool(result['result'] and result['result']['procedure_verified'])
            return {'as_of':stamp,'historical_snapshot':True,'procedure_verified':verified,'full_objective_verified':False,'direct_tool_invocation':False,'independent_model_runtime':False,'evidence_mode':self.mode,'sources':sorted(receipts),'pagination_pending':any(r['more'] for r in receipts.values()),'tasks':result['tasks'],'job':jid}
        finally:o.close()

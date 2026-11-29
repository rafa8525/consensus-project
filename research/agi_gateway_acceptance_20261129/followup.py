"""Synthetic-only snapshot bridge for the existing orchestrator. No network.
Source provenance is a fixture contract, NOT authenticated live evidence.
"""
import json, sqlite3, hashlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from orchestrator import Orchestrator, canonical, digest

SOURCES={'calendar','bills','packages'}

def stamp(s):
    d=datetime.fromisoformat(s)
    if d.tzinfo is None: raise ValueError('timezone required')
    return d.astimezone(timezone.utc)

class Followup:
    def __init__(self,path):
        self.path=Path(path); self.path.mkdir(mode=0o700,exist_ok=True)
        self.o=Orchestrator(self.path/'runtime')
        self.db=sqlite3.connect(self.path/'followup.db')
        self.db.executescript('''CREATE TABLE IF NOT EXISTS observations(source TEXT, item TEXT, observed TEXT, fingerprint TEXT, state TEXT, PRIMARY KEY(source,item));
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, payload TEXT NOT NULL);''')
    def close(self): self.o.close(); self.db.close()
    def run(self, snapshot, now):
        t=stamp(now)
        if type(snapshot) is not dict or set(snapshot)!={'mode','sources'} or snapshot['mode']!='synthetic': raise PermissionError('synthetic snapshots only')
        src=snapshot['sources']
        if type(src) is not dict or not set(src)<=SOURCES: raise ValueError('unknown sources')
        if len(canonical(snapshot))>80000: raise ValueError('snapshot too large')
        fixtures={}; findings=[]; updates=[]; notices=[]
        for source in sorted(SOURCES):
            s=src.get(source)
            if s is None: findings.append({'source':source,'state':'unavailable'});continue
            if type(s) is not dict or set(s)!={'observed','items'}: raise ValueError('source schema')
            observed=stamp(s['observed'])
            if observed>t or t-observed>timedelta(hours=24): findings.append({'source':source,'state':'stale_or_future'});continue
            if type(s['items']) is not list or len(s['items'])>100: raise ValueError('item count')
            ids=set(); clean=[]; conflict=False
            for item in s['items']:
                if type(item) is not dict or set(item)!={'id','state'} or type(item['id']) is not str or not 0<len(item['id'])<=64 or not item['id'].isascii() or item['id'] in ids or item['state'] not in ('open','reported_complete','unknown'): raise ValueError('item schema')
                ids.add(item['id']); fp=digest(item); old=self.db.execute('SELECT observed,fingerprint,state FROM observations WHERE source=? AND item=?',(source,item['id'])).fetchone()
                state=item['state']; obs=observed.isoformat()
                if old and (stamp(old[0])>observed or (stamp(old[0])==observed and old[1]!=fp)):
                    findings.append({'source':source,'id':item['id'],'state':'conflicting_or_older_evidence'});conflict=True;continue
                if not old or old[1]!=fp: notices.append({'source':source,'id':item['id'],'state':state})
                updates.append((source,item['id'],obs,fp,state));clean.append(item)
            if not conflict: fixtures[source]=clean
            findings.append({'source':source,'state':'observed','count':len(clean)})
        runid=digest([snapshot,t.isoformat()]); oldrun=self.db.execute('SELECT payload FROM runs WHERE id=?',(runid,)).fetchone()
        if oldrun: return json.loads(oldrun[0])
        # A new observation creates a new occurrence; missing sources are omitted, not invented.
        job=self.o.submit('prepare morning briefing',sorted(SOURCES),runid,t.isoformat(),fixtures,t.isoformat())
        result=self.o.run(job)
        output={'run_id':runid,'findings':findings,'notices':notices,'procedure_verified':bool(result['result'] and result['result']['procedure_verified']), 'real_world_completion_verified':False,'queue':result['tasks']}
        with self.db:
            self.db.executemany('INSERT OR REPLACE INTO observations VALUES(?,?,?,?,?)',updates)
            self.db.execute('INSERT INTO runs VALUES(?,?)',(runid,canonical(output)))
        return output

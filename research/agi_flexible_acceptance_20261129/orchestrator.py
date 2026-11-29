"""Research-only single-process adapter; no network, agents or external writes.
Reuses unchanged Prototype 008 Planner. Queue/lease schema adapted from
worker_runtime.py and leased_worker.py, not imported from those modules.
"""
import argparse, hashlib, json, sqlite3, time, uuid
from pathlib import Path
from planner import Planner

INTENTS={'prepare morning briefing':('overview',), 'track appointment':('appointment_tracking',), 'track bill':('bill_tracking',), 'track my appointment and bill':('appointment_tracking','bill_tracking')}
ROLES={'appointment_tracking':'AGI-50','bill_tracking':'AGI-23','overview':'AGI-45','verify':'AGI-54'}
PERMISSIONS={'calendar','bills','packages'}

def canonical(x): return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(x): return hashlib.sha256(canonical(x).encode()).hexdigest()
class Orchestrator:
 def __init__(self, directory):
  self.path=Path(directory); self.path.mkdir(mode=0o700,exist_ok=True)
  self.planner=Planner(self.path/'skills'); self.db=sqlite3.connect(self.path/'queue.db',isolation_level=None)
  self.db.executescript('''CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, spec TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS tasks(job TEXT, id TEXT, role TEXT, deps TEXT, state TEXT, attempts INTEGER DEFAULT 0, token TEXT, expires REAL, receipt TEXT, PRIMARY KEY(job,id));
  CREATE TABLE IF NOT EXISTS messages(job TEXT, task TEXT, kind TEXT, payload TEXT);''')
 def close(self): self.planner.close(); self.db.close()
 def submit(self,objective,permissions,occurrence,due,fixtures,now):
  if type(objective) is not str or objective.strip().lower() not in INTENTS: raise PermissionError('unsupported objective; no execution')
  if not isinstance(permissions,(list,tuple,set)) or not set(permissions)<=PERMISSIONS: raise PermissionError('unknown permission')
  if type(occurrence) is not str or not 0<len(occurrence)<=128: raise ValueError('occurrence')
  if type(fixtures) is not dict or not set(fixtures)<=set(permissions): raise PermissionError('fixture outside permission')
  goals=INTENTS[objective.strip().lower()]; self.planner.plan(list(goals),permissions)
  due=self.planner.engine.l.stamp(due); now=self.planner.engine.l.stamp(now)
  spec=dict(goals=goals,permissions=sorted(set(permissions)),occurrence=occurrence,due=due,fixtures=fixtures,now=now)
  blob=canonical(spec)
  if len(blob)>100000: raise ValueError('input too large')
  jid=digest([goals,occurrence]); self.db.execute('BEGIN IMMEDIATE')
  try:
   old=self.db.execute('SELECT spec FROM jobs WHERE id=?',(jid,)).fetchone()
   if old and old[0]!=blob: raise ValueError('occurrence conflict; new occurrence required')
   if not old:
    self.db.execute('INSERT INTO jobs VALUES(?,?)',(jid,blob))
    for goal in (*goals,'verify'):
     self.db.execute('INSERT INTO tasks(job,id,role,deps,state) VALUES(?,?,?,?,?)',(jid,goal,ROLES[goal],canonical(goals if goal=='verify' else []),'queued'))
   self.db.execute('COMMIT')
  except BaseException: self.db.execute('ROLLBACK'); raise
  return jid
 def claim(self,jid,clock):
  self.db.execute('BEGIN IMMEDIATE')
  try:
   for tid,n in self.db.execute("SELECT id,attempts FROM tasks WHERE job=? AND state='running' AND expires<=?",(jid,clock)).fetchall():
    self.db.execute('UPDATE tasks SET state=?,token=NULL,expires=NULL WHERE job=? AND id=?',('failed' if n>=2 else 'queued',jid,tid)); self.db.execute('INSERT INTO messages VALUES(?,?,?,?)',(jid,tid,'lease_expired',str(n)))
   selected=None
   for tid,deps in self.db.execute("SELECT id,deps FROM tasks WHERE job=? AND state='queued' ORDER BY id",(jid,)).fetchall():
    states=[self.db.execute('SELECT state FROM tasks WHERE job=? AND id=?',(jid,d)).fetchone()[0] for d in json.loads(deps)]
    if any(s=='failed' for s in states):
     self.db.execute("UPDATE tasks SET state='failed' WHERE job=? AND id=?",(jid,tid)); continue
    if all(s=='done' for s in states):
     token=uuid.uuid4().hex; self.db.execute("UPDATE tasks SET state='running',attempts=attempts+1,token=?,expires=? WHERE job=? AND id=?",(token,clock+30,jid,tid)); selected=(tid,token); break
   self.db.execute('COMMIT'); return selected
  except BaseException: self.db.execute('ROLLBACK'); raise
 def execute(self,jid,tid):
  spec=json.loads(self.db.execute('SELECT spec FROM jobs WHERE id=?',(jid,)).fetchone()[0])
  if tid=='verify':
   results=[]
   for dep in spec['goals']:
    row=self.db.execute("SELECT receipt FROM tasks WHERE job=? AND id=? AND state='done'",(jid,dep)).fetchone()
    if not row: raise ValueError('dependency missing')
    r=json.loads(row[0]); payload=r['payload']
    if r['digest']!=digest(payload): raise ValueError('receipt corruption')
    results.append(payload)
   return {'procedure_verified':all(r['procedure_verified'] for r in results),'objectives_confirmed':all(r['objectives_confirmed'] for r in results),'findings':results}
  return self.planner.run([tid],spec['permissions'],spec['occurrence'],spec['due'],spec['fixtures'],spec['now'])
 def complete(self,jid,claim,payload,clock):
  tid,token=claim; receipt=canonical({'payload':payload,'digest':digest(payload)})
  self.db.execute('BEGIN IMMEDIATE')
  try:
   n=self.db.execute("UPDATE tasks SET state='done',receipt=?,token=NULL,expires=NULL WHERE job=? AND id=? AND token=? AND state='running' AND expires>?",(receipt,jid,tid,token,clock)).rowcount
   if n: self.db.execute('INSERT INTO messages VALUES(?,?,?,?)',(jid,tid,'completed',receipt))
   self.db.execute('COMMIT'); return n==1
  except BaseException: self.db.execute('ROLLBACK'); raise
 def run(self,jid):
  for _ in range(10):
   claim=self.claim(jid,time.time())
   if not claim: break
   try: payload=self.execute(jid,claim[0])
   except Exception:
    self.db.execute("UPDATE tasks SET state='failed',token=NULL,expires=NULL WHERE job=? AND id=? AND token=?",(jid,*claim)); continue
   if not self.complete(jid,claim,payload,time.time()): break
  rows=self.db.execute('SELECT id,role,state,attempts,receipt FROM tasks WHERE job=? ORDER BY id',(jid,)).fetchall()
  return {'tasks':[dict(zip(('id','role','state','attempts'),r[:4])) for r in rows],'result':next((json.loads(r[4])['payload'] for r in rows if r[0]=='verify' and r[2]=='done'),None),'messages':self.db.execute('SELECT count(*) FROM messages WHERE job=?',(jid,)).fetchone()[0]}

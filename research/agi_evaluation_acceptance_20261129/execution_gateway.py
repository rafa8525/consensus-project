"""In-process research gateway. No network listener, real credentials or live tools."""
import sqlite3, json, hmac, time, re
from contextlib import contextmanager
from pathlib import Path
from integrated import run, OBJECTIVE

class Gateway:
    def __init__(self, root):
        self.root=Path(root); self.root.mkdir(exist_ok=True)
        self.path=self.root/'gateway.db'
        with self.tx() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, owner TEXT NOT NULL, objective TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, epoch INTEGER NOT NULL DEFAULT 0, result TEXT);
            CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY CHECK(id=1), stopped INTEGER NOT NULL);
            INSERT OR IGNORE INTO control VALUES(1,0);
            CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY, stamp REAL, actor TEXT, event TEXT, job TEXT);''')
    @contextmanager
    def tx(self):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            db.execute('BEGIN IMMEDIATE'); yield db; db.commit()
        except BaseException: db.rollback(); raise
        finally: db.close()
    @staticmethod
    def audit(db,actor,event,job=''):
        db.execute('INSERT INTO audit(stamp,actor,event,job) VALUES(?,?,?,?)',(time.time(),actor,event,job))
    def authenticate(self,token,admin=False):
        # Public fixtures, NEVER production credentials.
        if type(token) is str and token.isascii() and len(token)<=128:
            for value,actor in [('fixture-admin','admin'),('fixture-reader','reader'),('fixture-other','other')]:
                if hmac.compare_digest(token,value) and (not admin or actor=='admin'): return actor
        with self.tx() as db: self.audit(db,'unknown','auth_denied')
        raise PermissionError('fixture authentication denied')
    def allows(self, actor, objective):
        return objective == OBJECTIVE
    def execute_job(self, path, failures, actor, objective):
        return self.execute_fixture(path, failures)
    def submit(self,token,key,objective):
        actor=self.authenticate(token)
        if type(key) is not str or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',key): raise ValueError('invalid id')
        with self.tx() as db:
            row=db.execute('SELECT owner,objective,state FROM jobs WHERE id=?',(key,)).fetchone()
            if not self.allows(actor,objective): self.audit(db,actor,'scope_denied',key); return 'denied'
            if db.execute('SELECT stopped FROM control').fetchone()[0]: return 'stopped'
            if row:
                if row[:2]!=(actor,objective): self.audit(db,actor,'collision',key); return 'denied'
                return row[2]
            if db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running','recoverable')").fetchone()[0]>=10: return 'capacity'
            db.execute("INSERT INTO jobs(id,owner,objective,state) VALUES(?,?,?,'queued')",(key,actor,objective)); self.audit(db,actor,'submitted',key); return 'queued'
    def status(self,token,key):
        actor=self.authenticate(token)
        with self.tx() as db:
            r=db.execute('SELECT state,attempts,result FROM jobs WHERE id=? AND owner=?',(key,actor)).fetchone()
            if not r: raise PermissionError('not accessible')
            return {'state':r[0],'attempts':r[1],'result':json.loads(r[2]) if r[2] else None}
    def stop(self,token):
        actor=self.authenticate(token,True)
        with self.tx() as db:
            db.execute('UPDATE control SET stopped=1'); self.audit(db,actor,'stop')
            db.execute("UPDATE jobs SET state='stopped',result=NULL,epoch=epoch+1 WHERE state IN ('queued','recoverable')")
    def execute_fixture(self, path, failures):
        return run(path, failures=failures)
    def work(self, key, *, inject_failure=False, abandon=False):
        # Trusted internal worker only; not a public endpoint.
        with self.tx() as db:
            if db.execute('SELECT stopped FROM control').fetchone()[0]: return 'stopped'
            r=db.execute('SELECT state,attempts,epoch,owner,objective FROM jobs WHERE id=?',(key,)).fetchone()
            if not r or r[0] not in ('queued','recoverable'): return 'not_claimed'
            if r[1]>=2: return 'exhausted'
            actor,objective=r[3:5]
            epoch=r[2]+1
            db.execute("UPDATE jobs SET state='running',attempts=attempts+1,epoch=? WHERE id=?",(epoch,key)); self.audit(db,'worker','claimed',key)
        if abandon: return 'abandoned'
        try:
            result=self.execute_job(self.root/('task-'+key), ['AGI-25'] if inject_failure else [], actor, objective)
            ok=result['status']=='fixture_procedure_verified' and result['roles']==55 and result['live_complete'] is False
        except Exception:
            result=None; ok=False
        with self.tx() as db:
            r=db.execute('SELECT state,attempts,epoch FROM jobs WHERE id=?',(key,)).fetchone()
            if r[0]!='running' or r[2]!=epoch: return 'stale'
            stopped=db.execute('SELECT stopped FROM control').fetchone()[0]
            final='stopped' if stopped else 'fixture_verified' if ok else 'recoverable' if r[1]<2 else 'failed'
            db.execute('UPDATE jobs SET state=?,result=? WHERE id=?',(final,json.dumps(result) if ok and not stopped else None,key)); self.audit(db,'worker',final,key); return final
    def reconcile(self,token,key,*,worker_exit_confirmed=False):
        # Explicit admin reconciliation only after verifying old worker exited.
        actor=self.authenticate(token,True)
        if worker_exit_confirmed is not True: return 'exit_unverified'
        with self.tx() as db:
            if db.execute('SELECT stopped FROM control').fetchone()[0]: return 'stopped'
            r=db.execute('SELECT state,attempts FROM jobs WHERE id=?',(key,)).fetchone()
            if not r or r[0]!='running': return 'not_running'
            final='recoverable' if r[1]<2 else 'failed'
            db.execute('UPDATE jobs SET state=?,epoch=epoch+1 WHERE id=?',(final,key)); self.audit(db,actor,'reconciled',key); return final

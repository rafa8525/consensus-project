"""POSIX-only bounded synthetic evaluation recovery. No promotion or live tools."""
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from recursive_gateway import RecursiveGateway, RecursiveSDKGateway, VERSION, experiment

HEALING_VERSION = 'healing-cycle-v1'
MAX_ATTEMPTS = 2
TIMEOUT_SECONDS = 120

class HealingMixin:
    def __init__(self, root):
        super().__init__(root)
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS healing_evidence(owner TEXT, version TEXT, job TEXT, state TEXT, attempts INTEGER, receipt TEXT, PRIMARY KEY(owner,version))')
            db.execute('CREATE TABLE IF NOT EXISTS healing_events(id INTEGER PRIMARY KEY, owner TEXT, version TEXT, event TEXT)')

    def _event(self, db, owner, event):
        db.execute('INSERT INTO healing_events(owner,version,event) VALUES (?,?,?)',(owner,HEALING_VERSION,event))

    def _stopped(self):
        with self.tx() as db:
            return bool(db.execute('SELECT stopped FROM control').fetchone()[0])

    def _command(self):
        return [sys.executable,'-I',str(Path(__file__).resolve()),'experiment']

    def _run_experiment(self, lock_fd):
        # Inherit lock in worker: parent interruption cannot admit a second worker
        # while the original experiment process remains alive.
        with tempfile.TemporaryFile() as output:
            with subprocess.Popen(self._command(), stdout=output, stderr=subprocess.DEVNULL,
                                  env={'OPENAI_AGENTS_DISABLE_TRACING':'1'},
                                  start_new_session=True, pass_fds=(lock_fd,)) as process:
                try:
                    deadline=time.monotonic()+TIMEOUT_SECONDS
                    while process.poll() is None:
                        if self._stopped(): return 'stopped',None
                        if time.monotonic()>=deadline: return 'timeout',None
                        time.sleep(.05)
                    if process.returncode: return 'failed',None
                    output.seek(0)
                    data=output.read(262145)
                    if len(data)>262144: return 'failed',None
                    receipt=json.loads(data)
                    if (receipt.get('version')!=VERSION or receipt.get('automatic_changes') is not False
                        or receipt.get('synthetic_only') is not True
                        or receipt.get('decision')!={'batch':'rejected','read':'review_required'}):
                        return 'failed',None
                    return 'evaluated',receipt
                finally:
                    # Cancel the whole experiment process group, including crash-test children.
                    if process.poll() is None:
                        try: os.killpg(process.pid,signal.SIGKILL)
                        except ProcessLookupError: pass
                        process.wait()

    def evaluate_after_job(self,key):
        with self.tx() as db:
            row=db.execute("SELECT owner FROM jobs WHERE id=? AND state='fixture_verified' AND attempts>1",(key,)).fetchone()
        if not row: return 'not_eligible'
        owner=row[0]
        with open(self.root/('healing-'+owner+'.lock'),'a+b') as lock:
            try: fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: return 'busy'
            with self.tx() as db:
                row=db.execute('SELECT job,state,attempts FROM healing_evidence WHERE owner=? AND version=?',(owner,HEALING_VERSION)).fetchone()
                if row and row[1] in ('evaluated','stopped','exhausted'): return row[1]
                if db.execute('SELECT stopped FROM control').fetchone()[0]:
                    if row: db.execute("UPDATE healing_evidence SET state='stopped',receipt=NULL WHERE owner=? AND version=?",(owner,HEALING_VERSION))
                    return 'stopped'
                attempts=row[2] if row else 0
                if row and row[1]=='running': self._event(db,owner,'interrupted')
                if attempts>=MAX_ATTEMPTS:
                    db.execute("UPDATE healing_evidence SET state='exhausted' WHERE owner=? AND version=?",(owner,HEALING_VERSION)); return 'exhausted'
                if row: key=row[0]
                db.execute('INSERT OR REPLACE INTO healing_evidence VALUES (?,?,?,?,?,NULL)',(owner,HEALING_VERSION,key,'running',attempts+1))
                self._event(db,owner,'claimed')
            try: state,receipt=self._run_experiment(lock.fileno())
            except Exception: state,receipt='failed',None
            with self.tx() as db:
                if db.execute('SELECT stopped FROM control').fetchone()[0]: state,receipt='stopped',None
                if state not in ('evaluated','stopped') and attempts+1>=MAX_ATTEMPTS: state='exhausted'
                db.execute('UPDATE healing_evidence SET state=?,receipt=? WHERE owner=? AND version=?',(state,json.dumps(receipt,sort_keys=True) if receipt else None,owner,HEALING_VERSION))
                self._event(db,owner,state)
            return state

    def recover_evaluation(self,token):
        owner=self.authenticate(token)
        with self.tx() as db:
            row=db.execute('SELECT job FROM healing_evidence WHERE owner=? AND version=?',(owner,HEALING_VERSION)).fetchone()
        return self.evaluate_after_job(row[0]) if row else 'not_eligible'

    def improvement_report(self,token):
        owner=self.authenticate(token)
        with self.tx() as db:
            row=db.execute('SELECT job,state,attempts,receipt FROM healing_evidence WHERE owner=? AND version=?',(owner,HEALING_VERSION)).fetchone()
            events=db.execute('SELECT event FROM healing_events WHERE owner=? AND version=? ORDER BY id',(owner,HEALING_VERSION)).fetchall()
        return None if not row else {'job':row[0],'state':row[1],'attempts':row[2],'receipt':json.loads(row[3]) if row[3] else None,'events':[e[0] for e in events]}

class HealingGateway(HealingMixin,RecursiveGateway): pass
class HealingSDKGateway(HealingMixin,RecursiveSDKGateway): pass

if __name__=='__main__':
    assert sys.argv[1:]==['experiment']
    print(json.dumps(experiment(),sort_keys=True))

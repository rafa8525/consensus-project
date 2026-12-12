"""Offline sandbox only. SQLite incident memory and synthetic fallback selection."""
import sqlite3, tempfile, hashlib, subprocess, sys
from pathlib import Path
from contextlib import closing
from gate import IDS

def record(db,agent,fault,remedy):
    if agent not in IDS or fault not in ('database','config','channel','data') or remedy not in ('reopen','restore','retry'):
        raise ValueError('outside lab')
    with db: db.execute('insert into history(agent,fault,remedy) values(?,?,?)',(agent,fault,remedy))

def recall(db,agent,fault):
    row=db.execute('select remedy from history where agent=? and fault=? order by id desc limit 1',(agent,fault)).fetchone()
    return row[0] if row else None

def recover(db,agent,fault,resource,backup,digest):
    if fault not in ('config','data'): return 'escalate'
    if hashlib.sha256(backup).digest()!=digest: return 'escalate'
    if resource.exists() and hashlib.sha256(resource.read_bytes()).digest()==digest: return 'healthy'
    # Caller only provides ephemeral paths. No host connectors.
    fresh=resource.with_suffix('.candidate')
    with fresh.open('xb') as out: out.write(backup)
    if hashlib.sha256(fresh.read_bytes()).digest()!=digest: return 'escalate'
    fresh.replace(resource)
    record(db,agent,fault,'restore')
    return 'recovered'

def run():
    with tempfile.TemporaryDirectory() as t:
        base=Path(t)
        src=base/'memory.db'
        restored=base/'copy.db'
        with closing(sqlite3.connect(src)) as db:
            db.execute('create table history(id integer primary key,agent text,fault text,remedy text)')
            for i,agent in enumerate(IDS):
                for fault in ('config','data'):
                    target=base/(agent+fault)
                    good=f'synthetic-{agent}-{fault}'.encode()
                    digest=hashlib.sha256(good).digest()
                    if fault=='data': target.write_bytes(b'damaged')
                    assert recover(db,agent,fault,target,b'bad',digest)=='escalate'
                    assert recover(db,agent,fault,target,good,digest)=='recovered'
                    assert target.read_bytes()==good
                    assert recover(db,agent,fault,target,good,digest)=='healthy'
            db.execute("insert into history(agent,fault,remedy) values('ACS-01','config','retry')")
            db.rollback()
            assert recall(db,'ACS-01','config')=='restore'
            assert recall(db,'ACS-02','channel') is None
            with closing(sqlite3.connect(restored)) as copy: db.backup(copy)
        for path in (src,restored):
            subprocess.run([sys.executable,'-B',__file__,'verify',str(path)],check=True)
        print('10 synthetic recoveries, 10 invalid backups rejected, 10 repeat checks, rollback and two independent process reads OK')
if __name__=='__main__':
    if not __debug__: raise SystemExit('Assertions required')
    if len(sys.argv)==1: run()
    elif sys.argv[1]=='verify':
        with closing(sqlite3.connect(Path(sys.argv[2]).as_uri()+'?mode=ro',uri=True)) as db:
            assert db.execute('pragma integrity_check').fetchone()==('ok',)
            assert db.execute('select count(*) from history').fetchone()==(10,)
            for agent in IDS:
                for fault in ('config','data'): assert recall(db,agent,fault)=='restore'
    else: raise SystemExit(2)

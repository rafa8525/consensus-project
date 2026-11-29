"""Offline role messaging experiment. No external communication or live models."""
import hashlib, hmac, json, sqlite3, tempfile
from contextlib import closing
from pathlib import Path
from adapter import ROLES

MAX_ROUNDS = 2

def encode(job, sender, recipient, round_no, vote):
    return json.dumps([job,sender,recipient,round_no,vote], separators=(',',':')).encode()

class Mailbox:
    def __init__(self, path, keys):
        if set(keys)!=set(ROLES) or any(type(k) is not bytes or len(k)<32 for k in keys.values()) or len(set(keys.values()))!=55:
            raise ValueError('distinct role keys required')
        self.keys=dict(keys); self.path=path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS messages(job TEXT, sender TEXT, recipient TEXT, round INTEGER, vote TEXT, signature TEXT, PRIMARY KEY(job,sender,recipient,round))')
    def send(self, job, sender, recipient, round_no, vote, signature):
        if type(job) is not str or not job or len(job)>128 or sender not in ROLES or recipient not in ROLES or sender==recipient or type(round_no) is not int or not 1<=round_no<=MAX_ROUNDS or vote not in ('accept','reject','review'):
            raise ValueError('invalid message')
        expected=hmac.new(self.keys[sender],encode(job,sender,recipient,round_no,vote),hashlib.sha256).hexdigest()
        if type(signature) is not str or not hmac.compare_digest(expected,signature): raise PermissionError('invalid signature')
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT vote,signature FROM messages WHERE job=? AND sender=? AND recipient=? AND round=?',(job,sender,recipient,round_no)).fetchone()
            if row:
                if row!=(vote,signature): raise ValueError('conflicting replay')
                return False
            db.execute('INSERT INTO messages VALUES (?,?,?,?,?,?)',(job,sender,recipient,round_no,vote,signature))
            return True
    def inbox(self, job, recipient, proof):
        if recipient not in ROLES or type(proof) is not bytes or not hmac.compare_digest(self.keys[recipient],proof): raise PermissionError('invalid reader')
        with closing(sqlite3.connect(self.path)) as db:
            rows=db.execute('SELECT sender,round,vote,signature FROM messages WHERE job=? AND recipient=? ORDER BY round,sender',(job,recipient)).fetchall()
        for sender,r,vote,sig in rows:
            if sender not in ROLES or not hmac.compare_digest(hmac.new(self.keys[sender],encode(job,sender,recipient,r,vote),hashlib.sha256).hexdigest(),sig): raise ValueError('corrupted message')
        return [(s,r,v) for s,r,v,_ in rows]

def evaluate():
    # Ephemeral synthetic credentials; never stored in database or sent externally.
    import secrets
    keys={r:secrets.token_bytes(32) for r in ROLES}; roles=list(ROLES); job='fixture-collaboration'
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'messages.db'; box=Mailbox(path,keys)
        inserted=0; reused=0
        for i,s in enumerate(roles):
            dest=roles[(i+1)%55]; vote='reject' if i==0 else 'accept'
            sig=hmac.new(keys[s],encode(job,s,dest,1,vote),hashlib.sha256).hexdigest()
            inserted+=box.send(job,s,dest,1,vote,sig)
        box=Mailbox(path,keys)
        for i,s in enumerate(roles):
            dest=roles[(i+1)%55]; vote='reject' if i==0 else 'accept'
            sig=hmac.new(keys[s],encode(job,s,dest,1,vote),hashlib.sha256).hexdigest()
            reused+=not box.send(job,s,dest,1,vote,sig)
        for i,s in enumerate(roles):
            received=[m for m in box.inbox(job,s,keys[s]) if m[1]==1]; assert len(received)==1
            vote='review' if received[0][2]=='reject' else 'accept'; dest=roles[(i+1)%55]
            sig=hmac.new(keys[s],encode(job,s,dest,2,vote),hashlib.sha256).hexdigest()
            inserted+=box.send(job,s,dest,2,vote,sig)
        review=sum(v=='review' for r in roles for _,rnd,v in box.inbox(job,r,keys[r]) if rnd==2)
        return dict(roles=55,messages=inserted,replays=reused,rounds=2,conflicts_referred=review,automatic_changes=False,synthetic_only=True,status='review_required')

"""Synthetic outcome learning; no automatic code or policy changes."""
from natural_gateway import NaturalGateway, NaturalSDKGateway, canonicalize

class LearningMixin:
    def __init__(self, root):
        super().__init__(root)
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS lessons (job TEXT PRIMARY KEY, owner TEXT NOT NULL, goal TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL)')
    def refresh(self):
        # Derive only from committed terminal jobs, including after a restart.
        with self.tx() as db:
            for key, owner, objective, state, attempts in db.execute("SELECT id,owner,objective,state,attempts FROM jobs WHERE state IN ('fixture_verified','failed','stopped')").fetchall():
                db.execute('INSERT OR IGNORE INTO lessons VALUES (?,?,?,?,?)',(key,owner,canonicalize(objective),state,attempts))
    def work(self, key, **kwargs):
        result=super().work(key, **kwargs)
        self.refresh()
        return result
    def learning_report(self, token):
        owner=self.authenticate(token)
        self.refresh()
        with self.tx() as db:
            rows=db.execute('SELECT goal,state,attempts FROM lessons WHERE owner=? ORDER BY goal,job',(owner,)).fetchall()
        summary={}
        for goal,state,attempts in rows:
            s=summary.setdefault(goal,dict(completed=0,failed=0,stopped=0,retries=0))
            s[{'fixture_verified':'completed','failed':'failed','stopped':'stopped'}[state]]+=1
            s['retries']+=max(0,attempts-1)
        return {'synthetic_only':True,'goals':summary,'proposals':[{'goal':g,'recommendation':'review bounded retry outcomes','status':'review_required'} for g,s in summary.items() if s['retries'] or s['failed']], 'automatic_changes':False}

class LearningGateway(LearningMixin,NaturalGateway): pass
class LearningSDKGateway(LearningMixin,NaturalSDKGateway): pass

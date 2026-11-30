"""Research-only planning proposal endpoint; never executes proposed actions."""
import hashlib,json,re
from healing_gateway import HealingGateway, HealingSDKGateway
from planning_experiment import fit,order,TRAIN

class PlanningMixin:
    def __init__(self,root):
        super().__init__(root)
        self.model=fit()
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS planning_proposals(owner TEXT, digest TEXT, receipt TEXT NOT NULL, PRIMARY KEY(owner,digest))')
    def propose_plan(self,token,tasks):
        owner=self.authenticate(token)
        if owner not in ('admin','reader'):raise PermissionError('planning research scope denied')
        if type(tasks) is not list or len(tasks)!=3 or any(type(x) is not str or not re.fullmatch(r'[a-z]{1,24} [a-z]{1,32}',x) for x in tasks):raise ValueError('unsupported task format')
        key=hashlib.sha256(json.dumps(sorted(tasks)).encode()).hexdigest()
        with self.tx() as db:
            if db.execute('SELECT stopped FROM control').fetchone()[0]:raise PermissionError('stopped')
            existing=db.execute('SELECT receipt FROM planning_proposals WHERE owner=? AND digest=?',(owner,key)).fetchone()
            if existing:return json.loads(existing[0])
            # Do not extrapolate to unknown combinations of known verbs.
            actions={x.split()[0] for x in tasks}
            answer=order(self.model,sorted(tasks)) if any(actions==set(s) for s in TRAIN) else None
            receipt={'state':'review_required' if answer else 'abstained','proposal':list(answer) if answer else None,'automatic_changes':False,'live_complete':False,'research_only':True}
            db.execute('INSERT INTO planning_proposals VALUES (?,?,?)',(owner,key,json.dumps(receipt,sort_keys=True)))
            self.audit(db,owner,'planning_proposal',key)
            return receipt

class PlanningGateway(PlanningMixin, HealingGateway): pass
class PlanningSDKGateway(PlanningMixin, HealingSDKGateway): pass

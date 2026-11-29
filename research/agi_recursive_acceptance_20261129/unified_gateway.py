"""One bounded synthetic job: parallel role work, message exchange, plan and learning."""
import asyncio, hashlib, hmac, json
from adapter import ROLES
from collaboration import Mailbox, encode
from flexible_gateway import authorize, STAMP, FIXTURES
from natural_gateway import canonicalize
from learning_gateway import LearningGateway
from parallel_evaluation import run
from improvement_evaluator import ASSIGNMENTS
from planner import Planner
from sdk_bridge import sdk_evidence


def collaborate(path, identity, rows):
    # Reproducible PUBLIC fixture keys: not security credentials; no live authentication.
    keys = {r: hashlib.sha256(('public-fixture:'+identity+':'+r).encode()).digest() for r in ROLES}
    roles = list(ROLES)
    box = Mailbox(path, keys)
    expected = {(r,a,'fixture:'+r+':'+a) for r,a in ASSIGNMENTS}
    if set(map(tuple,rows)) != expected or len(rows)!=55:
        raise ValueError('incomplete or invalid role evidence')
    inserted = 0
    for rnd in (1,2):
        for i,r in enumerate(roles):
            recipient=roles[(i+1)%55]
            if rnd==2 and [m for m in box.inbox(identity,r,keys[r]) if m[1]==1] != [(roles[(i-1)%55],1,'accept')]:
                raise ValueError('unexpected dependency evidence')
            sig=hmac.new(keys[r],encode(identity,r,recipient,rnd,'accept'),hashlib.sha256).hexdigest()
            inserted += box.send(identity,r,recipient,rnd,'accept',sig)
    for i,r in enumerate(roles):
        if box.inbox(identity,r,keys[r]) != [(roles[(i-1)%55],1,'accept'),(roles[(i-1)%55],2,'accept')]:
            raise ValueError('message verification failed')
    return dict(messages=110,new_messages=inserted,rounds=2,fixture_only=True)

class UnifiedGateway(LearningGateway):
    def execute_job(self,path,failures,actor,objective):
        goals,permitted=authorize(actor,canonicalize(objective))
        path.mkdir(exist_ok=True)
        identity=hashlib.sha256(json.dumps([path.name,actor,goals,sorted(permitted)]).encode()).hexdigest()
        parallel=run(path/'parallel.db',8,failures,delay=0)
        result=dict(status='incomplete',roles=len(parallel['rows']),reused=parallel['reused'],live_complete=False,
                    parallel={k:parallel[k] for k in ('calls','unique_calls','peak','integrity')},automatic_changes=False)
        if parallel['errors'] or parallel['integrity']!='ok' or len(parallel['rows'])!=55:
            return result
        result['collaboration']=collaborate(path/'messages.db',identity,parallel['rows'])
        p=Planner(path/'plans')
        try:
            plan=p.run(list(goals),sorted(permitted),identity,STAMP,{k:v for k,v in FIXTURES.items() if k in permitted},STAMP)
        finally: p.close()
        result.update(status='fixture_procedure_verified' if plan['procedure_verified'] else 'incomplete',
                      goals=goals,plan=plan['plan'],procedure_verified=plan['procedure_verified'],
                      underlying_obligations_confirmed=plan['objectives_confirmed'],results=plan['results'])
        return result

class UnifiedSDKGateway(UnifiedGateway):
    def execute_job(self,path,failures,actor,objective):
        authorize(actor,canonicalize(objective))
        evidence=asyncio.run(sdk_evidence())
        result=super().execute_job(path,failures,actor,objective)
        result['sdk_evidence']=evidence
        return result

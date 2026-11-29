"""Bounded extension of the certified gateway. Synthetic data only; no live tools."""
import asyncio
import hashlib
import json
from adapter import Adapter, FixtureProvider, ROLES
from execution_gateway import Gateway
from planner import Planner, SKILLS
from sdk_bridge import sdk_evidence

# Trusted fixture policy, never inferred from a prompt or provider content.
READS = {'admin': frozenset({'calendar','bills','packages'}),
         'reader': frozenset({'calendar','bills','packages'}),
         'other': frozenset({'calendar'})}
INTENTS = {'prepare morning briefing':'overview', 'morning briefing':'overview',
           'track appointment':'appointment_tracking', 'track appointments':'appointment_tracking',
           'track bill':'bill_tracking', 'track bills':'bill_tracking'}
STAMP = '2026-11-29T12:00:00-08:00'
FIXTURES = {'calendar':[{'status':'confirmed','summary':'synthetic appointment'}],
            'bills':[{'id':'synthetic-bill'}], 'packages':[]}

def interpret(objective):
    if type(objective) is not str or not objective.isascii() or len(objective)>256:
        raise ValueError('invalid objective')
    clauses=' '.join(objective.lower().split()).split(' and ')
    if not 1<=len(clauses)<=3 or any(c not in INTENTS for c in clauses):
        raise ValueError('unsupported objective')
    goals=tuple(sorted({INTENTS[c] for c in clauses}))
    if len(goals)!=len(clauses): raise ValueError('duplicate objective')
    return goals

def authorize(actor, objective):
    goals=interpret(objective)
    permitted=READS.get(actor,frozenset())
    covered=set().union(*(provides for needs,provides in SKILLS.values() if needs<=permitted))
    if not set(goals)<=covered: raise PermissionError('missing fixture read permission')
    return goals,permitted

class FlexibleGateway(Gateway):
    def allows(self, actor, objective):
        try: authorize(actor,objective); return True
        except (ValueError,PermissionError): return False

    def execute_job(self,path,failures,actor,objective):
        goals,permitted=authorize(actor,objective)  # Recheck at execution boundary.
        path.mkdir(exist_ok=True)
        identity=hashlib.sha256(json.dumps([actor,goals,sorted(permitted)]).encode()).hexdigest()
        a=Adapter(path/'roles.db',FixtureProvider(failures))
        try:
            assignments=[(r,('synthetic_plan','synthetic_review','synthetic_evaluation')[i%3]) for i,r in enumerate(ROLES)]
            roles=a.run(identity,assignments)
        finally: a.close()
        result={'status':'incomplete','roles':len(roles['results']),
                'reused':sum(v=='reused' for v in roles['results'].values()),'live_complete':False}
        if not roles['fixture_complete']: return result
        p=Planner(path/'plans')
        try:
            plan=p.run(list(goals),sorted(permitted),identity,STAMP,
                       {k:v for k,v in FIXTURES.items() if k in permitted},STAMP)
        finally: p.close()
        result.update(status='fixture_procedure_verified' if plan['procedure_verified'] else 'incomplete',
                      goals=goals, plan=plan['plan'], procedure_verified=plan['procedure_verified'],
                      underlying_obligations_confirmed=plan['objectives_confirmed'],
                      results=plan['results'])
        return result

class FlexibleSDKGateway(FlexibleGateway):
    def execute_job(self,path,failures,actor,objective):
        authorize(actor,objective)
        # Same verified SDK role/handoff/tool smoke check; not a live planner.
        evidence=asyncio.run(sdk_evidence())
        result=super().execute_job(path,failures,actor,objective)
        result['sdk_evidence']=evidence
        return result

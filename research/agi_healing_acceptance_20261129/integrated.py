"""Offline integration of existing research components; no live transport."""
import json
from pathlib import Path
from datetime import date
from adapter import Adapter, FixtureProvider, ROLES
from standalone import run_fixture, FixtureTransport
from orchestrator import digest
OBJECTIVE='prepare morning briefing'
POLICY={'has_more':False,'results':[{'type':'paragraph','paragraph':{'rich_text':[{'plain_text':'OpenClaw functional parity. No additional spending, new schedules, production changes or independent agent activation. Single-prompt operating protocol'}]}}]}
FIXTURES={'policy':POLICY,'calendar':{'items':[{'status':'confirmed'}]},'bills':{'messages':[{'id':'synthetic-bill'}]},'packages':{'messages':[]}}
def run(path, objective=OBJECTIVE, failures=(), fixtures=None):
    if objective != OBJECTIVE: raise PermissionError('unsupported objective')
    fixtures=FIXTURES if fixtures is None else fixtures
    path=Path(path);path.mkdir(exist_ok=True)
    job=digest([objective,fixtures])
    a=Adapter(path/'roles.db',FixtureProvider(failures))
    try: roles=a.run(job,[(r,'synthetic_review') for r in ROLES])
    finally:a.close()
    if not roles['fixture_complete']: return {'status':'incomplete','live_complete':False,'roles':len(roles['results']),'reused':sum(v=='reused' for v in roles['results'].values())}
    f=FixtureTransport(fixtures)
    result=run_fixture(path/job,date(2026,11,29),'2026-11-29T08:00:00-08:00',f)
    sources=result['source_scope']
    complete=result['procedure_verified'] and not any(v['pagination_pending'] for v in sources.values())
    return {'status':'fixture_procedure_verified' if complete else 'incomplete','live_complete':False,'roles':len(roles['results']),'reused':sum(v=='reused' for v in roles['results'].values()),'sources':sources,'source_reads':f.calls,'underlying_obligations_confirmed':False}
if __name__=='__main__':
 import tempfile
 with tempfile.TemporaryDirectory() as p:
    print(json.dumps(run(p,failures=['AGI-25']),indent=2)); print(json.dumps(run(p),indent=2))

"""Research-only handoff of sanitized connector query summaries.
The caller supplies query metadata; this module has no connector credentials.
Notion policy booleans are caller-attested, not an authentication mechanism.
"""
from orchestrator import Orchestrator, digest
from pathlib import Path

def run(path, snapshot, observed):
    if set(snapshot) != {'calendar','bills','packages','policy'}:
        raise ValueError('unexpected source fields')
    policy=snapshot['policy']
    if policy != {'roadmap_present':True,'bounded_policy_present':True,'single_prompt_protocol_present':True}:
        raise PermissionError('required policy evidence missing')
    fixtures={}
    for k in ('calendar','bills','packages'):
        row=snapshot[k]
        if type(row) is not dict or set(row)!={'count','more'} or type(row['count']) is not int or not 0<=row['count']<=50 or type(row['more']) is not bool:
            raise ValueError('invalid aggregate')
        # A result count is not proof that an underlying obligation is complete.
        fixtures[k]={'query_matches':row['count'],'pagination_pending':row['more'],'meaning':'calendar_records_returned' if k=='calendar' else 'unreviewed_message_candidates','completion':'unverified'}
    o=Orchestrator(path)
    try:
        jid=o.submit('prepare morning briefing',['calendar','bills','packages'],digest([snapshot,observed]),observed,fixtures,observed)
        result=o.run(jid)
        # Existing worker receipts verify processing, not correctness of provider data.
        actual=result['result']
        return {'job':jid,'source_scope':fixtures,'policy_gate':'passed','procedure_verified':bool(actual and actual['procedure_verified']),'underlying_obligations_confirmed':False,'full_briefing_verified':False,'task_states':result['tasks'],'message_count':result['messages'],'external_writes':0,'paid_api_calls':0,'mode':'connector_summary_handoff_not_direct_connector_runtime'}
    finally:o.close()

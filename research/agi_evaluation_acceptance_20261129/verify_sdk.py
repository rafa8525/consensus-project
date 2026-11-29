"""Explicit remote acceptance runner. Never starts a service."""
import json, tempfile, os
from importlib.metadata import version
from sdk_bridge import SDKGateway
from execution_gateway import OBJECTIVE
from transport import Transport

def require(value, message):
    if not value: raise RuntimeError(message)

def main():
    require(version('openai-agents')=='0.26.0','SDK unavailable/wrong version')
    with tempfile.TemporaryDirectory() as tmp:
        g=SDKGateway(tmp); t=Transport(g); auth='Bearer fixture-reader'
        body=json.dumps({'id':'sdk-integration','objective':OBJECTIVE}).encode()
        require(t.request('POST','/tasks',auth,body)[2]=={'state':'queued'},'submission')
        require(t.request('POST','/tasks',auth,body)[2]=={'state':'queued'},'duplicate')
        require(g.work('sdk-integration',inject_failure=True)=='recoverable','recovery state')
        g=SDKGateway(tmp); t=Transport(g)
        require(g.work('sdk-integration')=='fixture_verified','recovery completion')
        code,_,data=t.request('GET','/tasks/sdk-integration',auth)
        require(code==200 and data['attempts']==2 and data['state']=='fixture_verified','status')
        result=data['result']; e=result['sdk_evidence']
        require(e=={'sdk_version':'0.26.0','sdk_roles':55,'handoffs':1,'tool_calls':1,'mode':'scripted_synthetic'},'SDK evidence')
        require(result['reused']==54 and result['live_complete'] is False,'fixture recovery')
        require(t.request('GET','/tasks/sdk-integration','Bearer fixture-other')[0]==403,'ownership')
        require(g.work('sdk-integration')=='not_claimed','duplicate execution')
        g.stop('fixture-admin')
        require(t.request('POST','/tasks',auth,body)[0]==409,'stop')
        print(json.dumps({'status':'SDK_GATEWAY_INTEGRATION_PASSED','sdk_evidence':e,'attempts':data['attempts'],'fixture_results_reused':result['reused'],'live_complete':False},sort_keys=True))
if __name__=='__main__': main()

"""Strictly synthetic SDK integration; no fallback, network listeners or real credentials."""
import asyncio
from importlib.metadata import version
from execution_gateway import Gateway
from adapter import ROLES
from integrated import run

async def sdk_evidence():
    from agents import Agent, Runner, RunConfig, function_tool, handoff
    from agents.testing import ScriptedModel, assistant_message, function_call
    if version('openai-agents') != '0.26.0':
        raise RuntimeError('unexpected SDK version')
    config=RunConfig(tracing_disabled=True)
    limit=asyncio.Semaphore(5)
    async def one(role):
        async with limit:
            expected='fixture:'+role.id
            model=ScriptedModel([[assistant_message(expected)]])
            agent=Agent(name=role.id+' '+role.name, model=model)
            result=await Runner.run(agent,'Synthetic role check',run_config=config,max_turns=2)
            model.assert_complete()
            if result.final_output!=expected or len(model.calls)!=1:
                raise ValueError('role evidence mismatch')
            return role.id
    ids=await asyncio.gather(*(one(r) for r in ROLES.values()))
    if len(ids)!=55 or set(ids)!=set(ROLES): raise ValueError('role coverage mismatch')
    observed=[]
    @function_tool
    def read_fixture() -> str:
        """Read an artificial appointment, never a connected account."""
        observed.append('synthetic appointment')
        return 'synthetic appointment'
    finish_model=ScriptedModel([[function_call('read_fixture',{},call_id='fixture_read')],[assistant_message('fixture complete')]])
    finish=Agent(name='AGI-23 Context Weaver',model=finish_model,tools=[read_fixture])
    start_model=ScriptedModel([[function_call('transfer_to_fixture',{},call_id='fixture_transfer')]])
    start=Agent(name='AGI-15 Hive Mother',model=start_model,handoffs=[handoff(finish,tool_name_override='transfer_to_fixture')])
    result=await Runner.run(start,'Prepare synthetic morning briefing',run_config=config,max_turns=5)
    start_model.assert_complete(); finish_model.assert_complete()
    if result.last_agent is not finish or result.final_output!='fixture complete' or observed!=['synthetic appointment']:
        raise ValueError('handoff/tool evidence mismatch')
    return {'sdk_version':version('openai-agents'),'sdk_roles':len(ids),'handoffs':1,'tool_calls':len(observed),'mode':'scripted_synthetic'}

class SDKGateway(Gateway):
    def execute_fixture(self,path,failures):
        # No fixture-only fallback if actual SDK import or execution fails.
        evidence=asyncio.run(sdk_evidence())
        result=run(path,failures=failures)
        result['sdk_evidence']=evidence
        return result

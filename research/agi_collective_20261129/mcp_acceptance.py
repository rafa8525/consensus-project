"""Actual MCP stdio roundtrip against pinned original gateway; synthetic only."""
import asyncio, os, sys, tempfile, warnings
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from execution_gateway import Gateway, OBJECTIVE
from mcp_readonly import build
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def check(root):
    g=Gateway(root)
    try:
        build(g)
    except PermissionError:
        pass
    else:
        raise AssertionError("simulation opt-in absent")
    assert g.submit("fixture-reader","job",OBJECTIVE)=="queued"
    assert g.submit("fixture-other","private",OBJECTIVE)=="queued"
    assert g.work("job",inject_failure=True)=="recoverable"
    params=StdioServerParameters(command=sys.executable,args=["-I",__file__,"server",root],env={"PATH":"/usr/bin:/bin","HOME":os.environ["HOME"],"OPENAI_AGENTS_DISABLE_TRACING":"1"})
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools=await session.list_tools()
            assert [t.name for t in tools.tools]==["read_job"]
            async def read_job(key):
                return await session.call_tool("read_job",{"job_id":key})
            r=await read_job("job")
            assert not r.isError and r.structuredContent["state"]=="recoverable"
            assert g.work("job")=="fixture_verified"
            r=await read_job("job")
            assert not r.isError
            assert r.structuredContent=={"state":"fixture_verified","attempts":2,"roles":55,"fixture_only":True,"live_complete":False}
            for key in ("private","missing","../escape"):
                assert (await read_job(key)).isError
            assert (await session.call_tool("send_email",{})).isError
            assert (await session.call_tool("read_job",{})).isError
            assert g.status("fixture-other","private")["state"]=="queued"
            assert g.status("fixture-reader","job")["result"]["reused"]==54
    print("MCP_STDIO_ACCEPTANCE_PASSED roles=55 recovered=54 denied=5 external_writes=0 live_agents=0",flush=True)

if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="server":
        build(Gateway(sys.argv[2]),simulation=True).run(transport="stdio")
    else:
        with tempfile.TemporaryDirectory() as root:
            asyncio.run(check(root))

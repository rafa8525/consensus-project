"""Synthetic-only read-only MCP adapter. No listener, credentials or live tools."""
import re
from mcp.server.fastmcp import FastMCP

def build(gateway, *, simulation=False):
    if simulation is not True:
        raise PermissionError("simulation required")
    server = FastMCP("AGI synthetic evidence")
    @server.tool()
    def read_job(job_id: str) -> dict:
        """Read a synthetic job owned by the fixture reader. No external writes."""
        if type(job_id) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id):
            raise ValueError("invalid job ID")
        try:
            row = gateway.status("fixture-reader", job_id)
        except PermissionError:
            raise ValueError("job unavailable") from None
        result = row.get("result")
        return {"state":row["state"],"attempts":row["attempts"],
                "roles":result.get("roles",0) if result else 0,
                "fixture_only":True,"live_complete":False}
    return server

"""Synthetic-only read-only MCP adapter. No listener, credentials or live tools."""
import re
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

class JobEvidence(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    state: Literal['queued','running','recoverable','fixture_verified','failed','stopped']
    attempts: int = Field(ge=0, le=2)
    roles: int = Field(ge=0, le=55)
    fixture_only: Literal[True]
    live_complete: Literal[False]

def build(gateway, *, simulation=False):
    if simulation is not True:
        raise PermissionError("simulation required")
    server = FastMCP("AGI synthetic evidence")
    @server.tool(structured_output=True)
    def read_job(job_id: str) -> JobEvidence:
        """Read a synthetic job owned by the fixture reader. No external writes."""
        if type(job_id) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id):
            raise ValueError("invalid job ID")
        try:
            row = gateway.status("fixture-reader", job_id)
        except PermissionError:
            raise ValueError("job unavailable") from None
        result = row.get("result")
        return JobEvidence(state=row["state"], attempts=row["attempts"],
                           roles=result.get("roles",0) if result else 0,
                           fixture_only=True, live_complete=False)
    return server

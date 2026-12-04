"""
PulseOps MCP Server — Model Context Protocol server exposing read-only
Engineering Operations intelligence tools and resources over stdio / HTTP.

Least-Privilege Boundary:
- Exposes read-only lookup and discovery tools (search_docs, get_service,
  list_open_prs, get_pr, list_tickets) and read-only resources.
- Write-side HITL tools (create_ticket_draft, summarize_pr) remain strictly
  guarded inside the agent orchestrator's local transaction & idempotency layer.

Run standalone:
    python -m app.mcp_server.server
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

# Ensure project root is importable when launched as a subprocess
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if sys.platform == "win32":
    try:
        import pywintypes  # noqa: F401
    except ImportError:
        import site
        for _sp in site.getsitepackages():
            for _sub in ("win32", os.path.join("win32", "lib"), "Pythonwin"):
                _cand = os.path.join(_sp, _sub)
                if os.path.isdir(_cand) and _cand not in sys.path:
                    sys.path.append(_cand)
        try:
            import pywin32_bootstrap  # noqa: F401
        except ImportError:
            pass

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from app.config import settings
from app.db.database import init_db
from app.tools.implementations import (
    get_pr as _get_pr,
    get_service as _get_service,
    list_open_prs as _list_open_prs,
    list_tickets as _list_tickets,
    search_docs as _search_docs,
)

# Initialize SQLite schema & FTS5 index on MCP server startup
init_db()

mcp = MCPServer(
    name="pulseops-engops-mcp",
    instructions=(
        "PulseOps Engineering Operations MCP Server for Northstar Checkout. "
        "Provides read-only access to internal runbooks (FTS5/RRF), service catalog, "
        "pull requests, and operational incidents/drafts."
    ),
)

_READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)


@mcp.tool(annotations=_READ_ONLY)
def search_docs(query: str, top_k: int = 3) -> Dict[str, Any]:
    """Search internal engineering documentation and on-call runbooks for answers and triage procedures."""
    return _search_docs(query=query, top_k=top_k)


@mcp.tool(annotations=_READ_ONLY)
def get_service(service_name_or_id: str) -> Dict[str, Any]:
    """Retrieve service inventory metadata, owner team, SLO, on-call handle, and dependencies."""
    return _get_service(service_name_or_id=service_name_or_id)


@mcp.tool(annotations=_READ_ONLY)
def list_open_prs(service_id: Optional[str] = None) -> Dict[str, Any]:
    """List open pull requests with authors, file changes, and risk ratings, optionally filtered by service."""
    return _list_open_prs(service_id=service_id)


@mcp.tool(annotations=_READ_ONLY)
def get_pr(pr_number: int) -> Dict[str, Any]:
    """Fetch detailed metadata, files changed, and diff summary for a specific pull request number."""
    return _get_pr(pr_number=pr_number)


@mcp.tool(annotations=_READ_ONLY)
def list_tickets(
    service_id: Optional[str] = None,
    severity: Optional[str] = None,
    include_drafts: bool = True,
) -> Dict[str, Any]:
    """List existing operational incidents, historical tickets, and locally created draft tickets."""
    return _list_tickets(service_id=service_id, severity=severity, include_drafts=include_drafts)


@mcp.resource("pulseops://services", mime_type="application/json")
def resource_services_catalog() -> str:
    """Full Northstar Checkout microservice inventory JSON."""
    path = settings.data_dir / "services.json"
    return path.read_text(encoding="utf-8") if path.exists() else "[]"


@mcp.resource("pulseops://prs", mime_type="application/json")
def resource_pull_requests() -> str:
    """Northstar Checkout pull requests metadata JSON."""
    path = settings.data_dir / "prs.json"
    return path.read_text(encoding="utf-8") if path.exists() else "[]"


def main() -> None:
    parser = argparse.ArgumentParser(description="PulseOps Engineering Ops MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default="stdio",
        help="MCP transport mode (default: stdio)",
    )
    args = parser.parse_args()
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()

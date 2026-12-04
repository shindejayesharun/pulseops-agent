import pytest
from app.agent.orchestrator import PulseOpsOrchestrator
from app.config import settings
from app.db.database import init_db
from app.mcp_server.client import mcp_client
from app.tools.registry import MCP_TOOL_NAMES, dispatch_tool


@pytest.fixture(autouse=True)
def setup_db():
    init_db()


def test_mcp_server_discovery():
    tools = mcp_client.list_tools()
    tool_names = {t["name"] for t in tools}
    assert MCP_TOOL_NAMES.issubset(tool_names)

    resources = mcp_client.list_resources()
    uris = {r["uri"] for r in resources}
    assert "pulseops://services" in uris
    assert "pulseops://prs" in uris


def test_mcp_tool_execution():
    svc = mcp_client.call_tool("get_service", {"service_name_or_id": "checkout-api"})
    assert svc["found"] is True
    assert svc["service"]["slo_availability"] == 99.95

    docs = mcp_client.call_tool("search_docs", {"query": "circuit breaker", "top_k": 2})
    assert docs["count"] > 0

    prs = mcp_client.call_tool("list_open_prs", {})
    assert prs["count"] >= 3


def test_dispatch_routes_reads_via_mcp_and_writes_locally(monkeypatch):
    monkeypatch.setattr(settings, "mcp_enabled", True)

    read_res = dispatch_tool("get_service", {"service_name_or_id": "fraud-detector"})
    assert read_res["ok"] is True
    assert read_res["transport"] == "mcp"
    assert read_res["result"]["service"]["team"] == "security"


def test_orchestrator_hybrid_mcp_and_hitl_chain(monkeypatch):
    monkeypatch.setattr(settings, "mcp_enabled", True)
    orch = PulseOpsOrchestrator(mode="mock")
    res = orch.run_turn(
        "pytest_mcp_chain",
        "Find who owns checkout-api and create a P3 ticket draft for missing runbook section.",
    )
    traces = res["tool_traces"]
    assert len(traces) == 2
    assert traces[0]["tool_name"] == "get_service"
    assert traces[0]["transport"] == "mcp"
    assert traces[1]["tool_name"] == "create_ticket_draft"
    assert traces[1]["transport"] == "local_hitl"

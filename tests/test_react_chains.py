import pytest
from app.agent.orchestrator import PulseOpsOrchestrator
from app.config import settings
from app.db.database import init_db
from app.db.repository import repo


@pytest.fixture(autouse=True)
def setup_db():
    init_db()
    created_ids = []
    yield created_ids
    for lid in created_ids:
        repo.delete_lesson(lid)


def test_five_tool_conditional_react_triage(monkeypatch):
    monkeypatch.setattr(settings, "mcp_enabled", True)
    orch = PulseOpsOrchestrator(mode="mock")

    res = orch.run_turn(
        "react_5_tool_triage",
        "Investigate active P1 incidents, look up the affected service owner, check the checkout latency runbook, inspect open PRs for that service, and create a P1 follow-up ticket draft.",
    )
    traces = res["tool_traces"]
    tools = [t["tool_name"] for t in traces]
    transports = [t["transport"] for t in traces]

    assert tools == [
        "list_tickets",
        "get_service",
        "search_docs",
        "list_open_prs",
        "create_ticket_draft",
    ]
    assert transports == ["mcp", "mcp", "mcp", "mcp", "local_hitl"]
    assert res["step_count"] == 5
    assert "INC-201" in res["response"]
    assert "payments" in res["response"]


def test_four_tool_conditional_branch_skips_duplicate_ticket(monkeypatch):
    monkeypatch.setattr(settings, "mcp_enabled", True)
    orch = PulseOpsOrchestrator(mode="mock")

    res = orch.run_turn(
        "react_4_tool_branch",
        "Check if pricing-engine already has an open runbook ticket; do not create a duplicate ticket if one exists, and instead inspect and summarize open PR #102.",
    )
    tools = [t["tool_name"] for t in res["tool_traces"]]

    assert tools == ["get_service", "list_tickets", "get_pr", "summarize_pr"]
    assert "create_ticket_draft" not in tools
    assert "TICK-301" in res["response"]


def test_four_step_react_with_self_learning(setup_db, monkeypatch):
    monkeypatch.setattr(settings, "self_learning_enabled", True)
    monkeypatch.setattr(settings, "auto_promote_lessons", True)
    monkeypatch.setattr(settings, "mcp_enabled", True)

    for lsn in repo.list_lessons():
        if "payments-gw" in lsn["trigger_pattern"].lower() or "payments-gw" in lsn["correction_rule"].lower():
            repo.delete_lesson(lsn["id"])

    orch = PulseOpsOrchestrator(mode="mock")

    # Turn 1: Misses on payments-gw -> recovers to payment-gateway -> completes 4-tool triage -> captures lesson
    r1 = orch.run_turn(
        "react_sl_t1",
        "Triage payments-gw: check its dependencies, open tickets, open PRs, and payment API spec.",
    )
    tools1 = [t["tool_name"] for t in r1["tool_traces"]]
    assert tools1 == ["get_service", "get_service", "list_tickets", "list_open_prs", "search_docs"]
    assert r1["tool_traces"][0]["result"].get("found") is False
    assert r1["tool_traces"][1]["result"].get("found") is True
    assert len(r1["captured_lessons"]) == 1
    setup_db.append(r1["captured_lessons"][0]["id"])

    # Turn 2: Recalls lesson -> zero mistakes, 4 clean MCP calls!
    r2 = orch.run_turn(
        "react_sl_t2",
        "Triage payments-gw: check its dependencies, open tickets, open PRs, and payment API spec.",
    )
    tools2 = [t["tool_name"] for t in r2["tool_traces"]]
    assert tools2 == ["get_service", "list_tickets", "list_open_prs", "search_docs"]
    assert all(t["result"].get("found", True) is not False for t in r2["tool_traces"])
    assert len(r2["recalled_lessons"]) >= 1
    assert "99.99%" in r2["response"]

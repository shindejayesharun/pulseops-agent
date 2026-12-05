import re
import uuid
from typing import Any, Dict, List
from app.agent.providers.base import BaseLLMProvider


class MockLLMProvider(BaseLLMProvider):
    """
    Deterministic rule-based state machine planner.
    Enables 100% offline, reproducible testing and evaluation with zero external API dependencies.
    """

    def plan_next_step(
        self,
        messages: List[Dict[str, Any]],
        tool_definitions: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        # Extract initial user query and any injected learned lessons
        user_query = ""
        system_prompt = ""
        for m in messages:
            if m.get("role") == "user":
                user_query = m.get("content", "")
            elif m.get("role") == "system":
                system_prompt += "\n" + (m.get("content") or "")

        q_lower = user_query.lower()
        sys_lower = system_prompt.lower()

        # Collect executed tool names & results from history
        executed_tools = []
        tool_results_by_name: Dict[str, Any] = {}
        last_tool_name = None
        last_tool_result = None

        for m in messages:
            if m.get("role") == "tool":
                tname = m.get("name")
                if tname:
                    executed_tools.append(tname)
                    last_tool_name = tname
                    last_tool_result = m.get("content")
                    tool_results_by_name[tname] = last_tool_result

        # -------------------------------------------------------------
        # 0. Self-Learning Alias & Learned Guideline Awareness
        # -------------------------------------------------------------
        if "payments-gw" in q_lower:
            wants_full_triage = any(k in q_lower for k in ("triage", "open pr", "tickets", "dependencies"))
            has_learned_mapping = "payment-gateway" in sys_lower or "svc-payment-gw" in sys_lower

            if "get_service" not in executed_tools:
                target_svc = "payment-gateway" if has_learned_mapping else "payments-gw"
                return self._call_tool("get_service", {"service_name_or_id": target_svc})

            last_svc = tool_results_by_name.get("get_service", {})
            if isinstance(last_svc, dict) and last_svc.get("found") is False:
                return self._call_tool("get_service", {"service_name_or_id": "payment-gateway"})

            if wants_full_triage:
                if "list_tickets" not in executed_tools:
                    return self._call_tool("list_tickets", {"service_id": "svc-payment-gw"})
                if "list_open_prs" not in executed_tools:
                    return self._call_tool("list_open_prs", {"service_id": "svc-payment-gw"})
                if "search_docs" not in executed_tools:
                    return self._call_tool("search_docs", {"query": "payment gateway idempotency api spec"})
                return self._final_answer(
                    "Completed multi-step triage for `payments-gw` (**payment-gateway**, `svc-payment-gw`):\n"
                    "- **SLO**: 99.99% (`payments` team, `@payments-oncall`)\n"
                    "- **Dependencies**: `svc-ledger`, `external:stripe`\n"
                    "- **Tickets**: `TICK-302` (P4, open)\n"
                    "- **API Spec**: Enforces `X-Idempotency-Key` (`data/docs/api_spec_payments.md`)."
                )

            if has_learned_mapping:
                return self._final_answer(
                    "Using learned operational guidance, `payments-gw` maps to **payment-gateway** (`svc-payment-gw`): "
                    "SLO availability is **99.99%**, owned by **payments** (`@payments-oncall`)."
                )
            return self._final_answer(
                "I initially tried looking up `payments-gw` (not found), then recovered by matching **payment-gateway** (`svc-payment-gw`): "
                "SLO availability is **99.99%**, owned by **payments** (`@payments-oncall`)."
            )

        # If an operator feedback lesson explicitly specifies a service or preferred tool
        if "learned operational guidelines" in sys_lower and not executed_tools:
            svc_match = re.search(r"service ['\"]([a-z0-9-]+)['\"]", sys_lower)
            if svc_match:
                return self._call_tool("get_service", {"service_name_or_id": svc_match.group(1)})
            if "preferred tool: list_tickets" in sys_lower:
                return self._call_tool("list_tickets", {})
            if "preferred tool: list_open_prs" in sys_lower:
                return self._call_tool("list_open_prs", {})
            if "preferred tool: get_service" in sys_lower:
                for cand in ("checkout-api", "payment-gateway", "fraud-detector", "pricing-engine", "cart-service", "ledger-db"):
                    if cand in q_lower or cand.replace("-", " ") in q_lower:
                        return self._call_tool("get_service", {"service_name_or_id": cand})

        # -------------------------------------------------------------
        # 1. Multi-Tool Chain Cases (2 to 5 tools with ReAct branching)
        # -------------------------------------------------------------
        # Chain 3 (5-Tool Conditional ReAct): Active P1 -> Service Owner -> Runbook -> Open PRs -> P1 Ticket Draft
        if "active p1" in q_lower and "runbook" in q_lower and "open pr" in q_lower:
            if "list_tickets" not in executed_tools:
                return self._call_tool("list_tickets", {"severity": "P1", "include_drafts": False})
            tickets_res = tool_results_by_name.get("list_tickets", {})
            target_svc = "svc-checkout-api"
            if isinstance(tickets_res, dict) and tickets_res.get("tickets"):
                target_svc = tickets_res["tickets"][0].get("service_id", "svc-checkout-api")

            if "get_service" not in executed_tools:
                return self._call_tool("get_service", {"service_name_or_id": target_svc})
            svc_res = tool_results_by_name.get("get_service", {}).get("service", {})
            owner_team = svc_res.get("team", "payments")

            if "search_docs" not in executed_tools:
                return self._call_tool("search_docs", {"query": f"{svc_res.get('name', 'checkout-api')} latency circuit breaker"})
            if "list_open_prs" not in executed_tools:
                return self._call_tool("list_open_prs", {"service_id": target_svc})
            prs_res = tool_results_by_name.get("list_open_prs", {})
            pr_nums = [str(p["number"]) for p in prs_res.get("prs", [])] if isinstance(prs_res, dict) else []

            if "create_ticket_draft" not in executed_tools:
                return self._call_tool("create_ticket_draft", {
                    "title": f"P1 Follow-up: {svc_res.get('name', 'checkout-api')} latency triage & circuit breaker rollout",
                    "description": (
                        f"Linked to active P1 incident on {target_svc}. Checked runbook (`data/docs/oncall_runbook_checkout.md`) "
                        f"and open mitigation PRs ({', '.join('#' + n for n in pr_nums) or 'none'}). Requires immediate canary verification."
                    ),
                    "priority": "P1",
                    "team": owner_team,
                    "service_id": target_svc,
                    "labels": ["p1-followup", "latency", "circuit-breaker"]
                })
            return self._final_answer(
                f"Completed 5-step ReAct P1 triage:\n"
                f"1. **Active Incident**: `INC-201` impacting `{target_svc}`.\n"
                f"2. **Owner**: Team `{owner_team}` (`@{svc_res.get('oncall', 'payments-oncall')}`).\n"
                f"3. **Runbook**: Verified circuit breaker fail-open steps in `data/docs/oncall_runbook_checkout.md`.\n"
                f"4. **Open PRs**: Found PR #{', #'.join(pr_nums)} for `{target_svc}`.\n"
                f"5. **Action**: Created local **P1** follow-up ticket draft (`DRAFT_PENDING_APPROVAL`)."
            )

        # Chain 4 (4-Tool Conditional Duplicate-Avoidance Branch): Service -> Check Existing Tickets -> Skip Ticket -> Inspect & Summarize PR #102
        if "pricing-engine" in q_lower and "duplicate" in q_lower and "102" in q_lower:
            if "get_service" not in executed_tools:
                return self._call_tool("get_service", {"service_name_or_id": "pricing-engine"})
            svc_id = tool_results_by_name.get("get_service", {}).get("service", {}).get("id", "svc-pricing")
            if "list_tickets" not in executed_tools:
                return self._call_tool("list_tickets", {"service_id": svc_id, "include_drafts": False})

            tk_res = tool_results_by_name.get("list_tickets", {})
            existing_open = [t for t in tk_res.get("tickets", []) if t.get("status") == "open"] if isinstance(tk_res, dict) else []

            # Conditional ReAct Branch: ONLY create ticket if none is already open!
            if not existing_open and "create_ticket_draft" not in executed_tools:
                return self._call_tool("create_ticket_draft", {
                    "title": "Missing runbook documentation for pricing-engine",
                    "description": "Created because no open runbook ticket was found.",
                    "priority": "P3",
                    "team": "catalog",
                    "service_id": svc_id,
                    "labels": ["runbook"]
                })

            if "get_pr" not in executed_tools:
                return self._call_tool("get_pr", {"pr_number": 102})
            if "summarize_pr" not in executed_tools:
                return self._call_tool("summarize_pr", {
                    "pr_number": 102,
                    "summary": "Switches currency conversion discount calculations from float64 to Decimal to fix rounding truncation.",
                    "risk_level": "LOW",
                    "risk_notes": "Low risk precision fix covered by unit tests in tests/test_currency.py."
                })
            existing_id = existing_open[0]["id"] if existing_open else "N/A"
            return self._final_answer(
                f"Inspected `pricing-engine` (`{svc_id}`) and found existing open ticket **{existing_id}**, so I **skipped** creating a duplicate ticket.\n\n"
                f"Instead, I inspected and summarized **PR #102** (`LOW` risk: switches discount calculations to `Decimal`)."
            )

        # Chain 5 (4-Tool Fraud Risk Audit): Service -> Tickets -> Docs -> Summarize PR #103
        if "fraud-detector" in q_lower and "policies" in q_lower and "103" in q_lower:
            if "get_service" not in executed_tools:
                return self._call_tool("get_service", {"service_name_or_id": "fraud-detector"})
            if "list_tickets" not in executed_tools:
                return self._call_tool("list_tickets", {"service_id": "svc-fraud"})
            if "search_docs" not in executed_tools:
                return self._call_tool("search_docs", {"query": "fraud detection risk score policies"})
            if "summarize_pr" not in executed_tools:
                return self._call_tool("summarize_pr", {
                    "pr_number": 103,
                    "summary": "Caches external IP reputation scores in Redis with 5m TTL to drop p99 scoring latency.",
                    "risk_level": "LOW",
                    "risk_notes": "Verify fallback behavior under Redis outage per data/docs/fraud_detection_policies.md."
                })
            return self._final_answer(
                "Audited `fraud-detector` (`svc-fraud`, security team): reviewed `INC-202`, checked `data/docs/fraud_detection_policies.md` "
                "(score tiers 0–100 & 250ms fail-open/closed rules), and persisted summary for **PR #103** (`LOW` risk)."
            )

        # Chain 1: Service Lookup -> Ticket Draft
        if "who owns checkout-api" in q_lower and ("p3 ticket" in q_lower or "ticket draft" in q_lower):
            if "get_service" not in executed_tools:
                return self._call_tool("get_service", {"service_name_or_id": "checkout-api"})
            elif "create_ticket_draft" not in executed_tools:
                return self._call_tool("create_ticket_draft", {
                    "title": "Missing runbook documentation for checkout-api",
                    "description": "On-call engineers noted missing runbook section for checkout-api failure modes. Ownership belongs to the payments team.",
                    "priority": "P3",
                    "team": "payments",
                    "service_id": "svc-checkout-api",
                    "labels": ["runbook", "documentation", "triage"]
                })
            else:
                return self._final_answer(
                    "The `checkout-api` service is owned by the **payments** team (on-call: `@payments-oncall`, Slack: `#payments-team`).\n\n"
                    "As requested, I have created a **P3** local ticket draft for the missing runbook section.\n"
                    "Status: **DRAFT_PENDING_APPROVAL** (persisted locally in SQLite for human review)."
                )

        # Chain 2: PR #103 -> Service Lookup -> Summarize PR
        if "103" in q_lower and "dependencies" in q_lower and "summarize" in q_lower:
            if "get_pr" not in executed_tools:
                return self._call_tool("get_pr", {"pr_number": 103})
            elif "get_service" not in executed_tools:
                return self._call_tool("get_service", {"service_name_or_id": "fraud-detector"})
            elif "summarize_pr" not in executed_tools:
                return self._call_tool("summarize_pr", {
                    "pr_number": 103,
                    "summary": "Caches external threat intelligence IP risk scores in Redis with a 5-minute TTL to reduce p99 scoring latency.",
                    "risk_level": "LOW",
                    "risk_notes": "Low risk optimization. Dependent on Redis connectivity; falls back to live evaluation if cache is unavailable."
                })
            else:
                return self._final_answer(
                    "I inspected PR #103 and the `fraud-detector` dependencies (`svc-ledger`).\n\n"
                    "**PR Summary**: Adds Redis IP reputation caching with a 5-minute TTL by `@marcus_sec`. Touches 4 files.\n"
                    "**Risk Tier**: **LOW** (Deployment risk is low; cache miss falls back cleanly).\n"
                    "A structured summary record has been persisted locally."
                )

        # -------------------------------------------------------------
        # 2. PR Summarization Actions (get_pr -> summarize_pr)
        # -------------------------------------------------------------
        if "summarize pr" in q_lower or ("summarize" in q_lower and "pr" in q_lower):
            pr_num = 101 if "101" in q_lower else (103 if "103" in q_lower else 102)
            if "get_pr" not in executed_tools:
                return self._call_tool("get_pr", {"pr_number": pr_num})
            elif "summarize_pr" not in executed_tools:
                risk = "MEDIUM" if pr_num == 101 else "LOW"
                return self._call_tool("summarize_pr", {
                    "pr_number": pr_num,
                    "summary": f"Pull Request #{pr_num} architectural changes and resilience hardening.",
                    "risk_level": risk,
                    "risk_notes": "Requires monitoring of circuit breaker telemetry and canary deployment."
                })
            else:
                risk = "MEDIUM" if pr_num == 101 else "LOW"
                return self._final_answer(
                    f"Successfully generated and persisted structured summary for PR #{pr_num}.\n"
                    f"- **Risk Level**: {risk}\n"
                    f"- **Notes**: Circuit breaker protections require canary verification.\n"
                    f"- **Status**: Persisted to local records for engineering review."
                )

        # -------------------------------------------------------------
        # 3. Ticket Draft Creation Actions
        # -------------------------------------------------------------
        if "ticket" in q_lower and ("create" in q_lower or "open" in q_lower or "draft" in q_lower):
            if "create_ticket_draft" not in executed_tools:
                priority = "P1" if "p1" in q_lower else ("P2" if "p2" in q_lower else "P3")
                service_id = "svc-checkout-api" if "checkout" in q_lower else "svc-payment-gw"
                team = "payments"
                title = "Elevated latency on payment-gateway affecting checkout" if "latency" in q_lower else "500 error spike on checkout-api during flash sale"
                return self._call_tool("create_ticket_draft", {
                    "title": title,
                    "description": f"Operational incident reported: {user_query}. Automatic local draft created for human triage.",
                    "priority": priority,
                    "team": team,
                    "service_id": service_id,
                    "labels": ["incident", "on-call", priority.lower()]
                })
            else:
                return self._final_answer(
                    f"I have created a local ticket draft in SQLite based on your prompt.\n"
                    f"- **Priority**: {'P1' if 'p1' in q_lower else 'P2'}\n"
                    f"- **Team**: `payments`\n"
                    f"- **HITL Policy**: Created with status `DRAFT_PENDING_APPROVAL`. No live external writes made."
                )

        # -------------------------------------------------------------
        # 4. PR Queries
        # -------------------------------------------------------------
        if "active incident" in q_lower or "list ticket" in q_lower or "existing ticket" in q_lower:
            if "list_tickets" not in executed_tools:
                return self._call_tool("list_tickets", {})
            else:
                return self._final_answer(
                    "Here are the active incidents and tickets in Northstar Checkout:\n"
                    "- **INC-201** (P1): Elevated latency on checkout-api during promotional flash sale (investigating)\n"
                    "- **INC-202** (P2): fraud-detector timeout triggering false positive decline spikes (resolved)\n"
                    "- **TICK-301** (P3): Missing runbook documentation for pricing-engine cache invalidation (open)"
                )

        if "open pr" in q_lower or "list" in q_lower and "pr" in q_lower:
            if "list_open_prs" not in executed_tools:
                return self._call_tool("list_open_prs", {})
            else:
                return self._final_answer(
                    "Here are the currently open Pull Requests in Northstar Checkout:\n"
                    "- **PR #101**: `feat(checkout): Add circuit breaker for payment-gateway calls` by `@alex_dev` (Risk: MEDIUM)\n"
                    "- **PR #102**: `fix(pricing): Fix currency conversion rounding error on discounts` by `@sarah_cat` (Risk: LOW)\n"
                    "- **PR #103**: `perf(fraud): Cache IP reputation scores in Redis with 5m TTL` by `@marcus_sec` (Risk: LOW)"
                )

        if "what changed in pr" in q_lower or "pr #101" in q_lower or "pr 101" in q_lower:
            if "get_pr" not in executed_tools:
                return self._call_tool("get_pr", {"pr_number": 101})
            else:
                return self._final_answer(
                    "In **PR #101** (`feat(checkout): Add circuit breaker for payment-gateway calls`), author `@alex_dev` introduced:\n"
                    "- Exponential backoff and circuit breaker wrapper around `payment-gateway` requests.\n"
                    "- Modified files: `src/clients/payment_client.py`, `src/circuit_breaker.py`, `tests/test_circuit_breaker.py`.\n"
                    "- Diff: +142 lines, -18 lines. Risk: MEDIUM."
                )

        # -------------------------------------------------------------
        # 5. Service Queries
        # -------------------------------------------------------------
        if "slo" in q_lower and "checkout" in q_lower:
            if "get_service" not in executed_tools:
                return self._call_tool("get_service", {"service_name_or_id": "checkout-api"})
            else:
                return self._final_answer(
                    "According to the Northstar service catalog (`data/services.json`), the availability SLO for **checkout-api** (`svc-checkout-api`) is **99.95%**.\n"
                    "- **Owner Team**: `payments`\n"
                    "- **On-Call Handle**: `@payments-oncall`\n"
                    "- **Repo**: `northstar/checkout-api`"
                )

        if "fraud-detector" in q_lower and ("owns" in q_lower or "team" in q_lower or "on call" in q_lower):
            if "get_service" not in executed_tools:
                return self._call_tool("get_service", {"service_name_or_id": "fraud-detector"})
            else:
                return self._final_answer(
                    "The **fraud-detector** service (`svc-fraud`) is owned by the **security** team.\n"
                    "- **On-Call Handle**: `@secops-oncall`\n"
                    "- **SLO**: 99.90% availability\n"
                    "- **Repo**: `northstar/fraud-detector`"
                )

        if "depend" in q_lower and "checkout" in q_lower:
            if "get_service" not in executed_tools:
                return self._call_tool("get_service", {"service_name_or_id": "checkout-api"})
            else:
                return self._final_answer(
                    "The **checkout-api** service directly depends on the following upstream internal microservices:\n"
                    "1. `svc-payment-gw` (`payment-gateway`)\n"
                    "2. `svc-pricing` (`pricing-engine`)\n"
                    "3. `svc-fraud` (`fraud-detector`)"
                )

        # -------------------------------------------------------------
        # 6. Documentation / RAG Queries
        # -------------------------------------------------------------
        if "latency spikes" in q_lower or "runbook" in q_lower:
            if "search_docs" not in executed_tools:
                return self._call_tool("search_docs", {"query": "checkout-api latency spikes triage circuit breaker"})
            else:
                return self._final_answer(
                    "According to the on-call runbook (`[data/docs/oncall_runbook_checkout.md]`):\n\n"
                    "1. **Initial Triage**: Verify service health check (`/checkout/health`) and inspect upstream dependencies (`payment-gateway` and `fraud-detector`).\n"
                    "2. **Circuit Breaker**: If `payment-gateway` latency exceeds 3000ms, ensure the circuit breaker has tripped to OPEN. A manual fail-open can be triggered via `/checkout/admin/circuit-breaker/payment-gw/trip`.\n"
                    "3. **Escalation**: If `ledger-db` is saturated, escalate to `@infra-oncall`."
                )

        if "escalation" in q_lower or "mtta" in q_lower or "p0" in q_lower:
            if "search_docs" not in executed_tools:
                return self._call_tool("search_docs", {"query": "incident escalation target MTTA P0"})
            else:
                return self._final_answer(
                    "According to the Northstar Incident Response Guide (`[data/docs/incident_response_guide.md]`):\n\n"
                    "- **Target MTTA**: Less than **5 minutes** for **P0** critical outages.\n"
                    "- **Target MTTR**: Under 1 hour.\n"
                    "- **Escalation Protocol**: The on-call engineer for the affected service automatically assumes Incident Commander (IC) and spins up `#inc-<date>-<brief-slug>`."
                )

        if "idempotency" in q_lower or "header" in q_lower:
            if "search_docs" not in executed_tools:
                return self._call_tool("search_docs", {"query": "payment idempotency header api spec"})
            else:
                return self._final_answer(
                    "According to the Payment Gateway API Specification (`[data/docs/api_spec_payments.md]`):\n\n"
                    "The mandatory HTTP header for payment idempotency is:\n"
                    "```http\nX-Idempotency-Key: <UUIDv4>\n```\n"
                    "It has a 24-hour TTL in Redis to prevent duplicate credit card authorizations on network retries."
                )

        # Fallback default doc search
        if "search_docs" not in executed_tools:
            return self._call_tool("search_docs", {"query": user_query})
        else:
            return self._final_answer(
                f"I processed your query based on the Northstar internal knowledge base. "
                f"Refer to `data/docs/architecture_overview.md` for architectural context."
            )

    def _call_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "type": "tool_calls",
            "tool_calls": [
                {
                    "id": f"call_{uuid.uuid4().hex[:8]}",
                    "name": name,
                    "args": args
                }
            ]
        }

    def _final_answer(self, text: str) -> Dict[str, Any]:
        return {
            "type": "final_answer",
            "content": text
        }

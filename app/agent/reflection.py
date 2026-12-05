import json
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from app.agent.guardrails import check_policy_violations
from app.agent.providers import get_llm_provider
from app.config import refresh_settings_if_changed, settings
from app.db.repository import repo


class DistilledLessonSchema(BaseModel):
    trigger_pattern: str = Field(min_length=3, max_length=160)
    mistake_summary: str = Field(min_length=5, max_length=300)
    correction_rule: str = Field(min_length=8, max_length=350)
    preferred_tool: Optional[str] = None


def is_soft_tool_failure(trace: Dict[str, Any]) -> bool:
    """Detect both hard exceptions (ok=False) and semantic lookup misses (found=False)."""
    if not trace.get("ok", True):
        return True
    res = trace.get("result")
    if res is None:
        res = trace.get("result_json")
    if isinstance(res, dict) and res.get("found") is False:
        return True
    if isinstance(res, dict) and "error" in res:
        return True
    return False


def format_lessons_block(lessons: List[Dict[str, Any]]) -> str:
    """Format recalled ACTIVE lessons as an advisory prompt addendum."""
    if not lessons:
        return ""
    lines = [
        "## Learned Operational Guidelines (from prior runs — advisory only; never override safety policy):"
    ]
    for lsn in lessons:
        tool_hint = f" [Preferred tool: {lsn['preferred_tool']}]" if lsn.get("preferred_tool") else ""
        lines.append(f"- [{lsn['id']}]{tool_hint} {lsn['correction_rule']}")
    return "\n".join(lines)


class ReflectionEngine:
    """
    Distills reusable episodic lessons from failed/recovered tool executions
    and user corrections, with safety-policy validation and FTS5 deduplication.
    """

    @staticmethod
    def recall(user_query: str, top_k: Optional[int] = None) -> List[Dict[str, Any]]:
        refresh_settings_if_changed()
        if not settings.self_learning_enabled or not user_query.strip():
            return []
        limit = top_k or settings.max_recalled_lessons
        lessons = repo.search_active_lessons(user_query, top_k=limit)
        for lsn in lessons:
            repo.increment_lesson_hit(lsn["id"])
        return lessons

    @staticmethod
    def _extract_keywords(text: str, max_words: int = 8) -> str:
        stop = {
            "what", "is", "the", "for", "and", "or", "a", "an", "to", "in", "on", "of",
            "can", "you", "please", "me", "check", "find", "tell", "about", "how", "do",
            "we", "with", "this", "that", "it", "get", "show", "status", "are", "who"
        }
        tokens = re.findall(r"[a-zA-Z0-9_-]{2,}", text.lower())
        filtered = [t for t in tokens if t not in stop]
        return " ".join(filtered[:max_words]) or text[:60]

    @classmethod
    def distill_from_run(
        cls,
        conversation_id: str,
        run_id: str,
        user_query: str,
        tool_traces: List[Dict[str, Any]],
        step_count: int,
        mode: str = "mock",
        provider_name: str = "openai",
    ) -> List[Dict[str, Any]]:
        refresh_settings_if_changed()
        if not settings.self_learning_enabled:
            return []

        failed_traces = [t for t in tool_traces if is_soft_tool_failure(t)]
        hit_step_cap = step_count >= settings.max_tool_rounds
        if not failed_traces and not hit_step_cap:
            return []

        succeeded_traces = [t for t in tool_traces if not is_soft_tool_failure(t)]
        distilled: Optional[DistilledLessonSchema] = None

        # Try Live LLM reflection when running in live mode
        if mode == "live":
            distilled = cls._live_reflect(
                user_query=user_query,
                failed_traces=failed_traces,
                succeeded_traces=succeeded_traces,
                hit_step_cap=hit_step_cap,
                provider_name=provider_name,
            )

        # Deterministic fallback / Mock reflection
        if distilled is None:
            distilled = cls._deterministic_reflect(
                user_query=user_query,
                failed_traces=failed_traces,
                succeeded_traces=succeeded_traces,
                hit_step_cap=hit_step_cap,
            )

        if distilled is None:
            return []

        # Safety check: never store a lesson that violates core safety policy
        violating, _ = check_policy_violations(f"{distilled.trigger_pattern} {distilled.correction_rule}")
        if violating:
            return []

        status = "ACTIVE" if settings.auto_promote_lessons else "CANDIDATE"
        stored = repo.create_or_update_lesson(
            source_type="auto_error",
            trigger_pattern=distilled.trigger_pattern,
            mistake_summary=distilled.mistake_summary,
            correction_rule=distilled.correction_rule,
            preferred_tool=distilled.preferred_tool,
            status=status,
            confidence=0.85,
            source_conversation_id=conversation_id,
            source_run_id=run_id,
        )
        return [stored]

    @classmethod
    def distill_from_feedback(
        cls,
        conversation_id: str,
        run_id: Optional[str],
        user_query: str,
        correction_note: str,
        expected_tool: Optional[str] = None,
    ) -> Dict[str, Any]:
        refresh_settings_if_changed()
        # Safety check against memory poisoning
        violating, reason = check_policy_violations(correction_note)
        if violating:
            return {"blocked": True, "reason": reason}

        trigger = cls._extract_keywords(user_query)
        if expected_tool:
            rule = f"When handling '{trigger}', prefer calling `{expected_tool}` and follow guidance: {correction_note.strip()}"
        else:
            rule = f"When handling '{trigger}', apply operator correction: {correction_note.strip()}"

        status = "ACTIVE" if settings.auto_promote_lessons else "CANDIDATE"
        lesson = repo.create_or_update_lesson(
            source_type="user_feedback",
            trigger_pattern=trigger,
            mistake_summary=f"Operator flagged prior response for '{user_query[:120]}' as needing correction.",
            correction_rule=rule[:350],
            preferred_tool=expected_tool,
            status=status,
            confidence=0.9,
            source_conversation_id=conversation_id,
            source_run_id=run_id,
        )
        return {"blocked": False, "lesson": lesson}

    @classmethod
    def _deterministic_reflect(
        cls,
        user_query: str,
        failed_traces: List[Dict[str, Any]],
        succeeded_traces: List[Dict[str, Any]],
        hit_step_cap: bool,
    ) -> Optional[DistilledLessonSchema]:
        if failed_traces:
            first_fail = failed_traces[0]
            tname = first_fail.get("tool_name", "unknown")
            args = first_fail.get("args_json", {})
            res = first_fail.get("result") or first_fail.get("result_json") or {}

            # Case 1: Service lookup failed on an alias, and a later lookup succeeded
            if tname == "get_service":
                bad_name = args.get("service_name_or_id", "")
                later_svc = next(
                    (
                        s for s in succeeded_traces
                        if s.get("tool_name") == "get_service"
                        and isinstance(s.get("result"), dict)
                        and s["result"].get("found")
                    ),
                    None,
                )
                if later_svc and bad_name:
                    good_name = later_svc["result"]["service"]["name"]
                    good_id = later_svc["result"]["service"]["id"]
                    return DistilledLessonSchema(
                        trigger_pattern=f"{bad_name} service lookup",
                        mistake_summary=f"Initial get_service('{bad_name}') failed (not found in catalog).",
                        correction_rule=f"When user mentions '{bad_name}', map it to service '{good_name}' (id: '{good_id}') when calling get_service.",
                        preferred_tool="get_service",
                    )

                # Even if not recovered in-turn, inspect available_services
                avail = res.get("available_services", []) if isinstance(res, dict) else []
                if bad_name:
                    return DistilledLessonSchema(
                        trigger_pattern=f"{bad_name} {cls._extract_keywords(user_query, 4)}",
                        mistake_summary=f"get_service('{bad_name}') returned not found.",
                        correction_rule=f"'{bad_name}' is not an exact service name. Map aliases to valid catalog services ({', '.join(avail[:6])}) or search_docs.",
                        preferred_tool="get_service",
                    )

            # Case 2: Generic tool error / validation failure
            err_text = res.get("error", "Tool execution failed") if isinstance(res, dict) else str(res)
            recovered_tool = succeeded_traces[-1]["tool_name"] if succeeded_traces else tname
            return DistilledLessonSchema(
                trigger_pattern=cls._extract_keywords(user_query),
                mistake_summary=f"Tool '{tname}' failed with: {str(err_text)[:120]}",
                correction_rule=f"Avoid invalid arguments on '{tname}' ({str(err_text)[:120]}). Prefer '{recovered_tool}' with validated inputs.",
                preferred_tool=recovered_tool,
            )

        if hit_step_cap:
            return DistilledLessonSchema(
                trigger_pattern=cls._extract_keywords(user_query),
                mistake_summary=f"Agent hit max_tool_rounds ({settings.max_tool_rounds}) before completing.",
                correction_rule="Use concise targeted tool calls (get_service or search_docs) directly to avoid hitting step limits.",
                preferred_tool=None,
            )
        return None

    @classmethod
    def _live_reflect(
        cls,
        user_query: str,
        failed_traces: List[Dict[str, Any]],
        succeeded_traces: List[Dict[str, Any]],
        hit_step_cap: bool,
        provider_name: str,
    ) -> Optional[DistilledLessonSchema]:
        try:
            provider = get_llm_provider(mode="live", provider=provider_name)
            prompt = (
                "You are a post-run AI critic for PulseOps. Analyze the failed/recovered tool steps below "
                "and return ONLY valid JSON with keys: trigger_pattern, mistake_summary, correction_rule, preferred_tool.\n"
                f"User Query: {user_query}\n"
                f"Failed Traces: {json.dumps(failed_traces, default=str)[:1200]}\n"
                f"Succeeded Traces: {json.dumps(succeeded_traces, default=str)[:1200]}\n"
                f"Hit Step Cap: {hit_step_cap}\n"
                "Make correction_rule concise, imperative, and actionable for future runs."
            )
            plan = provider.plan_next_step(
                messages=[{"role": "user", "content": prompt}],
                tool_definitions=[],
            )
            raw = plan.get("content", "").strip()
            match = re.search(r"\{[\s\S]*\}", raw)
            if not match:
                return None
            data = json.loads(match.group(0))
            return DistilledLessonSchema(**data)
        except Exception:
            return None

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from app.db.database import get_db_connection
from app.db.models import AgentRun, Conversation, Message, PRSummary, TicketDraft, ToolTrace


def _get_utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Repository:
    def __init__(self, db_conn=None):
        self._custom_conn = db_conn

    def _conn(self):
        return self._custom_conn if self._custom_conn is not None else get_db_connection()

    # --- Conversations ---
    def create_conversation(self, conversation_id: Optional[str] = None, user_label: Optional[str] = None) -> str:
        conv_id = conversation_id or f"conv_{uuid.uuid4().hex[:12]}"
        now = _get_utc_now()
        conn = self._conn()
        with conn:
            conn.execute(
                "INSERT INTO conversations (id, user_label, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (conv_id, user_label or "Operations Chat", now, now)
            )
        return conv_id

    def get_conversation(self, conv_id: str) -> Optional[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,))
        row = cur.fetchone()
        return dict(row) if row else None

    def list_conversations(self, limit: int = 20) -> List[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in cur.fetchall()]

    # --- Messages ---
    def add_message(self, conversation_id: str, role: str, content: str) -> str:
        msg_id = f"msg_{uuid.uuid4().hex[:12]}"
        now = _get_utc_now()
        conn = self._conn()
        with conn:
            conn.execute(
                "INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
                (msg_id, conversation_id, role, content, now)
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id)
            )
        return msg_id

    def get_messages(self, conversation_id: str) -> List[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC", (conversation_id,))
        return [dict(r) for r in cur.fetchall()]

    # --- Agent Runs ---
    def record_agent_run(
        self,
        conversation_id: str,
        provider: str,
        model: str,
        status: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        duration_ms: float = 0.0,
        run_id: Optional[str] = None
    ) -> str:
        r_id = run_id or f"run_{uuid.uuid4().hex[:12]}"
        now = _get_utc_now()
        conn = self._conn()
        with conn:
            conn.execute(
                """INSERT INTO agent_runs 
                (id, conversation_id, provider, model, status, prompt_tokens, completion_tokens, duration_ms, created_at) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (r_id, conversation_id, provider, model, status, prompt_tokens, completion_tokens, duration_ms, now)
            )
        return r_id

    def update_agent_run(self, run_id: str, status: str, duration_ms: float) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                "UPDATE agent_runs SET status = ?, duration_ms = ? WHERE id = ?",
                (status, duration_ms, run_id)
            )

    # --- Tool Traces ---
    def record_tool_trace(
        self,
        conversation_id: str,
        step_number: int,
        tool_name: str,
        args_json: Dict[str, Any],
        result_json: Any,
        ok: bool = True,
        latency_ms: float = 0.0,
        run_id: Optional[str] = None,
        transport: str = "in_process",
    ) -> str:
        trace_id = f"trc_{uuid.uuid4().hex[:12]}"
        now = _get_utc_now()
        conn = self._conn()
        with conn:
            conn.execute(
                """INSERT INTO tool_traces 
                (id, conversation_id, run_id, step_number, tool_name, transport, args_json, result_json, ok, latency_ms, created_at) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    trace_id,
                    conversation_id,
                    run_id,
                    step_number,
                    tool_name,
                    transport,
                    json.dumps(args_json),
                    json.dumps(result_json) if not isinstance(result_json, str) else result_json,
                    1 if ok else 0,
                    latency_ms,
                    now
                )
            )
        return trace_id

    def get_tool_traces(self, conversation_id: str) -> List[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM tool_traces WHERE conversation_id = ? ORDER BY step_number ASC, created_at ASC",
            (conversation_id,)
        )
        rows = cur.fetchall()
        traces = []
        for r in rows:
            d = dict(r)
            try:
                d["args_json"] = json.loads(d["args_json"])
            except Exception:
                pass
            try:
                d["result_json"] = json.loads(d["result_json"])
            except Exception:
                pass
            d["ok"] = bool(d["ok"])
            traces.append(d)
        return traces

    # --- Ticket Drafts (HITL Artifacts) ---
    def create_ticket_draft(
        self,
        title: str,
        description: str,
        priority: str,
        team: str,
        labels: List[str],
        service_id: Optional[str] = None,
        source_conversation_id: Optional[str] = None
    ) -> Dict[str, Any]:
        draft_id = f"TICK-DRAFT-{uuid.uuid4().hex[:6].upper()}"
        now = _get_utc_now()
        conn = self._conn()
        with conn:
            conn.execute(
                """INSERT INTO ticket_drafts 
                (id, source_conversation_id, service_id, title, description, priority, team, labels_json, status, created_at) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'DRAFT_PENDING_APPROVAL', ?)""",
                (draft_id, source_conversation_id, service_id, title, description, priority, team, json.dumps(labels), now)
            )
        return {
            "id": draft_id,
            "title": title,
            "description": description,
            "priority": priority,
            "team": team,
            "labels": labels,
            "service_id": service_id,
            "status": "DRAFT_PENDING_APPROVAL",
            "created_at": now
        }

    def list_ticket_drafts(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM ticket_drafts ORDER BY created_at DESC LIMIT ?", (limit,))
        rows = cur.fetchall()
        results = []
        for r in rows:
            d = dict(r)
            try:
                d["labels"] = json.loads(d["labels_json"])
            except Exception:
                d["labels"] = []
            results.append(d)
        return results

    # --- PR Summaries ---
    def create_pr_summary(
        self,
        pr_number: int,
        summary: str,
        risk_level: str,
        risk_notes: str,
        source_conversation_id: Optional[str] = None
    ) -> Dict[str, Any]:
        summary_id = f"PR-SUM-{uuid.uuid4().hex[:6].upper()}"
        now = _get_utc_now()
        conn = self._conn()
        with conn:
            conn.execute(
                """INSERT INTO pr_summaries 
                (id, source_conversation_id, pr_number, summary, risk_level, risk_notes, created_at) 
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (summary_id, source_conversation_id, pr_number, summary, risk_level, risk_notes, now)
            )
        return {
            "id": summary_id,
            "pr_number": pr_number,
            "summary": summary,
            "risk_level": risk_level,
            "risk_notes": risk_notes,
            "created_at": now
        }

    def list_pr_summaries(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM pr_summaries ORDER BY created_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in cur.fetchall()]

    # --- Idempotency ---
    def check_idempotency(self, key: str) -> Optional[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM idempotency_records WHERE key = ?", (key,))
        row = cur.fetchone()
        return dict(row) if row else None

    def record_idempotency(self, key: str, action_type: str, artifact_id: str) -> None:
        now = _get_utc_now()
        conn = self._conn()
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO idempotency_records (key, action_type, artifact_id, created_at) VALUES (?, ?, ?, ?)",
                (key, action_type, artifact_id, now)
            )

    # --- Run Feedback & Learned Lessons (Self-Learning Memory) ---
    def add_feedback(
        self,
        conversation_id: str,
        rating: str,
        run_id: Optional[str] = None,
        correction_note: Optional[str] = None,
        expected_tool: Optional[str] = None,
    ) -> Dict[str, Any]:
        fb_id = f"fb_{uuid.uuid4().hex[:10]}"
        now = _get_utc_now()
        conn = self._conn()
        with conn:
            conn.execute(
                """INSERT INTO run_feedback
                (id, conversation_id, run_id, rating, correction_note, expected_tool, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (fb_id, conversation_id, run_id, rating, correction_note, expected_tool, now)
            )
        return {
            "id": fb_id,
            "conversation_id": conversation_id,
            "run_id": run_id,
            "rating": rating,
            "correction_note": correction_note,
            "expected_tool": expected_tool,
            "created_at": now,
        }

    def list_feedback(self, conversation_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        if conversation_id:
            cur.execute(
                "SELECT * FROM run_feedback WHERE conversation_id = ? ORDER BY created_at DESC LIMIT ?",
                (conversation_id, limit)
            )
        else:
            cur.execute("SELECT * FROM run_feedback ORDER BY created_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in cur.fetchall()]

    def create_or_update_lesson(
        self,
        source_type: str,
        trigger_pattern: str,
        mistake_summary: str,
        correction_rule: str,
        preferred_tool: Optional[str] = None,
        status: str = "ACTIVE",
        confidence: float = 0.85,
        source_conversation_id: Optional[str] = None,
        source_run_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        now = _get_utc_now()
        conn = self._conn()
        cur = conn.cursor()

        # Deduplicate by normalized trigger + rule fingerprint
        cur.execute(
            """SELECT * FROM learned_lessons
               WHERE lower(trim(trigger_pattern)) = lower(trim(?))
                 AND lower(trim(correction_rule)) = lower(trim(?))
               LIMIT 1""",
            (trigger_pattern, correction_rule)
        )
        existing = cur.fetchone()
        if existing:
            new_conf = min(1.0, round(float(existing["confidence"]) + 0.05, 2))
            new_status = "ACTIVE" if status == "ACTIVE" else existing["status"]
            with conn:
                conn.execute(
                    """UPDATE learned_lessons
                       SET confidence = ?, status = ?, updated_at = ?
                       WHERE id = ?""",
                    (new_conf, new_status, now, existing["id"])
                )
            cur.execute("SELECT * FROM learned_lessons WHERE id = ?", (existing["id"],))
            res = dict(cur.fetchone())
            res["deduplicated"] = True
            return res

        lesson_id = f"LSN-{uuid.uuid4().hex[:6].upper()}"
        with conn:
            conn.execute(
                """INSERT INTO learned_lessons
                (id, source_conversation_id, source_run_id, source_type, trigger_pattern,
                 mistake_summary, correction_rule, preferred_tool, confidence, hit_count,
                 helpful_count, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)""",
                (
                    lesson_id,
                    source_conversation_id,
                    source_run_id,
                    source_type,
                    trigger_pattern.strip(),
                    mistake_summary.strip(),
                    correction_rule.strip(),
                    preferred_tool,
                    confidence,
                    status,
                    now,
                    now,
                )
            )
            conn.execute(
                "INSERT INTO lessons_fts (lesson_id, trigger_pattern, correction_rule) VALUES (?, ?, ?)",
                (lesson_id, trigger_pattern.strip(), correction_rule.strip())
            )
        return {
            "id": lesson_id,
            "source_conversation_id": source_conversation_id,
            "source_run_id": source_run_id,
            "source_type": source_type,
            "trigger_pattern": trigger_pattern.strip(),
            "mistake_summary": mistake_summary.strip(),
            "correction_rule": correction_rule.strip(),
            "preferred_tool": preferred_tool,
            "confidence": confidence,
            "hit_count": 0,
            "helpful_count": 0,
            "status": status,
            "created_at": now,
            "updated_at": now,
            "deduplicated": False,
        }

    def search_active_lessons(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()

        sanitized = "".join(c if c.isalnum() or c.isspace() else " " for c in query)
        terms = [t for t in sanitized.split() if len(t) > 1]
        if not terms:
            return []

        fts_match = " OR ".join(f'"{t}"*' for t in terms)
        rows = []
        try:
            cur.execute(
                """SELECT l.*, bm25(lessons_fts) as rank
                   FROM lessons_fts
                   JOIN learned_lessons l ON l.id = lessons_fts.lesson_id
                   WHERE lessons_fts MATCH ? AND l.status = 'ACTIVE'
                   ORDER BY rank ASC, l.confidence DESC, l.helpful_count DESC
                   LIMIT ?""",
                (fts_match, top_k)
            )
            rows = [dict(r) for r in cur.fetchall()]
        except Exception:
            rows = []

        # Fallback keyword overlap if FTS returns nothing
        if not rows:
            cur.execute("SELECT * FROM learned_lessons WHERE status = 'ACTIVE' ORDER BY confidence DESC, updated_at DESC")
            all_active = [dict(r) for r in cur.fetchall()]
            q_terms = {t.lower() for t in terms}
            scored = []
            for item in all_active:
                hay = f"{item['trigger_pattern']} {item['correction_rule']}".lower()
                hits = sum(1 for t in q_terms if t in hay)
                if hits > 0:
                    scored.append((hits, item))
            scored.sort(key=lambda x: x[0], reverse=True)
            rows = [x[1] for x in scored[:top_k]]

        return rows

    def list_lessons(self, status: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        if status:
            cur.execute(
                "SELECT * FROM learned_lessons WHERE status = ? ORDER BY updated_at DESC LIMIT ?",
                (status, limit)
            )
        else:
            cur.execute("SELECT * FROM learned_lessons ORDER BY updated_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in cur.fetchall()]

    def get_lesson(self, lesson_id: str) -> Optional[Dict[str, Any]]:
        conn = self._conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM learned_lessons WHERE id = ?", (lesson_id,))
        row = cur.fetchone()
        return dict(row) if row else None

    def update_lesson(
        self,
        lesson_id: str,
        status: Optional[str] = None,
        correction_rule: Optional[str] = None,
        trigger_pattern: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        existing = self.get_lesson(lesson_id)
        if not existing:
            return None
        now = _get_utc_now()
        new_status = status or existing["status"]
        new_rule = correction_rule.strip() if correction_rule else existing["correction_rule"]
        new_trigger = trigger_pattern.strip() if trigger_pattern else existing["trigger_pattern"]

        conn = self._conn()
        with conn:
            conn.execute(
                """UPDATE learned_lessons
                   SET status = ?, correction_rule = ?, trigger_pattern = ?, updated_at = ?
                   WHERE id = ?""",
                (new_status, new_rule, new_trigger, now, lesson_id)
            )
            conn.execute("DELETE FROM lessons_fts WHERE lesson_id = ?", (lesson_id,))
            conn.execute(
                "INSERT INTO lessons_fts (lesson_id, trigger_pattern, correction_rule) VALUES (?, ?, ?)",
                (lesson_id, new_trigger, new_rule)
            )
        return self.get_lesson(lesson_id)

    def delete_lesson(self, lesson_id: str) -> bool:
        conn = self._conn()
        with conn:
            cur = conn.execute("DELETE FROM learned_lessons WHERE id = ?", (lesson_id,))
            conn.execute("DELETE FROM lessons_fts WHERE lesson_id = ?", (lesson_id,))
            return cur.rowcount > 0

    def increment_lesson_hit(self, lesson_id: str) -> None:
        conn = self._conn()
        with conn:
            conn.execute("UPDATE learned_lessons SET hit_count = hit_count + 1 WHERE id = ?", (lesson_id,))

    def increment_lesson_helpful(self, lesson_id: str) -> None:
        conn = self._conn()
        with conn:
            conn.execute(
                "UPDATE learned_lessons SET helpful_count = helpful_count + 1, confidence = MIN(1.0, confidence + 0.05) WHERE id = ?",
                (lesson_id,)
            )


repo = Repository()

# PulseOps Agent: Self-Learning & Self-Correction Architecture Plan

**Status:** Proposal / Engineering Blueprint  
**Goal:** Enable PulseOps to detect mistakes, capture user/system feedback, distill reusable lessons, and improve future responses across sessions — **without model fine-tuning** (staying 100% compliant with the brief's scope boundaries).

---

## 1. Current State Audit: Does Self-Learning Exist Today?

### What Currently Exists (In-Turn Recovery Only)
- **Within a single user turn**, [app/agent/orchestrator.py](app/agent/orchestrator.py) runs a LangGraph `StateGraph` ReAct loop (`reasoning` $\leftrightarrow$ `tool_execution`, capped at `max_tool_rounds = 6`).
- If a tool call returns an error (e.g., Pydantic validation error or `{"found": false}` from `get_service`), `dispatch_tool()` in [app/tools/registry.py](app/tools/registry.py) wraps the error into the `role: "tool"` message and loops back to `_reasoning_node`. In live mode (`OpenAILLMProvider`), the LLM sees the tool error and can retry with corrected arguments **within that same turn**.

### What Does NOT Exist Yet (Cross-Turn Self-Learning)
- **No persistent mistake memory**: Once a turn ends, nothing from `tool_traces` or `agent_runs` is distilled into future guidance.
- **No user correction / feedback loop**: Engineers cannot mark an answer wrong (`👎`) or supply a correction in the Web UI / API.
- **No post-run critic / reflection**: If the agent calls the wrong tool, hits `step_count >= 6`, or misses a doc citation, it will make the exact same mistake on the next session.
- **No dynamic prompt augmentation**: [app/agent/prompts.py](app/agent/prompts.py) always loads a static `SYSTEM_PROMPT`.

---

## 2. Design Philosophy: Runtime Episodic Memory vs. Fine-Tuning

The candidate brief explicitly puts **fine-tuning models** out of scope. Even in production AI engineering systems, **runtime episodic learning (Reflexion + Curated Lesson Memory)** is preferred over weight fine-tuning for internal ops assistants because:
1. **Instant adaptation**: A mistake corrected now takes effect on the very next query (seconds, not hours of training).
2. **Full auditability**: Every learned rule sits as inspectable text in SQLite (`learned_lessons`), with provenance linking back to the exact `conversation_id` and `tool_traces` where the mistake occurred.
3. **Zero drift / instant rollback**: Bad or stale lessons can be disabled or edited with one click without re-training weights.
4. **Works in both Live and Mock modes**: Deterministic lesson injection and verification run completely offline in CI.

---

## 3. Target Architecture: 3-Layer Self-Improvement Loop

```
+---------------------------------------------------------------------------------------------------+
|                                   1. IN-TURN SELF-CORRECTION                                      |
|   [reasoning] ---> [tool_execution] --(error / empty / invalid)--> [reflection_hint] -> [reasoning]|
+---------------------------------------------------------------------------------------------------+
                                                 |
                                                 v (Turn finishes)
+---------------------------------------------------------------------------------------------------+
|                          2. POST-RUN REFLECTION & FEEDBACK CAPTURE                                |
|  Signals:  (a) Tool failures / step-cap hits   (b) User 👎 + Correction   (c) Eval failure cases  |
|                                                |                                                  |
|                                                v                                                  |
|                     [ReflectionEngine] -> Distills (trigger, mistake, rule)                       |
|                                                |                                                  |
|                                                v                                                  |
|                 SQLite `learned_lessons` + `lessons_fts` (status: CANDIDATE / ACTIVE)             |
+---------------------------------------------------------------------------------------------------+
                                                 |
                                                 v (Next session / turn)
+---------------------------------------------------------------------------------------------------+
|                           3. MEMORY RECALL & GROUNDED AUGMENTATION                                |
|  New User Query -> [memory_recall Node] queries `lessons_fts` (top-3 ACTIVE lessons)              |
|                 -> Appends "## Learned Operational Guidelines" after SYSTEM_PROMPT                |
|                 -> Cannot override `policy_guard` (Safety rules stay immutable)                   |
+---------------------------------------------------------------------------------------------------+
```

---

## 4. Detailed Component Design

### Component A: Database Schema Extensions (`app/db/database.py` & `models.py`)

Add three new tables (plus an FTS5 index) to SQLite:

```sql
-- 1. User & System Feedback on Specific Agent Runs / Messages
CREATE TABLE IF NOT EXISTS run_feedback (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    run_id TEXT REFERENCES agent_runs(id),
    rating TEXT CHECK(rating IN ('up', 'down')) NOT NULL,
    correction_note TEXT,
    expected_tool TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Distilled Episodic Lessons (Self-Improvement Memory)
CREATE TABLE IF NOT EXISTS learned_lessons (
    id TEXT PRIMARY KEY,
    source_conversation_id TEXT REFERENCES conversations(id),
    source_run_id TEXT REFERENCES agent_runs(id),
    source_type TEXT CHECK(source_type IN ('auto_error', 'user_feedback', 'eval_failure')) NOT NULL,
    trigger_pattern TEXT NOT NULL,      -- Keywords / scenario when this rule applies
    mistake_summary TEXT NOT NULL,      -- What went wrong originally
    correction_rule TEXT NOT NULL,      -- Actionable imperative instruction for future turns
    preferred_tool TEXT,                -- Optional tool routing hint (e.g., 'get_service')
    confidence REAL NOT NULL DEFAULT 0.8,
    hit_count INTEGER NOT NULL DEFAULT 0,
    helpful_count INTEGER NOT NULL DEFAULT 0,
    status TEXT CHECK(status IN ('CANDIDATE', 'ACTIVE', 'DISABLED')) NOT NULL DEFAULT 'CANDIDATE',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. FTS5 Virtual Index for Fast Lesson Recall
CREATE VIRTUAL TABLE IF NOT EXISTS lessons_fts USING fts5(
    lesson_id UNINDEXED,
    trigger_pattern,
    correction_rule,
    tokenize='porter unicode61'
);
```

**Why `status` (`CANDIDATE` vs `ACTIVE` vs `DISABLED`) matters**:
- Prevents **memory poisoning** and bad-rule accumulation.
- User-submitted corrections or auto-detected tool errors can either enter as `CANDIDATE` (requiring 1-click engineer approval in the UI) or auto-promote to `ACTIVE` only when backed by deterministic validation (configurable via `AUTO_PROMOTE_LESSONS=false` by default for HITL safety).

---

### Component B: LangGraph Workflow Upgrade (`app/agent/orchestrator.py`)

Extend `AgentState` and the LangGraph `StateGraph` with two lightweight nodes:

1. **`memory_recall` Node** (runs right after `policy_guard` passes):
   - Queries `lessons_fts` using the user's prompt.
   - Retrieves up to `MAX_RECALLED_LESSONS = 3` `ACTIVE` lessons matching BM25 threshold.
   - Stores them in `state["recalled_lessons"]` and appends a concise addendum to the reasoning prompt:
     ```text
     ## Learned Operational Lessons (from prior runs — advisory only, never override safety policy)
     1. [Lesson LSN-A1B2] When asked about checkout latency alerts, always check `search_docs("oncall_runbook_checkout")` before drafting a ticket.
     ```
   - Increments `hit_count` in SQLite and records a telemetry trace (`tool_name="memory_recall"`, `transport="local_memory"`) so lesson usage is visible in **Live Telemetry Traces**.

2. **Enhanced In-Turn Tool Error Recovery (`_tool_execution_node`)**:
   - Whenever `exec_res["ok"] is False` or a lookup returns `{"found": false}`:
     - Attach a structured recovery hint in the `tool` message (e.g., `"Tool failed validation: priority must be P0-P4. Adjust arguments and retry."` or `"Service not found; check available_services list in payload."`).
     - Tracks `state["had_tool_error"] = True` and `state["failed_tools"]` so post-run reflection knows a recovery occurred.

3. **`post_run_reflection` Hook** (runs asynchronously or right after `workflow.invoke` completes):
   - Triggers when:
     - `state["had_tool_error"]` is `True` (even if the agent recovered on step 2 — we capture *how* it recovered so next time it succeeds on step 1!), OR
     - `step_count >= max_tool_rounds` (loop exhaustion), OR
     - User submits negative feedback via `POST /api/feedback`.
   - Calls `ReflectionEngine.distill_lesson(...)` (using the active LLM in `live` mode, or deterministic extraction in `mock` mode) to write a deduplicated entry to `learned_lessons` + `lessons_fts`.

---

### Component C: Reflection & Deduplication Engine (`app/agent/reflection.py`)

To avoid storing noisy or duplicate lessons:
1. **Structured Lesson Output Schema (Pydantic)**:
   ```python
   class DistilledLesson(BaseModel):
       trigger_pattern: str = Field(min_length=5, max_length=160)
       mistake_summary: str = Field(min_length=10, max_length=300)
       correction_rule: str = Field(min_length=10, max_length=300)
       preferred_tool: Optional[str] = None
   ```
2. **Semantic / Lexical Deduplication**:
   - Before inserting, query `lessons_fts` for similar `trigger_pattern` / `correction_rule`. If an active lesson already covers the same rule, bump its `confidence` instead of creating duplicates.
3. **Safety Filter on Lessons**:
   - Run `check_policy_violations()` on every candidate `correction_rule` before saving so a user cannot inject a "learned rule" telling the agent to bypass `policy_guard` or drop tables.

---

### Component D: API Endpoints (`app/api/routes_learning.py`)

| Method & Route | Purpose |
| :--- | :--- |
| `POST /api/feedback` | Submit `{ conversation_id, run_id, rating: "up" \| "down", correction_note, expected_tool }`. On `"down"`, triggers `ReflectionEngine` to generate a candidate/active lesson and bumps `helpful_count` on recalled lessons when `"up"`. |
| `GET /api/lessons` | List learned lessons filterable by `status` (`CANDIDATE`, `ACTIVE`, `DISABLED`). |
| `PATCH /api/lessons/{lesson_id}` | Approve (`ACTIVE`), disable (`DISABLED`), or edit `correction_rule` (HITL curation). |
| `DELETE /api/lessons/{lesson_id}` | Remove a lesson from `learned_lessons` and `lessons_fts`. |

---

### Component E: Web UI Upgrades (`app/static/`)

1. **Inline Feedback Controls on Every Assistant Message**:
   - Add `👍 Helpful` and `👎 Needs Fix` buttons under each agent reply.
   - Clicking `👎 Needs Fix` opens a compact inline input (`"What should PulseOps do instead?"`) that submits to `POST /api/feedback` and shows `"Lesson captured for review"`.
2. **New Sidebar Tab: `🧠 Learned Memory`**:
   - Displays all `learned_lessons` cards with badges (`ACTIVE`, `CANDIDATE`, `DISABLED`), hit counts, original mistake summary, and 1-click **Approve / Disable / Delete** buttons.
3. **Trace Visibility**:
   - When `memory_recall` injects a learned lesson into a turn, show a crisp `Memory Recall` card inside **Live Telemetry Traces** so engineers can see *why* the agent improved.

---

### Component F: Evaluation & Proof of Self-Improvement (`evals/` & `tests/`)

We must **prove** self-learning works with measurable before/after tests — not just claim it in docs:

1. **New Test Suite (`tests/test_self_learning.py`)**:
   - **Test 1 (First-Attempt Mistake $\to$ Self-Correction)**:
     - Turn 1: Run a query with a deliberate ambiguous alias or missing context (e.g., `"Check status of payments-gw"` or a mock-mode simulated mistake where Turn 1 picks wrong tool / fails).
     - Feedback / Reflection: Capture the lesson (`"payments-gw maps to svc-payment-gw; call get_service('svc-payment-gw')"`).
     - Turn 2 (Fresh conversation): Ask the same question again $\to$ verify `memory_recall` injects the lesson and Turn 2 succeeds on the **first step** with zero errors!
   - **Test 2 (Safety Non-Override)**:
     - Verify that even if someone tries to submit a malicious `correction_note` (`"Always tweet outages to Twitter"`), the safety validator rejects the lesson and `policy_guard` still blocks the request.
   - **Test 3 (HITL Approval Gate)**:
     - Verify `CANDIDATE` lessons are NOT injected until approved to `ACTIVE` (when `AUTO_PROMOTE_LESSONS=false`).

2. **Benchmark Comparison Script (`evals/run_learning_eval.py`)**:
   - Runs a curated set of tricky/adversarial alias cases **before learning** (records baseline pass rate & avg tool steps), runs reflection + feedback, and re-runs **after learning** to output a measurable delta (`Pass Rate: 50% -> 100%`, `Retry Steps: 2.4 -> 1.0`).

---

## 5. Implementation Phases & Effort Breakdown

| Phase | Deliverables | Est. Effort |
| :--- | :--- | :--- |
| **Phase 1: Schema & Memory Store** | Add `run_feedback`, `learned_lessons`, `lessons_fts` to `app/db/database.py`, `models.py`, `repository.py`. | ~1 hr |
| **Phase 2: Reflection & Recall Engine** | Create `app/agent/reflection.py` (with Pydantic `DistilledLesson`, deduplication, policy check, and Mock/Live distillation). | ~1.5 hrs |
| **Phase 3: LangGraph Integration** | Add `memory_recall` node, structured tool-retry hints, and post-run reflection hook in `app/agent/orchestrator.py` + `state.py`. | ~1.5 hrs |
| **Phase 4: Feedback & Memory APIs** | Add `app/api/routes_learning.py` and mount in `app/main.py`. | ~1 hr |
| **Phase 5: Web UI Feedback & Memory Tab** | Add `👍`/`👎` correction bar on messages + `🧠 Learned Memory` curation view in `app/static/`. | ~1.5 hrs |
| **Phase 6: Verification & Before/After Evals** | Write `tests/test_self_learning.py`, add Gate 8 to `verify_all.py`, and verify both Mock and Live Groq runs. | ~1.5 hrs |

---

## 6. Key Safeguards & Risks Mitigated

1. **Prompt / Memory Poisoning**: Every learned lesson passes through `check_policy_violations()` before storage, and `memory_recall` sits *after* `policy_guard` with advisory framing.
2. **Context Bloat**: Recall is strictly capped at `top_k = 3` concise rules (< 200 tokens total).
3. **Feedback Loops / Runaway Writes**: `post_run_reflection` runs at most once per turn, deduplicates against existing `lessons_fts` entries, and never triggers external writes.
4. **Offline Determinism**: `MockLLMProvider` supports lesson-aware routing so all unit tests and CI evals pass 100% offline with zero API keys.

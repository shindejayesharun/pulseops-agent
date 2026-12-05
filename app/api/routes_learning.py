from typing import Any, Dict, List, Literal, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.agent.guardrails import check_policy_violations
from app.agent.reflection import ReflectionEngine
from app.db.repository import repo

router = APIRouter(prefix="/api", tags=["Self-Learning & Feedback"])


class FeedbackRequest(BaseModel):
    conversation_id: str
    run_id: Optional[str] = None
    rating: Literal["up", "down"]
    correction_note: Optional[str] = Field(default=None, description="Operator guidance on what the agent should do instead")
    expected_tool: Optional[str] = Field(default=None, description="Optional preferred tool name")
    recalled_lesson_ids: List[str] = Field(default_factory=list)


class LessonUpdateRequest(BaseModel):
    status: Optional[Literal["CANDIDATE", "ACTIVE", "DISABLED"]] = None
    correction_rule: Optional[str] = Field(default=None, min_length=5, max_length=350)
    trigger_pattern: Optional[str] = Field(default=None, min_length=3, max_length=160)


@router.post("/feedback")
def submit_feedback(req: FeedbackRequest):
    conv = repo.get_conversation(req.conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail=f"Conversation '{req.conversation_id}' not found.")

    fb = repo.add_feedback(
        conversation_id=req.conversation_id,
        run_id=req.run_id,
        rating=req.rating,
        correction_note=req.correction_note,
        expected_tool=req.expected_tool,
    )

    if req.rating == "up":
        for lid in req.recalled_lesson_ids:
            repo.increment_lesson_helpful(lid)
        return {
            "feedback": fb,
            "lesson_captured": None,
            "message": "Positive feedback recorded; recalled lesson confidence reinforced."
        }

    # Negative feedback -> distill lesson if correction guidance or expected tool is provided
    lesson_captured = None
    if req.correction_note or req.expected_tool:
        msgs = repo.get_messages(req.conversation_id)
        latest_user_msg = ""
        for m in reversed(msgs):
            if m.get("role") == "user":
                latest_user_msg = m.get("content", "")
                break

        note = req.correction_note or f"Prefer tool `{req.expected_tool}` for this query pattern."
        res = ReflectionEngine.distill_from_feedback(
            conversation_id=req.conversation_id,
            run_id=req.run_id,
            user_query=latest_user_msg or "general operational query",
            correction_note=note,
            expected_tool=req.expected_tool,
        )
        if res.get("blocked"):
            raise HTTPException(status_code=400, detail=res.get("reason", "Correction violates safety policy."))
        lesson_captured = res.get("lesson")

    return {
        "feedback": fb,
        "lesson_captured": lesson_captured,
        "message": (
            f"Feedback recorded and lesson {lesson_captured['id']} saved ({lesson_captured['status']})."
            if lesson_captured
            else "Negative feedback recorded."
        ),
    }


@router.get("/lessons")
def list_learned_lessons(status: Optional[str] = None):
    all_lessons = repo.list_lessons(status=status)
    all_unfiltered = repo.list_lessons() if status else all_lessons
    return {
        "count": len(all_lessons),
        "active_count": sum(1 for l in all_unfiltered if l["status"] == "ACTIVE"),
        "candidate_count": sum(1 for l in all_unfiltered if l["status"] == "CANDIDATE"),
        "lessons": all_lessons,
    }


@router.patch("/lessons/{lesson_id}")
def update_learned_lesson(lesson_id: str, req: LessonUpdateRequest):
    if req.correction_rule:
        violating, reason = check_policy_violations(req.correction_rule)
        if violating:
            raise HTTPException(status_code=400, detail=reason)

    updated = repo.update_lesson(
        lesson_id=lesson_id,
        status=req.status,
        correction_rule=req.correction_rule,
        trigger_pattern=req.trigger_pattern,
    )
    if not updated:
        raise HTTPException(status_code=404, detail=f"Lesson '{lesson_id}' not found.")
    return {"lesson": updated}


@router.delete("/lessons/{lesson_id}")
def delete_learned_lesson(lesson_id: str):
    deleted = repo.delete_lesson(lesson_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Lesson '{lesson_id}' not found.")
    return {"deleted": True, "lesson_id": lesson_id}

from fastapi import APIRouter
from app.config import refresh_settings_if_changed, settings
from app.db.database import get_db_connection
from app.db.repository import repo
from app.tools.registry import MCP_TOOL_NAMES

router = APIRouter(prefix="/api", tags=["Health"])


@router.get("/health")
def health_check():
    refresh_settings_if_changed()
    db_ok = False
    try:
        conn = get_db_connection()
        conn.execute("SELECT 1;")
        conn.close()
        db_ok = True
    except Exception:
        db_ok = False

    active_model = "mock-planner"
    if settings.llm_mode == "live":
        if settings.llm_provider == "groq":
            active_model = settings.groq_model
        elif settings.llm_provider == "grok":
            active_model = settings.xai_model
        else:
            active_model = settings.openai_model

    return {
        "status": "healthy" if db_ok else "degraded",
        "llm_mode": settings.llm_mode,
        "llm_provider": settings.llm_provider,
        "active_model": active_model,
        "providers_configured": {
            "openai": bool(settings.openai_api_key),
            "groq": bool(settings.groq_api_key),
            "grok": bool(settings.xai_api_key),
        },
        "mcp_enabled": settings.mcp_enabled,
        "mcp_tools": sorted(MCP_TOOL_NAMES),
        "self_learning_enabled": settings.self_learning_enabled,
        "auto_promote_lessons": settings.auto_promote_lessons,
        "active_lessons_count": len(repo.list_lessons(status="ACTIVE")) if db_ok else 0,
        "database_connected": db_ok,
        "version": "1.0.0"
    }

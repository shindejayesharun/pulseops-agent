import os
from pathlib import Path
from typing import Literal, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Engine Execution Mode: 'mock' (offline) or 'live' (OpenAI / Groq / Grok)
    llm_mode: Literal["mock", "live"] = "mock"

    # Active LLM Provider
    llm_provider: Literal["openai", "groq", "grok"] = "openai"

    # OpenAI Settings
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"

    # Groq Settings
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    # Grok / xAI Settings
    xai_api_key: str = ""
    xai_model: str = "grok-beta"
    xai_base_url: str = "https://api.x.ai/v1"

    # Storage
    database_url: str = "sqlite:///./pulseops.db"
    db_path: Path = Path(__file__).resolve().parent.parent / "pulseops.db"

    # Guardrails, Timeouts & MCP Transport
    max_tool_rounds: int = 8
    tool_timeout_seconds: float = 10.0
    mcp_enabled: bool = True

    # Self-Learning & Episodic Memory
    self_learning_enabled: bool = True
    auto_promote_lessons: bool = True
    max_recalled_lessons: int = 3

    # Paths
    project_root: Path = Path(__file__).resolve().parent.parent
    data_dir: Path = Path(__file__).resolve().parent.parent / "data"
    docs_dir: Path = Path(__file__).resolve().parent.parent / "data" / "docs"

    # Server
    host: str = "0.0.0.0"
    port: int = 8000


settings = Settings()
_env_path = settings.project_root / ".env"
_last_env_mtime: Optional[float] = _env_path.stat().st_mtime if _env_path.exists() else None


def refresh_settings_if_changed() -> Settings:
    """Reload settings in-place if .env was modified after process startup."""
    global _last_env_mtime
    if _env_path.exists():
        mtime = _env_path.stat().st_mtime
        if _last_env_mtime is None or mtime > _last_env_mtime:
            fresh = Settings()
            for field_name in fresh.model_fields:
                setattr(settings, field_name, getattr(fresh, field_name))
            _last_env_mtime = mtime
    return settings

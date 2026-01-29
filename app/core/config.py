from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import AnyHttpUrl
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "online-coaching-backend"
    debug: bool = True
    # Keep optional so the app can boot in environments
    # where Gemini is disabled or the secret isn't injected.
    gemini_api_key: str | None = None
    use_gemini: bool = True
    openai_api_key: str | None = None
    model_name: str = "models/gemini-2.5-flash"
    frontend_origin: AnyHttpUrl | str = "http://localhost:5173"

    # Auth
    secret_key: str = "TEST_SECRET_KEY_CHANGE_IN_PROD"

    # Storage
    # If unset, defaults to `backend/chat_history.db`.
    sqlite_db_path: str | None = None
    # Memory store path (for LangGraph Store with vector search)
    memory_store_db_path: str | None = None
    # Embedding model for vector search (local sentence-transformers model)
    embedding_model_name: str = "all-MiniLM-L6-v2"

    # --- Production streaming / concurrency knobs ---
    # SQLite is used for chat history. These settings reduce "database is locked"
    # errors under concurrent traffic.
    sqlite_timeout_secs: float = 30.0
    sqlite_busy_timeout_ms: int = 5000

    # SSE streaming
    stream_keepalive_secs: float = 15.0
    stream_queue_maxsize: int = 512
    stream_chunk_delay_ms: int = 0

    # --- History / memory retention ---
    history_max_messages_per_thread: int = 200
    message_max_chars: int = 8000

    # --- LLM runtime knobs ---
    llm_request_timeout_secs: float = 35.0
    llm_max_retries: int = 2
    llm_retry_base_delay_secs: float = 0.6
    llm_temperature: float = 0.8
    llm_max_output_tokens: int = 1536

    # --- Memory extractor ---
    memory_extractor_enabled: bool = True
    memory_extractor_timeout_secs: float = 25.0
    # Comma-separated list of allowed fields to persist.
    memory_allowed_keys: str = (
        "name,age,weight,height,goals,injuries,equipment,diet,language,timezone"
    )

    @property
    def sqlite_db_file(self) -> Path:
        if self.sqlite_db_path:
            return Path(self.sqlite_db_path)
        # backend/app/core/config.py -> backend/app/core -> backend/app -> backend
        backend_dir = Path(__file__).resolve().parents[2]
        return backend_dir / "chat_history.db"

    @property
    def memory_store_db_file(self) -> Path:
        if self.memory_store_db_path:
            return Path(self.memory_store_db_path)
        backend_dir = Path(__file__).resolve().parents[2]
        return backend_dir / "memory_store.db"

    @property
    def memory_allowed_keys_set(self) -> set[str]:
        raw = self.memory_allowed_keys or ""
        return {k.strip() for k in raw.split(",") if k.strip()}

    class Config:
        env_file = ".env"


settings = Settings()

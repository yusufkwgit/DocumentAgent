from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DocumentAgent"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    log_level: str = "INFO"

    data_dir: Path | None = None
    max_upload_mb: int = 25
    max_files_per_session: int = 20

    llm_provider: str = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.1"
    ollama_embed_model: str = "nomic-embed-text"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-5"
    allow_external_llm: bool = False

    tesseract_cmd: str = ""
    ocr_language: str = "tur+eng"
    ocr_min_chars: int = Field(default=50, ge=0)

    chunk_size: int = Field(default=1100, ge=200)
    chunk_overlap: int = Field(default=160, ge=0)
    retrieve_k: int = Field(default=6, ge=1, le=20)
    llm_timeout_seconds: float = Field(default=60.0, ge=1)
    embedding_provider: str = "auto"

    @property
    def resolved_data_dir(self) -> Path:
        return Path(self.data_dir) if self.data_dir else PROJECT_ROOT / "data"

    @property
    def uploads_dir(self) -> Path:
        return self.resolved_data_dir / "uploads"

    @property
    def processed_dir(self) -> Path:
        return self.resolved_data_dir / "processed"

    @property
    def vector_db_dir(self) -> Path:
        return self.resolved_data_dir / "vector_db"

    @property
    def reports_dir(self) -> Path:
        return self.resolved_data_dir / "reports"

    @property
    def sqlite_path(self) -> Path:
        return self.resolved_data_dir / "document_agent.db"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def ensure_dirs(self) -> None:
        for path in (
            self.uploads_dir,
            self.processed_dir,
            self.vector_db_dir,
            self.reports_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    bot_token: str = Field(min_length=1)
    openai_api_key: str = ""
    gemini_api_key: str = ""
    ai_provider: str = "openai"
    database_url: str = "postgresql+asyncpg://ielts:ielts@db:5432/ielts"
    admin_ids: str = ""

    openai_transcription_model: str = "whisper-1"
    openai_evaluation_model: str = "gpt-4o-mini"
    gemini_model: str = "gemini-3-flash-preview"

    max_audio_size_mb: int = 25
    max_audio_duration_seconds: int = 300
    temp_audio_dir: Path = Path("./tmp/audio")
    audio_retention_days: int = 0
    daily_user_limit: int = 10

    log_level: str = "INFO"
    environment: str = "development"

    @field_validator("admin_ids")
    @classmethod
    def normalize_admin_ids(cls, value: str) -> str:
        return ",".join(item.strip() for item in value.split(",") if item.strip())



def get_settings() -> Settings:
    return Settings()


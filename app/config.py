from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("admin_ids")
    @classmethod
    def normalize_admin_ids(cls, value: str) -> str:
        return ",".join(item.strip() for item in value.split(",") if item.strip())



def get_settings() -> Settings:
    return Settings()


def resolve_ai_configuration(settings: Settings) -> tuple[str, str]:
    provider = settings.ai_provider.lower()
    if provider == "gemini":
        return provider, settings.gemini_api_key or settings.openai_api_key
    if (
        provider == "openai"
        and settings.gemini_api_key
        and not settings.openai_api_key.startswith("sk-")
    ):
        return "gemini", settings.gemini_api_key
    return provider, settings.openai_api_key


def normalize_database_url(database_url: str) -> str:
    url = database_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    parsed = urlsplit(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    sslmode = query.pop("sslmode", None)
    query.pop("channel_binding", None)
    if sslmode is not None:
        query["ssl"] = sslmode

    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            urlencode(query),
            parsed.fragment,
        )
    )


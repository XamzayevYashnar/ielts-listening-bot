from app.config import get_settings


def validate_startup() -> dict[str, str]:
    settings = get_settings()
    placeholder_tokens = {"", "test-token"}
    placeholder_keys = {"", "test-key"}
    return {
        "environment": settings.environment,
        "telegram": "configured" if settings.bot_token not in placeholder_tokens else "missing",
        "openai": "configured" if settings.openai_api_key not in placeholder_keys else "missing",
        "database": settings.database_url,
    }

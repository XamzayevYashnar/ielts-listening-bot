import shutil

from imageio_ffmpeg import get_ffmpeg_exe

from app.config import get_settings


def validate_startup() -> dict[str, str]:
    settings = get_settings()
    placeholder_tokens = {"", "test-token"}
    placeholder_keys = {"", "test-key"}
    ffmpeg_configured = shutil.which("ffmpeg") is not None
    if not ffmpeg_configured:
        try:
            ffmpeg_configured = bool(get_ffmpeg_exe())
        except OSError:
            ffmpeg_configured = False
    return {
        "environment": settings.environment,
        "telegram": "configured" if settings.bot_token not in placeholder_tokens else "missing",
        "openai": "configured" if settings.openai_api_key not in placeholder_keys else "missing",
        "database": "configured" if settings.database_url else "missing",
        "ffmpeg": "configured" if ffmpeg_configured else "missing",
    }

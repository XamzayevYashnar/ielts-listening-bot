import asyncio
import logging
from pathlib import Path

from app.config import get_settings
from app.bot.setup import create_bot, create_dispatcher
from app.database.database import create_session_factory


async def main() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    api_key = (
        settings.gemini_api_key or settings.openai_api_key
        if settings.ai_provider.lower() == "gemini"
        else settings.openai_api_key
    )
    if settings.bot_token in {"", "test-token"} or api_key in {"", "test-key"}:
        logging.getLogger(__name__).info(
            "Configuration loaded for %s environment; live credentials are not configured.",
            settings.environment,
        )
        return

    if settings.ai_provider.lower() == "openai" and not settings.openai_api_key.startswith("sk-"):
        logging.getLogger(__name__).warning(
            "OpenAI API key format is not recognized; OpenAI keys normally start with sk-. "
            "OpenAI requests may return 401."
        )

    bot = create_bot(settings.bot_token)
    session_factory = create_session_factory(settings.database_url)
    dispatcher, _ = create_dispatcher(
        temp_dir=settings.temp_audio_dir,
        max_size_mb=settings.max_audio_size_mb,
        max_duration_seconds=settings.max_audio_duration_seconds,
        openai_api_key=settings.openai_api_key,
        transcription_model=settings.openai_transcription_model,
        evaluation_model=settings.openai_evaluation_model,
        session_factory=session_factory,
        ai_provider=settings.ai_provider,
        gemini_api_key=api_key,
        gemini_model=settings.gemini_model,
    )
    logging.getLogger(__name__).info("Starting Telegram bot polling")
    await dispatcher.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())


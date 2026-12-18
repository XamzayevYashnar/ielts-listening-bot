import asyncio
import logging

from app.config import get_settings
from app.bot.setup import create_bot, create_dispatcher
from app.database.database import create_session_factory


async def main() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    if settings.bot_token in {"", "test-token"} or settings.openai_api_key in {
        "",
        "test-key",
    }:
        logging.getLogger(__name__).info(
            "Configuration loaded for %s environment; live credentials are not configured.",
            settings.environment,
        )
        return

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
    )
    logging.getLogger(__name__).info("Starting Telegram bot polling")
    await dispatcher.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())


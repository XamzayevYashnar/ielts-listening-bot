from aiogram import Bot, Dispatcher

from app.bot.routers import get_routers
from app.bot.services.user_store import InMemoryUserStore
from app.bot.audio_router import get_audio_router
from app.bot.middlewares.database import DatabaseSessionMiddleware
from app.database.database import create_session_factory
from pathlib import Path
from sqlalchemy.ext.asyncio import async_sessionmaker


def create_dispatcher(
    temp_dir: Path = Path("./tmp/audio"),
    max_size_mb: int = 25,
    max_duration_seconds: int = 300,
    openai_api_key: str = "",
    transcription_model: str = "whisper-1",
    evaluation_model: str = "gpt-4o-mini",
    database_url: str = "",
    session_factory: async_sessionmaker | None = None,
    ai_provider: str = "openai",
    gemini_api_key: str = "",
    gemini_model: str = "gemini-3-flash-preview",
) -> tuple[Dispatcher, InMemoryUserStore]:
    dispatcher = Dispatcher()
    user_store = InMemoryUserStore()
    if session_factory is None and database_url:
        session_factory = create_session_factory(database_url)
    if session_factory is not None:
        middleware = DatabaseSessionMiddleware(session_factory)
        dispatcher.message.middleware(middleware)
        dispatcher.callback_query.middleware(middleware)
    for router in get_routers(user_store):
        dispatcher.include_router(router)
    dispatcher.include_router(
        get_audio_router(
            temp_dir,
            max_size_mb,
            max_duration_seconds,
            openai_api_key,
            transcription_model,
            evaluation_model,
            user_store,
            ai_provider,
            gemini_api_key,
            gemini_model,
        )
    )
    return dispatcher, user_store


def create_bot(token: str) -> Bot:
    return Bot(token=token)


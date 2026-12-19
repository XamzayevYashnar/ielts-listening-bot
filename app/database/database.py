from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy import text


def create_database_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=10,
    )


def create_session_factory(database_url: str) -> async_sessionmaker:
    engine = create_database_engine(database_url)
    return async_sessionmaker(engine, expire_on_commit=False)


async def check_database_connection(session_factory: async_sessionmaker) -> None:
    async with session_factory() as session:
        await session.execute(text("SELECT 1"))


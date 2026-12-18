from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Assessment, User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        statement = select(User).where(User.telegram_id == telegram_id)
        return (await self.session.execute(statement)).scalar_one_or_none()

    async def register(
        self, telegram_id: int, username: str | None, first_name: str | None
    ) -> User:
        user = await self.get_by_telegram_id(telegram_id)
        if user:
            user.username = username
            user.first_name = first_name
            return user
        user = User(telegram_id=telegram_id, username=username, first_name=first_name)
        self.session.add(user)
        await self.session.flush()
        return user


class AssessmentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        user_id: int,
        assessment_type: str,
        overall_band: float,
        cefr_level: str,
        confidence: str,
    ) -> Assessment:
        assessment = Assessment(
            user_id=user_id,
            assessment_type=assessment_type,
            status="completed",
            overall_band=overall_band,
            cefr_level=cefr_level,
            confidence=confidence,
        )
        self.session.add(assessment)
        await self.session.flush()
        return assessment

    async def history_for_user(self, user_id: int, limit: int = 5) -> Sequence[Assessment]:
        statement = (
            select(Assessment)
            .where(Assessment.user_id == user_id)
            .order_by(Assessment.created_at.desc())
            .limit(limit)
        )
        return (await self.session.execute(statement)).scalars().all()

from datetime import date, datetime, timedelta, timezone
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Assessment, AssessmentScore, User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        statement = select(User).where(User.telegram_id == telegram_id)
        return (await self.session.execute(statement)).scalar_one_or_none()

    async def register(
        self,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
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

    async def get_streak(self, user_id: int) -> int:
        user = await self.session.get(User, user_id)
        return user.streak_count if user else 0

    async def increment_streak(
        self,
        user_id: int,
        activity_date: date | None = None,
    ) -> int:
        user = await self.session.get(User, user_id)
        if user is None:
            return 0
        today = activity_date or datetime.now(timezone.utc).date()
        if user.streak_last_date == today:
            return user.streak_count
        if user.streak_last_date is None:
            if user.streak_count == 0:
                user.streak_count = 1
        elif user.streak_last_date == today - timedelta(days=1):
            user.streak_count += 1
        else:
            user.streak_count = 1
        user.streak_last_date = today
        await self.session.flush()
        return user.streak_count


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
        criterion_scores: tuple[float, float, float, float] | None = None,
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
        if criterion_scores is not None:
            score = AssessmentScore(
                assessment_id=assessment.id,
                fluency_score=criterion_scores[0],
                lexical_score=criterion_scores[1],
                grammar_score=criterion_scores[2],
                pronunciation_score=criterion_scores[3],
            )
            self.session.add(score)
            await self.session.flush()
        return assessment

    async def previous_quick_check_for_user(
        self,
        user_id: int,
    ) -> tuple[Assessment, AssessmentScore | None] | None:
        statement = (
            select(Assessment)
            .where(
                Assessment.user_id == user_id,
                Assessment.assessment_type == "quick_check",
            )
            .order_by(Assessment.created_at.desc())
            .limit(1)
        )
        assessment = (await self.session.execute(statement)).scalar_one_or_none()
        if assessment is None:
            return None
        score_statement = select(AssessmentScore).where(
            AssessmentScore.assessment_id == assessment.id
        )
        score = (await self.session.execute(score_statement)).scalar_one_or_none()
        return assessment, score

    async def history_for_user(self, user_id: int, limit: int = 5) -> Sequence[Assessment]:
        statement = (
            select(Assessment)
            .where(Assessment.user_id == user_id)
            .order_by(Assessment.created_at.desc())
            .limit(limit)
        )
        return (await self.session.execute(statement)).scalars().all()

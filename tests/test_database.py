from datetime import date

import pytest

from app.database.models import Assessment, Base, User
from app.database.repositories import AssessmentRepository, UserRepository
from sqlalchemy import BigInteger


def test_database_metadata_contains_core_entities() -> None:
    table_names = set(Base.metadata.tables)

    assert {"users", "assessments", "assessment_scores", "audio_records", "feedback"} <= table_names


def test_models_construct_without_database() -> None:
    user = User(telegram_id=123, username="speaker", first_name="Test")
    assessment = Assessment(
        user_id=1,
        assessment_type="quick_check",
        status="completed",
        overall_band=6.0,
        cefr_level="B2",
    )

    assert user.telegram_id == 123
    assert assessment.overall_band == 6.0


def test_telegram_id_uses_bigint() -> None:
    telegram_id = User.__table__.c.telegram_id

    assert isinstance(telegram_id.type, BigInteger)
    assert User(telegram_id=7888427770).telegram_id == 7888427770


@pytest.mark.asyncio
async def test_streak_increments_only_once_per_day() -> None:
    user = User(
        telegram_id=123,
        streak_count=2,
        streak_last_date=date(2026, 12, 18),
    )

    class FakeSession:
        async def get(self, model, user_id):
            _ = model, user_id
            return user

        async def flush(self):
            pass

    repository = UserRepository(FakeSession())

    assert await repository.increment_streak(1, date(2026, 12, 19)) == 3
    assert await repository.increment_streak(1, date(2026, 12, 19)) == 3
    assert await repository.increment_streak(1, date(2026, 12, 20)) == 4
    assert await repository.increment_streak(1, date(2026, 12, 22)) == 1


@pytest.mark.asyncio
async def test_assessment_create_saves_criterion_scores() -> None:
    added = []

    class FakeSession:
        async def flush(self):
            for item in added:
                if getattr(item, "id", None) is None:
                    item.id = 100

        def add(self, item):
            added.append(item)

    repository = AssessmentRepository(FakeSession())

    assessment = await repository.create(
        1,
        "quick_check",
        5.5,
        "B1",
        "low",
        (5.0, 5.5, 5.5, 6.0),
    )

    assert assessment.overall_band == 5.5
    assert len(added) == 2
    assert added[1].fluency_score == 5.0
    assert added[1].lexical_score == 5.5
    assert added[1].grammar_score == 5.5
    assert added[1].pronunciation_score == 6.0

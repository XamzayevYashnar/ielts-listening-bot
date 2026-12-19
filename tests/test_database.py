from app.database.models import Assessment, Base, User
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

from app.config import Settings, normalize_database_url


def test_config_defaults_and_admin_normalization() -> None:
    settings = Settings(
        bot_token="test-token",
        openai_api_key="test-key",
        admin_ids=" 123, 456 ",
        environment="development",
    )

    assert settings.environment == "development"
    assert settings.max_audio_size_mb == 25
    assert settings.admin_ids == "123,456"


def test_neon_database_url_is_asyncpg_compatible() -> None:
    url = normalize_database_url(
        "postgresql://owner:secret@ep-test-pooler.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )

    assert url.startswith("postgresql+asyncpg://")
    assert "ssl=require" in url
    assert "channel_binding" not in url


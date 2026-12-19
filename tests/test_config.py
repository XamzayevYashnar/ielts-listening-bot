from app.config import Settings, normalize_database_url, resolve_ai_configuration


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


def test_invalid_openai_key_falls_back_to_gemini() -> None:
    settings = Settings(
        bot_token="test-token",
        ai_provider="openai",
        openai_api_key="AQ.invalid-openai-key",
        gemini_api_key="AQ.valid-gemini-key",
    )

    assert resolve_ai_configuration(settings) == ("gemini", "AQ.valid-gemini-key")


def test_valid_openai_key_keeps_openai_provider() -> None:
    settings = Settings(
        bot_token="test-token",
        ai_provider="openai",
        openai_api_key="sk-valid-openai-key",
        gemini_api_key="AQ.valid-gemini-key",
    )

    assert resolve_ai_configuration(settings) == ("openai", "sk-valid-openai-key")


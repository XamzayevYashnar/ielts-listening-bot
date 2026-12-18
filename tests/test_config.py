from app.config import Settings


def test_config_defaults_and_admin_normalization() -> None:
    settings = Settings(
        bot_token="test-token",
        openai_api_key="test-key",
        admin_ids=" 123, 456 ",
    )

    assert settings.environment == "development"
    assert settings.max_audio_size_mb == 25
    assert settings.admin_ids == "123,456"


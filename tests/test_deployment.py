from app.health import validate_startup


def test_startup_health_shape(monkeypatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    health = validate_startup()

    assert health["telegram"] == "missing"
    assert health["openai"] == "missing"
    assert {"environment", "database"} <= health.keys()

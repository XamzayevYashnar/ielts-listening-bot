import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import GetMe

from app.main import run_polling_with_retry
from app.health import validate_startup


def test_startup_health_shape(monkeypatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    health = validate_startup()

    assert health["telegram"] == "missing"
    assert health["openai"] == "missing"
    assert health["database"] == "configured"
    assert health["ffmpeg"] == "configured"
    assert {"environment", "database"} <= health.keys()


@pytest.mark.asyncio
async def test_polling_retries_network_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeSession:
        closed = False

        async def close(self) -> None:
            self.closed = True

    class FakeBot:
        session = FakeSession()

    class FakeDispatcher:
        attempts = 0

        async def start_polling(self, bot, close_bot_session: bool) -> None:
            _ = bot
            assert close_bot_session is False
            self.attempts += 1
            if self.attempts < 3:
                raise TelegramNetworkError(
                    method=GetMe(),
                    message="DNS unavailable",
                )

    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("app.main.asyncio.sleep", fake_sleep)
    dispatcher = FakeDispatcher()
    bot = FakeBot()

    await run_polling_with_retry(dispatcher, bot, initial_delay_seconds=2.0)

    assert dispatcher.attempts == 3
    assert sleeps == [2.0, 4.0]
    assert bot.session.closed is True

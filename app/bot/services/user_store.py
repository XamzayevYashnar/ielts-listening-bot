from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass
class BotUser:
    telegram_id: int
    username: str | None
    first_name: str | None
    created_at: datetime


class InMemoryUserStore:
    """Temporary Phase 2 store; replaced by PostgreSQL repositories later."""

    def __init__(self) -> None:
        self._users: dict[int, BotUser] = {}
        self._assessments: dict[int, list[dict[str, Any]]] = {}
        self._feedback: dict[int, list[str]] = {}

    def register(
        self, telegram_id: int, username: str | None, first_name: str | None
    ) -> BotUser:
        existing = self._users.get(telegram_id)
        if existing:
            existing.username = username
            existing.first_name = first_name
            return existing

        user = BotUser(
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            created_at=datetime.now(timezone.utc),
        )
        self._users[telegram_id] = user
        return user

    def get(self, telegram_id: int) -> BotUser | None:
        return self._users.get(telegram_id)

    def save_assessment(self, telegram_id: int, result: dict[str, Any]) -> None:
        self._assessments.setdefault(telegram_id, []).append(result)

    def history(self, telegram_id: int) -> list[dict[str, Any]]:
        return list(reversed(self._assessments.get(telegram_id, [])))

    def save_feedback(self, telegram_id: int, text: str) -> None:
        self._feedback.setdefault(telegram_id, []).append(text)


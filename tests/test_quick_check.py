from app.bot.services.user_store import InMemoryUserStore
from app.states.assessment import QuickCheckFlow


def test_quick_check_state_exists() -> None:
    assert QuickCheckFlow.waiting_for_answer


def test_user_assessment_history_is_newest_first() -> None:
    store = InMemoryUserStore()
    store.register(1, "speaker", "Speaker")
    store.save_assessment(1, {"overall_band": 5.5, "cefr_level": "B1", "created_at": "first"})
    store.save_assessment(1, {"overall_band": 6.0, "cefr_level": "B2", "created_at": "second"})

    history = store.history(1)

    assert history[0]["created_at"] == "second"
    assert history[1]["created_at"] == "first"

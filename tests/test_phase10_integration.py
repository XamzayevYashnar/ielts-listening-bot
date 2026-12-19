from pathlib import Path

import pytest

from app.bot.setup import create_dispatcher
from app.services.audio_service import AudioService, AudioValidationError
from app.services.scoring_service import round_ielts_band
from app.services.gemini_service import GeminiClient
from app.bot.audio_router import (
    build_band_ladder,
    build_motivational_message,
    build_today_focus,
    compute_fluency_details,
    compute_transcription_stats,
    format_score_deltas,
    format_speaking_feedback,
    format_speaking_feedback_messages,
)
from app.bot.keyboards import speaking_feedback_keyboard
from app.ai.schemas import PracticeExercise
from app.ai.schemas import safe_fallback_evaluation
from app.bot.routers import answer_callback_safely
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import AnswerCallbackQuery


def test_dispatcher_includes_main_and_audio_routers() -> None:
    dispatcher, _ = create_dispatcher(openai_api_key="test-key")

    assert len(dispatcher.sub_routers) == 2


def test_supported_audio_validation_rejects_too_large_file(tmp_path: Path) -> None:
    path = tmp_path / "large.wav"
    path.write_bytes(b"x" * 1025)
    service = AudioService(tmp_path, max_size_mb=0)

    with pytest.raises(AudioValidationError, match="too large"):
        service.validate_file(path)


def test_scoring_is_deterministic_across_repeated_calls() -> None:
    criteria = [6.0, 6.5, 5.5, 6.0]

    assert round_ielts_band(criteria) == round_ielts_band(criteria)


def test_speaking_feedback_format_includes_requested_sections() -> None:
    from app.ai.schemas import EvaluationResult

    result = EvaluationResult.model_validate({
        "assessment_type": "quick_check",
        "transcription": "I enjoy studying English.",
        "fluency_coherence": {"score": 5.5, "evidence": ["Clear answer"]},
        "lexical_resource": {"score": 6.0, "evidence": ["Adequate vocabulary"]},
        "grammatical_range_accuracy": {"score": 6.0, "evidence": ["Mostly accurate"]},
        "pronunciation": {"score": 6.5, "evidence": []},
        "overall_band": 6.0,
        "cefr": {"level": "B2", "confidence": "low", "explanation": "Short sample"},
        "strengths": ["Clear idea"],
        "weaknesses": ["Limited range"],
        "grammar_corrections": [],
        "vocabulary_suggestions": [],
        "pronunciation_feedback": [],
        "recommendations": ["Practise longer answers"],
        "limitations": [],
    })

    report = format_speaking_feedback("I enjoy studying English.", result)

    assert "📊 **Natija: overall band 6.0**" in report
    assert "🗣 **Fluency and Coherence**" in report
    assert "📚 **Lexical Resource (Vocabulary)**" in report
    assert "✏️ **Grammatical Range and Accuracy**" in report
    assert "🔊 **Pronunciation**" in report


def test_interactive_feedback_uses_exact_stats_and_two_messages() -> None:
    from app.ai.schemas import EvaluationResult

    result = EvaluationResult.model_validate({
        "assessment_type": "quick_check",
        "transcription": "uh um very very and after that",
        "fluency_coherence": {"score": 5.0, "evidence": ["Uses pauses"]},
        "lexical_resource": {"score": 5.0, "evidence": ["Basic vocabulary"]},
        "grammatical_range_accuracy": {"score": 5.0, "evidence": ["Basic grammar"]},
        "pronunciation": {"score": 5.5, "evidence": []},
        "overall_band": 5.0,
        "cefr": {"level": "B1", "confidence": "low", "explanation": "Limited sample"},
        "strengths": ["Clear idea"],
        "weaknesses": [],
        "top_strengths": [{"strength": "Clear idea", "quote": "uh um"}],
        "top_priorities": [{
            "priority": "Reduce fillers",
            "fix": "Pause instead of saying uh",
            "band_reason": "This can make the answer smoother.",
        }],
        "error_breakdown": {
            "fluency": [{"was": "uh", "should_be": "(pause)", "rule": "Use a quiet pause."}],
            "vocabulary": [],
            "grammar": [{
                "was": "soft and heels foods",
                "should_be": "soft and healthy foods",
                "rule": "Likely recognition error.",
            }],
            "pronunciation": [],
        },
        "grammar_corrections": [],
        "vocabulary_suggestions": [],
        "pronunciation_feedback": [],
        "vocabulary_upgrade": [{
            "word": "stunning",
            "uzbek_translation": "hayratlanarli",
            "example": "Switzerland is stunning.",
            "replaces": "very beautiful",
        }],
        "improved_answer": "I visited Switzerland and enjoyed the scenery.",
        "practice_exercises": [
            {"kind": "fill_blank", "prompt": "It is ___ very beautiful country.", "answer": "a"},
            {"kind": "correct_sentence", "prompt": "Correct this.", "answer": "Switzerland is very good for doing this."},
            {"kind": "paraphrase", "prompt": "I visited Switzerland.", "answer": "I went to Switzerland."},
        ],
        "recognition_errors": [],
        "recommendations": ["Reduce fillers"],
        "limitations": [],
    })
    text = "uh um very very and after that soft and heels foods"

    stats = compute_transcription_stats(text)
    first, second = format_speaking_feedback_messages(
        text,
        result,
        streak_count=3,
        previous_scores={
            "Fluency": 4.5,
            "Vocabulary": 5.0,
            "Grammar": 5.0,
            "Pronunciation": 5.5,
        },
        previous_overall=4.5,
    )

    assert stats == {"words": 11, "very": 2, "and_after_that": 1}
    assert len(first) < 4000 and len(second) < 4000
    assert "soft and healthy foods" in first
    assert "soft and heels foods -> soft and healthy foods" not in first
    assert "Umumiy: 4.5 -> 5.0 (+0.5)" in first
    assert "Bugungi fokus: Reduce fillers" in first
    assert "Band ladder -> 5.5" in first
    assert "Pronunciation honesty" in first
    assert "||a||" in second
    assert "Streak: 3 kun" in second


def test_practice_validation_rejects_duplicate_words() -> None:
    from app.bot.audio_router import _validated_practice_exercises

    invalid = PracticeExercise(
        kind="fill_blank",
        prompt="It is ___ a very beautiful country.",
        answer="a",
    )

    assert _validated_practice_exercises([invalid]) == []


def test_speaking_feedback_keyboard_has_four_actions() -> None:
    callback_data = [
        button.callback_data
        for row in speaking_feedback_keyboard().inline_keyboard
        for button in row
    ]

    assert callback_data == [
        "feedback_try_again",
        "feedback_explain",
        "feedback_new_topic",
        "feedback_progress",
    ]


def test_phase1_fluency_details_and_score_deltas() -> None:
    text = "I went there. Uh and after that I went there. Um and after that I left."

    details = compute_fluency_details(text)

    assert details["filler_rate_per_100"] == 12.5
    assert details["repeated_connectors"] == 1
    assert details["longest_sentence"] == 7
    assert details["average_sentence_length"] == 5.3
    assert "Fluency: 5.0 -> 5.5 (+0.5)" in format_score_deltas(
        {"Fluency": 5.5},
        {"Fluency": 5.0},
    )


def test_phase1_focus_ladder_and_motivation() -> None:
    result = safe_fallback_evaluation("I enjoy studying English.")
    result.top_priorities = [
        type(
            "Priority",
            (),
            {
                "priority": "Reduce filler",
                "fix": "Pause instead of saying filler",
                "band_reason": "This makes fluency smoother.",
            },
        )()
    ]

    focus = build_today_focus(result.top_priorities, None)
    ladder = build_band_ladder(5.0)
    motivation = build_motivational_message(
        "I enjoy studying English.",
        5.5,
        5.0,
    )

    assert "Bugungi fokus: Reduce filler" in focus
    assert "Band ladder -> 5.5" in ladder
    assert "Yashnar" in motivation


def test_safe_fallback_evaluation_is_pydantic_valid() -> None:
    result = safe_fallback_evaluation("I enjoy studying English.")

    assert result.overall_band == 0.0
    assert result.cefr.level == "A1"
    assert result.limitations


@pytest.mark.asyncio
async def test_stale_callback_query_is_ignored() -> None:
    class StaleCallback:
        async def answer(self) -> None:
            raise TelegramBadRequest(
                method=AnswerCallbackQuery(callback_query_id="stale"),
                message="Bad Request: query is too old",
            )

    await answer_callback_safely(StaleCallback())


@pytest.mark.asyncio
async def test_invalid_callback_query_id_is_ignored() -> None:
    class InvalidCallback:
        async def answer(self) -> None:
            raise TelegramBadRequest(
                method=AnswerCallbackQuery(callback_query_id="invalid"),
                message="Bad Request: query ID is invalid",
            )

    await answer_callback_safely(InvalidCallback())


@pytest.mark.asyncio
async def test_gemini_falls_back_after_primary_429(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class FakeResponse:
        def __init__(self, status_code: int, url: str) -> None:
            self.status_code = status_code
            self.headers = {}
            self.url = url

        def json(self) -> dict:
            return {"candidates": [{"content": {"parts": [{"text": "fallback response"}]}}]}

    class FakeAsyncClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            _ = args, kwargs
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args: object) -> None:
            _ = args
            pass

        async def post(self, url: str, **kwargs: object) -> FakeResponse:
            _ = kwargs
            calls.append(url)
            if "gemini-3-flash-preview" in url:
                return FakeResponse(429, url)
            return FakeResponse(200, url)

    monkeypatch.setattr("app.services.gemini_service.httpx.AsyncClient", FakeAsyncClient)

    text = await GeminiClient("test-key", "gemini-3-flash-preview")._generate(
        [{"text": "test"}]
    )

    assert text == "fallback response"
    assert any("gemini-flash-lite-latest" in url for url in calls)


@pytest.mark.asyncio
async def test_gemini_preserves_nonzero_criterion_scores(monkeypatch: pytest.MonkeyPatch) -> None:
    response = {
        "assessment_type": "quick_check",
        "transcription": "I enjoy studying English.",
        "fluency_coherence": {"score": 5.5, "evidence": ["Extended answer"]},
        "lexical_resource": {"score": 5.0, "evidence": ["Adequate vocabulary"]},
        "grammatical_range_accuracy": {"score": 5.5, "evidence": ["Mostly controlled"]},
        "pronunciation": {"score": 5.0, "evidence": []},
        "overall_band": 0,
        "cefr": {"level": "B1", "confidence": "low", "explanation": "Short sample"},
        "strengths": ["Clear idea"],
        "weaknesses": ["Limited range"],
        "grammar_corrections": [],
        "vocabulary_suggestions": [],
        "pronunciation_feedback": [],
        "recommendations": ["Practise longer answers"],
        "limitations": ["Text-only pronunciation"],
    }
    import json

    async def fake_generate(parts: list[dict], generation_config: dict | None = None) -> str:
        _ = parts, generation_config
        return json.dumps(response)

    client = GeminiClient("test-key")
    monkeypatch.setattr(client, "_generate", fake_generate)

    result = await client.evaluate("I enjoy studying English.")

    assert result.fluency_coherence.score == 5.5
    assert result.overall_band == 5.5


@pytest.mark.asyncio
async def test_gemini_normalizes_malformed_interactive_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    response = {
        "assessment_type": "quick_check",
        "transcription": "I enjoy studying English.",
        "fluency_coherence": {"score": 5.5, "evidence": ["Clear answer"]},
        "lexical_resource": {"score": 5.0, "evidence": ["Basic vocabulary"]},
        "grammatical_range_accuracy": {"score": 5.5, "evidence": ["Mostly accurate"]},
        "pronunciation": {"score": 5.0, "evidence": []},
        "overall_band": 5.0,
        "cefr": {"level": "B1", "confidence": "low confidence", "explanation": "Short sample"},
        "strengths": ["Clear idea"],
        "weaknesses": [],
        "top_strengths": ["Clear idea"],
        "top_priorities": ["Reduce fillers"],
        "error_breakdown": {
            "fluency": [{"original": "uh", "corrected": "(pause)", "explanation": "Pause."}],
            "vocabulary": "not a list",
            "grammar": [],
            "pronunciation": [],
        },
        "grammar_corrections": [],
        "vocabulary_suggestions": [],
        "pronunciation_feedback": [],
        "vocabulary_upgrade": "not a list",
        "improved_answer": None,
        "practice_exercises": [
            {"kind": "fill in the blank", "prompt": "It is ___ country.", "answer": "a"},
            {"kind": "correct the sentence", "prompt": "Fix it.", "answer": "It is a country."},
            {"kind": "paraphrase", "prompt": "I visited.", "answer": "I went."},
        ],
        "recognition_errors": None,
        "recommendations": ["Reduce fillers"],
        "limitations": [],
    }

    async def fake_generate(parts: list[dict], generation_config: dict | None = None) -> str:
        _ = parts, generation_config
        return json.dumps(response)

    client = GeminiClient("test-key")
    monkeypatch.setattr(client, "_generate", fake_generate)

    result = await client.evaluate("I enjoy studying English.")

    assert result.cefr.confidence == "low"
    assert result.error_breakdown.fluency[0].was == "uh"
    assert result.practice_exercises[0].kind == "fill_blank"
    assert result.improved_answer == ""


@pytest.mark.asyncio
async def test_gemini_normalizes_evidence_and_text_lists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    response = {
        "fluency_coherence": {
            "score": 5.0,
            "evidence": [{"text": "Maintains communication"}, 123],
        },
        "lexical_resource": {"score": 5.0, "evidence": ["Basic vocabulary"]},
        "grammatical_range_accuracy": {"score": 5.0, "evidence": ["Basic grammar"]},
        "pronunciation": {"score": 5.5, "evidence": []},
        "overall_band": 5.0,
        "cefr": {"level": "B1", "confidence": "low", "explanation": "Limited sample"},
        "strengths": [{"strength": "Clear idea"}, {"other": "ignored"}],
        "weaknesses": [{"text": "Limited range"}],
        "grammar_corrections": [],
        "vocabulary_suggestions": [],
        "pronunciation_feedback": [],
        "recommendations": [{"description": "Practise longer answers"}],
        "limitations": [],
    }

    async def fake_generate(parts: list[dict], generation_config: dict | None = None) -> str:
        _ = parts, generation_config
        return json.dumps(response)

    client = GeminiClient("test-key")
    monkeypatch.setattr(client, "_generate", fake_generate)

    result = await client.evaluate("I enjoy studying English.")

    assert result.fluency_coherence.evidence == ["Maintains communication"]
    assert result.strengths == ["Clear idea"]
    assert result.weaknesses == ["Limited range"]
    assert result.recommendations == ["Practise longer answers"]


@pytest.mark.asyncio
async def test_gemini_returns_safe_fallback_for_malformed_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_generate(parts: list[dict], generation_config: dict | None = None) -> str:
        _ = parts, generation_config
        return "{invalid"

    client = GeminiClient("test-key")
    monkeypatch.setattr(client, "_generate", fake_generate)

    result = await client.evaluate("I enjoy studying English.")

    assert result.overall_band == 0.0
    assert result.limitations


@pytest.mark.asyncio
async def test_gemini_returns_safe_fallback_for_all_zero_scores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    response = {
        "assessment_type": "quick_check",
        "transcription": "I enjoy studying English.",
        "fluency_coherence": {"score": 0, "evidence": []},
        "lexical_resource": {"score": 0, "evidence": []},
        "grammatical_range_accuracy": {"score": 0, "evidence": []},
        "pronunciation": {"score": 0, "evidence": []},
        "overall_band": 0,
        "cefr": {"level": "A1", "confidence": "low", "explanation": "No usable evidence"},
        "strengths": [],
        "weaknesses": [],
        "grammar_corrections": [],
        "vocabulary_suggestions": [],
        "pronunciation_feedback": [],
        "recommendations": [],
        "limitations": [],
    }

    async def fake_generate(parts: list[dict], generation_config: dict | None = None) -> str:
        _ = parts, generation_config
        return json.dumps(response)

    client = GeminiClient("test-key")
    monkeypatch.setattr(client, "_generate", fake_generate)

    result = await client.evaluate("I enjoy studying English.")

    assert result.overall_band == 0.0
    assert result.limitations

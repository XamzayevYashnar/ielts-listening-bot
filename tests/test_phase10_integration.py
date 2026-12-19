from pathlib import Path

import pytest

from app.bot.setup import create_dispatcher
from app.services.audio_service import AudioService, AudioValidationError
from app.services.scoring_service import round_ielts_band
from app.services.gemini_service import GeminiClient
from app.services.gemini_service import GeminiError
from app.bot.audio_router import format_speaking_feedback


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
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def post(self, url: str, **kwargs: object) -> FakeResponse:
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
        return json.dumps(response)

    client = GeminiClient("test-key")
    monkeypatch.setattr(client, "_generate", fake_generate)

    result = await client.evaluate("I enjoy studying English.")

    assert result.fluency_coherence.score == 5.5
    assert result.overall_band == 5.5


@pytest.mark.asyncio
async def test_gemini_rejects_all_zero_criterion_scores(monkeypatch: pytest.MonkeyPatch) -> None:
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
        return json.dumps(response)

    client = GeminiClient("test-key")
    monkeypatch.setattr(client, "_generate", fake_generate)

    with pytest.raises(GeminiError):
        await client.evaluate("I enjoy studying English.")

import pytest

from app.ai.schemas import EvaluationResult
from app.services.evaluation_service import EvaluationService


VALID_EVALUATION = {
    "assessment_type": "quick_check",
    "transcription": "I enjoy studying English.",
    "fluency_coherence": {"score": 6.0, "evidence": ["Clear main idea"]},
    "lexical_resource": {"score": 6.0, "evidence": ["Adequate topic vocabulary"]},
    "grammatical_range_accuracy": {"score": 5.5, "evidence": ["Simple accurate sentences"]},
    "pronunciation": {"score": 6.0, "evidence": ["No direct audio analysis available"]},
    "overall_band": 6.0,
    "cefr": {
        "level": "B2",
        "confidence": "low",
        "explanation": "The short sample is insufficient for a confident estimate.",
    },
    "strengths": ["Clear idea"],
    "weaknesses": ["Limited sample"],
    "grammar_corrections": [],
    "vocabulary_suggestions": [],
    "pronunciation_feedback": [],
    "recommendations": ["Provide a longer response"],
    "limitations": ["The sample is too short.", "Direct audio pronunciation analysis is unavailable."],
}


def test_evaluation_schema_accepts_valid_output() -> None:
    result = EvaluationResult.model_validate(VALID_EVALUATION)
    assert result.overall_band == 6.0


@pytest.mark.parametrize("field", ["fluency_coherence", "lexical_resource", "grammatical_range_accuracy", "pronunciation"])
def test_evaluation_schema_rejects_invalid_band_increment(field: str) -> None:
    invalid = {**VALID_EVALUATION, field: {"score": 6.25, "evidence": ["unsupported increment"]}}

    with pytest.raises(Exception):
        EvaluationResult.model_validate(invalid)


@pytest.mark.asyncio
async def test_evaluation_service_validates_ai_json(monkeypatch: pytest.MonkeyPatch) -> None:
    service = EvaluationService("test-key")

    class FakeMessage:
        content = __import__("json").dumps(VALID_EVALUATION)

    class FakeChoice:
        message = FakeMessage()

    class FakeResponse:
        choices = [FakeChoice()]

    class FakeCompletions:
        async def create(self, **kwargs: object) -> FakeResponse:
            _ = kwargs
            return FakeResponse()

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    monkeypatch.setattr(service, "client", FakeClient())
    result = await service.evaluate("I enjoy studying English.")
    assert result.transcription == "I enjoy studying English."


@pytest.mark.asyncio
async def test_evaluation_service_returns_safe_fallback_for_invalid_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = EvaluationService("test-key")

    class FakeMessage:
        content = "{invalid"

    class FakeChoice:
        message = FakeMessage()

    class FakeResponse:
        choices = [FakeChoice()]

    class FakeCompletions:
        async def create(self, **kwargs: object) -> FakeResponse:
            _ = kwargs
            return FakeResponse()

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    monkeypatch.setattr(service, "client", FakeClient())
    result = await service.evaluate("I enjoy studying English.")

    assert result.overall_band == 0.0
    assert result.limitations

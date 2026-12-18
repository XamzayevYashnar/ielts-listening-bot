from app.ai.schemas import CEFREstimate
from app.services.cefr_service import CEFRService


def test_short_transcript_is_provisional() -> None:
    estimate = CEFREstimate(
        level="B2",
        confidence="medium",
        explanation="The speaker communicates clearly.",
    )

    result = CEFRService().assess("I enjoy studying English.", estimate)

    assert result.confidence == "low"
    assert "Insufficient speaking evidence" in result.explanation


def test_long_transcript_preserves_ai_estimate() -> None:
    estimate = CEFREstimate(
        level="B2",
        confidence="medium",
        explanation="The speaker communicates clearly.",
    )
    transcript = " ".join(["English"] * 40)

    assert CEFRService().assess(transcript, estimate) == estimate

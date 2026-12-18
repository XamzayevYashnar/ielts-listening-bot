from app.ai.schemas import CEFREstimate


class CEFRService:
    MIN_PROVISIONAL_WORDS = 30

    def assess(self, transcription: str, estimate: CEFREstimate) -> CEFREstimate:
        word_count = len(transcription.split())
        if word_count < self.MIN_PROVISIONAL_WORDS:
            explanation = (
                "Insufficient speaking evidence for a confident CEFR estimate. "
                f"{estimate.explanation}"
            )
            return CEFREstimate(
                level=estimate.level,
                confidence="low",
                explanation=explanation,
            )
        return estimate


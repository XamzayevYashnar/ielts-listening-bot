from typing import Literal

from pydantic import BaseModel, Field, field_validator


Band = float


class CriterionEvidence(BaseModel):
    score: Band = Field(ge=0, le=9)
    evidence: list[str] = Field(default_factory=list)

    @field_validator("score")
    @classmethod
    def score_is_band_increment(cls, value: float) -> float:
        if round(value * 2) / 2 != value:
            raise ValueError("IELTS scores must use 0.5 increments")
        return value


class GrammarCorrection(BaseModel):
    original: str = Field(min_length=1)
    corrected: str = Field(min_length=1)
    explanation: str = Field(min_length=1)


class VocabularySuggestion(BaseModel):
    original: str = Field(min_length=1)
    alternative: str = Field(min_length=1)
    explanation: str = Field(min_length=1)


class PronunciationFeedback(BaseModel):
    target: str = Field(min_length=1)
    issue: str = Field(min_length=1)
    recommendation: str = Field(min_length=1)


class StrengthQuote(BaseModel):
    strength: str = Field(min_length=1)
    quote: str = Field(min_length=1)


class Priority(BaseModel):
    priority: str = Field(min_length=1)
    fix: str = Field(min_length=1)
    band_reason: str = Field(min_length=1)


class CriterionError(BaseModel):
    was: str = Field(min_length=1)
    should_be: str = Field(min_length=1)
    rule: str = Field(min_length=1)


class ErrorBreakdown(BaseModel):
    fluency: list[CriterionError] = Field(default_factory=list)
    vocabulary: list[CriterionError] = Field(default_factory=list)
    grammar: list[CriterionError] = Field(default_factory=list)
    pronunciation: list[CriterionError] = Field(default_factory=list)


class VocabularyFlashcard(BaseModel):
    word: str = Field(min_length=1)
    uzbek_translation: str = Field(min_length=1)
    example: str = Field(min_length=1)
    replaces: str = Field(min_length=1)


class PracticeExercise(BaseModel):
    kind: Literal["fill_blank", "correct_sentence", "paraphrase"]
    prompt: str = Field(min_length=1)
    answer: str = Field(min_length=1)


class RecognitionError(BaseModel):
    phrase: str = Field(min_length=1)
    likely_correction: str = Field(min_length=1)
    note: str = Field(min_length=1)


class CEFREstimate(BaseModel):
    level: Literal["A1", "A2", "B1", "B2", "C1", "C2"]
    confidence: Literal["low", "medium", "high"]
    explanation: str


class EvaluationResult(BaseModel):
    assessment_type: Literal["quick_check", "single_answer", "mock_test"]
    transcription: str = Field(min_length=1)
    fluency_coherence: CriterionEvidence
    lexical_resource: CriterionEvidence
    grammatical_range_accuracy: CriterionEvidence
    pronunciation: CriterionEvidence
    overall_band: Band = Field(ge=0, le=9)
    cefr: CEFREstimate
    strengths: list[str]
    weaknesses: list[str]
    top_strengths: list[StrengthQuote] = Field(default_factory=list)
    top_priorities: list[Priority] = Field(default_factory=list)
    error_breakdown: ErrorBreakdown = Field(default_factory=ErrorBreakdown)
    grammar_corrections: list[GrammarCorrection]
    vocabulary_suggestions: list[VocabularySuggestion]
    pronunciation_feedback: list[PronunciationFeedback] = Field(default_factory=list)
    vocabulary_upgrade: list[VocabularyFlashcard] = Field(default_factory=list)
    improved_answer: str = ""
    practice_exercises: list[PracticeExercise] = Field(default_factory=list)
    recognition_errors: list[RecognitionError] = Field(default_factory=list)
    recommendations: list[str]
    limitations: list[str]

    @field_validator("overall_band")
    @classmethod
    def overall_is_band_increment(cls, value: float) -> float:
        if round(value * 2) / 2 != value:
            raise ValueError("IELTS scores must use 0.5 increments")
        return value


def safe_fallback_evaluation(
    transcription: str,
    assessment_type: Literal["quick_check", "single_answer", "mock_test"] = "quick_check",
) -> EvaluationResult:
    return EvaluationResult(
        assessment_type=assessment_type,
        transcription=transcription,
        fluency_coherence=CriterionEvidence(score=0.0, evidence=[]),
        lexical_resource=CriterionEvidence(score=0.0, evidence=[]),
        grammatical_range_accuracy=CriterionEvidence(score=0.0, evidence=[]),
        pronunciation=CriterionEvidence(score=0.0, evidence=[]),
        overall_band=0.0,
        cefr=CEFREstimate(
            level="A1",
            confidence="low",
            explanation="AI structured feedback could not be completed.",
        ),
        strengths=[],
        weaknesses=[],
        top_strengths=[],
        top_priorities=[],
        error_breakdown=ErrorBreakdown(),
        grammar_corrections=[],
        vocabulary_suggestions=[],
        pronunciation_feedback=[],
        vocabulary_upgrade=[],
        improved_answer="",
        practice_exercises=[],
        recognition_errors=[],
        recommendations=[],
        limitations=["AI structured feedback could not be completed."],
    )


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
    grammar_corrections: list[GrammarCorrection]
    vocabulary_suggestions: list[VocabularySuggestion]
    pronunciation_feedback: list[PronunciationFeedback] = Field(default_factory=list)
    recommendations: list[str]
    limitations: list[str]

    @field_validator("overall_band")
    @classmethod
    def overall_is_band_increment(cls, value: float) -> float:
        if round(value * 2) / 2 != value:
            raise ValueError("IELTS scores must use 0.5 increments")
        return value


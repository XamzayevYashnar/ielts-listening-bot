import json

from openai import AsyncOpenAI, AuthenticationError
from pydantic import ValidationError

from app.ai.schemas import EvaluationResult
from app.services.cefr_service import CEFRService
from app.services.scoring_service import round_ielts_band


class EvaluationError(RuntimeError):
    pass


EVALUATION_PROMPT = """You are an experienced IELTS Speaking examiner.
Evaluate only evidence in the provided transcript and available assessment context.
Do not invent grammar or pronunciation problems.
Pronunciation feedback must be empty unless direct audio analysis evidence is supplied.
Return JSON matching the requested schema. Scores must be 0 to 9 in 0.5 increments.
Every criterion must include evidence; if evidence is insufficient, say so in limitations.
"""


class EvaluationService:
    def __init__(self, api_key: str, model: str = "gpt-4o-mini") -> None:
        self.model = model
        self.client = AsyncOpenAI(api_key=api_key)
        self.cefr_service = CEFRService()

    async def evaluate(
        self,
        transcription: str,
        assessment_type: str = "quick_check",
        audio_analysis_available: bool = False,
    ) -> EvaluationResult:
        if not transcription.strip():
            raise EvaluationError("Cannot evaluate an empty transcription.")

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": EVALUATION_PROMPT},
                    {
                        "role": "user",
                        "content": (
                            f"Assessment type: {assessment_type}\n"
                            f"Direct audio analysis available: {audio_analysis_available}\n"
                            f"Transcript:\n{transcription}"
                        ),
                    },
                ],
            )
            content = response.choices[0].message.content
            data = json.loads(content or "")
            data["assessment_type"] = assessment_type
            data["transcription"] = transcription
            result = EvaluationResult.model_validate(data)
            overall = round_ielts_band(
                [
                    result.fluency_coherence.score,
                    result.lexical_resource.score,
                    result.grammatical_range_accuracy.score,
                    result.pronunciation.score,
                ]
            )
            cefr = self.cefr_service.assess(transcription, result.cefr)
            result.overall_band = overall
            result.cefr = cefr
            if len(transcription.split()) < CEFRService.MIN_PROVISIONAL_WORDS:
                result.limitations.append(
                    "The transcript is too short for a highly reliable CEFR estimate."
                )
            return result
        except (ValidationError, json.JSONDecodeError, KeyError, IndexError, AttributeError) as error:
            raise EvaluationError("AI evaluation returned invalid structured output.") from error
        except AuthenticationError as error:
            raise EvaluationError("The OpenAI API key is invalid or unauthorized.") from error
        except Exception as error:
            if isinstance(error, EvaluationError):
                raise
            raise EvaluationError("IELTS evaluation failed.") from error

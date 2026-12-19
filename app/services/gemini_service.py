import base64
import asyncio
import json
import logging
from typing import Any
import re
import email.utils
from datetime import datetime, timezone
from pathlib import Path

import httpx
from pydantic import ValidationError

from app.ai.schemas import EvaluationResult, safe_fallback_evaluation
from app.services.cefr_service import CEFRService
from app.services.scoring_service import round_ielts_band


class GeminiError(RuntimeError):
    pass


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _string_list(value: Any) -> list[str]:
    items = _as_list(value)
    normalized: list[str] = []
    for item in items:
        if isinstance(item, str) and item.strip():
            normalized.append(item)
            continue
        if isinstance(item, dict):
            for key in ("text", "evidence", "strength", "item", "description"):
                candidate = item.get(key)
                if isinstance(candidate, str) and candidate.strip():
                    normalized.append(candidate)
                    break
    return normalized


def _normalize_evaluation_data(data: dict[str, Any], transcription: str) -> dict[str, Any]:
    for criterion in (
        "fluency_coherence",
        "lexical_resource",
        "grammatical_range_accuracy",
        "pronunciation",
    ):
        value = data.get(criterion)
        if isinstance(value, (int, float)):
            data[criterion] = {"score": value, "evidence": []}
        elif isinstance(value, str):
            try:
                data[criterion] = {"score": float(value), "evidence": []}
            except ValueError:
                raise ValueError(f"{criterion} has invalid score")
        elif isinstance(value, dict):
            raw_score = next(
                (
                    value[key]
                    for key in ("score", "band", "rating", "value", "points")
                    if key in value
                ),
                None,
            )
            if raw_score is None:
                raise ValueError(f"{criterion} is missing score")
            try:
                score = float(raw_score)
            except (TypeError, ValueError):
                raise ValueError(f"{criterion} has invalid score")
            evidence = value.get("evidence", [])
            data[criterion] = {
                "score": score,
                "evidence": _string_list(evidence),
            }

    cefr = data.get("cefr")
    if isinstance(cefr, str):
        level = next(
            (value for value in ("A1", "A2", "B1", "B2", "C1", "C2") if value in cefr),
            "B1",
        )
        data["cefr"] = {
            "level": level,
            "confidence": "low",
            "explanation": "Estimated from limited evidence.",
        }
    elif isinstance(cefr, dict):
        raw_level = str(cefr.get("level", "B1"))
        level = raw_level if raw_level in {"A1", "A2", "B1", "B2", "C1", "C2"} else "B1"
        raw_confidence = str(cefr.get("confidence", "low")).lower()
        confidence = next(
            (value for value in ("low", "medium", "high") if value in raw_confidence),
            "low",
        )
        data["cefr"] = {
            "level": level,
            "confidence": confidence,
            "explanation": str(cefr.get("explanation", "")),
        }
    else:
        data["cefr"] = {
            "level": "B1",
            "confidence": "low",
            "explanation": "Estimated from limited evidence.",
        }

    for key in ("strengths", "weaknesses", "recommendations", "limitations"):
        value = data.get(key, [])
        if isinstance(value, str):
            data[key] = [value]
        else:
            data[key] = _string_list(value)

    for key in (
        "grammar_corrections",
        "vocabulary_suggestions",
        "pronunciation_feedback",
    ):
        items = _as_list(data.get(key, []))
        required = {
            "grammar_corrections": ("original", "corrected", "explanation"),
            "vocabulary_suggestions": ("original", "alternative", "explanation"),
            "pronunciation_feedback": ("target", "issue", "recommendation"),
        }[key]
        data[key] = [
            item
            for item in items
            if isinstance(item, dict)
            and all(isinstance(item.get(field), str) and item[field] for field in required)
        ]

    data["top_strengths"] = [
        item
        for item in _as_list(data.get("top_strengths", []))
        if isinstance(item, dict)
        and all(isinstance(item.get(field), str) and item[field] for field in ("strength", "quote"))
    ]
    data["top_priorities"] = [
        item
        for item in _as_list(data.get("top_priorities", []))
        if isinstance(item, dict)
        and all(
            isinstance(item.get(field), str) and item[field]
            for field in ("priority", "fix", "band_reason")
        )
    ]

    raw_breakdown = data.get("error_breakdown", {})
    breakdown = raw_breakdown if isinstance(raw_breakdown, dict) else {}
    normalized_breakdown: dict[str, list[dict[str, str]]] = {}
    for criterion in ("fluency", "vocabulary", "grammar", "pronunciation"):
        items = _as_list(breakdown.get(criterion, []))
        normalized_breakdown[criterion] = [
            {
                "was": str(item.get("was") or item.get("original") or item.get("phrase") or ""),
                "should_be": str(
                    item.get("should_be")
                    or item.get("corrected")
                    or item.get("alternative")
                    or ""
                ),
                "rule": str(
                    item.get("rule")
                    or item.get("explanation")
                    or item.get("recommendation")
                    or ""
                ),
            }
            for item in items
            if isinstance(item, dict)
            and (
                item.get("was")
                or item.get("original")
                or item.get("phrase")
            )
            and (
                item.get("should_be")
                or item.get("corrected")
                or item.get("alternative")
            )
            and (
                item.get("rule")
                or item.get("explanation")
                or item.get("recommendation")
            )
        ]
    data["error_breakdown"] = normalized_breakdown

    data["vocabulary_upgrade"] = [
        item
        for item in _as_list(data.get("vocabulary_upgrade", []))
        if isinstance(item, dict)
        and all(
            isinstance(item.get(field), str) and item[field]
            for field in ("word", "uzbek_translation", "example", "replaces")
        )
    ]

    kind_aliases = {
        "fill_blank": "fill_blank",
        "fill in the blank": "fill_blank",
        "fill_in_the_blank": "fill_blank",
        "correct_sentence": "correct_sentence",
        "correct the sentence": "correct_sentence",
        "paraphrase": "paraphrase",
    }
    exercises = []
    for item in _as_list(data.get("practice_exercises", [])):
        if not isinstance(item, dict):
            continue
        kind = kind_aliases.get(str(item.get("kind", "")).lower())
        prompt = item.get("prompt")
        answer = item.get("answer")
        if kind and isinstance(prompt, str) and prompt and isinstance(answer, str) and answer:
            exercises.append({"kind": kind, "prompt": prompt, "answer": answer})
    data["practice_exercises"] = exercises

    data["recognition_errors"] = [
        item
        for item in _as_list(data.get("recognition_errors", []))
        if isinstance(item, dict)
        and all(
            isinstance(item.get(field), str) and item[field]
            for field in ("phrase", "likely_correction", "note")
        )
    ]
    data["improved_answer"] = (
        data.get("improved_answer", "")
        if isinstance(data.get("improved_answer"), str)
        else ""
    )
    data["assessment_type"] = "quick_check"
    data["transcription"] = transcription
    data["overall_band"] = 0.0
    return data


LOGGER = logging.getLogger(__name__)


def extract_json_object(text: str) -> dict:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    if start < 0:
        raise json.JSONDecodeError("No JSON object found", cleaned, 0)

    depth = 0
    in_string = False
    escaped = False
    end = None
    for index in range(start, len(cleaned)):
        char = cleaned[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break

    if end is None:
        raise json.JSONDecodeError("Incomplete JSON object", cleaned, start)

    candidate = cleaned[start:end]
    candidate = re.sub(r",(\s*[}\]])", r"\1", candidate)
    return json.loads(candidate)


class GeminiClient:
    FALLBACK_MODELS = ("gemini-flash-lite-latest",)

    def __init__(self, api_key: str, model: str = "gemini-3-flash-preview") -> None:
        self.api_key = api_key
        self.model = model
        self.endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/"
            f"models/{model}:generateContent"
        )

    async def _generate(
        self, parts: list[dict], generation_config: dict | None = None
    ) -> str:
        if not self.api_key:
            raise GeminiError("Gemini API key is not configured.")
        models = (self.model,) + tuple(
            model for model in self.FALLBACK_MODELS if model != self.model
        )
        last_429 = False
        for model in models:
            endpoint = (
                "https://generativelanguage.googleapis.com/v1beta/"
                f"models/{model}:generateContent"
            )
            for attempt in range(3):
                try:
                    async with httpx.AsyncClient(timeout=120) as client:
                        response = await client.post(
                            endpoint,
                            headers={"x-goog-api-key": self.api_key},
                            json={
                                "contents": [{"parts": parts}],
                                **({"generationConfig": generation_config} if generation_config else {}),
                            },
                        )
                except httpx.HTTPError as error:
                    if attempt < 2:
                        await asyncio.sleep(1 + attempt)
                        continue
                    raise GeminiError("Could not reach the Gemini API.") from error

                if response.status_code in (429, 502, 503, 504) and model != models[-1]:
                    last_429 = response.status_code == 429
                    if response.status_code != 429:
                        await asyncio.sleep(min(30, 2 ** attempt))
                        continue
                    break
                if response.status_code in (429, 502, 503, 504) and attempt < 2:
                    await asyncio.sleep(min(30, 2 ** attempt))
                    continue
                if response.status_code >= 400:
                    if response.status_code in (401, 403):
                        raise GeminiError(
                            f"Gemini API denied access (HTTP {response.status_code}). "
                            "Check API-key permissions, billing/quota, and model availability."
                        )
                    if response.status_code == 429:
                        last_429 = True
                        break
                    raise GeminiError(
                        f"Gemini API request failed with HTTP {response.status_code}. "
                        "Check the Gemini API key and model."
                    )
                try:
                    data = response.json()
                    response_parts = data["candidates"][0]["content"]["parts"]
                    return "\n".join(
                        part["text"] for part in response_parts if "text" in part
                    ).strip()
                except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
                    raise GeminiError("Gemini returned an unexpected response.") from error

        if last_429:
            raise GeminiError(
                "Gemini is rate-limited or quota has been reached (HTTP 429) for available "
                "models. Please wait and retry, or check the API plan/quota."
            )
        raise GeminiError("Gemini API remained unavailable after retries.")

    async def transcribe(self, audio_path: Path) -> str:
        if not audio_path.is_file() or audio_path.stat().st_size == 0:
            raise GeminiError("The converted audio file is empty.")
        encoded = base64.b64encode(audio_path.read_bytes()).decode("ascii")
        text = await self._generate(
            [
                {
                    "text": "Transcribe this audio exactly. Return only the spoken text; "
                    "if speech is unintelligible, return 'UNKNOWN'."
                },
                {
                    "inline_data": {
                        "mime_type": "audio/wav",
                        "data": encoded,
                    }
                },
            ]
        )
        if text.upper() == "UNKNOWN" or not text:
            raise GeminiError("Gemini could not transcribe recognizable speech.")
        return text

    async def evaluate(self, transcription: str) -> EvaluationResult:
        prompt = (
            "You are an IELTS Speaking examiner. Evaluate only the transcript below. "
            "Return JSON only, with no Markdown, commentary, or code fences. "
            "Return nested arrays using objects only. "
            "grammar_corrections objects require original, corrected, explanation. "
            "vocabulary_suggestions objects require original, alternative, explanation. "
            "pronunciation_feedback objects require target, issue, recommendation. "
            "top_strengths objects require strength, quote. "
            "top_priorities objects require priority, fix, band_reason. "
            "error_breakdown requires fluency, vocabulary, grammar, pronunciation arrays; "
            "each error requires was, should_be, rule. "
            "vocabulary_upgrade objects require word, uzbek_translation, example, replaces. "
            "practice_exercises objects require kind, prompt, answer. "
            "recognition_errors objects require phrase, likely_correction, note. "
            "Use simple friendly Uzbek for report text, but keep English examples in English. "
            "Keep criteria separate: fluency is pauses/fillers/cohesive devices, vocabulary "
            "is word choice, grammar is grammar, pronunciation is pronunciation. "
            "Return exactly 3 strengths, 3 priorities, 5 flashcards, one 80-100 word "
            "Band 6.5 improved_answer, and 3 practice exercises. "
            "For fill_blank, use ___ and an answer that makes the sentence grammatically "
            "correct without duplicated words. "
            "Flag likely speech-recognition errors instead of treating them as student mistakes. "
            "Use an empty array rather than strings or 'N/A' for unavailable feedback. "
            "Criterion scores must be realistic IELTS bands based on the transcript; "
            "do not return 0.0 unless there is no usable spoken communication. "
            "The JSON object must include assessment_type, transcription, fluency_coherence, "
            "lexical_resource, grammatical_range_accuracy, pronunciation, overall_band, cefr, "
            "strengths, weaknesses, grammar_corrections, vocabulary_suggestions, "
            "pronunciation_feedback, top_strengths, top_priorities, error_breakdown, "
            "vocabulary_upgrade, improved_answer, practice_exercises, recognition_errors, "
            "recommendations, and limitations.\n"
            "Scores must use 0.5 increments. Do not invent pronunciation problems from text only.\n"
            f"Transcript:\n{transcription}"
        )
        last_error: Exception | None = None
        for attempt in range(2):
            retry_prompt = prompt
            if attempt:
                retry_prompt = (
                    "Previous response was not valid JSON. "
                    "Return only a complete valid JSON object, no Markdown or commentary.\n"
                    + prompt
                )
            try:
                text = await self._generate(
                    [{"text": retry_prompt}],
                    {
                        "responseMimeType": "application/json",
                        "temperature": 0.1,
                        "maxOutputTokens": 8192,
                    },
                )
                data = _normalize_evaluation_data(
                    extract_json_object(text),
                    transcription,
                )

                criteria = (
                    "fluency_coherence",
                    "lexical_resource",
                    "grammatical_range_accuracy",
                    "pronunciation",
                )
                scores = [data[name]["score"] for name in criteria]
                if all(float(score) == 0 for score in scores):
                    raise GeminiError("Model returned zero for every criterion")

                result = EvaluationResult.model_validate(data)
                result.overall_band = round_ielts_band(
                    [
                        result.fluency_coherence.score,
                        result.lexical_resource.score,
                        result.grammatical_range_accuracy.score,
                        result.pronunciation.score,
                    ]
                )
                result.cefr = CEFRService().assess(transcription, result.cefr)
                return result
            except (
                json.JSONDecodeError,
                ValidationError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
            ) as error:
                last_error = error
                LOGGER.warning(
                    "Gemini evaluation JSON validation failed (attempt %d): %s",
                    attempt + 1,
                    error,
                )

        LOGGER.error(
            "Gemini evaluation fallback used after invalid JSON: %s",
            last_error,
        )
        return safe_fallback_evaluation(transcription)

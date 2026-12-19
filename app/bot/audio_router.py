from datetime import datetime, timezone
from pathlib import Path
import re
import logging

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards import speaking_feedback_keyboard
from app.bot.services.user_store import InMemoryUserStore
from app.data.questions import CUE_CARD, PART_1_QUESTIONS, PART_3_QUESTIONS
from app.database.repositories import AssessmentRepository, UserRepository
from app.services.audio_service import AudioService, AudioValidationError
from app.services.evaluation_service import EvaluationService, EvaluationError
from app.services.gemini_service import GeminiClient, GeminiError
from app.services.scoring_service import round_ielts_band
from app.services.transcription_service import TranscriptionService, TranscriptionError
from app.states.assessment import FeatureFlow, MockTestFlow, QuickCheckFlow


LOGGER = logging.getLogger(__name__)


def get_audio_router(
    temp_dir: Path,
    max_size_mb: int,
    max_duration_seconds: int,
    openai_api_key: str,
    transcription_model: str,
    evaluation_model: str,
    user_store: InMemoryUserStore,
    ai_provider: str = "openai",
    gemini_api_key: str = "",
    gemini_model: str = "gemini-3-flash-preview",
) -> Router:
    router = Router(name="audio")
    service = AudioService(temp_dir, max_size_mb, max_duration_seconds)
    if ai_provider.lower() == "gemini":
        gemini = GeminiClient(gemini_api_key or openai_api_key, gemini_model)
        transcription = gemini
        evaluation = gemini
    else:
        transcription = TranscriptionService(openai_api_key, transcription_model) if openai_api_key else None
        evaluation = EvaluationService(openai_api_key, evaluation_model) if openai_api_key else None

    @router.message(F.voice)
    async def receive_voice(message: Message, bot: Bot, state: FSMContext, db_session: AsyncSession | None = None) -> None:
        await process_audio(message, bot, service, transcription, evaluation, user_store, state, db_session, ".ogg")

    @router.message(F.audio)
    async def receive_audio(message: Message, bot: Bot, state: FSMContext, db_session: AsyncSession | None = None) -> None:
        suffix = Path(message.audio.file_name or "audio.mp3").suffix or ".mp3"
        await process_audio(message, bot, service, transcription, evaluation, user_store, state, db_session, suffix)

    @router.message(F.document)
    async def receive_document(message: Message, bot: Bot, state: FSMContext, db_session: AsyncSession | None = None) -> None:
        if not message.document:
            return
        suffix = Path(message.document.file_name or "").suffix
        await process_audio(message, bot, service, transcription, evaluation, user_store, state, db_session, suffix)

    return router


async def process_audio(
    message: Message,
    bot: Bot,
    service: AudioService,
    transcription: object | None,
    evaluation: object | None,
    user_store: InMemoryUserStore,
    state: FSMContext,
    db_session: AsyncSession | None,
    suffix: str,
) -> None:
    file = message.voice or message.audio or message.document
    if not file:
        return
    current_state = await state.get_state()
    if current_state == MockTestFlow.part2_preparation.state:
        await message.answer("Please send /ready before recording your Part 2 answer.")
        return

    service.temp_dir.mkdir(parents=True, exist_ok=True)
    source = service.temp_dir / f"{message.message_id}{suffix.lower()}"
    converted: Path | None = None
    try:
        telegram_file = await bot.get_file(file.file_id)
        await bot.download_file(telegram_file.file_path, destination=source)
        service.validate_file(source)
        await service.probe_duration(source)
        converted = await service.convert_to_wav(source)
        if transcription is None:
            await message.answer("AI transcription credentials are unavailable.")
            return
        await message.answer("Transcribing your recording...")
        text = await transcription.transcribe(converted)
        if evaluation is None:
            await message.answer(f"Transcription:\n{text}")
            return
        await message.answer("Evaluating your speaking...")
        result = await evaluation.evaluate(text)
        streak_count = 0
        previous_scores: dict[str, float] | None = None
        previous_overall: float | None = None
        if message.from_user:
            if current_state == FeatureFlow.fix_mistakes.state:
                await state.clear()
            elif current_state and current_state.startswith("MockTestFlow"):
                if db_session is not None:
                    user = await ensure_db_user(db_session, message)
                    streak_count = await UserRepository(db_session).get_streak(user.id)
            else:
                if db_session is not None:
                    user = await ensure_db_user(db_session, message)
                    assessment_repo = AssessmentRepository(db_session)
                    previous = await assessment_repo.previous_quick_check_for_user(
                        user.id
                    )
                    if previous is not None:
                        previous_assessment, previous_score = previous
                        previous_overall = previous_assessment.overall_band
                        if previous_score is not None:
                            previous_scores = {
                                name: score
                                for name, score in {
                                    "Fluency": previous_score.fluency_score,
                                    "Vocabulary": previous_score.lexical_score,
                                    "Grammar": previous_score.grammar_score,
                                    "Pronunciation": previous_score.pronunciation_score,
                                }.items()
                                if score is not None
                            }
                    await assessment_repo.create(
                        user.id,
                        "quick_check",
                        result.overall_band,
                        result.cefr.level,
                        result.cefr.confidence,
                        (
                            result.fluency_coherence.score,
                            result.lexical_resource.score,
                            result.grammatical_range_accuracy.score,
                            result.pronunciation.score,
                        ),
                    )
                    streak_count = await UserRepository(db_session).increment_streak(
                        user.id
                    )
                else:
                    user_store.save_assessment(
                        message.from_user.id,
                        {
                            "overall_band": result.overall_band,
                            "cefr_level": result.cefr.level,
                            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                        },
                    )
                if current_state == QuickCheckFlow.waiting_for_answer.state:
                    await state.clear()
        first_message, second_message = format_speaking_feedback_messages(
            text,
            result,
            streak_count,
            previous_scores,
            previous_overall,
        )
        await message.answer(
            escape_markdown_v2(first_message),
            parse_mode="MarkdownV2",
        )
        await message.answer(
            escape_markdown_v2(second_message),
            parse_mode="MarkdownV2",
            reply_markup=speaking_feedback_keyboard(),
        )
        if message.from_user and current_state and current_state.startswith("MockTestFlow"):
            await advance_mock_test(message, state, user_store, db_session, result)
    except (AudioValidationError, TranscriptionError, EvaluationError, GeminiError) as error:
        await message.answer(str(error))
    except Exception as error:
        LOGGER.exception("Audio processing failed: %s", error)
        await message.answer("The audio could not be processed. Please try another recording.")
    finally:
        service.cleanup(source, converted)


async def advance_mock_test(
    message: Message,
    state: FSMContext,
    user_store: InMemoryUserStore,
    db_session: AsyncSession | None,
    result,
) -> None:
    current_state = await state.get_state()
    data = await state.get_data()
    answers = list(data.get("mock_answers", []))
    answers.append({"overall_band": result.overall_band})
    await state.update_data(mock_answers=answers, mock_cefr=result.cefr.level)
    if current_state == MockTestFlow.part1_1.state:
        await state.set_state(MockTestFlow.part1_2)
        await message.answer(PART_1_QUESTIONS[1])
    elif current_state == MockTestFlow.part1_2.state:
        await state.set_state(MockTestFlow.part2_preparation)
        await message.answer(
            "Part 1 complete.\n\nPart 2 — preparation time: 1 minute.\n"
            f"{CUE_CARD}\n\nSend /ready when you are ready to record."
        )
    elif current_state == MockTestFlow.part2_answer.state:
        await state.set_state(MockTestFlow.part3_1)
        await message.answer(f"Part 2 complete.\n\nPart 3 — Discussion\n{PART_3_QUESTIONS[0]}")
    elif current_state == MockTestFlow.part3_1.state:
        await state.set_state(MockTestFlow.part3_2)
        await message.answer(PART_3_QUESTIONS[1])
    elif current_state == MockTestFlow.part3_2.state:
        await state.set_state(MockTestFlow.part3_3)
        await message.answer(PART_3_QUESTIONS[2])
    elif current_state == MockTestFlow.part3_3.state:
        final_band = round_ielts_band([answer["overall_band"] for answer in answers])
        if db_session is not None and message.from_user:
            user_id = (await ensure_db_user(db_session, message)).id
            await AssessmentRepository(db_session).create(
                user_id,
                "mock_test",
                final_band,
                result.cefr.level,
                result.cefr.confidence,
            )
            await UserRepository(db_session).increment_streak(user_id)
        elif message.from_user:
            user_store.save_assessment(
                message.from_user.id,
                {
                    "overall_band": final_band,
                    "cefr_level": result.cefr.level,
                    "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                    "assessment_type": "mock_test",
                },
            )
        await state.clear()
        await message.answer(f"Mock test complete.\nEstimated combined IELTS band: {final_band:.1f}")


async def ensure_db_user(db_session: AsyncSession, message: Message):
    telegram_user = message.from_user
    if telegram_user is None:
        raise RuntimeError("Message has no Telegram user")
    return await UserRepository(db_session).register(telegram_user.id, telegram_user.username, telegram_user.first_name)


def format_speaking_feedback(text: str, result) -> str:
    strengths = "; ".join(result.strengths[:3]) or "Nutqda tushunarli fikr bildirilgan."
    weaknesses = "\n".join(f"• {item}" for item in result.weaknesses[:4]) or "• Aniqlik va kengaytirilgan javoblarni mashq qilish."
    recommendations = "\n".join(f"• {item}" for item in result.recommendations[:4]) or "• Har kuni 60 soniyalik javob mashq qiling."
    grammar = "\n".join(
        f"• {item.original} -> {item.corrected}\n  {item.explanation}"
        for item in result.grammar_corrections[:4]
    ) or "• Nutq matnidan aniqlangan qo'llab-quvvatlangan xato topilmadi."
    vocabulary = "\n".join(
        f"• {item.original} -> {item.alternative}\n  {item.explanation}"
        for item in result.vocabulary_suggestions[:4]
    ) or "• Aniq so'z almashtirish taklifi topilmadi."

    return (
        f"📊 **Natija: overall band {result.overall_band:.1f}** (taxminiy)\n"
        f"CEFR: {result.cefr.level} ({result.cefr.confidence} confidence)\n\n"
        f"🗣 Fluency: {result.fluency_coherence.score:.1f}\n"
        f"📚 Vocabulary: {result.lexical_resource.score:.1f}\n"
        f"✏️ Grammar: {result.grammatical_range_accuracy.score:.1f}\n"
        f"🔊 Pronunciation: {result.pronunciation.score:.1f}\n\n"
        "🗣 **Fluency and Coherence**\n\n"
        f"✅ **Yaxshi tomoni:** {strengths}\n\n"
        "❌ **Xatolar:**\n"
        f"{weaknesses}\n\n"
        "🛠 **Qanday tuzatish:**\n"
        f"{recommendations}\n\n"
        "📚 **Lexical Resource (Vocabulary)**\n\n"
        "✅ **Yaxshi tomoni:** Matnda mavzuga oid so'zlardan foydalanilgan.\n\n"
        "🛠 **Takomillashtirish:**\n"
        f"{vocabulary}\n\n"
        "✏️ **Grammatical Range and Accuracy**\n\n"
        "🛠 **Grammar corrections:**\n"
        f"{grammar}\n\n"
        "🔊 **Pronunciation**\n"
        "Audio-only pronunciation analysis mavjud bo'lmasa, bu bo'lim faqat cheklangan "
        "transcript asosida baholanadi.\n\n"
        f"🎙 **Transcription:**\n{text}"
    )


def build_progress_bar(score: float) -> str:
    filled = min(9, max(0, round(score)))
    return "▰" * filled + "▱" * (9 - filled)


def compute_transcription_stats(text: str) -> dict[str, int]:
    lowered = text.lower()
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", lowered)
    return {
        "words": len(words),
        "very": len(re.findall(r"\bvery\b", lowered)),
        "and_after_that": len(re.findall(r"\band\s+after\s+that\b", lowered)),
    }


def compute_fluency_details(text: str) -> dict[str, float | int]:
    lowered = text.lower()
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", lowered)
    filler_count = len(re.findall(r"\b(?:uh|um|er)\b", lowered))
    connectors = re.findall(
        r"\b(?:and after that|and|but|so|because|then)\b",
        lowered,
    )
    connector_counts: dict[str, int] = {}
    for connector in connectors:
        connector_counts[connector] = connector_counts.get(connector, 0) + 1
    repeated_connectors = sum(max(0, count - 1) for count in connector_counts.values())

    sentence_parts = [
        part.strip()
        for part in re.split(r"[.!?]+", text)
        if part.strip()
    ]
    sentence_lengths = [
        len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", sentence))
        for sentence in sentence_parts
    ]
    word_count = len(words)
    filler_rate = round((filler_count / word_count * 100), 1) if word_count else 0.0
    average_sentence = (
        round(sum(sentence_lengths) / len(sentence_lengths), 1)
        if sentence_lengths
        else 0.0
    )
    return {
        "filler_rate_per_100": filler_rate,
        "repeated_connectors": repeated_connectors,
        "longest_sentence": max(sentence_lengths, default=0),
        "average_sentence_length": average_sentence,
    }


def calculate_score_delta(
    current: float,
    previous: float | None,
) -> float | None:
    if previous is None:
        return None
    return round(current - previous, 1)


def format_score_deltas(
    current_scores: dict[str, float],
    previous_scores: dict[str, float] | None,
) -> str:
    if previous_scores is None:
        return "📈 Birinchi urinish — oldingi natija yo‘q."
    lines = []
    for name, current in current_scores.items():
        previous = previous_scores.get(name)
        if previous is None:
            lines.append(f"{name}: birinchi natija")
            continue
        delta = calculate_score_delta(current, previous)
        if delta is None:
            continue
        arrow = "⬆️" if delta > 0 else "⬇️" if delta < 0 else "➡️"
        sign = "+" if delta > 0 else ""
        lines.append(
            f"{arrow} {name}: {previous:.1f} -> {current:.1f} ({sign}{delta:.1f})"
        )
    return "\n".join(lines)


def build_today_focus(
    priorities,
    error_breakdown,
) -> str:
    if not priorities:
        return "Bugungi fokus: javobni aniqroq va uzunroq aytish."
    priority = priorities[0]
    example = priority.fix
    if error_breakdown is not None:
        for field_name in ("fluency", "vocabulary", "grammar", "pronunciation"):
            items = getattr(error_breakdown, field_name, [])
            if items:
                example = f"{items[0].was} -> {items[0].should_be}"
                break
    return (
        f"Bugungi fokus: {priority.priority}\n"
        f"Nega: {priority.band_reason}\n"
        f"Misol: {example}"
    )


def build_band_ladder(current_score: float) -> str:
    target = min(9.0, current_score + 0.5)
    if target == current_score:
        return "Band ladder: 9.0 — eng yuqori band."
    return (
        f"Band ladder -> {target:.1f}\n"
        "1. 100 so‘zda filler 2 dan kam bo‘lsin.\n"
        "2. Javobda kamida 3 xil connector ishlansin.\n"
        "3. Gap uzunligi 12-20 so‘z oralig‘ida bo‘lsin."
    )


def build_motivational_message(
    text: str,
    current_overall: float,
    previous_overall: float | None,
) -> str:
    if previous_overall is None:
        templates = (
            "Yashnar, birinchi urinishdan boshladik — bu yangi bosqich!",
            "Yashnar, birinchi natija qo‘lida — endi kichik qadamlar bilan oshiramiz.",
            "Yashnar, boshlanish yaxshi — hozir asosiy fokusni birga kuchaytiramiz.",
        )
    elif current_overall > previous_overall:
        templates = (
            "Yashnar, natija oshdi — shu usulni davom ettir!",
            "Yashnar, yaxshi yuksalish! Keyingi urinishda ham shu ritmni saqla.",
            "Yashnar, progress ko‘rinib turibdi — birinchi qadam muvaffaqiyatli.",
        )
    elif current_overall < previous_overall:
        templates = (
            "Yashnar, bu urinish pastroq — bitta fokusni tuzatib, qaytadan ko‘ramiz.",
            "Yashnar, natija bir oz tushdi — bu faqat keyingi fokus uchun signal.",
            "Yashnar, bugun xato topdik — endi bitta aniq vazifaga e‘tibor beramiz.",
        )
    else:
        templates = (
            "Yashnar, natija barqaror — endi bir kichik detallarni yaxshilaymiz.",
            "Yashnar, bir xil band saqlanmoqda — keyingi qadam uchun fokusni almashtiramiz.",
            "Yashnar, barqarorlik yaxshi — bugun bitta yangi usul qo‘shamiz.",
        )
    index = sum(ord(char) for char in text) % len(templates)
    return templates[index]


def find_recognition_errors(text: str) -> list[dict[str, str]]:
    lowered = text.lower()
    errors: list[dict[str, str]] = []
    if re.search(r"\bsoft\s+and\s+heels\s+foods\b", lowered):
        errors.append(
            {
                "phrase": "soft and heels foods",
                "likely_correction": "soft and healthy foods",
                "note": "Bu ehtimol nutqni taniy olish xatosi; student xatosi deb hisoblamang.",
            }
        )
    return errors


def escape_markdown_v2(text: str) -> str:
    spoiler_pattern = re.compile(r"\|\|(.*?)\|\|", re.DOTALL)
    escaped_parts: list[str] = []
    cursor = 0
    special = "_*[]()~`>#+-=|{}.!\\"
    for match in spoiler_pattern.finditer(text):
        outside = text[cursor : match.start()]
        escaped_parts.append("".join(f"\\{char}" if char in special else char for char in outside))
        answer = match.group(1)
        escaped_answer = "".join(
            f"\\{char}" if char in special else char for char in answer
        )
        escaped_parts.append(f"||{escaped_answer}||")
        cursor = match.end()
    outside = text[cursor:]
    escaped_parts.append("".join(f"\\{char}" if char in special else char for char in outside))
    return "".join(escaped_parts)


def format_speaking_feedback_messages(
    text: str,
    result,
    streak_count: int = 0,
    previous_scores: dict[str, float] | None = None,
    previous_overall: float | None = None,
) -> tuple[str, str]:
    stats = compute_transcription_stats(text)
    fluency_details = compute_fluency_details(text)
    if stats["words"] < 50:
        answer_length = "qisqa"
    elif stats["words"] < 100:
        answer_length = "qisqa-o‘rtacha"
    else:
        answer_length = "uzun"

    criteria = [
        ("Fluency", result.fluency_coherence.score),
        ("Vocabulary", result.lexical_resource.score),
        ("Grammar", result.grammatical_range_accuracy.score),
        ("Pronunciation", result.pronunciation.score),
    ]
    current_scores = {name: score for name, score in criteria}
    progress = "\n".join(
        f"{name}: {build_progress_bar(score)} {score:.1f}/9\n"
        f"Keyingi qadam -> {min(9.0, score + 0.5):.1f}"
        for name, score in criteria
    )

    strengths = getattr(result, "top_strengths", [])
    if strengths:
        strength_lines = [
            f"{index}. {item.strength}\n   “{item.quote}”"
            for index, item in enumerate(strengths[:3], start=1)
        ]
    else:
        strength_lines = [
            f"{index}. {item}"
            for index, item in enumerate(result.strengths[:3], start=1)
        ]

    priorities = getattr(result, "top_priorities", [])
    recognition_phrases = _recognition_error_phrases(text, result)
    priorities = [
        item
        for item in priorities
        if not any(
            phrase in f"{item.priority} {item.fix} {item.band_reason}".lower()
            for phrase in recognition_phrases
        )
    ]
    priority_lines = [
        f"{index}. {item.priority}\n   Tuzatish: {item.fix}\n   Sababi: {item.band_reason}"
        for index, item in enumerate(priorities[:3], start=1)
    ]
    if not priority_lines:
        priority_lines = [
            f"{index}. {item}"
            for index, item in enumerate(result.recommendations[:3], start=1)
        ]

    error_breakdown = getattr(result, "error_breakdown", None)
    error_sections = []
    for label, field_name in (
        ("Fluency", "fluency"),
        ("Vocabulary", "vocabulary"),
        ("Grammar", "grammar"),
        ("Pronunciation", "pronunciation"),
    ):
        items = getattr(error_breakdown, field_name, []) if error_breakdown else []
        lines = [
            f"• {item.was} -> {item.should_be}\n  Qoida: {item.rule}"
            for item in items[:3]
            if not _is_recognition_error(item.was, text, recognition_phrases)
        ]
        error_sections.append(
            f"{label}\n" + ("\n".join(lines) if lines else "• Bu kriteriya uchun aniq xato topilmadi.")
        )

    recognition_errors = list(getattr(result, "recognition_errors", []))
    recognition_errors.extend(find_recognition_errors(text))
    recognition_lines = []
    seen_recognition = set()
    for item in recognition_errors:
        if isinstance(item, dict):
            phrase = item["phrase"]
            correction = item["likely_correction"]
            note = item["note"]
        else:
            phrase = item.phrase
            correction = item.likely_correction
            note = item.note
        key = phrase.lower()
        if key not in seen_recognition:
            seen_recognition.add(key)
            recognition_lines.append(
                f"⚠️ “{phrase}” -> ehtimol “{correction}”. {note}"
            )

    score_deltas = format_score_deltas(current_scores, previous_scores)
    if previous_overall is not None:
        overall_delta = calculate_score_delta(
            result.overall_band,
            previous_overall,
        )
        if overall_delta is not None:
            arrow = "⬆️" if overall_delta > 0 else "⬇️" if overall_delta < 0 else "➡️"
            sign = "+" if overall_delta > 0 else ""
            score_deltas = (
                f"{arrow} Umumiy: {previous_overall:.1f} -> "
                f"{result.overall_band:.1f} ({sign}{overall_delta:.1f})\n"
                f"{score_deltas}"
            )
    today_focus = build_today_focus(priorities, error_breakdown)
    band_ladder = build_band_ladder(min(score for _, score in criteria))
    motivation = build_motivational_message(
        text,
        result.overall_band,
        previous_overall,
    )
    confidence = {
        "low": "past",
        "medium": "o‘rtacha",
        "high": "yuqori",
    }.get(result.cefr.confidence, result.cefr.confidence)
    first_message = (
        f"🎉 Yashnar, yaxshi ish! Umumiy band {result.overall_band:.1f}, "
        f"CEFR daraja {result.cefr.level} ({confidence} ishonch).\n\n"
        "📊 Vizual progress\n"
        f"{progress}\n\n"
        "🔎 Mini statistika\n"
        f"• very: {stats['very']}\n"
        f"• and after that: {stats['and_after_that']}\n"
        f"• Jami so‘z: {stats['words']}\n"
        f"• Javob uzunligi: {answer_length}\n\n"
        "🗣 Fluency details\n"
        f"• Filler rate: 100 so‘zga {fluency_details['filler_rate_per_100']:.1f}\n"
        f"• Takrorlangan connectorlar: {fluency_details['repeated_connectors']}\n"
        f"• Eng uzun gap: {fluency_details['longest_sentence']} so‘z\n"
        f"• O‘rtacha gap uzunligi: {fluency_details['average_sentence_length']:.1f} so‘z\n\n"
        "📈 O‘tgan urinish bilan\n"
        f"{score_deltas}\n\n"
        "🎯 Bugungi fokus\n"
        f"{today_focus}\n\n"
        f"{band_ladder}\n\n"
        "💪 Eng yaxshi 3 kuchli tomon\n"
        f"{chr(10).join(strength_lines)}\n\n"
        "🎯 Eng muhim 3 ustuvor vazifa\n"
        f"{chr(10).join(priority_lines)}\n\n"
        "✏️ Xatolar — kriteriya bo‘yicha\n"
        f"{chr(10).join(error_sections)}\n\n"
        "🔊 Pronunciation honesty\n"
        "Faqat transcript tahlil qilindi; audio talaffuz bahosi berilmadi."
    )
    if recognition_lines:
        first_message += "\n\n" + "\n".join(recognition_lines)

    flashcards = getattr(result, "vocabulary_upgrade", [])
    flashcard_lines = [
        f"{index}. {item.word} — {item.uzbek_translation}\n"
        f"   Misol: {item.example}\n"
        f"   Almashtiradi: {item.replaces}"
        for index, item in enumerate(flashcards[:5], start=1)
    ]
    if not flashcard_lines:
        flashcard_lines = ["• Bu javob uchun 5 ta flashcard yetarli emas."]

    practice_lines = []
    for index, item in enumerate(
        _validated_practice_exercises(getattr(result, "practice_exercises", [])),
        start=1,
    ):
        practice_name = {
            "fill_blank": "Bo‘sh joyni to‘ldiring",
            "correct_sentence": "Gapni tuzating",
            "paraphrase": "Boshqacha ifodalang",
        }.get(item.kind, item.kind)
        practice_lines.append(
            f"{index}. {practice_name}\n"
            f"   {item.prompt}\n"
            f"   Javob: ||{item.answer}||"
        )

    second_message = (
        "📚 So‘z boyligini oshirish\n"
        f"{chr(10).join(flashcard_lines)}\n\n"
        "🌟 Band 6.5 uchun yaxshilangan variant\n"
        f"{getattr(result, 'improved_answer', '') or 'AI yaxshilangan javobni bera olmadi.'}\n\n"
        "🧩 2 daqiqalik mini mashq\n"
        f"{chr(10).join(practice_lines) or '• Mashq topshiriqlari mavjud emas.'}\n\n"
        "🔁 Qiyin vazifa\n"
        "Javobingizni qayta yozib oling va 'very' so'zini "
        "2 martadan ko'p ishlatmang.\n\n"
        f"{motivation}\n\n"
        f"🔥 Streak: {max(0, streak_count)} kun"
    )
    return _limit_message(first_message), _limit_message(second_message)


def _recognition_error_phrases(text: str, result) -> list[str]:
    phrases = {
        item["phrase"].lower()
        for item in find_recognition_errors(text)
    }
    for item in getattr(result, "recognition_errors", []):
        if isinstance(item, dict):
            phrase = item.get("phrase")
        else:
            phrase = getattr(item, "phrase", None)
        if isinstance(phrase, str) and phrase:
            phrases.add(phrase.lower())
    return list(phrases)


def _is_recognition_error(
    was: str,
    text: str,
    recognition_phrases: list[str] | None = None,
) -> bool:
    lowered = was.lower()
    phrases = recognition_phrases or _recognition_error_phrases(text, None)
    return any(phrase in lowered for phrase in phrases)


def _validated_practice_exercises(exercises) -> list:
    validated = []
    for exercise in exercises:
        answer = exercise.answer.strip()
        if not answer:
            continue
        candidate = answer
        if exercise.kind == "fill_blank":
            if exercise.prompt.count("___") != 1:
                continue
            candidate = exercise.prompt.replace("___", answer, 1)
        if re.search(r"\b([A-Za-z]+)\s+\1\b", candidate, re.IGNORECASE):
            continue
        if "___" in candidate:
            continue
        validated.append(exercise)
        if len(validated) == 3:
            break
    return validated


def _limit_message(message: str) -> str:
    if len(message) <= 3990:
        return message
    return message[:3987] + "..."

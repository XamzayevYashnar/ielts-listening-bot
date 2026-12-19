from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.services.user_store import InMemoryUserStore
from app.data.questions import CUE_CARD, PART_1_QUESTIONS, PART_3_QUESTIONS
from app.database.repositories import AssessmentRepository, UserRepository
from app.services.audio_service import AudioService, AudioValidationError
from app.services.evaluation_service import EvaluationService, EvaluationError
from app.services.gemini_service import GeminiClient, GeminiError
from app.services.scoring_service import round_ielts_band
from app.services.transcription_service import TranscriptionService, TranscriptionError
from app.states.assessment import FeatureFlow, MockTestFlow, QuickCheckFlow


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
        await message.answer(format_speaking_feedback(text, result))

        if message.from_user:
            if current_state == FeatureFlow.fix_mistakes.state:
                await state.clear()
            elif current_state and current_state.startswith("MockTestFlow"):
                await advance_mock_test(message, state, user_store, db_session, result)
            else:
                if db_session is not None:
                    user = await ensure_db_user(db_session, message)
                    await AssessmentRepository(db_session).create(
                        user.id,
                        "quick_check",
                        result.overall_band,
                        result.cefr.level,
                        result.cefr.confidence,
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
    except (AudioValidationError, TranscriptionError, EvaluationError, GeminiError) as error:
        await message.answer(str(error))
    except Exception:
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
            user = await ensure_db_user(db_session, message)
            await AssessmentRepository(db_session).create(
                user.id, "mock_test", final_band, result.cefr.level, result.cefr.confidence
            )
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

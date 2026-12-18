from pathlib import Path
import shutil

from aiogram import Bot, F, Router
from aiogram.types import Message

from app.services.audio_service import AudioService, AudioValidationError
from app.services.transcription_service import TranscriptionService, TranscriptionError
from app.services.evaluation_service import EvaluationService, EvaluationError
from app.bot.services.user_store import InMemoryUserStore
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.repositories import AssessmentRepository, UserRepository
from app.data.questions import CUE_CARD, PART_3_QUESTIONS
from app.services.scoring_service import round_ielts_band
from app.states.assessment import MockTestFlow, QuickCheckFlow
from datetime import datetime, timezone


def get_audio_router(
    temp_dir: Path,
    max_size_mb: int,
    max_duration_seconds: int,
    openai_api_key: str,
    transcription_model: str,
    evaluation_model: str,
    user_store: InMemoryUserStore,
) -> Router:
    router = Router(name="audio")
    service = AudioService(temp_dir, max_size_mb, max_duration_seconds)
    transcription = (
        TranscriptionService(openai_api_key, transcription_model)
        if openai_api_key
        else None
    )
    evaluation = (
        EvaluationService(openai_api_key, evaluation_model) if openai_api_key else None
    )

    @router.message(F.voice)
    async def receive_voice(
        message: Message, bot: Bot, state: FSMContext, db_session: AsyncSession | None = None
    ) -> None:
        await process_audio(
            message, bot, service, transcription, evaluation, user_store, state, db_session, ".ogg"
        )

    @router.message(F.audio)
    async def receive_audio(
        message: Message, bot: Bot, state: FSMContext, db_session: AsyncSession | None = None
    ) -> None:
        suffix = Path(message.audio.file_name or "audio.mp3").suffix or ".mp3"
        await process_audio(
            message, bot, service, transcription, evaluation, user_store, state, db_session, suffix
        )

    @router.message(F.document)
    async def receive_document(
        message: Message, bot: Bot, state: FSMContext, db_session: AsyncSession | None = None
    ) -> None:
        document = message.document
        if not document:
            return
        suffix = Path(document.file_name or "").suffix
        await process_audio(
            message, bot, service, transcription, evaluation, user_store, state, db_session, suffix
        )

    return router


async def process_audio(
    message: Message,
    bot: Bot,
    service: AudioService,
    transcription: TranscriptionService | None,
    evaluation: EvaluationService | None,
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
            await message.answer(
                "Audio processing is configured, but speech-to-text credentials are unavailable."
            )
            service.cleanup(source, converted)
            return
        await message.answer("Transcribing your recording...")
        text = await transcription.transcribe(converted)
        if evaluation is None:
            await message.answer(f"Transcription:\n{text}")
            service.cleanup(source, converted)
            return
        await message.answer("Evaluating your speaking...")
        result = await evaluation.evaluate(text)
        await message.answer(
            f"Estimated overall IELTS band: {result.overall_band:.1f}\n"
            f"Estimated CEFR level: {result.cefr.level}\n"
            f"Fluency and Coherence: {result.fluency_coherence.score:.1f}\n"
            f"Lexical Resource: {result.lexical_resource.score:.1f}\n"
            f"Grammar Range and Accuracy: {result.grammatical_range_accuracy.score:.1f}\n"
            f"Pronunciation: {result.pronunciation.score:.1f}\n\n"
            "Pronunciation may be limited because direct audio analysis is not yet available."
        )
        if message.from_user:
            if current_state and current_state.startswith("MockTestFlow"):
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
                    await message.answer(
                        "Part 2 complete.\n\nPart 3 — Discussion\n"
                        f"{PART_3_QUESTIONS[0]}"
                    )
                elif current_state == MockTestFlow.part3_1.state:
                    await state.set_state(MockTestFlow.part3_2)
                    await message.answer(PART_3_QUESTIONS[1])
                elif current_state == MockTestFlow.part3_2.state:
                    await state.set_state(MockTestFlow.part3_3)
                    await message.answer(PART_3_QUESTIONS[2])
                elif current_state == MockTestFlow.part3_3.state:
                    final_band = round_ielts_band([a["overall_band"] for a in answers])
                    data["mock_cefr"] = result.cefr.level
                    if db_session is not None:
                        user = await ensure_db_user(db_session, message)
                        await AssessmentRepository(db_session).create(
                            user.id, "mock_test", final_band,
                            data.get("mock_cefr", result.cefr.level), result.cefr.confidence
                        )
                    else:
                        user_store.save_assessment(
                            message.from_user.id,
                            {
                                "overall_band": final_band,
                                "cefr_level": data.get("mock_cefr", result.cefr.level),
                                "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                                "assessment_type": "mock_test",
                            },
                        )
                    await state.clear()
                    await message.answer(
                        f"Mock test complete.\nEstimated combined IELTS band: {final_band:.1f}"
                    )
            else:
                if db_session is not None:
                    user = await ensure_db_user(db_session, message)
                    await AssessmentRepository(db_session).create(
                        user.id, "quick_check", result.overall_band,
                        result.cefr.level, result.cefr.confidence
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
        service.cleanup(source, converted)
    except AudioValidationError as error:
        await message.answer(str(error))
        service.cleanup(source)
    except TranscriptionError as error:
        await message.answer(str(error))
        service.cleanup(source, converted)
    except EvaluationError as error:
        await message.answer(str(error))
        service.cleanup(source, converted)
    except Exception:
        await message.answer("The audio could not be processed. Please try another recording.")
        service.cleanup(source, converted)


async def ensure_db_user(db_session: AsyncSession, message: Message):
    telegram_user = message.from_user
    if telegram_user is None:
        raise RuntimeError("Message has no Telegram user")
    return await UserRepository(db_session).register(
        telegram_user.id, telegram_user.username, telegram_user.first_name
    )

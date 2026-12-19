from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.keyboards import main_menu_keyboard
from app.bot.services.user_store import InMemoryUserStore
from app.states.assessment import FeatureFlow, MockTestFlow, QuickCheckFlow
from app.data.questions import PART_1_QUESTIONS
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.repositories import AssessmentRepository, UserRepository
from app.config import get_settings
from app.services.gemini_service import GeminiClient, GeminiError


QUICK_CHECK_PROMPT = (
    "Tell me about a place you have visited that you would like to visit again. "
    "Explain why it was memorable and speak for around 60–90 seconds."
)


async def answer_callback_safely(callback: CallbackQuery) -> None:
    try:
        await callback.answer()
    except TelegramBadRequest as error:
        message = str(error).lower()
        stale_errors = (
            "query is too old",
            "query id is invalid",
            "response timeout expired",
        )
        if not any(stale_error in message for stale_error in stale_errors):
            raise


def get_routers(user_store: InMemoryUserStore) -> list[Router]:
    router = Router(name="main")

    @router.message(CommandStart())
    async def start(message: Message, db_session: AsyncSession | None = None) -> None:
        if message.from_user:
            if db_session is not None:
                await UserRepository(db_session).register(
                    telegram_id=message.from_user.id,
                    username=message.from_user.username,
                    first_name=message.from_user.first_name,
                )
            else:
                user_store.register(
                    telegram_id=message.from_user.id,
                    username=message.from_user.username,
                    first_name=message.from_user.first_name,
                )
        await message.answer(
            "Welcome to IELTS Speaking AI!\n\n"
            "Send a recording to assess your speaking, or choose an option below.",
            reply_markup=main_menu_keyboard(),
        )

    @router.message(Command("help"))
    async def help_command(message: Message) -> None:
        await message.answer(
            "Send an English voice message or audio file for an IELTS Speaking assessment.\n\n"
            "Current bot commands:\n"
            "/start — open the main menu\n"
            "/help — show instructions\n"
            "/check — start a quick speaking check\n"
            "/history — show recent assessments\n"
            "/test — start a full mock test\n"
            "/grammar — grammar information\n"
            "/words — C1-C2 speaking words\n"
            "/fix — fix mistakes from text or audio\n"
            "/feedback — send feedback\n"
            "/cancel — cancel the current flow"
        )

    @router.message(Command("check"))
    async def quick_check(message: Message, state: FSMContext) -> None:
        await state.set_state(QuickCheckFlow.waiting_for_answer)
        await message.answer(
            "Quick Speaking Check\n\n"
            f"{QUICK_CHECK_PROMPT}\n\n"
            "Send a voice message or audio file. "
            "You may also upload a spontaneous recording without answering this prompt."
        )

    @router.message(Command("history"))
    async def history(message: Message, db_session: AsyncSession | None = None) -> None:
        if not message.from_user:
            return
        if db_session is not None:
            user = await UserRepository(db_session).get_by_telegram_id(message.from_user.id)
            if user is None:
                await message.answer("No quick checks have been saved yet.")
                return
            assessments = await AssessmentRepository(db_session).history_for_user(user.id)
            if not assessments:
                await message.answer("No quick checks have been saved yet.")
                return
            lines = ["Recent speaking assessments:"]
            for index, assessment in enumerate(assessments, start=1):
                lines.append(
                    f"{index}. IELTS {assessment.overall_band:.1f} | "
                    f"CEFR {assessment.cefr_level}"
                )
            await message.answer("\n".join(lines))
            return
        assessments = user_store.history(message.from_user.id)
        if not assessments:
            await message.answer("No quick checks have been saved yet.")
            return
        lines = ["Recent speaking assessments:"]
        for index, assessment in enumerate(assessments[:5], start=1):
            lines.append(
                f"{index}. IELTS {assessment['overall_band']:.1f} | "
                f"CEFR {assessment['cefr_level']} | {assessment['created_at']}"
            )
        await message.answer("\n".join(lines))

    @router.message(Command("test"))
    async def mock_test(message: Message, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(MockTestFlow.part1_1)
        await state.update_data(mock_answers=[], mock_cefr="B1")
        await message.answer(
            "Full IELTS Mock Test — Part 1\n\n"
            f"{PART_1_QUESTIONS[0]}"
        )

    @router.message(Command("ready"))
    async def mock_ready(message: Message, state: FSMContext) -> None:
        current = await state.get_state()
        if current == MockTestFlow.part2_preparation.state:
            await state.set_state(MockTestFlow.part2_answer)
            await message.answer(
                "Preparation is finished. Send your Part 2 long-turn recording now."
            )
        else:
            await message.answer("There is no Part 2 preparation phase active.")

    @router.message(Command("cancel"))
    async def cancel(message: Message, state: FSMContext) -> None:
        await state.clear()
        await message.answer("The current assessment flow has been cancelled.")

    @router.message(Command("grammar"))
    async def grammar_command(message: Message) -> None:
        await message.answer(GRAMMAR_INFORMATION)

    @router.message(Command("words"))
    async def words_command(message: Message) -> None:
        await message.answer(ADVANCED_WORDS)

    @router.message(Command("feedback"))
    async def feedback_command(message: Message, state: FSMContext) -> None:
        await state.set_state(FeatureFlow.feedback)
        await message.answer("Please send your feedback or suggestion for the bot.")

    @router.message(FeatureFlow.feedback)
    async def receive_feedback(message: Message, state: FSMContext) -> None:
        text = (message.text or "").strip()
        if text:
            if message.from_user:
                user_store.save_feedback(message.from_user.id, text)
            await message.answer("Thank you. Your feedback has been recorded.")
        await state.clear()

    @router.message(Command("fix"))
    async def fix_command(message: Message, state: FSMContext) -> None:
        await state.set_state(FeatureFlow.fix_mistakes)
        await message.answer(
            "Send a voice/audio recording or type the English sentence you want corrected."
        )

    @router.message(FeatureFlow.fix_mistakes, F.text)
    async def fix_text(message: Message, state: FSMContext) -> None:
        text = (message.text or "").strip()
        if not text:
            return
        settings = get_settings()
        if settings.ai_provider.lower() != "gemini":
            await message.answer("Text correction currently requires Gemini AI_PROVIDER=gemini.")
            return
        key = settings.gemini_api_key or settings.openai_api_key
        if not key:
            await message.answer("AI key is not configured.")
            return
        await message.answer("Checking your sentence...")
        try:
            result = await GeminiClient(key, settings.gemini_model).evaluate(text)
            await message.answer(format_fix_response(text, result))
        except GeminiError as error:
            await message.answer(str(error))
        await state.clear()

    @router.callback_query(F.data == "quick_check")
    async def quick_check_button(callback: CallbackQuery, state: FSMContext) -> None:
        await answer_callback_safely(callback)
        await state.set_state(QuickCheckFlow.waiting_for_answer)
        await callback.message.answer(
            "Quick Speaking Check\n\n"
            f"{QUICK_CHECK_PROMPT}\n\n"
            "Send a voice message or audio file."
        )

    @router.callback_query(F.data == "mock_test")
    async def mock_test_button(callback: CallbackQuery, state: FSMContext) -> None:
        await answer_callback_safely(callback)
        await state.clear()
        await state.set_state(MockTestFlow.part1_1)
        await state.update_data(mock_answers=[], mock_cefr="B1")
        await callback.message.answer(
            "Full IELTS Mock Test — Part 1\n\n"
            f"{PART_1_QUESTIONS[0]}"
        )

    @router.callback_query(F.data == "help")
    async def help_button(callback: CallbackQuery) -> None:
        await answer_callback_safely(callback)
        await callback.message.answer(
            "Send an English voice message or audio file for an assessment. "
            "Use the menu for grammar information, C1-C2 words, mistake correction, and feedback."
        )

    @router.callback_query(F.data == "grammar_info")
    async def grammar_button(callback: CallbackQuery) -> None:
        await answer_callback_safely(callback)
        await callback.message.answer(GRAMMAR_INFORMATION)

    @router.callback_query(F.data == "advanced_words")
    async def words_button(callback: CallbackQuery) -> None:
        await answer_callback_safely(callback)
        await callback.message.answer(ADVANCED_WORDS)

    @router.callback_query(F.data == "fix_mistakes")
    async def fix_button(callback: CallbackQuery, state: FSMContext) -> None:
        await answer_callback_safely(callback)
        await state.set_state(FeatureFlow.fix_mistakes)
        await callback.message.answer(
            "Send a voice/audio recording or type the English sentence you want corrected."
        )

    @router.callback_query(F.data == "feedback")
    async def feedback_button(callback: CallbackQuery, state: FSMContext) -> None:
        await answer_callback_safely(callback)
        await state.set_state(FeatureFlow.feedback)
        await callback.message.answer("Please send your feedback or suggestion for the bot.")

    @router.callback_query(F.data == "feedback_try_again")
    async def feedback_try_again(callback: CallbackQuery, state: FSMContext) -> None:
        await answer_callback_safely(callback)
        await state.set_state(QuickCheckFlow.waiting_for_answer)
        await callback.message.answer(
            "Qayta yozish uchun yangi voice/audio yuboring. "
            "Oldingi feedbackdagi vazifani ishlatib ko'ring."
        )

    @router.callback_query(F.data == "feedback_explain")
    async def feedback_explain(callback: CallbackQuery) -> None:
        await answer_callback_safely(callback)
        await callback.message.answer(
            "Xatoni tushuntirish uchun xato gapni yuboring. "
            "Men grammar yoki vocabulary qoidasini qisqa tushuntiraman."
        )

    @router.callback_query(F.data == "feedback_new_topic")
    async def feedback_new_topic(callback: CallbackQuery, state: FSMContext) -> None:
        await answer_callback_safely(callback)
        await state.set_state(QuickCheckFlow.waiting_for_answer)
        await callback.message.answer(
            "Yangi mavzu: Describe a person who has influenced your life. "
            "Nega bu odam muhimligini 60-90 sekundda tushuntiring."
        )

    @router.callback_query(F.data == "feedback_progress")
    async def feedback_progress(callback: CallbackQuery) -> None:
        await answer_callback_safely(callback)
        await callback.message.answer(
            "Progress: yangi javob yuboring va oldingi band bilan solishtiring. "
            "Streak qiymati feedback xabarida ko'rsatiladi."
        )

    return [router]


GRAMMAR_INFORMATION = (
    "My Grammar Information\n\n"
    "1. Articles: use \"a/an\" for singular countable nouns and \"the\" for specific nouns.\n"
    "2. Present perfect: use since/for, and have/has + past participle.\n"
    "3. Past simple vs present perfect: completed past time vs life experience/recent result.\n"
    "4. Prepositions: listen for fixed phrases (depend on, interested in, good at).\n"
    "5. Relative clauses: who/whom/whose/which/that develop and link ideas.\n"
    "6. Conditionals: 0 facts, 1 real possibility, 2 hypothetical present/future, "
    "3 hypothetical past.\n"
    "Practice: make 3 spoken sentences for each topic."
)


ADVANCED_WORDS = (
    "C1-C2 Speaking Words\n\n"
    "conducive — making something likely or possible\n"
    "substantially — to a large or significant degree\n"
    "alleviate — make a problem or suffering less severe\n"
    "pragmatic — practical and realistic\n"
    "prevalent — widespread or common\n"
    "nuance — a subtle difference\n"
    "conundrum — a difficult problem\n"
    "scrutinize — examine carefully\n"
    "mitigate — reduce the harmful effect\n"
    "paradigm — a model or typical pattern\n\n"
    "Use each word in one IELTS-style sentence; do not add advanced words only to sound complex."
)


def format_fix_response(text: str, result) -> str:
    corrections = "\n".join(
        f"- {item.original} -> {item.corrected}\n  {item.explanation}"
        for item in result.grammar_corrections
    ) or "- No supported grammar correction was identified."
    vocabulary = "\n".join(
        f"- {item.original} -> {item.alternative}\n  {item.explanation}"
        for item in result.vocabulary_suggestions
    ) or "- No specific vocabulary replacement was identified."
    return (
        "Speaking Mistake Check\n\n"
        f"Text: {text}\n\n"
        "Grammar corrections:\n"
        f"{corrections}\n\n"
        "Vocabulary improvements:\n"
        f"{vocabulary}"
    )


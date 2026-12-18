from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.keyboards import main_menu_keyboard
from app.bot.services.user_store import InMemoryUserStore
from app.states.assessment import MockTestFlow, QuickCheckFlow
from app.data.questions import CUE_CARD, PART_1_QUESTIONS, PART_3_QUESTIONS
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.repositories import AssessmentRepository, UserRepository


QUICK_CHECK_PROMPT = (
    "Tell me about a place you have visited that you would like to visit again. "
    "Explain why it was memorable and speak for around 60–90 seconds."
)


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

    @router.callback_query(F.data == "quick_check")
    async def quick_check_button(callback: CallbackQuery, state: FSMContext) -> None:
        await callback.answer()
        await state.set_state(QuickCheckFlow.waiting_for_answer)
        await callback.message.answer(
            "Quick Speaking Check\n\n"
            f"{QUICK_CHECK_PROMPT}\n\n"
            "Send a voice message or audio file."
        )

    @router.callback_query(F.data == "mock_test")
    async def mock_test_button(callback: CallbackQuery, state: FSMContext) -> None:
        await callback.answer()
        await state.clear()
        await state.set_state(MockTestFlow.part1_1)
        await state.update_data(mock_answers=[], mock_cefr="B1")
        await callback.message.answer(
            "Full IELTS Mock Test — Part 1\n\n"
            f"{PART_1_QUESTIONS[0]}"
        )

    @router.callback_query(F.data == "help")
    async def help_button(callback: CallbackQuery) -> None:
        await callback.answer()
        await callback.message.answer(
            "Send an English voice message or audio file. "
            "Audio assessment functionality is implemented in later phases."
        )

    return [router]


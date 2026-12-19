from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Quick Speaking Check", callback_data="quick_check"
                )
            ],
            [InlineKeyboardButton(text="Full IELTS Mock Test", callback_data="mock_test")],
            [InlineKeyboardButton(text="My Grammar Information", callback_data="grammar_info")],
            [InlineKeyboardButton(text="C1-C2 Speaking Words", callback_data="advanced_words")],
            [InlineKeyboardButton(text="Fix Mistakes with Speaking", callback_data="fix_mistakes")],
            [InlineKeyboardButton(text="Feedback", callback_data="feedback")],
            [InlineKeyboardButton(text="Help", callback_data="help")],
        ]
    )


def speaking_feedback_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 Try again",
                    callback_data="feedback_try_again",
                ),
                InlineKeyboardButton(
                    text="📖 Explain my mistake",
                    callback_data="feedback_explain",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🎧 New topic",
                    callback_data="feedback_new_topic",
                ),
                InlineKeyboardButton(
                    text="📈 My progress",
                    callback_data="feedback_progress",
                ),
            ],
        ]
    )


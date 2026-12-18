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
            [InlineKeyboardButton(text="Help", callback_data="help")],
        ]
    )


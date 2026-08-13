from __future__ import annotations

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.keyboards import main_keyboard
from app.models import User
from app.services import ensure_user


async def get_user(session: AsyncSession, event_user: object) -> User:
    return await ensure_user(session, event_user)  # type: ignore[arg-type]


async def edit_or_answer(
    callback: CallbackQuery,
    text: str,
    *,
    reply_markup: object | None = None,
) -> Message | None:
    if callback.message is None:
        return None
    try:
        return await callback.message.edit_text(text, reply_markup=reply_markup)
    except TelegramBadRequest:
        return await callback.message.answer(text, reply_markup=reply_markup)


async def show_main_message(message: Message, user: User) -> None:
    from app.i18n import tr

    await message.answer(tr(user.language, "main"), reply_markup=main_keyboard(user.language))


async def notify_user(bot: Bot, telegram_id: int, text: str, reply_markup: object = None) -> bool:
    try:
        await bot.send_message(telegram_id, text, reply_markup=reply_markup)
        return True
    except Exception:
        return False

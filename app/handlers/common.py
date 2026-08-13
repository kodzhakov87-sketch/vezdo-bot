from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.domain import OrderStatus
from app.handlers.utils import edit_or_answer, get_user, show_main_message
from app.i18n import tr
from app.keyboards import (
    consent_keyboard,
    language_keyboard,
    main_keyboard,
    service_catalog_keyboard,
)
from app.models import Order, ParkingRequest, ProviderProfile, TowCheckRequest
from app.services import accept_consent, ensure_user

router = Router(name="common")


@router.message(CommandStart())
async def start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    await state.clear()
    await ensure_user(session, message.from_user)
    await message.answer(
        "Choose language / Izaberite jezik / Выберите язык", reply_markup=language_keyboard()
    )


@router.message(Command("id"))
async def show_ids(message: Message) -> None:
    user_id = message.from_user.id if message.from_user else "—"
    await message.answer(
        f"User ID: <code>{user_id}</code>\nChat ID: <code>{message.chat.id}</code>"
    )


@router.channel_post(Command("id"))
async def show_channel_id(message: Message) -> None:
    await message.answer(
        f"Channel ID: <code>{message.chat.id}</code>\nУдалите это сообщение после настройки."
    )


@router.message(Command("menu"))
async def menu_command(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    await state.clear()
    user = await get_user(session, message.from_user)
    await show_main_message(message, user)


@router.message(Command("cancel"))
async def cancel_command(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    await state.clear()
    await message.answer(tr(user.language, "cancelled"), reply_markup=main_keyboard(user.language))


@router.callback_query(F.data.startswith("lang:"))
async def set_language(callback: CallbackQuery, session: AsyncSession) -> None:
    if callback.from_user is None:
        return
    language = callback.data.split(":", 1)[1]
    if language not in {"ru", "me", "en"}:
        await callback.answer("Unsupported language", show_alert=True)
        return
    user = await ensure_user(session, callback.from_user, language=language)
    await callback.answer()
    await edit_or_answer(
        callback,
        f"{tr(user.language, 'welcome')}\n\n{tr(user.language, 'consent')}",
        reply_markup=consent_keyboard(user.language),
    )


@router.callback_query(F.data == "consent:accept")
async def consent(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    await accept_consent(session, user)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "main"),
        reply_markup=main_keyboard(user.language),
    )


@router.callback_query(F.data == "flow:cancel")
async def cancel_callback(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    await state.clear()
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "cancelled"),
        reply_markup=main_keyboard(user.language),
    )


@router.callback_query(F.data == "menu:main")
async def main_menu(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "main"),
        reply_markup=main_keyboard(user.language),
    )


@router.callback_query(F.data == "menu:services")
async def services_catalog(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "service_catalog"),
        reply_markup=service_catalog_keyboard(user.language),
    )


@router.callback_query(F.data == "menu:orders")
async def my_orders(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    orders = list(
        await session.scalars(
            select(Order)
            .where(Order.client_id == user.id)
            .order_by(Order.created_at.desc())
            .limit(10)
        )
    )
    parking_requests = list(
        await session.scalars(
            select(ParkingRequest)
            .where(ParkingRequest.client_id == user.id)
            .order_by(ParkingRequest.created_at.desc())
            .limit(10)
        )
    )
    tow_checks = list(
        await session.scalars(
            select(TowCheckRequest)
            .where(TowCheckRequest.client_id == user.id)
            .order_by(TowCheckRequest.created_at.desc())
            .limit(10)
        )
    )
    if not orders and not parking_requests and not tow_checks:
        text = tr(user.language, "not_available")
    else:
        lines = ["<b>Последние заявки</b>"]
        recent = sorted(
            [*orders, *parking_requests, *tow_checks],
            key=lambda item: item.created_at,
            reverse=True,
        )[:10]
        for item in recent:
            if isinstance(item, Order):
                lines.append(f"{item.public_id} — {OrderStatus(item.status).value}")
            elif isinstance(item, ParkingRequest):
                lines.append(f"🅿️ {item.public_id} — {item.status}")
            else:
                lines.append(f"🚙 {item.public_id} — {item.status}")
        text = "\n".join(lines)
    await callback.answer()
    await edit_or_answer(callback, text, reply_markup=main_keyboard(user.language))


@router.callback_query(F.data == "menu:profile")
async def profile(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    provider = await session.scalar(
        select(ProviderProfile).where(ProviderProfile.user_id == user.id)
    )
    text = (
        f"<b>{user.first_name or 'VEZDO user'}</b>\n"
        f"Язык: {user.language}\n"
        f"Телефон: {user.phone or '—'}\n"
        f"Исполнитель: {provider.status if provider else 'нет анкеты'}"
    )
    await callback.answer()
    await edit_or_answer(callback, text, reply_markup=main_keyboard(user.language))


@router.callback_query(F.data == "menu:safety")
async def safety(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    text = (
        "<b>Безопасность VEZDO</b>\n\n"
        "Не отправляйте паспорт, данные банковской карты или коды подтверждения. "
        "Точные контакты открываются только после выбора исполнителя. Оплата работы проходит напрямую между сторонами. "
        "Для парковки проверяйте номер автомобиля и знак: она активна только после отдельного официального подтверждения. "
        "VEZDO проверяет только официальную эвакуацию автомобиля; при возможном угоне сразу звоните 122."
    )
    await callback.answer()
    await edit_or_answer(callback, text, reply_markup=main_keyboard(user.language))


@router.callback_query(F.data == "menu:support")
async def support(callback: CallbackQuery, session: AsyncSession, settings: Settings) -> None:
    user = await get_user(session, callback.from_user)
    if settings.support_enabled:
        text = (
            "Связаться с администратором: "
            f"{settings.support_contact}\n\nУкажите номер заявки и кратко опишите вопрос."
        )
    else:
        text = "Поддержка пока не включена. Для срочного вопроса обратитесь к администратору лично."
    await callback.answer()
    await edit_or_answer(callback, text, reply_markup=main_keyboard(user.language))

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database import category_names
from app.domain import NO_MATERIAL_CATEGORIES
from app.handlers.utils import edit_or_answer, get_user
from app.i18n import tr
from app.keyboards import (
    admin_order_keyboard,
    area_keyboard,
    budget_keyboard,
    category_keyboard,
    contact_keyboard,
    date_keyboard,
    flow_cancel_keyboard,
    gift_payment_keyboard,
    gift_purchase_keyboard,
    main_keyboard,
    materials_keyboard,
    media_keyboard,
    payment_keyboard,
    preview_keyboard,
    time_keyboard,
)
from app.presenters import admin_order_card, client_preview
from app.services import create_order, parse_euro_amount
from app.states import ClientRequestFlow

router = Router(name="client")


async def _advance_after_budget(
    target: Message | CallbackQuery,
    state: FSMContext,
    language: str,
) -> None:
    data = await state.get_data()
    if data.get("category") == "flowers_gifts":
        await state.set_state(ClientRequestFlow.materials)
        text = tr(language, "client_gift_purchase")
        keyboard = gift_purchase_keyboard(language)
    elif data.get("category") in NO_MATERIAL_CATEGORIES:
        await state.update_data(materials="not_needed")
        await state.set_state(ClientRequestFlow.payment)
        text = tr(language, "client_payment")
        keyboard = payment_keyboard(language)
    else:
        await state.set_state(ClientRequestFlow.materials)
        text = tr(language, "client_materials")
        keyboard = materials_keyboard(language)
    if isinstance(target, CallbackQuery):
        await edit_or_answer(target, text, reply_markup=keyboard)
    else:
        await target.answer(text, reply_markup=keyboard)


async def begin_client_request(
    target: Message | CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    event_user = target.from_user
    user = await get_user(session, event_user)
    await state.clear()
    await state.set_state(ClientRequestFlow.category)
    names = await category_names(session, user.language)
    if isinstance(target, CallbackQuery):
        await target.answer()
        await edit_or_answer(
            target,
            tr(user.language, "client_category"),
            reply_markup=category_keyboard(names, user.language),
        )
    else:
        await target.answer(
            tr(user.language, "client_category"),
            reply_markup=category_keyboard(names, user.language),
        )


@router.callback_query(F.data == "menu:client")
async def client_start(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    await begin_client_request(callback, state, session)


@router.callback_query(ClientRequestFlow.category, F.data.startswith("client_cat:"))
async def client_category(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    code = callback.data.split(":", 1)[1]
    await state.update_data(category=code, media=[])
    await state.set_state(ClientRequestFlow.description)
    prompt_key = {
        "passenger_transport": "client_description_passenger_transport",
        "housing_help": "client_description_housing_help",
        "flowers_gifts": "client_description_flowers",
        "consultation": "client_description_consultation",
        "technology": "client_description_technology",
    }.get(code, "client_description")
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, prompt_key),
        reply_markup=flow_cancel_keyboard(user.language),
    )


@router.message(ClientRequestFlow.description)
async def client_description(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    data = await state.get_data()
    media = list(data.get("media", []))
    if message.text:
        description = message.text.strip()
    elif message.voice:
        description = "Голосовое описание задачи"
        media.append({"type": "voice", "file_id": message.voice.file_id})
    elif message.video_note:
        description = "Видеоописание задачи"
        media.append({"type": "video_note", "file_id": message.video_note.file_id})
    else:
        await message.answer(
            tr(user.language, "client_description"),
            reply_markup=flow_cancel_keyboard(user.language),
        )
        return
    await state.update_data(description=description, media=media)
    await state.set_state(ClientRequestFlow.media)
    await message.answer(
        tr(user.language, "client_media"), reply_markup=media_keyboard(user.language)
    )


@router.message(ClientRequestFlow.media, F.photo | F.video | F.document | F.voice)
async def client_media(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    data = await state.get_data()
    items = list(data.get("media", []))
    if len(items) >= 10:
        await message.answer(
            "Можно добавить не больше 10 файлов.", reply_markup=media_keyboard(user.language)
        )
        return
    if message.photo:
        items.append({"type": "photo", "file_id": message.photo[-1].file_id})
    elif message.video:
        items.append({"type": "video", "file_id": message.video.file_id})
    elif message.document:
        items.append({"type": "document", "file_id": message.document.file_id})
    elif message.voice:
        items.append({"type": "voice", "file_id": message.voice.file_id})
    await state.update_data(media=items)
    await message.answer(
        f"Добавлено файлов: {len(items)}", reply_markup=media_keyboard(user.language)
    )


@router.callback_query(ClientRequestFlow.media, F.data == "client:media_done")
async def client_media_done(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    data = await state.get_data()
    await state.set_state(ClientRequestFlow.area)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(
            user.language,
            "client_area_flowers" if data.get("category") == "flowers_gifts" else "client_area",
        ),
        reply_markup=area_keyboard(
            user.language,
            online=data.get("category") == "consultation",
            transport=data.get("category") == "passenger_transport",
        ),
    )


@router.callback_query(ClientRequestFlow.area, F.data.startswith("client_area:"))
async def client_area(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    area = callback.data.split(":", 1)[1]
    data = await state.get_data()
    if area == "Online" and data.get("category") != "consultation":
        await callback.answer("Онлайн доступен только для консультации.", show_alert=True)
        return
    if (
        area in {"Tivat Airport", "Podgorica Airport"}
        and data.get("category") != "passenger_transport"
    ):
        await callback.answer("Аэропорты доступны в категории трансфера.", show_alert=True)
        return
    await callback.answer()
    if area == "custom":
        await state.set_state(ClientRequestFlow.custom_area)
        await edit_or_answer(
            callback,
            tr(user.language, "client_custom_area"),
            reply_markup=flow_cancel_keyboard(user.language),
        )
        return
    await state.update_data(area=area)
    await state.set_state(ClientRequestFlow.desired_date)
    await edit_or_answer(
        callback,
        tr(user.language, "client_date"),
        reply_markup=date_keyboard(user.language),
    )


@router.message(ClientRequestFlow.custom_area, F.text)
async def client_custom_area(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    await state.update_data(area=message.text.strip())
    await state.set_state(ClientRequestFlow.desired_date)
    await message.answer(
        tr(user.language, "client_date"), reply_markup=date_keyboard(user.language)
    )


@router.callback_query(ClientRequestFlow.desired_date, F.data.startswith("client_date:"))
async def client_date(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    await state.update_data(desired_date=callback.data.split(":", 1)[1])
    await state.set_state(ClientRequestFlow.time_slot)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "client_time"),
        reply_markup=time_keyboard(user.language),
    )


@router.callback_query(ClientRequestFlow.time_slot, F.data.startswith("client_time:"))
async def client_time(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    await state.update_data(time_slot=callback.data.split(":", 1)[1])
    data = await state.get_data()
    await state.set_state(ClientRequestFlow.budget)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(
            user.language,
            "client_budget_flowers"
            if data.get("category") == "flowers_gifts"
            else "client_budget",
        ),
        reply_markup=budget_keyboard(user.language),
    )


@router.callback_query(ClientRequestFlow.budget, F.data.startswith("client_budget:"))
async def client_budget(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    choice = callback.data.split(":", 1)[1]
    await callback.answer()
    if choice == "amount":
        data = await state.get_data()
        await state.set_state(ClientRequestFlow.budget_amount)
        await edit_or_answer(
            callback,
            tr(
                user.language,
                "client_budget_amount_flowers"
                if data.get("category") == "flowers_gifts"
                else "client_budget_amount",
            ),
            reply_markup=flow_cancel_keyboard(user.language),
        )
        return
    await state.update_data(
        budget_cents=None, budget_note="нужна оценка" if choice == "estimate" else "—"
    )
    await _advance_after_budget(callback, state, user.language)


@router.message(ClientRequestFlow.budget_amount, F.text)
async def client_budget_amount(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    try:
        amount = parse_euro_amount(message.text)
    except ValueError:
        await message.answer(
            tr(user.language, "invalid_amount"),
            reply_markup=flow_cancel_keyboard(user.language),
        )
        return
    await state.update_data(budget_cents=amount, budget_note=None)
    await _advance_after_budget(message, state, user.language)


@router.callback_query(ClientRequestFlow.materials, F.data.startswith("client_materials:"))
async def client_materials(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    data = await state.get_data()
    choice = callback.data.split(":", 1)[1]
    gift_choices = {
        "gift_buy_deliver",
        "gift_collect_deliver",
        "gift_help_choose",
        "gift_delivery_only",
    }
    if data.get("category") == "flowers_gifts" and choice not in gift_choices:
        await callback.answer("Выберите способ покупки и вручения.", show_alert=True)
        return
    if data.get("category") != "flowers_gifts" and choice in gift_choices:
        await callback.answer("Этот вариант доступен только для сюрпризов.", show_alert=True)
        return
    await state.update_data(materials=choice)
    data = await state.get_data()
    await state.set_state(ClientRequestFlow.payment)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(
            user.language,
            "client_gift_payment" if data.get("category") == "flowers_gifts" else "client_payment",
        ),
        reply_markup=(
            gift_payment_keyboard(user.language)
            if data.get("category") == "flowers_gifts"
            else payment_keyboard(user.language)
        ),
    )


@router.callback_query(ClientRequestFlow.payment, F.data.startswith("client_payment:"))
async def client_payment(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    payment_method = callback.data.split(":", 1)[1]
    data = await state.get_data()
    if data.get("category") == "flowers_gifts" and payment_method not in {
        "transfer",
        "crypto",
        "later",
    }:
        await callback.answer(
            "Для сюрприза нужна предоплата покупки безналичным способом.", show_alert=True
        )
        return
    await state.update_data(payment_method=payment_method)
    await state.set_state(ClientRequestFlow.contact)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            tr(user.language, "client_contact"),
            reply_markup=contact_keyboard(user.language),
        )


@router.message(ClientRequestFlow.contact)
async def client_contact(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    telegram_only = {
        "Связь только через Telegram",
        "Samo Telegram",
        "Telegram only",
    }
    if message.contact and message.contact.user_id in {None, message.from_user.id}:
        phone = message.contact.phone_number
        via_telegram = True
    elif message.text in telegram_only:
        phone = None
        via_telegram = True
    elif message.text:
        phone = message.text.strip()
        via_telegram = True
    else:
        await message.answer(tr(user.language, "client_contact"))
        return
    await state.update_data(contact_phone=phone, contact_via_telegram=via_telegram)
    await state.set_state(ClientRequestFlow.preview)
    data = await state.get_data()
    names = await category_names(session, user.language)
    await message.answer("Клавиатура скрыта.", reply_markup=ReplyKeyboardRemove())
    await message.answer(
        client_preview(data, names.get(data["category"], data["category"])),
        reply_markup=preview_keyboard(user.language),
    )


@router.callback_query(ClientRequestFlow.preview, F.data == "client:restart")
async def client_restart(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    await begin_client_request(callback, state, session)


@router.callback_query(ClientRequestFlow.preview, F.data == "client:submit")
async def client_submit(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    user = await get_user(session, callback.from_user)
    data = await state.get_data()
    order = await create_order(session, user, data)
    await state.clear()
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "client_submitted", public_id=order.public_id),
        reply_markup=main_keyboard(user.language),
    )
    if settings.admin_chat_id:
        client_name = " ".join(filter(None, [user.first_name, user.last_name]))
        await bot.send_message(
            settings.admin_chat_id,
            admin_order_card(order, client_name),
            reply_markup=admin_order_keyboard(order.id),
        )

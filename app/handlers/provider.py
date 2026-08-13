from __future__ import annotations

from html import escape

from aiogram import Bot, Dispatcher, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database import category_names
from app.domain import (
    NO_MATERIAL_CATEGORIES,
    SEPARATE_PURCHASE_CATEGORIES,
    OrderStatus,
    ProviderStatus,
    format_eur,
    provider_is_commission_blocked,
)
from app.handlers.utils import edit_or_answer, get_user, notify_user
from app.i18n import tr
from app.keyboards import (
    admin_commission_payment_keyboard,
    admin_offer_keyboard,
    admin_provider_keyboard,
    client_completion_keyboard,
    commission_method_keyboard,
    contact_keyboard,
    offer_materials_keyboard,
    offer_preview_keyboard,
    offer_price_keyboard,
    preview_keyboard,
    provider_categories_keyboard,
    provider_dashboard_keyboard,
    provider_order_keyboard,
    provider_payment_keyboard,
    skip_keyboard,
    verification_keyboard,
)
from app.models import Order, ProviderProfile, User
from app.presenters import admin_offer_card, admin_provider_card, offer_preview, provider_preview
from app.services import (
    create_offer,
    parse_euro_amount,
    start_order,
    submit_commission_payment,
    submit_completion_report,
    submit_provider,
)
from app.states import CommissionPaymentFlow, CompletionFlow, OfferFlow, ProviderRegistrationFlow

router = Router(name="provider")


async def _provider_for_user(session: AsyncSession, user: User) -> ProviderProfile | None:
    return await session.scalar(select(ProviderProfile).where(ProviderProfile.user_id == user.id))


async def _begin_registration(
    target: Message | CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, target.from_user)
    await state.clear()
    await state.set_state(ProviderRegistrationFlow.full_name)
    text = f"{tr(user.language, 'provider_intro')}\n\n{tr(user.language, 'provider_name')}"
    if isinstance(target, CallbackQuery):
        await target.answer()
        await edit_or_answer(target, text)
    else:
        await target.answer(text)


@router.callback_query(F.data == "menu:provider")
async def provider_menu(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    provider = await _provider_for_user(session, user)
    if provider is None or provider.status in {
        ProviderStatus.DRAFT.value,
        ProviderStatus.NEEDS_INFO.value,
        ProviderStatus.REJECTED.value,
    }:
        await _begin_registration(callback, state, session)
        return
    text = (
        f"<b>Профиль исполнителя #{provider.id}</b>\n\n"
        f"Статус: {provider.status}\n"
        f"Выполнено заказов: {provider.completed_orders}\n"
        f"Долг комиссии: {format_eur(provider.debt_cents)}\n"
        f"Неоплаченных заказов: {provider.unpaid_orders}"
    )
    await callback.answer()
    await edit_or_answer(
        callback,
        text,
        reply_markup=provider_dashboard_keyboard(user.language, has_debt=provider.debt_cents > 0),
    )


@router.message(ProviderRegistrationFlow.full_name, F.text)
async def provider_name(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    value = message.text.strip()
    if len(value) < 3:
        await message.answer(tr(user.language, "provider_name"))
        return
    await state.update_data(full_name=value)
    await state.set_state(ProviderRegistrationFlow.phone)
    await message.answer(
        tr(user.language, "provider_phone"), reply_markup=contact_keyboard(user.language)
    )


@router.message(ProviderRegistrationFlow.phone)
async def provider_phone(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    if message.contact and message.contact.user_id in {None, message.from_user.id}:
        phone = message.contact.phone_number
    elif message.text and len(message.text.strip()) >= 5:
        phone = message.text.strip()
    else:
        await message.answer(tr(user.language, "provider_phone"))
        return
    await state.update_data(phone=phone, categories=[])
    await state.set_state(ProviderRegistrationFlow.categories)
    names = await category_names(session, user.language)
    await message.answer("Клавиатура скрыта.", reply_markup=ReplyKeyboardRemove())
    await message.answer(
        tr(user.language, "provider_categories"),
        reply_markup=provider_categories_keyboard(names, user.language, []),
    )


@router.callback_query(ProviderRegistrationFlow.categories, F.data.startswith("provider_cat:"))
async def provider_categories(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    code = callback.data.split(":", 1)[1]
    data = await state.get_data()
    selected = list(data.get("categories", []))
    if code == "done":
        if not selected:
            await callback.answer("Выберите хотя бы одну категорию.", show_alert=True)
            return
        await state.set_state(ProviderRegistrationFlow.experience)
        await callback.answer()
        await edit_or_answer(callback, tr(user.language, "provider_experience"))
        return
    if code in selected:
        selected.remove(code)
    else:
        selected.append(code)
    await state.update_data(categories=selected)
    names = await category_names(session, user.language)
    await callback.answer()
    if callback.message:
        await callback.message.edit_reply_markup(
            reply_markup=provider_categories_keyboard(names, user.language, selected)
        )


@router.message(ProviderRegistrationFlow.experience)
async def provider_experience(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    if message.text:
        experience = message.text.strip()
        voice_file_id = None
    elif message.voice:
        experience = "Голосовое описание опыта"
        voice_file_id = message.voice.file_id
    else:
        await message.answer(tr(user.language, "provider_experience"))
        return
    await state.update_data(
        experience=experience,
        experience_voice_file_id=voice_file_id,
        payment_methods=[],
    )
    await state.set_state(ProviderRegistrationFlow.payment_methods)
    await message.answer(
        tr(user.language, "provider_payment"),
        reply_markup=provider_payment_keyboard(user.language, []),
    )


@router.callback_query(
    ProviderRegistrationFlow.payment_methods, F.data.startswith("provider_payment:")
)
async def provider_payment_methods(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    code = callback.data.split(":", 1)[1]
    data = await state.get_data()
    selected = list(data.get("payment_methods", []))
    if code == "done":
        if not selected:
            await callback.answer("Выберите хотя бы один способ.", show_alert=True)
            return
        await state.set_state(ProviderRegistrationFlow.verification_method)
        await callback.answer()
        await edit_or_answer(
            callback,
            tr(user.language, "provider_verification"),
            reply_markup=verification_keyboard(user.language),
        )
        return
    if code in selected:
        selected.remove(code)
    else:
        selected.append(code)
    await state.update_data(payment_methods=selected)
    await callback.answer()
    if callback.message:
        await callback.message.edit_reply_markup(
            reply_markup=provider_payment_keyboard(user.language, selected)
        )


@router.callback_query(
    ProviderRegistrationFlow.verification_method,
    F.data.startswith("provider_verify:"),
)
async def provider_verification(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    await state.update_data(verification_method=callback.data.split(":", 1)[1])
    await state.set_state(ProviderRegistrationFlow.preview)
    data = await state.get_data()
    names = await category_names(session, user.language)
    await callback.answer()
    await edit_or_answer(
        callback,
        provider_preview(data, names),
        reply_markup=preview_keyboard(user.language, provider=True),
    )


@router.callback_query(ProviderRegistrationFlow.preview, F.data == "provider:restart")
async def provider_restart(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    await _begin_registration(callback, state, session)


@router.callback_query(ProviderRegistrationFlow.preview, F.data == "provider:submit")
async def provider_submit(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    user = await get_user(session, callback.from_user)
    data = await state.get_data()
    provider = await submit_provider(session, user, data)
    await state.clear()
    await callback.answer()
    await edit_or_answer(callback, tr(user.language, "provider_submitted"))
    if settings.admin_chat_id:
        await bot.send_message(
            settings.admin_chat_id,
            admin_provider_card(provider),
            reply_markup=admin_provider_keyboard(
                provider.id,
                requires_transport_check="passenger_transport" in provider.categories,
                transport_verified=provider.transport_documents_verified_at is not None,
            ),
        )
        voice_file_id = data.get("experience_voice_file_id")
        if voice_file_id:
            await bot.send_voice(settings.admin_chat_id, voice_file_id)


@router.callback_query(F.data.startswith("offer_start:"))
async def offer_start(
    callback: CallbackQuery,
    dispatcher: Dispatcher,
    bot: Bot,
    session: AsyncSession,
    settings: Settings,
) -> None:
    user = await get_user(session, callback.from_user)
    provider = await _provider_for_user(session, user)
    order_id = int(callback.data.split(":", 1)[1])
    order = await session.get(Order, order_id)
    if provider is None or provider.status != ProviderStatus.ACTIVE.value:
        await callback.answer(
            "Сначала пройдите проверку исполнителя в личном чате с ботом.", show_alert=True
        )
        return
    blocked = provider_is_commission_blocked(
        provider.debt_cents,
        provider.unpaid_orders,
        debt_limit_cents=settings.commission_debt_limit_cents,
        unpaid_order_limit=settings.unpaid_order_limit,
    )
    if blocked or not provider.accepts_orders:
        if blocked:
            provider.status = ProviderStatus.COMMISSION_BLOCKED.value
            await session.commit()
        await callback.answer(
            tr(
                user.language,
                "offer_blocked",
                debt=format_eur(provider.debt_cents),
                orders=provider.unpaid_orders,
            ),
            show_alert=True,
        )
        return
    if order is None or order.status != OrderStatus.OPEN.value:
        await callback.answer("Заявка уже закрыта.", show_alert=True)
        return
    if order.category == "passenger_transport" and provider.transport_documents_verified_at is None:
        await callback.answer(
            "Для перевозки людей администратор должен отдельно проверить документы перевозчика и автомобиля.",
            show_alert=True,
        )
        return
    if order.category not in provider.categories and order.category not in {"other", "unknown"}:
        await callback.answer("Категория не указана в вашей анкете.", show_alert=True)
        return
    private_state = await dispatcher.fsm.get_context(
        bot=bot, chat_id=callback.from_user.id, user_id=callback.from_user.id
    )
    await private_state.clear()
    await private_state.update_data(order_id=order.id)
    await private_state.set_state(OfferFlow.price_type)
    try:
        await bot.send_message(
            callback.from_user.id,
            f"<b>{order.public_id}</b>\n{escape(order.description)}\n\n"
            f"{tr(user.language, 'offer_price_type_flowers' if order.category == 'flowers_gifts' else 'offer_price_type')}",
            reply_markup=offer_price_keyboard(
                user.language,
                consultation=order.category == "consultation",
                gift=order.category == "flowers_gifts",
            ),
        )
    except Exception:
        await callback.answer(
            "Сначала откройте личный чат с ботом и нажмите /start.", show_alert=True
        )
        return
    await callback.answer("Продолжите в личном чате с ботом.")


@router.callback_query(OfferFlow.price_type, F.data.startswith("offer_price:"))
async def offer_price_type(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    price_type = callback.data.split(":", 1)[1]
    data = await state.get_data()
    order = await session.get(Order, data.get("order_id"))
    if order and order.category == "flowers_gifts" and price_type != "fixed":
        await callback.answer("Для сюрприза укажите фиксированную стоимость услуги.", show_alert=True)
        return
    await state.update_data(price_type=price_type)
    await callback.answer()
    if price_type == "inspection":
        await state.update_data(amount_cents=None)
        await state.set_state(OfferFlow.available_time)
        await edit_or_answer(callback, tr(user.language, "offer_time"))
    else:
        await state.set_state(OfferFlow.amount)
        await edit_or_answer(
            callback,
            tr(
                user.language,
                "offer_amount_flowers"
                if order and order.category == "flowers_gifts"
                else "offer_amount",
            ),
        )


@router.message(OfferFlow.amount, F.text)
async def offer_amount(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    try:
        amount = parse_euro_amount(message.text)
    except ValueError:
        await message.answer(tr(user.language, "invalid_amount"))
        return
    if amount <= 0:
        await message.answer(tr(user.language, "invalid_amount"))
        return
    await state.update_data(amount_cents=amount)
    data = await state.get_data()
    order = await session.get(Order, data.get("order_id"))
    await state.set_state(OfferFlow.available_time)
    await message.answer(
        tr(
            user.language,
            "offer_time_flowers"
            if order and order.category == "flowers_gifts"
            else "offer_time",
        )
    )


@router.message(OfferFlow.available_time, F.text)
async def offer_time(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    await state.update_data(available_time=message.text.strip())
    data = await state.get_data()
    order = await session.get(Order, data.get("order_id"))
    if order and order.category in NO_MATERIAL_CATEGORIES | SEPARATE_PURCHASE_CATEGORIES:
        materials_included = (
            "separate_purchase"
            if order.category in SEPARATE_PURCHASE_CATEGORIES
            else "no"
        )
        await state.update_data(materials_included=materials_included)
        await state.set_state(OfferFlow.comment)
        await message.answer(
            tr(user.language, "offer_comment"),
            reply_markup=skip_keyboard(user.language, "offer:skip_comment"),
        )
        return
    await state.set_state(OfferFlow.materials)
    await message.answer(
        tr(user.language, "offer_materials"),
        reply_markup=offer_materials_keyboard(user.language),
    )


@router.callback_query(OfferFlow.materials, F.data.startswith("offer_materials:"))
async def offer_materials(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    await state.update_data(materials_included=callback.data.split(":", 1)[1])
    await state.set_state(OfferFlow.comment)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "offer_comment"),
        reply_markup=skip_keyboard(user.language, "offer:skip_comment"),
    )


async def _show_offer_preview(
    target: Message | CallbackQuery, state: FSMContext, language: str
) -> None:
    await state.set_state(OfferFlow.preview)
    data = await state.get_data()
    if isinstance(target, CallbackQuery):
        await edit_or_answer(
            target,
            offer_preview(data),
            reply_markup=offer_preview_keyboard(language),
        )
    else:
        await target.answer(offer_preview(data), reply_markup=offer_preview_keyboard(language))


@router.message(OfferFlow.comment, F.text)
async def offer_comment(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    await state.update_data(comment=message.text.strip())
    await _show_offer_preview(message, state, user.language)


@router.callback_query(OfferFlow.comment, F.data == "offer:skip_comment")
async def offer_skip_comment(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    await state.update_data(comment=None)
    await callback.answer()
    await _show_offer_preview(callback, state, user.language)


@router.callback_query(OfferFlow.preview, F.data == "offer:restart")
async def offer_restart(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    data = await state.get_data()
    order = await session.get(Order, data.get("order_id"))
    await state.set_state(OfferFlow.price_type)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(
            user.language,
            "offer_price_type_flowers"
            if order and order.category == "flowers_gifts"
            else "offer_price_type",
        ),
        reply_markup=offer_price_keyboard(
            user.language,
            consultation=bool(order and order.category == "consultation"),
            gift=bool(order and order.category == "flowers_gifts"),
        ),
    )


@router.callback_query(OfferFlow.preview, F.data == "offer:submit")
async def offer_submit(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    user = await get_user(session, callback.from_user)
    provider = await _provider_for_user(session, user)
    data = await state.get_data()
    order = await session.get(Order, data.get("order_id"))
    if provider is None or order is None or order.status != OrderStatus.OPEN.value:
        await callback.answer("Заявка уже недоступна.", show_alert=True)
        await state.clear()
        return
    offer = await create_offer(session, provider, order, data)
    await state.clear()
    await callback.answer()
    await edit_or_answer(callback, tr(user.language, "offer_submitted"))
    if settings.admin_chat_id:
        await bot.send_message(
            settings.admin_chat_id,
            admin_offer_card(offer, order, provider),
            reply_markup=admin_offer_keyboard(offer.id),
        )


@router.callback_query(F.data.startswith("provider_order_start:"))
async def provider_work_start(callback: CallbackQuery, session: AsyncSession) -> None:
    user = await get_user(session, callback.from_user)
    provider = await _provider_for_user(session, user)
    order = await session.get(Order, int(callback.data.split(":", 1)[1]))
    if provider is None or order is None or order.selected_provider_id != provider.id:
        await callback.answer("Нет доступа.", show_alert=True)
        return
    if order.status == OrderStatus.SCHEDULED.value:
        await start_order(session, order, callback.from_user.id)
    elif order.status != OrderStatus.IN_PROGRESS.value:
        await callback.answer("Заказ нельзя начать в текущем статусе.", show_alert=True)
        return
    await callback.answer("Начало работы отмечено.")
    await edit_or_answer(
        callback,
        f"🔨 Работа по {order.public_id} начата.",
        reply_markup=provider_order_keyboard(order.id),
    )


@router.callback_query(F.data.startswith("provider_order_finish:"))
async def provider_work_finish(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    provider = await _provider_for_user(session, user)
    order = await session.get(Order, int(callback.data.split(":", 1)[1]))
    if provider is None or order is None or order.selected_provider_id != provider.id:
        await callback.answer("Нет доступа.", show_alert=True)
        return
    if order.status not in {OrderStatus.SCHEDULED.value, OrderStatus.IN_PROGRESS.value}:
        await callback.answer("Заказ нельзя завершить в текущем статусе.", show_alert=True)
        return
    await state.clear()
    await state.update_data(order_id=order.id)
    await state.set_state(CompletionFlow.labor_amount)
    await callback.answer()
    await edit_or_answer(
        callback,
        "Введите окончательную стоимость <b>работы без материалов</b> в евро. С неё будет начислено 10% комиссии.",
    )


@router.message(CompletionFlow.labor_amount, F.text)
async def completion_labor(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    try:
        amount = parse_euro_amount(message.text)
    except ValueError:
        await message.answer(tr(user.language, "invalid_amount"))
        return
    await state.update_data(labor_cents=amount)
    data = await state.get_data()
    order = await session.get(Order, data.get("order_id"))
    if order and order.category in NO_MATERIAL_CATEGORIES:
        await state.update_data(materials_cents=0)
        await state.set_state(CompletionFlow.comment)
        await message.answer(
            "Кратко напишите, что выполнено, или пропустите.",
            reply_markup=skip_keyboard(user.language, "completion:skip_comment"),
        )
        return
    await state.set_state(CompletionFlow.materials_amount)
    if order and order.category == "flowers_gifts":
        await message.answer(
            "Введите фактическую стоимость цветов или подарка отдельно по чеку. "
            "Если покупку оплачивал клиент напрямую — 0. Комиссия на эту сумму не начисляется."
        )
    else:
        await message.answer("Введите стоимость материалов отдельно. Если их не было — 0.")


@router.message(CompletionFlow.materials_amount, F.text)
async def completion_materials(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    try:
        amount = parse_euro_amount(message.text)
    except ValueError:
        await message.answer(tr(user.language, "invalid_amount"))
        return
    await state.update_data(materials_cents=amount)
    await state.set_state(CompletionFlow.comment)
    await message.answer(
        "Кратко напишите, что выполнено, или пропустите.",
        reply_markup=skip_keyboard(user.language, "completion:skip_comment"),
    )


async def _finish_completion(
    target: Message | CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    comment: str | None,
) -> None:
    data = await state.get_data()
    order = await session.get(Order, data["order_id"])
    if order is None:
        await state.clear()
        return
    await submit_completion_report(
        session,
        order,
        labor_cents=data["labor_cents"],
        materials_cents=data["materials_cents"],
        comment=comment,
        actor_telegram_id=target.from_user.id,
    )
    client = await session.get(User, order.client_id)
    await state.clear()
    text = f"✅ Отчёт по {order.public_id} отправлен клиенту на подтверждение."
    if isinstance(target, CallbackQuery):
        await edit_or_answer(target, text)
    else:
        await target.answer(text)
    if client:
        total = data["labor_cents"] + data["materials_cents"]
        await notify_user(
            bot,
            client.telegram_id,
            f"Исполнитель завершил {order.public_id}.\n\nРабота: {format_eur(data['labor_cents'])}\nМатериалы: {format_eur(data['materials_cents'])}\nИтого напрямую исполнителю: {format_eur(total)}\n\nПодтвердите результат:",
            client_completion_keyboard(order.id),
        )


@router.message(CompletionFlow.comment, F.text)
async def completion_comment(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    await _finish_completion(message, state, session, bot, message.text.strip())


@router.callback_query(CompletionFlow.comment, F.data == "completion:skip_comment")
async def completion_skip_comment(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    await callback.answer()
    await _finish_completion(callback, state, session, bot, None)


@router.callback_query(F.data.startswith("provider_order_problem:"))
async def provider_problem(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    order_id = int(callback.data.split(":", 1)[1])
    if settings.admin_chat_id:
        await bot.send_message(
            settings.admin_chat_id,
            f"⚠️ Исполнитель @{callback.from_user.username or callback.from_user.id} сообщил о проблеме по заказу #{order_id}.",
        )
    await callback.answer("Администратор уведомлён.", show_alert=True)


@router.callback_query(F.data == "commission:report")
async def commission_report_start(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, settings: Settings
) -> None:
    user = await get_user(session, callback.from_user)
    provider = await _provider_for_user(session, user)
    if provider is None or provider.debt_cents <= 0:
        await callback.answer("Задолженности нет.", show_alert=True)
        return
    await state.clear()
    await state.update_data(provider_id=provider.id, debt_cents=provider.debt_cents)
    await state.set_state(CommissionPaymentFlow.amount)
    await callback.answer()
    await edit_or_answer(
        callback,
        f"Ваш долг: {format_eur(provider.debt_cents)}.\n\n{settings.payment_instructions}\n\nВведите оплаченную сумму в евро.",
    )


@router.message(CommissionPaymentFlow.amount, F.text)
async def commission_amount(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    data = await state.get_data()
    try:
        amount = parse_euro_amount(message.text)
    except ValueError:
        await message.answer(tr(user.language, "invalid_amount"))
        return
    if amount <= 0 or amount > data["debt_cents"]:
        await message.answer(f"Введите сумму от 0,01 € до {format_eur(data['debt_cents'])}.")
        return
    await state.update_data(amount_cents=amount)
    await state.set_state(CommissionPaymentFlow.method)
    await message.answer(
        "Как была оплачена комиссия?",
        reply_markup=commission_method_keyboard(user.language),
    )


@router.callback_query(CommissionPaymentFlow.method, F.data.startswith("commission_method:"))
async def commission_method(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    method = callback.data.split(":", 1)[1]
    await state.update_data(method=method)
    await state.set_state(CommissionPaymentFlow.proof)
    await callback.answer()
    await edit_or_answer(
        callback,
        "Пришлите скриншот/файл подтверждения. Для оплаты наличными можно пропустить.",
        reply_markup=skip_keyboard(user.language, "commission:skip_proof"),
    )


async def _save_commission_payment(
    target: Message | CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
    proof_file_id: str | None,
) -> None:
    data = await state.get_data()
    provider = await session.get(ProviderProfile, data["provider_id"])
    if provider is None:
        await state.clear()
        return
    payment = await submit_commission_payment(
        session,
        provider,
        amount_cents=data["amount_cents"],
        method=data["method"],
        proof_file_id=proof_file_id,
    )
    await state.clear()
    text = "✅ Информация об оплате отправлена администратору. Долг изменится после проверки."
    if isinstance(target, CallbackQuery):
        await edit_or_answer(target, text)
    else:
        await target.answer(text)
    if settings.admin_chat_id:
        await bot.send_message(
            settings.admin_chat_id,
            f"💳 <b>Оплата комиссии #{payment.id}</b>\nИсполнитель: {provider.full_name or provider.id}\nСумма: {format_eur(payment.amount_cents)}\nМетод: {payment.method}",
            reply_markup=admin_commission_payment_keyboard(payment.id),
        )
        if proof_file_id:
            try:
                await bot.send_document(settings.admin_chat_id, proof_file_id)
            except Exception:
                await bot.send_photo(settings.admin_chat_id, proof_file_id)


@router.message(CommissionPaymentFlow.proof, F.photo | F.document)
async def commission_proof(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    file_id = message.photo[-1].file_id if message.photo else message.document.file_id
    await _save_commission_payment(message, state, session, settings, bot, file_id)


@router.callback_query(CommissionPaymentFlow.proof, F.data == "commission:skip_proof")
async def commission_skip_proof(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    data = await state.get_data()
    if data.get("method") != "cash":
        await callback.answer("Для перевода нужно подтверждение.", show_alert=True)
        return
    await callback.answer()
    await _save_commission_payment(callback, state, session, settings, bot, None)

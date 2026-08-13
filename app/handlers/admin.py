from __future__ import annotations

import contextlib
from html import escape

from aiogram import Bot, Dispatcher, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.domain import OfferStatus, OrderStatus, ProviderStatus, format_eur
from app.handlers.utils import edit_or_answer, get_user, notify_user
from app.i18n import tr
from app.keyboards import (
    admin_match_keyboard,
    admin_order_keyboard,
    admin_provider_keyboard,
    client_offer_keyboard,
    provider_channel_order_keyboard,
    provider_order_keyboard,
    request_address_keyboard,
)
from app.models import (
    CommissionPayment,
    Offer,
    Order,
    OrderMedia,
    OrderMessage,
    ProviderProfile,
    User,
)
from app.presenters import (
    admin_order_card,
    admin_provider_card,
    client_offer_card,
    provider_channel_card,
)
from app.services import (
    confirm_commission_payment,
    confirm_completion,
    now_utc,
    present_offer,
    presented_offer_count,
    select_offer,
    set_exact_address,
    set_provider_status,
    transition_order,
)
from app.states import ClarificationFlow, ExactAddressFlow, OfferQuestionFlow

router = Router(name="admin")


async def _require_admin(callback: CallbackQuery, settings: Settings) -> bool:
    if callback.from_user.id not in settings.admin_id_set:
        await callback.answer("Нет доступа.", show_alert=True)
        return False
    return True


async def _order_client(session: AsyncSession, order: Order) -> User | None:
    return await session.get(User, order.client_id)


async def _provider_user(session: AsyncSession, provider: ProviderProfile) -> User | None:
    return await session.get(User, provider.user_id)


async def _schedule_and_share_contacts(
    session: AsyncSession,
    bot: Bot,
    order: Order,
    client: User,
    address: str,
) -> None:
    await set_exact_address(session, order, address, client.telegram_id)
    provider = await session.get(ProviderProfile, order.selected_provider_id)
    provider_user = await _provider_user(session, provider) if provider else None
    if provider is None or provider_user is None:
        return
    client_contact = order.contact_phone or (
        f"@{client.username}" if client.username else f"Telegram ID {client.telegram_id}"
    )
    provider_contact = provider_user.phone or (
        f"@{provider_user.username}"
        if provider_user.username
        else f"Telegram ID {provider_user.telegram_id}"
    )
    online = order.area == "Online"
    location_label = "Формат: онлайн" if online else f"Адрес: {escape(address)}"
    payment_note = (
        "Не покупайте цветы или подарок за свои деньги. Сначала согласуйте заказ и "
        "получите предоплату; после покупки сохраните и отправьте чек."
        if order.category == "flowers_gifts"
        else "Оплата услуги — напрямую от клиента."
    )
    await notify_user(
        bot,
        provider_user.telegram_id,
        f"{'💻' if online else '📍'} <b>{order.public_id}</b>\n{location_label}\n"
        f"Клиент: {escape(client.first_name or 'Клиент')}\n"
        f"Контакт: {escape(client_contact)}\n\n{payment_note}",
        provider_order_keyboard(order.id),
    )
    await notify_user(
        bot,
        client.telegram_id,
        f"Исполнитель: {escape(provider.full_name or '—')}\nКонтакт: {escape(provider_contact)}",
    )


@router.callback_query(F.data.startswith("adm_order_open:"))
async def admin_order_open(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    if not await _require_admin(callback, settings):
        return
    order = await session.get(Order, int(callback.data.split(":", 1)[1]))
    if order is None:
        await callback.answer("Заявка не найдена.", show_alert=True)
        return
    if settings.provider_channel_id is None:
        await callback.answer("Не задан PROVIDER_CHANNEL_ID.", show_alert=True)
        return
    if order.status == OrderStatus.MODERATION.value:
        await transition_order(
            session,
            order,
            OrderStatus.OPEN,
            action="admin_approved",
            actor_telegram_id=callback.from_user.id,
        )
    elif order.status != OrderStatus.OPEN.value:
        await callback.answer("Заявка уже обработана.", show_alert=True)
        return
    await bot.send_message(
        settings.provider_channel_id,
        provider_channel_card(order),
        reply_markup=provider_channel_order_keyboard(order.id),
    )
    media = list(
        await session.scalars(
            select(OrderMedia).where(
                OrderMedia.order_id == order.id,
                OrderMedia.provider_visible.is_(True),
            )
        )
    )
    for item in media:
        try:
            if item.media_type == "photo":
                await bot.send_photo(settings.provider_channel_id, item.telegram_file_id)
            elif item.media_type == "video":
                await bot.send_video(settings.provider_channel_id, item.telegram_file_id)
            elif item.media_type == "voice":
                await bot.send_voice(settings.provider_channel_id, item.telegram_file_id)
            elif item.media_type == "video_note":
                await bot.send_video_note(settings.provider_channel_id, item.telegram_file_id)
            else:
                await bot.send_document(settings.provider_channel_id, item.telegram_file_id)
        except Exception:
            continue
    client = await _order_client(session, order)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            f"✅ Заявка {order.public_id} опубликована. Ждём предложения исполнителей.",
        )
    await callback.answer("Опубликовано.")
    await edit_or_answer(callback, f"✅ {admin_order_card(order)}")


@router.callback_query(F.data.startswith("adm_order_info:"))
async def admin_order_info(
    callback: CallbackQuery,
    dispatcher: Dispatcher,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if not await _require_admin(callback, settings):
        return
    order = await session.get(Order, int(callback.data.split(":", 1)[1]))
    if order is None or order.status != OrderStatus.MODERATION.value:
        await callback.answer("Заявка уже обработана.", show_alert=True)
        return
    await transition_order(
        session,
        order,
        OrderStatus.CLARIFICATION,
        action="admin_requested_clarification",
        actor_telegram_id=callback.from_user.id,
    )
    client = await _order_client(session, order)
    if client:
        private_state = await dispatcher.fsm.get_context(
            bot=bot, chat_id=client.telegram_id, user_id=client.telegram_id
        )
        await private_state.clear()
        await private_state.update_data(order_id=order.id)
        await private_state.set_state(ClarificationFlow.response)
        await notify_user(
            bot,
            client.telegram_id,
            f"По заявке {order.public_id} нужны дополнительные сведения. Пришлите одним сообщением важные детали; точный адрес и платёжные данные не отправляйте.",
        )
    await callback.answer("Клиенту отправлен запрос.")
    await edit_or_answer(callback, f"❓ Ожидаем уточнение по {order.public_id}.")


@router.message(ClarificationFlow.response)
async def clarification_response(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    data = await state.get_data()
    order = await session.get(Order, data.get("order_id"))
    if (
        order is None
        or order.client_id != user.id
        or order.status != OrderStatus.CLARIFICATION.value
    ):
        await state.clear()
        return
    text = message.text or "Приложен файл/медиа без текста"
    file_id = None
    if message.photo:
        file_id = message.photo[-1].file_id
    elif message.document:
        file_id = message.document.file_id
    elif message.voice:
        file_id = message.voice.file_id
    session.add(
        OrderMessage(
            order_id=order.id,
            sender_user_id=user.id,
            text=text,
            telegram_file_id=file_id,
            moderation_status="received",
        )
    )
    order.description = f"{order.description}\n\nУточнение клиента: {text}"
    await transition_order(
        session,
        order,
        OrderStatus.MODERATION,
        action="client_clarified",
        actor_telegram_id=message.from_user.id,
    )
    await state.clear()
    await message.answer(f"✅ Уточнение по {order.public_id} отправлено администратору.")
    if settings.admin_chat_id:
        await bot.send_message(
            settings.admin_chat_id,
            admin_order_card(order),
            reply_markup=admin_order_keyboard(order.id),
        )
        if file_id:
            with contextlib.suppress(Exception):
                await bot.send_document(settings.admin_chat_id, file_id)


@router.callback_query(F.data.startswith("adm_order_reject:"))
async def admin_order_reject(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    if not await _require_admin(callback, settings):
        return
    order = await session.get(Order, int(callback.data.split(":", 1)[1]))
    if order is None or order.status not in {
        OrderStatus.MODERATION.value,
        OrderStatus.CLARIFICATION.value,
    }:
        await callback.answer("Заявка уже обработана.", show_alert=True)
        return
    await transition_order(
        session,
        order,
        OrderStatus.CANCELLED,
        action="admin_rejected",
        actor_telegram_id=callback.from_user.id,
    )
    client = await _order_client(session, order)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            f"Заявка {order.public_id} не прошла модерацию. Свяжитесь с поддержкой, если это ошибка.",
        )
    await callback.answer("Отклонено.")
    await edit_or_answer(callback, f"🚫 {order.public_id} отклонена.")


@router.callback_query(F.data.startswith("adm_provider_approve:"))
async def admin_provider_approve(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    if not await _require_admin(callback, settings):
        return
    provider = await session.get(ProviderProfile, int(callback.data.split(":", 1)[1]))
    if provider is None:
        await callback.answer("Анкета не найдена.", show_alert=True)
        return
    if (
        "passenger_transport" in provider.categories
        and provider.transport_documents_verified_at is None
    ):
        await callback.answer(
            "Сначала подтвердите документы перевозчика отдельной кнопкой.",
            show_alert=True,
        )
        return
    await set_provider_status(session, provider, ProviderStatus.ACTIVE, callback.from_user.id)
    user = await _provider_user(session, provider)
    if user:
        await notify_user(
            bot,
            user.telegram_id,
            "✅ Проверка пройдена. Теперь вы можете откликаться на заявки в канале исполнителей.",
        )
    await callback.answer("Исполнитель активирован.")
    await edit_or_answer(callback, f"✅ Исполнитель #{provider.id} проверен.")


@router.callback_query(F.data.startswith("adm_transport_verify:"))
async def admin_transport_verify(
    callback: CallbackQuery, session: AsyncSession, settings: Settings
) -> None:
    if not await _require_admin(callback, settings):
        return
    provider = await session.get(ProviderProfile, int(callback.data.split(":", 1)[1]))
    if provider is None or "passenger_transport" not in provider.categories:
        await callback.answer("Анкета перевозчика не найдена.", show_alert=True)
        return
    provider.transport_documents_verified_at = now_utc()
    provider.transport_documents_verified_by = callback.from_user.id
    await session.commit()
    await callback.answer("Проверка документов отмечена.")
    await edit_or_answer(
        callback,
        admin_provider_card(provider),
        reply_markup=admin_provider_keyboard(
            provider.id,
            requires_transport_check=True,
            transport_verified=True,
        ),
    )


@router.callback_query(F.data.startswith("adm_provider_info:"))
async def admin_provider_info(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    if not await _require_admin(callback, settings):
        return
    provider = await session.get(ProviderProfile, int(callback.data.split(":", 1)[1]))
    if provider is None:
        await callback.answer("Анкета не найдена.", show_alert=True)
        return
    await set_provider_status(session, provider, ProviderStatus.NEEDS_INFO, callback.from_user.id)
    user = await _provider_user(session, provider)
    if user:
        await notify_user(
            bot,
            user.telegram_id,
            "Нужно дополнить анкету. Откройте раздел «Хочу выполнять заказы» и заполните её заново.",
        )
    await callback.answer("Исполнителю отправлен запрос.")
    await edit_or_answer(callback, f"❓ Анкета #{provider.id}: нужны сведения.")


@router.callback_query(F.data.startswith("adm_provider_reject:"))
async def admin_provider_reject(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    if not await _require_admin(callback, settings):
        return
    provider = await session.get(ProviderProfile, int(callback.data.split(":", 1)[1]))
    if provider is None:
        await callback.answer("Анкета не найдена.", show_alert=True)
        return
    await set_provider_status(session, provider, ProviderStatus.REJECTED, callback.from_user.id)
    user = await _provider_user(session, provider)
    if user:
        await notify_user(
            bot,
            user.telegram_id,
            "Анкета не прошла проверку. Обратитесь в поддержку, если считаете это ошибкой.",
        )
    await callback.answer("Отклонено.")
    await edit_or_answer(callback, f"🚫 Анкета #{provider.id} отклонена.")


@router.callback_query(F.data.startswith("adm_offer_present:"))
async def admin_offer_present(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    if not await _require_admin(callback, settings):
        return
    offer = await session.get(Offer, int(callback.data.split(":", 1)[1]))
    if offer is None or offer.status != OfferStatus.PENDING.value:
        await callback.answer("Предложение уже обработано.", show_alert=True)
        return
    order = await session.get(Order, offer.order_id)
    provider = await session.get(ProviderProfile, offer.provider_id)
    if order is None or provider is None or order.status != OrderStatus.OPEN.value:
        await callback.answer("Заявка уже закрыта.", show_alert=True)
        return
    count = await presented_offer_count(session, order.id)
    if count >= settings.max_client_offers:
        await callback.answer("Клиенту уже показан лимит предложений.", show_alert=True)
        return
    await present_offer(session, offer)
    client = await _order_client(session, order)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            client_offer_card(offer, provider, order),
            client_offer_keyboard(offer.id),
        )
    await callback.answer("Отправлено клиенту.")
    await edit_or_answer(callback, f"📨 Предложение #{offer.id} показано клиенту.")


@router.callback_query(F.data.startswith("adm_offer_reject:"))
async def admin_offer_reject(
    callback: CallbackQuery, session: AsyncSession, settings: Settings
) -> None:
    if not await _require_admin(callback, settings):
        return
    offer = await session.get(Offer, int(callback.data.split(":", 1)[1]))
    if offer is None or offer.status != OfferStatus.PENDING.value:
        await callback.answer("Предложение уже обработано.", show_alert=True)
        return
    offer.status = OfferStatus.REJECTED.value
    await session.commit()
    await callback.answer("Отклонено.")
    await edit_or_answer(callback, f"🚫 Предложение #{offer.id} отклонено.")


@router.callback_query(F.data.startswith("client_offer_select:"))
async def client_offer_select(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    user = await get_user(session, callback.from_user)
    offer = await session.get(Offer, int(callback.data.split(":", 1)[1]))
    order = await session.get(Order, offer.order_id) if offer else None
    if (
        offer is None
        or order is None
        or order.client_id != user.id
        or offer.status != OfferStatus.PRESENTED.value
        or order.status != OrderStatus.OPEN.value
    ):
        await callback.answer("Предложение уже недоступно.", show_alert=True)
        return
    if settings.admin_chat_id:
        await bot.send_message(
            settings.admin_chat_id,
            f"👤 Клиент выбрал предложение #{offer.id} по {order.public_id}.",
            reply_markup=admin_match_keyboard(offer.id),
        )
    await callback.answer("Выбор отправлен администратору.")
    await edit_or_answer(
        callback,
        "✅ Вы выбрали исполнителя. Администратор подтвердит назначение; после этого бот запросит точный адрес.",
    )


@router.callback_query(F.data.startswith("client_offer_question:"))
async def client_offer_question_start(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    offer = await session.get(Offer, int(callback.data.split(":", 1)[1]))
    order = await session.get(Order, offer.order_id) if offer else None
    if offer is None or order is None or order.client_id != user.id:
        await callback.answer("Нет доступа.", show_alert=True)
        return
    await state.clear()
    await state.update_data(offer_id=offer.id, order_id=order.id)
    await state.set_state(OfferQuestionFlow.question)
    await callback.answer()
    await edit_or_answer(
        callback, "Напишите вопрос исполнителю. Администратор передаст его без раскрытия контактов."
    )


@router.message(OfferQuestionFlow.question, F.text)
async def client_offer_question_send(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    data = await state.get_data()
    order = await session.get(Order, data["order_id"])
    session.add(
        OrderMessage(
            order_id=order.id,
            sender_user_id=user.id,
            text=message.text.strip(),
            moderation_status="pending",
        )
    )
    await session.commit()
    await state.clear()
    await message.answer("✅ Вопрос отправлен администратору.")
    if settings.admin_chat_id:
        await bot.send_message(
            settings.admin_chat_id,
            f"💬 Вопрос клиента по предложению #{data['offer_id']} / {order.public_id}:\n{escape(message.text.strip())}",
        )


@router.callback_query(F.data.startswith("adm_match_approve:"))
async def admin_match_approve(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    if not await _require_admin(callback, settings):
        return
    offer = await session.get(Offer, int(callback.data.split(":", 1)[1]))
    if offer is None or offer.status != OfferStatus.PRESENTED.value:
        await callback.answer("Предложение уже недоступно.", show_alert=True)
        return
    try:
        order, provider = await select_offer(session, offer, callback.from_user.id)
    except ValueError as error:
        await callback.answer(str(error), show_alert=True)
        return
    client = await _order_client(session, order)
    provider_user = await _provider_user(session, provider)
    if client:
        if order.area == "Online":
            await _schedule_and_share_contacts(session, bot, order, client, "Онлайн-консультация")
            await notify_user(
                bot,
                client.telegram_id,
                f"✅ Исполнитель назначен на {order.public_id}. Контакты открыты; согласуйте платформу и время консультации.",
            )
        else:
            await notify_user(
                bot,
                client.telegram_id,
                f"✅ Исполнитель назначен на {order.public_id}. Точный адрес увидит только выбранный исполнитель.",
                request_address_keyboard(order.id, client.language),
            )
    if provider_user and order.area != "Online":
        await notify_user(
            bot,
            provider_user.telegram_id,
            f"Вас выбрали для {order.public_id}. Ждём точный адрес от клиента; пока контакты скрыты.",
        )
    await callback.answer("Назначение подтверждено.")
    await edit_or_answer(callback, f"✅ Исполнитель #{provider.id} назначен на {order.public_id}.")


@router.callback_query(F.data.startswith("adm_match_reject:"))
async def admin_match_reject(
    callback: CallbackQuery, session: AsyncSession, settings: Settings
) -> None:
    if not await _require_admin(callback, settings):
        return
    offer = await session.get(Offer, int(callback.data.split(":", 1)[1]))
    if offer is None:
        await callback.answer("Предложение не найдено.", show_alert=True)
        return
    await callback.answer("Назначение не подтверждено.")
    await edit_or_answer(
        callback, f"🚫 Выбор предложения #{offer.id} отклонён; заявка остаётся открытой."
    )


@router.callback_query(F.data.startswith("client_address_start:"))
async def client_address_start(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    order = await session.get(Order, int(callback.data.split(":", 1)[1]))
    if order is None or order.client_id != user.id or order.status != OrderStatus.MATCHED.value:
        await callback.answer("Адрес сейчас нельзя изменить.", show_alert=True)
        return
    await state.clear()
    await state.update_data(order_id=order.id)
    await state.set_state(ExactAddressFlow.address)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(
            user.language,
            "exact_address_flowers" if order.category == "flowers_gifts" else "exact_address",
        ),
    )


@router.message(ExactAddressFlow.address)
async def client_address(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    data = await state.get_data()
    order = await session.get(Order, data.get("order_id"))
    if order is None or order.client_id != user.id:
        await state.clear()
        return
    if message.location:
        address = f"Геолокация: {message.location.latitude}, {message.location.longitude}"
    elif message.text:
        address = message.text.strip()
    else:
        await message.answer("Отправьте адрес текстом или геолокацией.")
        return
    await _schedule_and_share_contacts(session, bot, order, user, address)
    await state.clear()
    if order.category == "flowers_gifts":
        await message.answer(
            f"✅ Данные для вручения по {order.public_id} переданы исполнителю. "
            "Согласуйте вариант цветов или подарка, получите итоговую сумму и внесите "
            "предоплату до покупки. Попросите фотографию покупки и чек."
        )
    else:
        await message.answer(
            f"✅ Адрес по {order.public_id} передан выбранному исполнителю. "
            "Оплачивайте работу напрямую — наличными или переводом по договорённости."
        )


@router.callback_query(F.data.startswith("client_complete_confirm:"))
async def client_complete_confirm(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    user = await get_user(session, callback.from_user)
    order = await session.get(Order, int(callback.data.split(":", 1)[1]))
    if order is None or order.client_id != user.id:
        await callback.answer("Нет доступа.", show_alert=True)
        return
    try:
        entry = await confirm_completion(session, order, settings, callback.from_user.id)
    except ValueError as error:
        await callback.answer(str(error), show_alert=True)
        return
    provider = await session.get(ProviderProfile, order.selected_provider_id)
    provider_user = await _provider_user(session, provider) if provider else None
    await callback.answer("Спасибо, заказ завершён.")
    completion_text = (
        f"✅ {order.public_id} завершён. Спасибо! Комиссия рассчитывается только со "
        "стоимости услуги, без стоимости цветов или подарка."
        if order.category == "flowers_gifts"
        else f"✅ {order.public_id} завершён. Спасибо! Работа и материалы оплачиваются "
        "напрямую исполнителю."
    )
    await edit_or_answer(callback, completion_text)
    if provider and provider_user:
        await notify_user(
            bot,
            provider_user.telegram_id,
            f"✅ Клиент подтвердил {order.public_id}.\nНачислена комиссия: {format_eur(entry.amount_cents)}.\nОбщий долг: {format_eur(provider.debt_cents)}.\nНеоплаченных заказов: {provider.unpaid_orders}.\n\n{settings.payment_instructions}",
        )


async def _open_dispute(
    callback: CallbackQuery,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
    reason: str,
) -> None:
    user = await get_user(session, callback.from_user)
    order = await session.get(Order, int(callback.data.split(":", 1)[1]))
    if (
        order is None
        or order.client_id != user.id
        or order.status != OrderStatus.CONFIRMATION.value
    ):
        await callback.answer("Заказ уже обработан.", show_alert=True)
        return
    await transition_order(
        session,
        order,
        OrderStatus.DISPUTE,
        action=reason,
        actor_telegram_id=callback.from_user.id,
    )
    if settings.admin_chat_id:
        await bot.send_message(
            settings.admin_chat_id,
            f"⚠️ Спор по {order.public_id}: {reason}. Свяжитесь с клиентом и исполнителем; комиссия пока не начислена.",
        )
    await callback.answer("Администратор уведомлён.")
    await edit_or_answer(
        callback,
        f"⚠️ По {order.public_id} открыт спор. До решения комиссия не начисляется.",
    )


@router.callback_query(F.data.startswith("client_complete_mismatch:"))
async def client_complete_mismatch(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    await _open_dispute(callback, session, settings, bot, "client_amount_mismatch")


@router.callback_query(F.data.startswith("client_complete_dispute:"))
async def client_complete_dispute(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    await _open_dispute(callback, session, settings, bot, "client_quality_dispute")


@router.callback_query(F.data.startswith("adm_commission_confirm:"))
async def admin_commission_confirm(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    if not await _require_admin(callback, settings):
        return
    payment = await session.get(CommissionPayment, int(callback.data.split(":", 1)[1]))
    if payment is None or payment.status != "pending":
        await callback.answer("Платёж уже обработан.", show_alert=True)
        return
    provider = await confirm_commission_payment(session, payment, callback.from_user.id, settings)
    provider_user = await _provider_user(session, provider)
    if provider_user:
        await notify_user(
            bot,
            provider_user.telegram_id,
            f"✅ Оплата комиссии {format_eur(payment.amount_cents)} подтверждена. Остаток долга: {format_eur(provider.debt_cents)}.",
        )
    await callback.answer("Платёж подтверждён.")
    await edit_or_answer(
        callback,
        f"✅ Платёж #{payment.id} подтверждён. Долг исполнителя: {format_eur(provider.debt_cents)}.",
    )


@router.callback_query(F.data.startswith("adm_commission_reject:"))
async def admin_commission_reject(
    callback: CallbackQuery, session: AsyncSession, settings: Settings, bot: Bot
) -> None:
    if not await _require_admin(callback, settings):
        return
    payment = await session.get(CommissionPayment, int(callback.data.split(":", 1)[1]))
    if payment is None or payment.status != "pending":
        await callback.answer("Платёж уже обработан.", show_alert=True)
        return
    payment.status = "rejected"
    payment.confirmed_by = callback.from_user.id
    await session.commit()
    provider = await session.get(ProviderProfile, payment.provider_id)
    provider_user = await _provider_user(session, provider) if provider else None
    if provider_user:
        await notify_user(
            bot,
            provider_user.telegram_id,
            f"Подтверждение оплаты #{payment.id} отклонено. Пришлите корректное подтверждение или свяжитесь с администратором.",
        )
    await callback.answer("Отклонено.")
    await edit_or_answer(callback, f"🚫 Платёж #{payment.id} отклонён.")

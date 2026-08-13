from __future__ import annotations

from datetime import UTC, datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.domain import ParkingStatus, format_eur
from app.handlers.utils import edit_or_answer, get_user, notify_user
from app.i18n import tr
from app.keyboards import (
    admin_parking_activation_keyboard,
    admin_parking_details_keyboard,
    admin_parking_payment_keyboard,
    admin_parking_quote_keyboard,
    admin_parking_refund_keyboard,
    main_keyboard,
    parking_active_keyboard,
    parking_entry_keyboard,
    parking_hours_keyboard,
    parking_payment_method_keyboard,
    parking_preview_keyboard,
    parking_quote_keyboard,
    parking_self_pay_keyboard,
)
from app.models import ParkingRequest, User
from app.presenters import (
    parking_active_card,
    parking_admin_card,
    parking_client_preview,
    parking_quote_card,
)
from app.services import (
    create_parking_request,
    normalize_parking_plate,
    now_utc,
    parse_euro_amount,
    parse_parking_expiry,
    queue_parking_status,
    quote_parking_request,
)
from app.states import (
    ParkingActivationFlow,
    ParkingPaymentDetailsFlow,
    ParkingPaymentFlow,
    ParkingQuoteFlow,
    ParkingRequestFlow,
)

router = Router(name="parking")


def _aware_utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _local_expiry(value, timezone_name: str) -> str:
    aware = _aware_utc(value)
    if aware is None:
        return "—"
    return aware.astimezone(ZoneInfo(timezone_name)).strftime("%d.%m.%Y %H:%M")


async def _require_admin(callback: CallbackQuery, settings: Settings) -> bool:
    if callback.from_user.id not in settings.admin_id_set:
        await callback.answer("Нет доступа.", show_alert=True)
        return False
    return True


async def _client_for_request(
    session: AsyncSession, request: ParkingRequest
) -> User | None:
    return await session.get(User, request.client_id)


async def _show_hours_preview(
    target: Message | CallbackQuery,
    state: FSMContext,
    language: str,
    settings: Settings,
) -> None:
    data = await state.get_data()
    fee = settings.parking_fee_cents(extension=data.get("parent_request_id") is not None)
    await state.set_state(ParkingRequestFlow.preview)
    text = parking_client_preview(data, fee, language)
    keyboard = parking_preview_keyboard(language)
    if isinstance(target, CallbackQuery):
        await edit_or_answer(target, text, reply_markup=keyboard)
    else:
        await target.answer(text, reply_markup=keyboard)


async def _send_parking_to_admin(
    bot: Bot,
    settings: Settings,
    request: ParkingRequest,
    client: User,
) -> None:
    if settings.admin_chat_id is None:
        return
    client_name = " ".join(filter(None, [client.first_name, client.last_name])) or None
    await bot.send_photo(
        settings.admin_chat_id,
        request.sign_photo_file_id,
        caption=parking_admin_card(request, client_name),
        reply_markup=admin_parking_quote_keyboard(request.id),
    )


@router.callback_query(F.data == "menu:parking")
async def parking_menu(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    await state.clear()
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "parking_intro"),
        reply_markup=parking_entry_keyboard(user.language),
    )


@router.callback_query(F.data == "parking:self")
async def parking_self_pay(
    callback: CallbackQuery, session: AsyncSession, settings: Settings
) -> None:
    user = await get_user(session, callback.from_user)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "parking_self_guide"),
        reply_markup=parking_self_pay_keyboard(
            user.language,
            android_url=settings.parking_android_url,
            ios_url=settings.parking_ios_url,
        ),
    )


@router.callback_query(F.data == "parking:assist")
async def parking_assist_start(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    await state.clear()
    await state.set_state(ParkingRequestFlow.sign_photo)
    await callback.answer()
    await edit_or_answer(callback, tr(user.language, "parking_sign_prompt"))


@router.message(ParkingRequestFlow.sign_photo, F.photo)
async def parking_sign_photo(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    await state.update_data(sign_photo_file_id=message.photo[-1].file_id)
    await state.set_state(ParkingRequestFlow.plate_number)
    await message.answer(tr(user.language, "parking_plate_prompt"))


@router.message(ParkingRequestFlow.sign_photo)
async def parking_sign_photo_required(message: Message, session: AsyncSession) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    await message.answer(tr(user.language, "parking_sign_prompt"))


@router.message(ParkingRequestFlow.plate_number, F.text)
async def parking_plate(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    try:
        plate = normalize_parking_plate(message.text)
    except ValueError:
        await message.answer(tr(user.language, "parking_invalid_plate"))
        return
    await state.update_data(plate_number=plate)
    await state.set_state(ParkingRequestFlow.hours)
    await message.answer(
        tr(user.language, "parking_hours_prompt"),
        reply_markup=parking_hours_keyboard(user.language),
    )


@router.callback_query(ParkingRequestFlow.hours, F.data.startswith("parking_hours:"))
async def parking_hours(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    user = await get_user(session, callback.from_user)
    choice = callback.data.split(":", 1)[1]
    await callback.answer()
    if choice == "custom":
        await state.set_state(ParkingRequestFlow.custom_hours)
        await edit_or_answer(callback, tr(user.language, "parking_custom_hours_prompt"))
        return
    hours = int(choice)
    if hours > settings.parking_max_hours:
        await callback.answer(tr(user.language, "parking_invalid_hours"), show_alert=True)
        return
    await state.update_data(hours=hours)
    await _show_hours_preview(callback, state, user.language, settings)


@router.message(ParkingRequestFlow.custom_hours, F.text)
async def parking_custom_hours(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    try:
        hours = int(message.text.strip())
    except ValueError:
        hours = 0
    if not 1 <= hours <= settings.parking_max_hours:
        await message.answer(tr(user.language, "parking_invalid_hours"))
        return
    await state.update_data(hours=hours)
    await _show_hours_preview(message, state, user.language, settings)


@router.callback_query(ParkingRequestFlow.preview, F.data == "parking:restart")
async def parking_restart(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    await parking_assist_start(callback, state, session)


@router.callback_query(ParkingRequestFlow.preview, F.data == "parking:submit")
async def parking_submit(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    user = await get_user(session, callback.from_user)
    data = await state.get_data()
    request = await create_parking_request(session, user, data, settings)
    await state.clear()
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "parking_submitted", public_id=request.public_id),
        reply_markup=main_keyboard(user.language),
    )
    await _send_parking_to_admin(bot, settings, request, user)


@router.callback_query(F.data.startswith("adm_parking_quote:"))
async def admin_parking_quote_start(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != ParkingStatus.AWAITING_QUOTE.value:
        await callback.answer("Заявка уже обработана.", show_alert=True)
        return
    await state.clear()
    await state.update_data(parking_request_id=request.id)
    await state.set_state(ParkingQuoteFlow.amount)
    await callback.answer()
    await edit_or_answer(
        callback,
        f"Введите официальную стоимость парковки для {request.public_id} за {request.hours} ч. "
        "в евро, например <code>3</code> или <code>4,50</code>. Сервисный сбор добавится автоматически.",
    )


@router.message(ParkingQuoteFlow.amount, F.text)
async def admin_parking_quote_amount(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        return
    try:
        amount = parse_euro_amount(message.text)
    except ValueError:
        await message.answer("Не удалось распознать сумму. Пример: 3 или 4,50.")
        return
    if amount <= 0:
        await message.answer("Официальная стоимость должна быть больше нуля.")
        return
    data = await state.get_data()
    request = await session.get(ParkingRequest, data.get("parking_request_id"))
    if request is None or request.status != ParkingStatus.AWAITING_QUOTE.value:
        await state.clear()
        await message.answer("Заявка уже обработана.")
        return
    await quote_parking_request(session, request, amount, message.from_user.id)
    await state.clear()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            parking_quote_card(request, client.language),
            parking_quote_keyboard(request.id, client.language),
        )
    await message.answer(f"✅ Расчёт отправлен клиенту.\n\n{parking_admin_card(request)}")


@router.callback_query(F.data.startswith("adm_parking_cancel:"))
async def admin_parking_cancel(
    callback: CallbackQuery,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != ParkingStatus.AWAITING_QUOTE.value:
        await callback.answer("Заявка уже обработана.", show_alert=True)
        return
    request.status = ParkingStatus.CANCELLED.value
    request.failure_reason = "Отклонено администратором до расчёта"
    await queue_parking_status(session, request)
    await session.commit()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            f"⚠️ Запрос {request.public_id} не удалось принять. Парковка не активирована.",
        )
    await callback.answer("Отклонено.")
    await edit_or_answer(callback, parking_admin_card(request))


@router.callback_query(F.data.startswith("parking_pay_start:"))
async def parking_pay_start(
    callback: CallbackQuery, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if (
        request is None
        or request.client_id != user.id
        or request.status != ParkingStatus.QUOTED.value
    ):
        await callback.answer(tr(user.language, "parking_unavailable"), show_alert=True)
        return
    await callback.answer()
    await edit_or_answer(
        callback,
        f"{parking_quote_card(request, user.language)}\n\n{tr(user.language, 'parking_payment_choose')}",
        reply_markup=parking_payment_method_keyboard(request.id, user.language),
    )


@router.callback_query(F.data.startswith("parking_cancel:"))
async def parking_client_cancel(
    callback: CallbackQuery, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if (
        request is None
        or request.client_id != user.id
        or request.status != ParkingStatus.QUOTED.value
    ):
        await callback.answer(tr(user.language, "parking_unavailable"), show_alert=True)
        return
    request.status = ParkingStatus.CANCELLED.value
    await queue_parking_status(session, request)
    await session.commit()
    await callback.answer()
    await edit_or_answer(
        callback,
        f"❌ {request.public_id}: {tr(user.language, 'cancelled')}",
        reply_markup=main_keyboard(user.language),
    )


@router.callback_query(F.data.startswith("parking_payment:"))
async def parking_payment_method(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    user = await get_user(session, callback.from_user)
    _, request_id, method = callback.data.split(":", 2)
    if method not in {"bank_me", "russian_card", "usdt", "other"}:
        await callback.answer("Недоступный способ оплаты.", show_alert=True)
        return
    request = await session.get(ParkingRequest, int(request_id))
    if (
        request is None
        or request.client_id != user.id
        or request.status != ParkingStatus.QUOTED.value
    ):
        await callback.answer(tr(user.language, "parking_unavailable"), show_alert=True)
        return
    request.payment_method = method
    await session.commit()
    await state.clear()
    await state.update_data(parking_request_id=request.id)
    await state.set_state(ParkingPaymentFlow.proof)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(
            user.language,
            "parking_proof_prompt",
            instructions=escape(settings.parking_payment_text(method)),
        ),
    )
    if settings.admin_chat_id:
        await bot.send_message(
            settings.admin_chat_id,
            f"💳 Клиент выбрал способ оплаты для {request.public_id}: "
            f"<b>{escape(method)}</b>. Итого: <b>{format_eur(request.total_cents)}</b>. "
            "Если инструкция в конфигурации не содержит точной суммы и реквизитов, отправьте их кнопкой ниже.",
            reply_markup=admin_parking_details_keyboard(request.id),
        )


@router.callback_query(F.data.startswith("adm_parking_details:"))
async def admin_parking_details_start(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if (
        request is None
        or request.status != ParkingStatus.QUOTED.value
        or not request.payment_method
    ):
        await callback.answer("Реквизиты для этой заявки уже не нужны.", show_alert=True)
        return
    await state.clear()
    await state.update_data(parking_request_id=request.id)
    await state.set_state(ParkingPaymentDetailsFlow.text)
    await callback.answer()
    await edit_or_answer(
        callback,
        f"Одним сообщением введите точную сумму, валюту, курс при необходимости, получателя и реквизиты для {request.public_id}. Не запрашивайте данные карты или SMS-коды клиента.",
    )


@router.message(ParkingPaymentDetailsFlow.text, F.text)
async def admin_parking_details_send(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        return
    data = await state.get_data()
    request = await session.get(ParkingRequest, data.get("parking_request_id"))
    if request is None or request.status != ParkingStatus.QUOTED.value:
        await state.clear()
        await message.answer("Заявка уже обработана.")
        return
    details = message.text.strip()[:3000]
    request.payment_instructions_text = details
    await session.commit()
    await state.clear()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            tr(
                client.language,
                "parking_admin_payment_details",
                public_id=request.public_id,
                details=escape(details),
            ),
        )
    await message.answer(f"✅ Точные реквизиты по {request.public_id} отправлены клиенту.")


@router.message(ParkingPaymentFlow.proof, F.photo | F.document)
async def parking_payment_proof(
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
    request = await session.get(ParkingRequest, data.get("parking_request_id"))
    if (
        request is None
        or request.client_id != user.id
        or request.status != ParkingStatus.QUOTED.value
    ):
        await state.clear()
        await message.answer(tr(user.language, "parking_unavailable"))
        return
    if message.photo:
        file_id = message.photo[-1].file_id
        proof_type = "photo"
    else:
        file_id = message.document.file_id
        proof_type = "document"
    request.payment_proof_file_id = file_id
    request.payment_proof_type = proof_type
    request.status = ParkingStatus.PAYMENT_REVIEW.value
    await queue_parking_status(session, request)
    await session.commit()
    await state.clear()
    await message.answer(tr(user.language, "parking_proof_received"))
    if settings.admin_chat_id:
        caption = parking_admin_card(request)
        keyboard = admin_parking_payment_keyboard(request.id)
        if proof_type == "photo":
            await bot.send_photo(
                settings.admin_chat_id, file_id, caption=caption, reply_markup=keyboard
            )
        else:
            await bot.send_document(
                settings.admin_chat_id, file_id, caption=caption, reply_markup=keyboard
            )


@router.message(ParkingPaymentFlow.proof)
async def parking_payment_proof_required(
    message: Message, session: AsyncSession
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    await message.answer(tr(user.language, "parking_proof_required"))


@router.callback_query(F.data.startswith("adm_parking_payment_reject:"))
async def admin_parking_payment_reject(
    callback: CallbackQuery,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != ParkingStatus.PAYMENT_REVIEW.value:
        await callback.answer("Оплата уже обработана.", show_alert=True)
        return
    request.status = ParkingStatus.QUOTED.value
    request.payment_proof_file_id = None
    request.payment_proof_type = None
    await queue_parking_status(session, request)
    await session.commit()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            tr(client.language, "parking_payment_rejected", public_id=request.public_id),
            parking_quote_keyboard(request.id, client.language),
        )
    await callback.answer("Отклонено.")
    await edit_or_answer(callback, parking_admin_card(request))


@router.callback_query(F.data.startswith("adm_parking_payment_ok:"))
async def admin_parking_payment_ok(
    callback: CallbackQuery,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != ParkingStatus.PAYMENT_REVIEW.value:
        await callback.answer("Оплата уже обработана.", show_alert=True)
        return
    request.status = ParkingStatus.PAID.value
    request.payment_confirmed_at = now_utc()
    request.payment_confirmed_by = callback.from_user.id
    await queue_parking_status(session, request)
    await session.commit()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            tr(client.language, "parking_payment_confirmed", public_id=request.public_id),
        )
    await callback.answer("Оплата подтверждена.")
    await edit_or_answer(
        callback,
        parking_admin_card(request),
        reply_markup=admin_parking_activation_keyboard(request.id),
    )


@router.callback_query(F.data.startswith("adm_parking_activate:"))
async def admin_parking_activate_start(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != ParkingStatus.PAID.value:
        await callback.answer("Заявка не готова к активации.", show_alert=True)
        return
    await state.clear()
    await state.update_data(parking_request_id=request.id)
    await state.set_state(ParkingActivationFlow.expires_at)
    await callback.answer()
    await edit_or_answer(
        callback,
        f"Введите срок действия парковки {request.public_id} по времени Черногории: "
        f"<code>{(datetime.now(ZoneInfo(settings.timezone)) + timedelta(hours=1)).strftime('%Y-%m-%d %H:%M')}</code>.",
    )


@router.message(ParkingActivationFlow.expires_at, F.text)
async def admin_parking_expiry(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        return
    try:
        expires_at = parse_parking_expiry(message.text, settings.timezone)
    except ValueError:
        await message.answer("Формат не распознан. Пример: <code>2026-08-11 15:40</code>.")
        return
    if expires_at <= now_utc() or expires_at > now_utc() + timedelta(days=7):
        await message.answer("Время должно быть в будущем, но не дальше семи дней.")
        return
    await state.update_data(parking_expires_at=expires_at.isoformat())
    await state.set_state(ParkingActivationFlow.confirmation)
    await message.answer(
        "Вставьте текст официального SMS-подтверждения. Если текста нет, отправьте дефис <code>-</code>."
    )


@router.message(ParkingActivationFlow.confirmation, F.text)
async def admin_parking_confirmation(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        return
    data = await state.get_data()
    request = await session.get(ParkingRequest, data.get("parking_request_id"))
    if request is None or request.status != ParkingStatus.PAID.value:
        await state.clear()
        await message.answer("Заявка уже обработана.")
        return
    expires_at = datetime.fromisoformat(data["parking_expires_at"]).astimezone(UTC)
    request.status = ParkingStatus.ACTIVE.value
    request.expires_at = expires_at
    request.activated_at = now_utc()
    request.activated_by = message.from_user.id
    request.official_confirmation = (
        None if message.text.strip() == "-" else message.text.strip()[:2000]
    )
    request.reminder_sent_at = None
    await queue_parking_status(session, request)
    await session.commit()
    await state.clear()
    client = await _client_for_request(session, request)
    expires_local = _local_expiry(request.expires_at, settings.timezone)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            parking_active_card(request, expires_local, client.language),
            parking_active_keyboard(request.id, client.language),
        )
    await message.answer(f"✅ Клиент уведомлён.\n\n{parking_admin_card(request)}")


@router.callback_query(F.data.startswith("adm_parking_fail:"))
async def admin_parking_fail(
    callback: CallbackQuery,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != ParkingStatus.PAID.value:
        await callback.answer("Заявка уже обработана.", show_alert=True)
        return
    request.status = ParkingStatus.REFUND_REQUIRED.value
    request.refund_required = True
    request.failure_reason = "SMS-активация не подтверждена"
    await queue_parking_status(session, request)
    await session.commit()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            tr(client.language, "parking_refund_required", public_id=request.public_id),
        )
    await callback.answer("Отмечен обязательный возврат.")
    await edit_or_answer(
        callback,
        parking_admin_card(request),
        reply_markup=admin_parking_refund_keyboard(request.id),
    )


@router.callback_query(F.data.startswith("adm_parking_refund:"))
async def admin_parking_refund(
    callback: CallbackQuery,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != ParkingStatus.REFUND_REQUIRED.value:
        await callback.answer("Возврат уже обработан.", show_alert=True)
        return
    request.status = ParkingStatus.REFUNDED.value
    request.refund_required = False
    request.refunded_at = now_utc()
    request.refunded_by = callback.from_user.id
    await queue_parking_status(session, request)
    await session.commit()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            tr(client.language, "parking_refunded", public_id=request.public_id),
        )
    await callback.answer("Возврат подтверждён.")
    await edit_or_answer(callback, parking_admin_card(request))


@router.callback_query(F.data.startswith("parking_extend:"))
async def parking_extend(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    user = await get_user(session, callback.from_user)
    request = await session.get(ParkingRequest, int(callback.data.rsplit(":", 1)[1]))
    expires_at = _aware_utc(request.expires_at) if request else None
    if (
        request is None
        or request.client_id != user.id
        or request.status != ParkingStatus.ACTIVE.value
        or expires_at is None
        or expires_at <= now_utc()
    ):
        await callback.answer(tr(user.language, "parking_unavailable"), show_alert=True)
        return
    await state.clear()
    await state.update_data(
        parent_request_id=request.id,
        sign_photo_file_id=request.sign_photo_file_id,
        plate_number=request.plate_number,
    )
    await state.set_state(ParkingRequestFlow.hours)
    await callback.answer()
    await edit_or_answer(
        callback,
        f"<b>Продление {escape(request.public_id or str(request.id))}</b>\n\n"
        f"{tr(user.language, 'parking_hours_prompt')}",
        reply_markup=parking_hours_keyboard(user.language),
    )

from __future__ import annotations

from html import escape

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.domain import TowCheckStatus
from app.handlers.utils import edit_or_answer, get_user, notify_user
from app.i18n import tr
from app.keyboards import (
    admin_tow_check_keyboard,
    main_keyboard,
    tow_check_clarification_keyboard,
    tow_check_entry_keyboard,
    tow_check_preview_keyboard,
    tow_check_vehicle_keyboard,
)
from app.models import TowCheckRequest, User
from app.presenters import tow_check_admin_card, tow_check_found_card, tow_check_preview
from app.services import (
    create_tow_check_request,
    normalize_parking_plate,
    now_utc,
    queue_tow_check_status,
)
from app.states import (
    TowAdminClarificationFlow,
    TowAdminResultFlow,
    TowCheckFlow,
    TowClientClarificationFlow,
)

router = Router(name="tow_check")


async def _require_admin(callback: CallbackQuery, settings: Settings) -> bool:
    if callback.from_user.id not in settings.admin_id_set:
        await callback.answer("Нет доступа.", show_alert=True)
        return False
    return True


async def _client_for_request(
    session: AsyncSession, request: TowCheckRequest
) -> User | None:
    return await session.get(User, request.client_id)


async def _send_request_to_admin(
    bot: Bot,
    settings: Settings,
    request: TowCheckRequest,
    client: User,
) -> None:
    if settings.admin_chat_id is None:
        return
    client_name = " ".join(filter(None, [client.first_name, client.last_name])) or None
    await bot.send_message(
        settings.admin_chat_id,
        tow_check_admin_card(request, client_name, client.language),
        reply_markup=admin_tow_check_keyboard(request.id),
    )


async def _show_preview(
    target: Message | CallbackQuery,
    state: FSMContext,
    language: str,
) -> None:
    data = await state.get_data()
    await state.set_state(TowCheckFlow.preview)
    text = tow_check_preview(data, language)
    keyboard = tow_check_preview_keyboard(language)
    if isinstance(target, CallbackQuery):
        await edit_or_answer(target, text, reply_markup=keyboard)
    else:
        await target.answer(text, reply_markup=keyboard)


@router.callback_query(F.data == "menu:tow_check")
async def tow_check_menu(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    user = await get_user(session, callback.from_user)
    await state.clear()
    await callback.answer()
    if (
        not settings.tow_check_enabled
        or settings.admin_chat_id is None
        or not settings.admin_id_set
    ):
        await edit_or_answer(
            callback,
            tr(user.language, "tow_check_disabled"),
            reply_markup=main_keyboard(user.language),
        )
        return
    await edit_or_answer(
        callback,
        tr(user.language, "tow_check_intro"),
        reply_markup=tow_check_entry_keyboard(user.language),
    )


@router.callback_query(F.data == "tow_check:start")
async def tow_check_start(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    user = await get_user(session, callback.from_user)
    if (
        not settings.tow_check_enabled
        or settings.admin_chat_id is None
        or not settings.admin_id_set
    ):
        await callback.answer(tr(user.language, "tow_check_disabled"), show_alert=True)
        return
    await state.clear()
    await state.set_state(TowCheckFlow.plate_number)
    await callback.answer()
    await edit_or_answer(callback, tr(user.language, "tow_check_plate_prompt"))


@router.message(TowCheckFlow.plate_number, F.text)
async def tow_check_plate(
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
    await state.set_state(TowCheckFlow.vehicle_description)
    await message.answer(
        tr(user.language, "tow_check_vehicle_prompt"),
        reply_markup=tow_check_vehicle_keyboard(user.language),
    )


@router.message(TowCheckFlow.vehicle_description, F.text)
async def tow_check_vehicle(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    value = message.text.strip()
    if len(value) > 240:
        await message.answer(tr(user.language, "tow_check_vehicle_prompt"))
        return
    await state.update_data(vehicle_description=value or None)
    await state.set_state(TowCheckFlow.last_seen_location)
    await message.answer(tr(user.language, "tow_check_location_prompt"))


@router.callback_query(
    TowCheckFlow.vehicle_description, F.data == "tow_check:vehicle_skip"
)
async def tow_check_vehicle_skip(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession
) -> None:
    user = await get_user(session, callback.from_user)
    await state.update_data(vehicle_description=None)
    await state.set_state(TowCheckFlow.last_seen_location)
    await callback.answer()
    await edit_or_answer(callback, tr(user.language, "tow_check_location_prompt"))


@router.message(TowCheckFlow.last_seen_location, F.location)
async def tow_check_location_pin(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    if message.from_user is None or message.location is None:
        return
    user = await get_user(session, message.from_user)
    latitude = f"{message.location.latitude:.6f}"
    longitude = f"{message.location.longitude:.6f}"
    await state.update_data(
        last_seen_location=(
            f"{latitude}, {longitude} — https://maps.google.com/?q={latitude},{longitude}"
        )
    )
    await state.set_state(TowCheckFlow.last_seen_at)
    await message.answer(tr(user.language, "tow_check_time_prompt"))


@router.message(TowCheckFlow.last_seen_location, F.text)
async def tow_check_location_text(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    value = message.text.strip()
    if not value:
        await message.answer(tr(user.language, "tow_check_location_prompt"))
        return
    await state.update_data(last_seen_location=value)
    await state.set_state(TowCheckFlow.last_seen_at)
    await message.answer(tr(user.language, "tow_check_time_prompt"))


@router.message(TowCheckFlow.last_seen_at, F.text)
async def tow_check_last_seen(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    if message.from_user is None:
        return
    user = await get_user(session, message.from_user)
    value = message.text.strip()
    if not value or len(value) > 160:
        await message.answer(tr(user.language, "tow_check_time_prompt"))
        return
    await state.update_data(last_seen_at_text=value)
    await _show_preview(message, state, user.language)


@router.callback_query(TowCheckFlow.preview, F.data == "tow_check:restart")
async def tow_check_restart(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    await tow_check_start(callback, state, session, settings)


@router.callback_query(TowCheckFlow.preview, F.data == "tow_check:submit")
async def tow_check_submit(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    user = await get_user(session, callback.from_user)
    data = await state.get_data()
    request = await create_tow_check_request(session, user, data)
    await state.clear()
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "tow_check_submitted", public_id=request.public_id),
        reply_markup=main_keyboard(user.language),
    )
    await _send_request_to_admin(bot, settings, request, user)


@router.callback_query(F.data.startswith("adm_tow_found:"))
async def admin_tow_found_start(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(TowCheckRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != TowCheckStatus.PENDING.value:
        await callback.answer("Запрос уже обработан.", show_alert=True)
        return
    await state.clear()
    await state.update_data(tow_check_request_id=request.id)
    await state.set_state(TowAdminResultFlow.location)
    await callback.answer()
    await edit_or_answer(
        callback,
        f"Введите подтверждённый адрес или точку выдачи автомобиля для {request.public_id}.",
    )


@router.message(TowAdminResultFlow.location, F.text)
async def admin_tow_found_location(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        return
    value = message.text.strip()
    if not value:
        await message.answer("Адрес не может быть пустым.")
        return
    await state.update_data(result_location=value)
    await state.set_state(TowAdminResultFlow.phone)
    await message.answer(
        "Введите актуальный телефон официальной службы. Если телефон не подтверждён, отправьте <code>-</code>."
    )


@router.message(TowAdminResultFlow.phone, F.text)
async def admin_tow_found_phone(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        return
    value = message.text.strip()
    if len(value) > 64:
        await message.answer("Телефон слишком длинный. Введите один подтверждённый контакт или -.")
        return
    await state.update_data(result_phone=None if value == "-" else value)
    await state.set_state(TowAdminResultFlow.instructions)
    await message.answer(
        "Введите полученный порядок выдачи: часы, необходимые документы и официальный способ оплаты. "
        "Не придумывайте требования; если данных нет, укажите, что клиент должен уточнить их по телефону."
    )


@router.message(TowAdminResultFlow.instructions, F.text)
async def admin_tow_found_finish(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        return
    data = await state.get_data()
    request = await session.get(TowCheckRequest, data.get("tow_check_request_id"))
    if request is None or request.status != TowCheckStatus.PENDING.value:
        await state.clear()
        await message.answer("Запрос уже обработан.")
        return
    instructions = message.text.strip()
    if not instructions:
        await message.answer("Инструкция не может быть пустой.")
        return
    request.result_location = data["result_location"]
    request.result_phone = data.get("result_phone")
    request.result_instructions = instructions
    request.status = TowCheckStatus.CONFIRMED_TOWED.value
    request.checked_at = now_utc()
    request.checked_by = message.from_user.id
    await queue_tow_check_status(session, request)
    await session.commit()
    await state.clear()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            tow_check_found_card(request, client.language),
            main_keyboard(client.language),
        )
    await message.answer(f"✅ Результат отправлен клиенту.\n\n{tow_check_admin_card(request)}")


@router.callback_query(F.data.startswith("adm_tow_not_found:"))
async def admin_tow_not_found(
    callback: CallbackQuery,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(TowCheckRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != TowCheckStatus.PENDING.value:
        await callback.answer("Запрос уже обработан.", show_alert=True)
        return
    request.status = TowCheckStatus.NOT_CONFIRMED.value
    request.checked_at = now_utc()
    request.checked_by = callback.from_user.id
    await queue_tow_check_status(session, request)
    await session.commit()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            tr(client.language, "tow_check_not_confirmed", public_id=request.public_id),
            main_keyboard(client.language),
        )
    await callback.answer("Клиент направлен в полицию 122.")
    await edit_or_answer(callback, tow_check_admin_card(request))


@router.callback_query(F.data.startswith("adm_tow_clarify:"))
async def admin_tow_clarify_start(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(TowCheckRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status != TowCheckStatus.PENDING.value:
        await callback.answer("Запрос уже обработан.", show_alert=True)
        return
    await state.clear()
    await state.update_data(tow_check_request_id=request.id)
    await state.set_state(TowAdminClarificationFlow.question)
    await callback.answer()
    await edit_or_answer(callback, f"Введите вопрос клиенту по {request.public_id}.")


@router.message(TowAdminClarificationFlow.question, F.text)
async def admin_tow_clarify_send(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        return
    data = await state.get_data()
    request = await session.get(TowCheckRequest, data.get("tow_check_request_id"))
    if request is None or request.status != TowCheckStatus.PENDING.value:
        await state.clear()
        await message.answer("Запрос уже обработан.")
        return
    question = message.text.strip()
    if not question:
        await message.answer("Вопрос не может быть пустым.")
        return
    request.clarification_question = question
    request.clarification_answer = None
    request.status = TowCheckStatus.AWAITING_CLIENT.value
    await queue_tow_check_status(session, request)
    await session.commit()
    await state.clear()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            tr(
                client.language,
                "tow_check_clarification",
                public_id=request.public_id,
                question=escape(question),
            ),
            tow_check_clarification_keyboard(request.id, client.language),
        )
    await message.answer("✅ Вопрос отправлен клиенту.")


@router.callback_query(F.data.startswith("tow_check_reply:"))
async def tow_check_reply_start(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    user = await get_user(session, callback.from_user)
    request = await session.get(TowCheckRequest, int(callback.data.rsplit(":", 1)[1]))
    if (
        request is None
        or request.client_id != user.id
        or request.status != TowCheckStatus.AWAITING_CLIENT.value
    ):
        await callback.answer(tr(user.language, "tow_check_unavailable"), show_alert=True)
        return
    await state.clear()
    await state.update_data(tow_check_request_id=request.id)
    await state.set_state(TowClientClarificationFlow.response)
    await callback.answer()
    await edit_or_answer(
        callback,
        tr(user.language, "tow_check_reply_prompt", public_id=request.public_id),
    )


@router.message(TowClientClarificationFlow.response, F.text)
async def tow_check_reply_send(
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
    request = await session.get(TowCheckRequest, data.get("tow_check_request_id"))
    if (
        request is None
        or request.client_id != user.id
        or request.status != TowCheckStatus.AWAITING_CLIENT.value
    ):
        await state.clear()
        await message.answer(tr(user.language, "tow_check_unavailable"))
        return
    answer = message.text.strip()
    if not answer:
        await message.answer(tr(user.language, "tow_check_reply_prompt", public_id=request.public_id))
        return
    request.clarification_answer = answer
    request.status = TowCheckStatus.PENDING.value
    await queue_tow_check_status(session, request)
    await session.commit()
    await state.clear()
    await message.answer(
        tr(user.language, "tow_check_reply_sent"),
        reply_markup=main_keyboard(user.language),
    )
    await _send_request_to_admin(bot, settings, request, user)


@router.callback_query(F.data.startswith("adm_tow_cancel:"))
async def admin_tow_cancel(
    callback: CallbackQuery,
    session: AsyncSession,
    settings: Settings,
    bot: Bot,
) -> None:
    if not await _require_admin(callback, settings):
        return
    request = await session.get(TowCheckRequest, int(callback.data.rsplit(":", 1)[1]))
    if request is None or request.status not in {
        TowCheckStatus.PENDING.value,
        TowCheckStatus.AWAITING_CLIENT.value,
    }:
        await callback.answer("Запрос уже обработан.", show_alert=True)
        return
    request.status = TowCheckStatus.CANCELLED.value
    request.checked_at = now_utc()
    request.checked_by = callback.from_user.id
    await queue_tow_check_status(session, request)
    await session.commit()
    client = await _client_for_request(session, request)
    if client:
        await notify_user(
            bot,
            client.telegram_id,
            tr(client.language, "tow_check_cancelled", public_id=request.public_id),
            main_keyboard(client.language),
        )
    await callback.answer("Проверка отменена.")
    await edit_or_answer(callback, tow_check_admin_card(request))

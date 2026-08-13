from __future__ import annotations

from html import escape
from typing import Any

from app.domain import format_eur
from app.models import Offer, Order, ParkingRequest, ProviderProfile, TowCheckRequest

CODE_LABELS = {
    "today": "Сегодня / Danas / Today",
    "tomorrow": "Завтра / Sjutra / Tomorrow",
    "week": "На этой неделе / Ove sedmice / This week",
    "flexible": "Гибко / Fleksibilno / Flexible",
    "morning": "08:00–12:00",
    "day": "12:00–17:00",
    "evening": "17:00–21:00",
    "any": "Любое время / Bilo kada / Any time",
    "ready": "Материалы есть",
    "provider_buys": "Покупает исполнитель",
    "gift_buy_deliver": "Купить и вручить",
    "gift_collect_deliver": "Забрать готовый заказ и вручить",
    "gift_help_choose": "Помочь выбрать и вручить",
    "gift_delivery_only": "Только доставить",
    "unknown": "Неизвестно",
    "not_needed": "Не требуется",
    "cash": "Наличные",
    "transfer": "Перевод",
    "both": "Наличные или перевод",
    "later": "По договорённости",
    "crypto": "USDT",
    "fixed": "Фиксированная цена",
    "from": "Цена от",
    "hourly": "Почасовая",
    "inspection": "Нужен осмотр",
    "per_session": "За консультацию",
    "yes": "Входят",
    "no": "Не входят",
    "separate_purchase": "Цветы или подарок оплачиваются отдельно",
}

CATEGORY_LABELS = {
    "passenger_transport": "🚗 Трансфер и перевозка людей",
    "housing_help": "🏠 Помощь с жильём",
    "consultation": "💬 Консультация специалиста",
    "flowers_gifts": "💐 Цветы и сюрпризы",
    "minor_repair": "🔧 Мелкий ремонт",
    "technology": "💻 Техника, велосипеды и самокаты",
    "furniture": "🪑 Мебель и установка",
    "moving": "📦 Переезд и груз",
    "cleaning": "🧹 Уборка",
    "errands": "🛒 Доставка и поручения",
    "garden": "🌿 Дом и участок",
    "inspection": "📸 Фото и проверка объекта",
    "unknown": "❓ Категория не определена",
    "other": "🧑‍🔧 Другой специалист",
}

PARKING_STATUS_LABELS = {
    "awaiting_quote": "ожидает расчёт",
    "quoted": "рассчитана",
    "payment_review": "проверка оплаты",
    "paid": "оплачена, ждёт SMS",
    "active": "активна",
    "expired": "завершена",
    "refund_required": "нужен возврат",
    "refunded": "возврат выполнен",
    "cancelled": "отменена",
}

TOW_CHECK_STATUS_LABELS = {
    "pending": "проверяется",
    "awaiting_client": "ждёт уточнение клиента",
    "confirmed_towed": "официальная эвакуация подтверждена",
    "not_confirmed": "эвакуация не подтверждена",
    "cancelled": "проверка отменена",
}


def parking_client_preview(
    data: dict[str, Any], service_fee_cents: int, language: str = "ru"
) -> str:
    extension = data.get("parent_request_id") is not None
    labels = {
        "ru": {
            "title": "Продление парковки" if extension else "Проверьте запрос парковки",
            "car": "Автомобиль",
            "time": "Время",
            "hours": "ч.",
            "sign": "Знак: фотография добавлена",
            "fee": "Сервис VEZDO",
            "note": (
                "Официальную стоимость и ограничение зоны проверит администратор. "
                "До отдельного сообщения об активации парковка не считается оплаченной."
            ),
        },
        "me": {
            "title": "Produženje parkinga" if extension else "Provjerite zahtjev za parking",
            "car": "Vozilo",
            "time": "Vrijeme",
            "hours": "h",
            "sign": "Znak: fotografija je dodata",
            "fee": "VEZDO usluga",
            "note": (
                "Administrator provjerava zvaničnu cijenu i ograničenje zone. "
                "Parking nije plaćen dok ne dobijete posebnu potvrdu aktivacije."
            ),
        },
        "en": {
            "title": "Parking extension" if extension else "Review parking request",
            "car": "Vehicle",
            "time": "Time",
            "hours": "h",
            "sign": "Sign: photo added",
            "fee": "VEZDO service",
            "note": (
                "An administrator will verify the official price and zone limit. "
                "Parking is not paid until you receive a separate activation message."
            ),
        },
    }.get(language, {})
    return (
        f"<b>{labels['title']}</b>\n\n"
        f"{labels['car']}: <code>{escape(data.get('plate_number', '—'))}</code>\n"
        f"{labels['time']}: {int(data.get('hours', 0))} {labels['hours']}\n"
        f"{labels['sign']}\n"
        f"{labels['fee']}: {format_eur(service_fee_cents)}\n\n"
        f"{labels['note']}"
    )


def parking_admin_card(request: ParkingRequest, client_name: str | None = None) -> str:
    extension = f"\nПродление заявки: PK-{request.parent_request_id:06d}" if request.parent_request_id else ""
    return (
        f"🅿️ <b>{escape(request.public_id or str(request.id))}</b>{extension}\n\n"
        f"Клиент: {escape(client_name or str(request.client_id))}\n"
        f"Автомобиль: <code>{escape(request.plate_number)}</code>\n"
        f"Запрошено: {request.hours} ч.\n"
        f"Статус: {escape(PARKING_STATUS_LABELS.get(request.status, request.status))}\n"
        f"Официальная парковка: {format_eur(request.official_cost_cents)}\n"
        f"Сервис VEZDO: {format_eur(request.service_fee_cents)}\n"
        f"Итого: {format_eur(request.total_cents)}\n"
        f"Оплата: {escape(request.payment_method or '—')}"
    )


def parking_quote_card(request: ParkingRequest, language: str = "ru") -> str:
    labels = {
        "ru": (
            "Расчёт парковки",
            "Автомобиль",
            "Период",
            "ч.",
            "Официальная стоимость",
            "Сервис VEZDO",
            "Итого",
            "Сервисный сбор в пилоте: 0 €.",
            "После оплаты дождитесь отдельного подтверждения SMS. До него парковка не активна.",
        ),
        "me": (
            "Obračun parkinga",
            "Vozilo",
            "Period",
            "h",
            "Zvanična cijena",
            "VEZDO usluga",
            "Ukupno",
            "Naknada VEZDO u pilotu: 0 €.",
            "Poslije uplate sačekajte posebnu SMS potvrdu. Do tada parking nije aktivan.",
        ),
        "en": (
            "Parking quote",
            "Vehicle",
            "Period",
            "h",
            "Official parking cost",
            "VEZDO service",
            "Total",
            "VEZDO pilot service fee: €0.",
            "After payment, wait for a separate SMS confirmation. Parking is not active before it.",
        ),
    }.get(language, ())
    pilot_note = (
        f"\n🧪 {labels[7]}"
        if request.service_fee_cents == 0
        else ""
    )
    return (
        f"<b>{labels[0]} {escape(request.public_id or str(request.id))}</b>\n\n"
        f"{labels[1]}: <code>{escape(request.plate_number)}</code>\n"
        f"{labels[2]}: {request.hours} {labels[3]}\n"
        f"{labels[4]}: {format_eur(request.official_cost_cents)}\n"
        f"{labels[5]}: {format_eur(request.service_fee_cents)}\n"
        f"<b>{labels[6]}: {format_eur(request.total_cents)}</b>{pilot_note}\n\n"
        f"{labels[8]}"
    )


def parking_active_card(
    request: ParkingRequest, expires_local: str, language: str = "ru"
) -> str:
    default_confirmation = {
        "ru": "получено администратором",
        "me": "primio administrator",
        "en": "received by administrator",
    }.get(language, "получено администратором")
    confirmation = escape(request.official_confirmation or default_confirmation)
    labels = {
        "ru": (
            "Парковка активирована",
            "Автомобиль",
            "Действует до",
            "Официальное подтверждение",
            "Сохраните это сообщение. Если автомобиль остаётся на месте, запросите продление заранее.",
        ),
        "me": (
            "Parking je aktiviran",
            "Vozilo",
            "Važi do",
            "Zvanična potvrda",
            "Sačuvajte ovu poruku. Ako vozilo ostaje, zatražite produženje unaprijed.",
        ),
        "en": (
            "Parking activated",
            "Vehicle",
            "Valid until",
            "Official confirmation",
            "Save this message. If the vehicle is staying, request an extension early.",
        ),
    }.get(language, ())
    return (
        f"✅ <b>{labels[0]} — {escape(request.public_id or str(request.id))}</b>\n\n"
        f"{labels[1]}: <code>{escape(request.plate_number)}</code>\n"
        f"{labels[2]}: <b>{escape(expires_local)}</b>\n"
        f"{labels[3]}: {confirmation}\n\n"
        f"{labels[4]}"
    )


def tow_check_preview(data: dict[str, Any], language: str = "ru") -> str:
    labels = {
        "ru": (
            "Проверьте запрос",
            "Госномер",
            "Автомобиль",
            "Где был оставлен",
            "Когда видели последний раз",
            "VEZDO бесплатно проверит только официальную эвакуацию в Будве/Бечичах. "
            "Это не розыск автомобиля. Если есть признаки угона, не ждите ответа и звоните 122.",
        ),
        "me": (
            "Provjerite zahtjev",
            "Registarska oznaka",
            "Vozilo",
            "Gdje je ostavljeno",
            "Kada je posljednji put viđeno",
            "VEZDO besplatno provjerava samo zvanično uklanjanje vozila u Budvi/Bečićima. "
            "Ovo nije potraga za vozilom. Ako sumnjate na krađu, ne čekajte odgovor i pozovite 122.",
        ),
        "en": (
            "Review request",
            "Plate",
            "Vehicle",
            "Where it was left",
            "Last seen",
            "VEZDO checks official towing in Budva/Bečići free of charge. This is not a vehicle "
            "search. If theft is possible, do not wait for us—call 122.",
        ),
    }.get(language, ())
    return (
        f"🚙 <b>{labels[0]}</b>\n\n"
        f"{labels[1]}: <code>{escape(data.get('plate_number', '—'))}</code>\n"
        f"{labels[2]}: {escape(data.get('vehicle_description') or '—')}\n"
        f"{labels[3]}: {escape(data.get('last_seen_location', '—'))}\n"
        f"{labels[4]}: {escape(data.get('last_seen_at_text', '—'))}\n\n"
        f"⚠️ {labels[5]}"
    )


def tow_check_admin_card(
    request: TowCheckRequest,
    client_name: str | None = None,
    client_language: str | None = None,
) -> str:
    clarification = ""
    if request.clarification_question:
        clarification = f"\nВопрос: {escape(request.clarification_question)}"
    if request.clarification_answer:
        clarification += f"\nОтвет клиента: {escape(request.clarification_answer)}"
    return (
        f"🚙 <b>{escape(request.public_id or str(request.id))}</b> — бесплатная проверка эвакуации\n\n"
        f"Клиент: {escape(client_name or str(request.client_id))}\n"
        f"Язык клиента: {escape(client_language or '—')}\n"
        f"Госномер: <code>{escape(request.plate_number)}</code>\n"
        f"Автомобиль: {escape(request.vehicle_description or 'не указан')}\n"
        f"Последнее место: {escape(request.last_seen_location)}\n"
        f"Последний раз видели: {escape(request.last_seen_at_text)}\n"
        f"Статус: {escape(TOW_CHECK_STATUS_LABELS.get(request.status, request.status))}"
        f"{clarification}"
    )


def tow_check_found_card(request: TowCheckRequest, language: str = "ru") -> str:
    labels = {
        "ru": (
            "Официальная эвакуация подтверждена",
            "Госномер",
            "Где находится автомобиль",
            "Контакт официальной службы",
            "Что делать",
            "Перед поездкой свяжитесь с официальной службой и уточните часы работы, документы "
            "и действующую сумму. VEZDO не является эвакуатором, не назначает штраф и не принимает оплату за выдачу автомобиля.",
        ),
        "me": (
            "Zvanično uklanjanje vozila je potvrđeno",
            "Registarska oznaka",
            "Gdje se vozilo nalazi",
            "Kontakt zvanične službe",
            "Šta dalje",
            "Prije polaska pozovite zvaničnu službu i provjerite radno vrijeme, potrebna dokumenta "
            "i važeći iznos. VEZDO nije pauk služba, ne određuje kaznu i ne naplaćuje preuzimanje vozila.",
        ),
        "en": (
            "Official towing confirmed",
            "Plate",
            "Vehicle location",
            "Official service contact",
            "What to do",
            "Before travelling, contact the official service to confirm opening hours, required "
            "documents and the current amount. VEZDO is not the tow operator, does not issue fines "
            "and does not collect vehicle-release payments.",
        ),
    }.get(language, ())
    return (
        f"✅ <b>{labels[0]} — {escape(request.public_id or str(request.id))}</b>\n\n"
        f"{labels[1]}: <code>{escape(request.plate_number)}</code>\n"
        f"{labels[2]}: {escape(request.result_location or '—')}\n"
        f"{labels[3]}: {escape(request.result_phone or '—')}\n"
        f"{labels[4]}: {escape(request.result_instructions or '—')}\n\n"
        f"⚠️ {labels[5]}"
    )


def client_preview(data: dict[str, Any], category_name: str) -> str:
    budget = (
        format_eur(data.get("budget_cents"))
        if data.get("budget_cents") is not None
        else data.get("budget_note", "—")
    )
    media_count = len(data.get("media", []))
    is_gift = data.get("category") == "flowers_gifts"
    budget_label = "Бюджет услуги" if is_gift else "Бюджет"
    materials_label = "Сценарий сюрприза" if is_gift else "Материалы"
    return (
        "<b>Проверьте заявку</b>\n\n"
        f"Категория: {escape(category_name)}\n"
        f"Задача: {escape(data.get('description', '—'))}\n"
        f"Район: {escape(data.get('area', '—'))}\n"
        f"Дата: {escape(CODE_LABELS.get(data.get('desired_date'), data.get('desired_date', '—')))}\n"
        f"Время: {escape(CODE_LABELS.get(data.get('time_slot'), data.get('time_slot', '—')))}\n"
        f"{budget_label}: {escape(str(budget))}\n"
        f"{materials_label}: {escape(CODE_LABELS.get(data.get('materials'), data.get('materials', '—')))}\n"
        f"Оплата: {escape(CODE_LABELS.get(data.get('payment_method'), data.get('payment_method', '—')))}\n"
        f"Файлов: {media_count}"
    )


def provider_preview(data: dict[str, Any], category_names: dict[str, str]) -> str:
    categories = ", ".join(category_names.get(code, code) for code in data.get("categories", []))
    payments = ", ".join(CODE_LABELS.get(code, code) for code in data.get("payment_methods", []))
    return (
        "<b>Проверьте анкету исполнителя</b>\n\n"
        f"Имя: {escape(data.get('full_name', '—'))}\n"
        f"Телефон: {escape(data.get('phone', '—'))}\n"
        f"Категории: {escape(categories or '—')}\n"
        f"Опыт: {escape(data.get('experience', '—'))}\n"
        f"Оплата: {escape(payments or '—')}\n"
        f"Проверка: {escape(data.get('verification_method', '—'))}"
    )


def admin_order_card(order: Order, client_name: str | None = None) -> str:
    is_gift = order.category == "flowers_gifts"
    budget_label = "Бюджет услуги" if is_gift else "Бюджет"
    materials_label = "Сценарий сюрприза" if is_gift else "Материалы"
    return (
        f"🆕 <b>{escape(order.public_id or str(order.id))}</b>\n\n"
        f"Клиент: {escape(client_name or str(order.client_id))}\n"
        f"Категория: {escape(CATEGORY_LABELS.get(order.category, order.category))}\n"
        f"Задача: {escape(order.description)}\n"
        f"Район: {escape(order.area)}\n"
        f"Дата: {escape(CODE_LABELS.get(order.desired_date, order.desired_date or '—'))}\n"
        f"Время: {escape(CODE_LABELS.get(order.time_slot, order.time_slot or '—'))}\n"
        f"{budget_label}: {format_eur(order.budget_cents) if order.budget_cents is not None else escape(order.budget_note or '—')}\n"
        f"{materials_label}: {escape(CODE_LABELS.get(order.materials, order.materials or '—'))}\n"
        f"Оплата: {escape(CODE_LABELS.get(order.payment_method, order.payment_method or '—'))}"
    )


def provider_channel_card(order: Order) -> str:
    budget_label = "Стоимость услуги" if order.category == "flowers_gifts" else "Бюджет"
    return (
        f"🆕 <b>{escape(order.public_id or str(order.id))}</b>\n\n"
        f"{escape(CATEGORY_LABELS.get(order.category, order.category))}\n"
        f"📍 {escape(order.area)}\n"
        f"🧰 {escape(order.description)}\n"
        f"📅 {escape(CODE_LABELS.get(order.desired_date, order.desired_date or '—'))}, "
        f"{escape(CODE_LABELS.get(order.time_slot, order.time_slot or '—'))}\n"
        f"💶 {budget_label}: {format_eur(order.budget_cents) if order.budget_cents is not None else escape(order.budget_note or 'нужна оценка')}\n"
        f"💵 Оплата: {escape(CODE_LABELS.get(order.payment_method, order.payment_method or '—'))}\n\n"
        "Контактные данные скрыты."
    )


def admin_provider_card(provider: ProviderProfile) -> str:
    transport_status = ""
    if "passenger_transport" in provider.categories:
        if provider.transport_documents_verified_at:
            transport_status = "\n🚗 Документы перевозчика: ✅ проверены"
        else:
            transport_status = (
                "\n🚗 Документы перевозчика: ⚠️ не проверены\n"
                "До активации проверьте лицензию/разрешение перевозчика, документы автомобиля, "
                "водительское удостоверение и страхование пассажиров."
            )
    qualification_warning = ""
    if "consultation" in provider.categories:
        qualification_warning = (
            "\n💬 Консультации: проверьте опыт. Если заявлена регулируемая профессия, "
            "до активации проверьте профильное образование, лицензию или членство в палате."
        )
    gift_warning = ""
    if "flowers_gifts" in provider.categories:
        gift_warning = (
            "\n💐 Сюрпризы: исполнитель не покупает товар за свои деньги, показывает чек "
            "и прекращает вручение при отказе получателя."
        )
    return (
        f"🧰 <b>Новая анкета исполнителя #{provider.id}</b>\n\n"
        f"Имя: {escape(provider.full_name or '—')}\n"
        f"Категории: {escape(', '.join(CATEGORY_LABELS.get(code, code) for code in provider.categories) or '—')}\n"
        f"Опыт: {escape(provider.experience or '—')}\n"
        f"Оплата: {escape(', '.join(provider.payment_methods) or '—')}\n"
        f"Проверка личности: {escape(provider.verification_method or '—')}"
        f"{transport_status}"
        f"{qualification_warning}"
        f"{gift_warning}"
    )


def offer_preview(data: dict[str, Any]) -> str:
    return (
        "<b>Проверьте предложение</b>\n\n"
        f"Тип цены: {escape(CODE_LABELS.get(data.get('price_type'), data.get('price_type', '—')))}\n"
        f"Сумма: {format_eur(data.get('amount_cents'))}\n"
        f"Когда сможете: {escape(data.get('available_time', '—'))}\n"
        f"Материалы: {escape(CODE_LABELS.get(data.get('materials_included'), data.get('materials_included', '—')))}\n"
        f"Комментарий: {escape(data.get('comment') or '—')}"
    )


def admin_offer_card(offer: Offer, order: Order, provider: ProviderProfile) -> str:
    amount_label = "Стоимость услуги" if order.category == "flowers_gifts" else "Сумма"
    return (
        f"✋ <b>Отклик на {escape(order.public_id or str(order.id))}</b>\n\n"
        f"Исполнитель: {escape(provider.full_name or str(provider.id))}\n"
        f"Тип цены: {escape(CODE_LABELS.get(offer.price_type, offer.price_type))}\n"
        f"{amount_label}: {format_eur(offer.amount_cents)}\n"
        f"Когда: {escape(offer.available_time)}\n"
        f"Материалы: {escape(CODE_LABELS.get(offer.materials_included, offer.materials_included))}\n"
        f"Комментарий: {escape(offer.comment or '—')}"
    )


def client_offer_card(offer: Offer, provider: ProviderProfile, order: Order) -> str:
    rating = "Новый исполнитель"
    if provider.rating_count:
        rating = f"{provider.rating_sum / provider.rating_count:.1f} из 5"
    return (
        f"👤 <b>{escape(provider.full_name or 'Исполнитель')}</b>\n"
        "✅ Личность проверена\n"
        f"⭐ {rating}\n"
        f"Выполнено заказов: {provider.completed_orders}\n\n"
        f"{'Стоимость услуги' if order.category == 'flowers_gifts' else 'Цена'}: "
        f"{escape(CODE_LABELS.get(offer.price_type, offer.price_type))} — {format_eur(offer.amount_cents)}\n"
        f"Может приехать: {escape(offer.available_time)}\n"
        f"Материалы: {escape(CODE_LABELS.get(offer.materials_included, offer.materials_included))}\n"
        f"Комментарий: {escape(offer.comment or '—')}"
    )

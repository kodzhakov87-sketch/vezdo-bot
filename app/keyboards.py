from __future__ import annotations

from collections.abc import Iterable, Mapping

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.i18n import button


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang:ru"),
                InlineKeyboardButton(text="🇲🇪 Crnogorski", callback_data="lang:me"),
            ],
            [InlineKeyboardButton(text="🇬🇧 English", callback_data="lang:en")],
        ]
    )


def consent_keyboard(language: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=button(language, "continue"), callback_data="consent:accept"
                )
            ]
        ]
    )


def main_keyboard(language: str) -> InlineKeyboardMarkup:
    rows = [
        [({"ru": "🏡 Недвижимость", "en": "🏡 Real estate", "me": "🏡 Nekretnine"}[language], "menu:estate")],
        [(button(language, "need_help"), "menu:client")],
        [(button(language, "parking"), "menu:parking")],
        [(button(language, "tow_check"), "menu:tow_check")],
        [(button(language, "services"), "menu:services")],
        [(button(language, "be_provider"), "menu:provider")],
        [
            (button(language, "my_orders"), "menu:orders"),
            (button(language, "profile"), "menu:profile"),
        ],
        [
            (button(language, "safety"), "menu:safety"),
            (button(language, "support"), "menu:support"),
        ],
    ]
    return _inline(rows)


def flow_cancel_keyboard(language: str) -> InlineKeyboardMarkup:
    main_menu = {
        "ru": "⬅️ Главное меню",
        "me": "⬅️ Glavni meni",
        "en": "⬅️ Main menu",
    }[language]
    return _inline([[(main_menu, "flow:cancel")]])


def category_keyboard(
    names: Mapping[str, str],
    language: str,
    *,
    prefix: str = "client_cat",
    selected: Iterable[str] = (),
) -> InlineKeyboardMarkup:
    selected_set = set(selected)
    builder = InlineKeyboardBuilder()
    for code, name in names.items():
        mark = "✅ " if code in selected_set else ""
        builder.button(text=f"{mark}{name}", callback_data=f"{prefix}:{code}")
    builder.adjust(1)
    builder.row(
        InlineKeyboardButton(
            text={
                "ru": "⬅️ Главное меню",
                "me": "⬅️ Glavni meni",
                "en": "⬅️ Main menu",
            }[language],
            callback_data="flow:cancel",
        )
    )
    return builder.as_markup()


def provider_categories_keyboard(
    names: Mapping[str, str], language: str, selected: Iterable[str]
) -> InlineKeyboardMarkup:
    selected_set = set(selected)
    builder = InlineKeyboardBuilder()
    for code, name in names.items():
        mark = "✅ " if code in selected_set else ""
        builder.button(text=f"{mark}{name}", callback_data=f"provider_cat:{code}")
    builder.adjust(1)
    builder.row(
        InlineKeyboardButton(text=button(language, "done"), callback_data="provider_cat:done")
    )
    return builder.as_markup()


def service_catalog_keyboard(language: str) -> InlineKeyboardMarkup:
    back = {"ru": "⬅️ Главное меню", "me": "⬅️ Glavni meni", "en": "⬅️ Main menu"}[language]
    return _inline(
        [
            [(button(language, "need_help"), "menu:client")],
            [(button(language, "parking"), "menu:parking")],
            [(button(language, "tow_check"), "menu:tow_check")],
            [(back, "menu:main")],
        ]
    )


def tow_check_entry_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("🚙 Начать бесплатную проверку", "⬅️ Главное меню"),
        "me": ("🚙 Pokreni besplatnu provjeru", "⬅️ Glavni meni"),
        "en": ("🚙 Start free check", "⬅️ Main menu"),
    }[language]
    return _inline(
        [[(labels[0], "tow_check:start")], [(labels[1], "menu:main")]]
    )


def tow_check_vehicle_keyboard(language: str) -> InlineKeyboardMarkup:
    return _inline(
        [
            [(button(language, "skip"), "tow_check:vehicle_skip")],
            [(button(language, "cancel"), "flow:cancel")],
        ]
    )


def tow_check_preview_keyboard(language: str) -> InlineKeyboardMarkup:
    submit = {
        "ru": "✅ Отправить на проверку",
        "me": "✅ Pošalji na provjeru",
        "en": "✅ Send for checking",
    }[language]
    return _inline(
        [
            [(submit, "tow_check:submit")],
            [
                (button(language, "edit"), "tow_check:restart"),
                (button(language, "cancel"), "flow:cancel"),
            ],
        ]
    )


def admin_tow_check_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [("✅ Эвакуация подтверждена", f"adm_tow_found:{request_id}")],
            [("🔎 Эвакуация не подтверждена", f"adm_tow_not_found:{request_id}")],
            [("❓ Уточнить у клиента", f"adm_tow_clarify:{request_id}")],
            [("🚫 Отменить проверку", f"adm_tow_cancel:{request_id}")],
        ]
    )


def tow_check_clarification_keyboard(request_id: int, language: str) -> InlineKeyboardMarkup:
    label = {
        "ru": "✍️ Ответить",
        "me": "✍️ Odgovori",
        "en": "✍️ Reply",
    }[language]
    return _inline([[(label, f"tow_check_reply:{request_id}")]])


def parking_entry_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("📱 Оплатить самостоятельно", "🅿️ VEZDO оплатит за меня", "⬅️ Главное меню"),
        "me": ("📱 Plati samostalno", "🅿️ VEZDO plaća za mene", "⬅️ Glavni meni"),
        "en": ("📱 Pay myself", "🅿️ VEZDO pays for me", "⬅️ Main menu"),
    }[language]
    return _inline(
        [
            [(labels[0], "parking:self")],
            [(labels[1], "parking:assist")],
            [(labels[2], "menu:main")],
        ]
    )


def parking_self_pay_keyboard(
    language: str, *, android_url: str, ios_url: str
) -> InlineKeyboardMarkup:
    back = {"ru": "⬅️ Назад", "me": "⬅️ Nazad", "en": "⬅️ Back"}[language]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Android / Google Play", url=android_url),
                InlineKeyboardButton(text="iPhone / App Store", url=ios_url),
            ],
            [InlineKeyboardButton(text=back, callback_data="menu:parking")],
        ]
    )


def parking_hours_keyboard(language: str) -> InlineKeyboardMarkup:
    other = {"ru": "Другое", "me": "Drugo", "en": "Other"}[language]
    return _inline(
        [
            [
                ("1 час / sat / hour", "parking_hours:1"),
                ("2", "parking_hours:2"),
                ("3", "parking_hours:3"),
                ("4", "parking_hours:4"),
            ],
            [(other, "parking_hours:custom")],
            [(button(language, "cancel"), "flow:cancel")],
        ]
    )


def parking_preview_keyboard(language: str) -> InlineKeyboardMarkup:
    submit = {
        "ru": "✅ Отправить на проверку",
        "me": "✅ Pošalji na provjeru",
        "en": "✅ Send for review",
    }[language]
    return _inline(
        [
            [(submit, "parking:submit")],
            [
                (button(language, "edit"), "parking:restart"),
                (button(language, "cancel"), "flow:cancel"),
            ],
        ]
    )


def parking_quote_keyboard(request_id: int, language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("💳 Перейти к оплате", "❌ Отменить"),
        "me": ("💳 Pređi na plaćanje", "❌ Otkaži"),
        "en": ("💳 Continue to payment", "❌ Cancel"),
    }[language]
    return _inline(
        [
            [(labels[0], f"parking_pay_start:{request_id}")],
            [(labels[1], f"parking_cancel:{request_id}")],
        ]
    )


def parking_payment_method_keyboard(request_id: int, language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("🏦 Счёт Черногории", "🇷🇺 Российская карта", "🪙 USDT", "Другой безнал"),
        "me": ("🏦 Račun u Crnoj Gori", "🇷🇺 Ruska kartica", "🪙 USDT", "Drugo bezgotovinski"),
        "en": ("🏦 Montenegro account", "🇷🇺 Russian card", "🪙 USDT", "Other cashless"),
    }[language]
    codes = ("bank_me", "russian_card", "usdt", "other")
    return _inline(
        [
            [(label, f"parking_payment:{request_id}:{code}")]
            for label, code in zip(labels, codes, strict=True)
        ]
    )


def parking_active_keyboard(request_id: int, language: str) -> InlineKeyboardMarkup:
    extend = {
        "ru": "⏱ Продлить парковку",
        "me": "⏱ Produži parking",
        "en": "⏱ Extend parking",
    }[language]
    return _inline([[(extend, f"parking_extend:{request_id}")]])


def admin_parking_quote_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [("💶 Указать официальную стоимость", f"adm_parking_quote:{request_id}")],
            [("🚫 Отклонить", f"adm_parking_cancel:{request_id}")],
        ]
    )


def admin_parking_payment_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [
                ("✅ Оплата получена", f"adm_parking_payment_ok:{request_id}"),
                ("🚫 Не подтверждена", f"adm_parking_payment_reject:{request_id}"),
            ]
        ]
    )


def admin_parking_details_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [[("✉️ Отправить точные реквизиты", f"adm_parking_details:{request_id}")]]
    )


def admin_parking_activation_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [("✅ SMS подтверждено", f"adm_parking_activate:{request_id}")],
            [("⚠️ SMS не сработало", f"adm_parking_fail:{request_id}")],
        ]
    )


def admin_parking_refund_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return _inline([[("✅ Возврат выполнен", f"adm_parking_refund:{request_id}")]])


def media_keyboard(language: str) -> InlineKeyboardMarkup:
    return _inline(
        [
            [(button(language, "done"), "client:media_done")],
            [(button(language, "cancel"), "flow:cancel")],
        ]
    )


def area_keyboard(
    language: str, *, online: bool = False, transport: bool = False
) -> InlineKeyboardMarkup:
    other = {
        "ru": "Другой район или маршрут",
        "me": "Drugo naselje ili relacija",
        "en": "Other area or route",
    }[language]
    rows = [[("Будва / Budva", "client_area:Budva"), ("Бечичи / Bečići", "client_area:Becici")]]
    if transport:
        rows.append(
            [
                ("✈️ Аэропорт Тиват", "client_area:Tivat Airport"),
                ("✈️ Аэропорт Подгорица", "client_area:Podgorica Airport"),
            ]
        )
    if online:
        rows.append([("💻 Онлайн / Online", "client_area:Online")])
    rows.append([(other, "client_area:custom")])
    return _inline(rows)


def date_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("Сегодня", "Завтра", "На этой неделе", "Время не важно"),
        "me": ("Danas", "Sjutra", "Ove sedmice", "Vrijeme nije važno"),
        "en": ("Today", "Tomorrow", "This week", "Flexible"),
    }[language]
    codes = ("today", "tomorrow", "week", "flexible")
    return _inline([list(zip(labels, [f"client_date:{code}" for code in codes], strict=True))])


def time_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("Утро 08–12", "День 12–17", "Вечер 17–21", "Любое время"),
        "me": ("Jutro 08–12", "Dan 12–17", "Veče 17–21", "Bilo kada"),
        "en": ("Morning 08–12", "Day 12–17", "Evening 17–21", "Any time"),
    }[language]
    codes = ("morning", "day", "evening", "any")
    return _inline([list(zip(labels, [f"client_time:{code}" for code in codes], strict=True))])


def budget_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("Указать сумму", "Нужна оценка", "Пропустить"),
        "me": ("Unijeti iznos", "Potrebna procjena", "Preskoči"),
        "en": ("Enter amount", "Need an estimate", "Skip"),
    }[language]
    return _inline(
        [
            [(labels[0], "client_budget:amount")],
            [(labels[1], "client_budget:estimate"), (labels[2], "client_budget:skip")],
        ]
    )


def materials_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("Материалы есть", "Покупает исполнитель", "Не знаю", "Не требуется"),
        "me": ("Materijal imam", "Kupuje izvršilac", "Ne znam", "Nije potreban"),
        "en": ("Materials ready", "Provider buys", "Not sure", "Not needed"),
    }[language]
    codes = ("ready", "provider_buys", "unknown", "not_needed")
    return _inline([list(zip(labels, [f"client_materials:{code}" for code in codes], strict=True))])


def gift_purchase_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": (
            "💐 Купить и вручить",
            "🛍 Забрать заказ и вручить",
            "🎁 Помочь выбрать и вручить",
            "🚗 Только доставить",
        ),
        "me": (
            "💐 Kupiti i uručiti",
            "🛍 Preuzeti i uručiti",
            "🎁 Pomoći pri izboru i uručiti",
            "🚗 Samo dostaviti",
        ),
        "en": (
            "💐 Buy and hand-deliver",
            "🛍 Collect and hand-deliver",
            "🎁 Help choose and hand-deliver",
            "🚗 Delivery only",
        ),
    }[language]
    codes = (
        "gift_buy_deliver",
        "gift_collect_deliver",
        "gift_help_choose",
        "gift_delivery_only",
    )
    return _inline(
        [[(label, f"client_materials:{code}")] for label, code in zip(labels, codes, strict=True)]
    )


def payment_keyboard(language: str, *, prefix: str = "client_payment") -> InlineKeyboardMarkup:
    labels = {
        "ru": ("💶 Наличные", "🏦 Перевод", "Оба варианта", "Решим позже"),
        "me": ("💶 Gotovina", "🏦 Transfer", "Oba načina", "Dogovorićemo se"),
        "en": ("💶 Cash", "🏦 Bank transfer", "Either", "Decide later"),
    }[language]
    codes = ("cash", "transfer", "both", "later")
    return _inline([list(zip(labels, [f"{prefix}:{code}" for code in codes], strict=True))])


def gift_payment_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("🏦 Перевод", "🪙 USDT", "Согласовать другой безналичный способ"),
        "me": ("🏦 Transfer", "🪙 USDT", "Dogovoriti drugi bezgotovinski način"),
        "en": ("🏦 Bank transfer", "🪙 USDT", "Agree another cashless method"),
    }[language]
    codes = ("transfer", "crypto", "later")
    return _inline(
        [[(label, f"client_payment:{code}")] for label, code in zip(labels, codes, strict=True)]
    )


def provider_payment_keyboard(language: str, selected: Iterable[str]) -> InlineKeyboardMarkup:
    selected_set = set(selected)
    labels = {
        "ru": {"cash": "Наличные", "transfer": "Перевод", "crypto": "USDT"},
        "me": {"cash": "Gotovina", "transfer": "Transfer", "crypto": "USDT"},
        "en": {"cash": "Cash", "transfer": "Bank transfer", "crypto": "USDT"},
    }[language]
    rows: list[list[tuple[str, str]]] = []
    for code, label in labels.items():
        mark = "✅ " if code in selected_set else ""
        rows.append([(f"{mark}{label}", f"provider_payment:{code}")])
    rows.append([(button(language, "done"), "provider_payment:done")])
    return _inline(rows)


def contact_keyboard(language: str) -> ReplyKeyboardMarkup:
    share = {"ru": "📱 Поделиться номером", "me": "📱 Podijeli broj", "en": "📱 Share phone"}[
        language
    ]
    telegram = {"ru": "Связь только через Telegram", "me": "Samo Telegram", "en": "Telegram only"}[
        language
    ]
    cancel = button(language, "cancel")
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=share, request_contact=True)],
            [KeyboardButton(text=telegram)],
            [KeyboardButton(text=cancel)],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def preview_keyboard(language: str, *, provider: bool = False) -> InlineKeyboardMarkup:
    prefix = "provider" if provider else "client"
    submit_label = {
        "ru": "✅ Отправить анкету" if provider else button(language, "submit"),
        "me": "✅ Pošalji prijavu" if provider else button(language, "submit"),
        "en": "✅ Submit application" if provider else button(language, "submit"),
    }[language]
    return _inline(
        [
            [(submit_label, f"{prefix}:submit")],
            [
                (button(language, "edit"), f"{prefix}:restart"),
                (button(language, "cancel"), "flow:cancel"),
            ],
        ]
    )


def verification_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("Личная встреча", "Видеозвонок"),
        "me": ("Lični sastanak", "Video poziv"),
        "en": ("In-person meeting", "Video call"),
    }[language]
    return _inline(
        [[(labels[0], "provider_verify:in_person"), (labels[1], "provider_verify:video")]]
    )


def offer_price_keyboard(
    language: str, *, consultation: bool = False, gift: bool = False
) -> InlineKeyboardMarkup:
    if gift:
        label = {
            "ru": "Стоимость моей услуги",
            "me": "Cijena moje usluge",
            "en": "My service fee",
        }[language]
        return _inline([[(label, "offer_price:fixed")]])
    if consultation:
        labels = {
            "ru": ("За консультацию", "Фиксированная", "Почасовая"),
            "me": ("Po konsultaciji", "Fiksna", "Po satu"),
            "en": ("Per consultation", "Fixed", "Hourly"),
        }[language]
        codes = ("per_session", "fixed", "hourly")
        return _inline(
            [[(label, f"offer_price:{code}")] for label, code in zip(labels, codes, strict=True)]
        )
    labels = {
        "ru": ("Фиксированная", "Цена от", "Почасовая", "Нужен осмотр"),
        "me": ("Fiksna", "Cijena od", "Po satu", "Potreban pregled"),
        "en": ("Fixed", "Starting from", "Hourly", "Inspection needed"),
    }[language]
    codes = ("fixed", "from", "hourly", "inspection")
    options = list(zip(labels, [f"offer_price:{code}" for code in codes], strict=True))
    return _inline([options[:2], options[2:]])


def offer_materials_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("Входят", "Не входят", "Не знаю"),
        "me": ("Uključeni", "Nisu uključeni", "Ne znam"),
        "en": ("Included", "Not included", "Not sure"),
    }[language]
    codes = ("yes", "no", "unknown")
    return _inline([list(zip(labels, [f"offer_materials:{code}" for code in codes], strict=True))])


def offer_preview_keyboard(language: str) -> InlineKeyboardMarkup:
    submit = {"ru": "✅ Отправить предложение", "me": "✅ Pošalji ponudu", "en": "✅ Submit offer"}[
        language
    ]
    return _inline(
        [
            [(submit, "offer:submit")],
            [
                (button(language, "edit"), "offer:restart"),
                (button(language, "cancel"), "flow:cancel"),
            ],
        ]
    )


def request_address_keyboard(order_id: int, language: str) -> InlineKeyboardMarkup:
    label = {
        "ru": "📍 Указать точный адрес",
        "me": "📍 Unesi tačnu adresu",
        "en": "📍 Enter exact address",
    }[language]
    return _inline([[(label, f"client_address_start:{order_id}")]])


def admin_order_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [
                ("✅ Одобрить", f"adm_order_open:{order_id}"),
                ("❓ Уточнить", f"adm_order_info:{order_id}"),
            ],
            [("🚫 Отклонить", f"adm_order_reject:{order_id}")],
        ]
    )


def provider_channel_order_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return _inline([[("✋ Откликнуться", f"offer_start:{order_id}")]])


def admin_provider_keyboard(
    provider_id: int,
    *,
    requires_transport_check: bool = False,
    transport_verified: bool = False,
) -> InlineKeyboardMarkup:
    rows: list[list[tuple[str, str]]] = []
    if requires_transport_check and not transport_verified:
        rows.append(
            [("📄 Подтвердить документы перевозчика", f"adm_transport_verify:{provider_id}")]
        )
    rows.extend(
        [
            [
                ("✅ Проверен", f"adm_provider_approve:{provider_id}"),
                ("❓ Дополнить", f"adm_provider_info:{provider_id}"),
            ],
            [("🚫 Отклонить", f"adm_provider_reject:{provider_id}")],
        ]
    )
    return _inline(rows)


def admin_offer_keyboard(offer_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [
                ("📨 Показать клиенту", f"adm_offer_present:{offer_id}"),
                ("🚫 Отклонить", f"adm_offer_reject:{offer_id}"),
            ]
        ]
    )


def client_offer_keyboard(offer_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [
                ("✅ Выбрать исполнителя", f"client_offer_select:{offer_id}"),
                ("💬 Задать вопрос", f"client_offer_question:{offer_id}"),
            ]
        ]
    )


def admin_match_keyboard(offer_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [
                ("✅ Подтвердить назначение", f"adm_match_approve:{offer_id}"),
                ("🚫 Отклонить", f"adm_match_reject:{offer_id}"),
            ]
        ]
    )


def provider_order_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [("🔨 Начал работу", f"provider_order_start:{order_id}")],
            [
                ("✅ Работа завершена", f"provider_order_finish:{order_id}"),
                ("⚠️ Проблема", f"provider_order_problem:{order_id}"),
            ],
        ]
    )


def provider_dashboard_keyboard(language: str, *, has_debt: bool) -> InlineKeyboardMarkup:
    rows: list[list[tuple[str, str]]] = []
    if has_debt:
        label = {
            "ru": "💳 Сообщить об оплате комиссии",
            "me": "💳 Prijavi uplatu provizije",
            "en": "💳 Report commission payment",
        }[language]
        rows.append([(label, "commission:report")])
    rows.append([(button(language, "cancel"), "flow:cancel")])
    return _inline(rows)


def skip_keyboard(language: str, callback_data: str) -> InlineKeyboardMarkup:
    return _inline([[(button(language, "skip"), callback_data)]])


def commission_method_keyboard(language: str) -> InlineKeyboardMarkup:
    labels = {
        "ru": ("Банковский перевод", "USDT/криптовалюта", "Наличные администратору"),
        "me": ("Bankovni transfer", "USDT/kripto", "Gotovina administratoru"),
        "en": ("Bank transfer", "USDT/crypto", "Cash to administrator"),
    }[language]
    codes = ("bank", "crypto", "cash")
    return _inline(
        [list(zip(labels, [f"commission_method:{code}" for code in codes], strict=True))]
    )


def admin_commission_payment_keyboard(payment_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [
                ("✅ Подтвердить оплату", f"adm_commission_confirm:{payment_id}"),
                ("🚫 Отклонить", f"adm_commission_reject:{payment_id}"),
            ]
        ]
    )


def client_completion_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [
            [("✅ Всё выполнено", f"client_complete_confirm:{order_id}")],
            [
                ("✏️ Сумма отличается", f"client_complete_mismatch:{order_id}"),
                ("⚠️ Есть претензия", f"client_complete_dispute:{order_id}"),
            ],
        ]
    )


def _inline(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=text, callback_data=data) for text, data in row]
            for row in rows
        ]
    )

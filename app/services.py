from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from aiogram.types import User as TelegramUser
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.domain import (
    CommissionType,
    OfferStatus,
    OrderStatus,
    ParkingStatus,
    ProviderStatus,
    TowCheckStatus,
    calculate_commission,
    calculate_parking_total,
    provider_is_commission_blocked,
    validate_transition,
)
from app.models import (
    CommissionEntry,
    CommissionPayment,
    CompletionReport,
    Consent,
    Offer,
    Order,
    OrderEvent,
    OrderMedia,
    ParkingRequest,
    ProviderProfile,
    SyncOutbox,
    TowCheckRequest,
    User,
)


def now_utc() -> datetime:
    return datetime.now(UTC)


def parse_euro_amount(value: str) -> int:
    normalized = value.strip().replace("€", "").replace(" ", "").replace(",", ".")
    try:
        amount = Decimal(normalized)
    except InvalidOperation as error:
        raise ValueError("Invalid monetary amount") from error
    if not amount.is_finite() or amount < 0 or amount > Decimal("1000000"):
        raise ValueError("Amount is out of range")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def normalize_parking_plate(value: str) -> str:
    normalized = "".join(character for character in value.upper() if character.isalnum())
    if not 3 <= len(normalized) <= 16:
        raise ValueError("Invalid plate number")
    return normalized


def mask_parking_plate(value: str) -> str:
    normalized = normalize_parking_plate(value)
    visible = min(4, len(normalized))
    return f"{'*' * (len(normalized) - visible)}{normalized[-visible:]}"


def parse_parking_expiry(value: str, timezone_name: str) -> datetime:
    raw = value.strip()
    parsed: datetime | None = None
    for pattern in ("%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M"):
        try:
            parsed = datetime.strptime(raw, pattern)
            break
        except ValueError:
            continue
    if parsed is None:
        raise ValueError("Invalid parking expiry")
    return parsed.replace(tzinfo=ZoneInfo(timezone_name)).astimezone(UTC)


async def create_parking_request(
    session: AsyncSession,
    user: User,
    data: dict[str, Any],
    settings: Settings,
) -> ParkingRequest:
    parent_request_id = data.get("parent_request_id")
    request = ParkingRequest(
        client_id=user.id,
        parent_request_id=parent_request_id,
        city="Budva",
        sign_photo_file_id=data["sign_photo_file_id"],
        plate_number=normalize_parking_plate(data["plate_number"]),
        hours=int(data["hours"]),
        service_fee_cents=settings.parking_fee_cents(extension=parent_request_id is not None),
        status=ParkingStatus.AWAITING_QUOTE.value,
    )
    if not 1 <= request.hours <= settings.parking_max_hours:
        raise ValueError("Parking duration is out of range")
    session.add(request)
    await session.flush()
    request.public_id = f"PK-{request.id:06d}"
    await queue_sync(
        session,
        "parking",
        {
            "public_id": request.public_id,
            "status": request.status,
            "plate_number": mask_parking_plate(request.plate_number),
            "hours": request.hours,
            "official_cost_cents": None,
            "service_fee_cents": request.service_fee_cents,
            "total_cents": None,
            "payment_method": None,
            "created_at": request.created_at.isoformat(),
        },
    )
    await session.commit()
    return request


async def quote_parking_request(
    session: AsyncSession,
    request: ParkingRequest,
    official_cost_cents: int,
    admin_telegram_id: int,
) -> None:
    if request.status != ParkingStatus.AWAITING_QUOTE.value:
        raise ValueError("Parking request is not awaiting a quote")
    request.official_cost_cents = official_cost_cents
    request.total_cents = calculate_parking_total(
        official_cost_cents, request.service_fee_cents
    )
    request.status = ParkingStatus.QUOTED.value
    request.quoted_at = now_utc()
    request.quoted_by = admin_telegram_id
    await queue_parking_status(session, request)
    await session.commit()


async def queue_parking_status(session: AsyncSession, request: ParkingRequest) -> None:
    await queue_sync(
        session,
        "parking_status",
        {
            "public_id": request.public_id,
            "status": request.status,
            "official_cost_cents": request.official_cost_cents,
            "service_fee_cents": request.service_fee_cents,
            "total_cents": request.total_cents,
            "payment_method": request.payment_method,
            "expires_at": request.expires_at.isoformat() if request.expires_at else None,
            "updated_at": now_utc().isoformat(),
        },
    )


async def create_tow_check_request(
    session: AsyncSession,
    user: User,
    data: dict[str, Any],
) -> TowCheckRequest:
    request = TowCheckRequest(
        client_id=user.id,
        city="Budva",
        plate_number=normalize_parking_plate(data["plate_number"]),
        vehicle_description=data.get("vehicle_description"),
        last_seen_location=data["last_seen_location"].strip(),
        last_seen_at_text=data["last_seen_at_text"].strip(),
        status=TowCheckStatus.PENDING.value,
    )
    if not request.last_seen_location or not request.last_seen_at_text:
        raise ValueError("Last seen location and time are required")
    session.add(request)
    await session.flush()
    request.public_id = f"EV-{request.id:06d}"
    await queue_sync(
        session,
        "tow_check",
        {
            "public_id": request.public_id,
            "status": request.status,
            "city": request.city,
            "plate_number": mask_parking_plate(request.plate_number),
            "created_at": request.created_at.isoformat(),
        },
    )
    await session.commit()
    return request


async def queue_tow_check_status(
    session: AsyncSession, request: TowCheckRequest
) -> None:
    await queue_sync(
        session,
        "tow_check_status",
        {
            "public_id": request.public_id,
            "status": request.status,
            "checked_at": request.checked_at.isoformat() if request.checked_at else None,
            "updated_at": now_utc().isoformat(),
        },
    )


async def ensure_user(
    session: AsyncSession, telegram_user: TelegramUser, language: str | None = None
) -> User:
    user = await session.scalar(select(User).where(User.telegram_id == telegram_user.id))
    if user is None:
        user = User(
            telegram_id=telegram_user.id,
            username=telegram_user.username,
            first_name=telegram_user.first_name,
            last_name=telegram_user.last_name,
            language=language or telegram_user.language_code or "ru",
        )
        session.add(user)
        await session.flush()
    else:
        user.username = telegram_user.username
        user.first_name = telegram_user.first_name
        user.last_name = telegram_user.last_name
        user.last_active_at = now_utc()
        if language:
            user.language = language
    await session.commit()
    return user


async def accept_consent(session: AsyncSession, user: User, version: str = "1.0") -> None:
    existing = await session.scalar(
        select(Consent).where(
            Consent.user_id == user.id,
            Consent.document == "terms_privacy",
            Consent.version == version,
        )
    )
    if existing is None:
        session.add(
            Consent(
                user_id=user.id,
                document="terms_privacy",
                version=version,
                language=user.language,
            )
        )
        await session.commit()


async def create_order(session: AsyncSession, user: User, data: dict[str, Any]) -> Order:
    order = Order(
        client_id=user.id,
        country="ME",
        city="Budva",
        area=data["area"],
        category=data["category"],
        description=data["description"],
        desired_date=data.get("desired_date"),
        time_slot=data.get("time_slot"),
        budget_cents=data.get("budget_cents"),
        budget_note=data.get("budget_note"),
        materials=data.get("materials"),
        payment_method=data.get("payment_method"),
        contact_phone=data.get("contact_phone"),
        contact_via_telegram=data.get("contact_via_telegram", True),
        status=OrderStatus.MODERATION.value,
    )
    session.add(order)
    await session.flush()
    order.public_id = f"VZ-{order.id:06d}"
    for item in data.get("media", []):
        session.add(
            OrderMedia(
                order_id=order.id,
                uploader_id=user.id,
                media_type=item["type"],
                telegram_file_id=item["file_id"],
            )
        )
    session.add(
        OrderEvent(
            order_id=order.id,
            action="submitted",
            previous_status=OrderStatus.DRAFT.value,
            new_status=OrderStatus.MODERATION.value,
            actor_telegram_id=user.telegram_id,
        )
    )
    await queue_sync(
        session,
        "order",
        {
            "public_id": order.public_id,
            "status": order.status,
            "city": order.city,
            "area": order.area,
            "category": order.category,
            "client_id": user.id,
            "created_at": order.created_at.isoformat(),
        },
    )
    await session.commit()
    return order


async def transition_order(
    session: AsyncSession,
    order: Order,
    target: OrderStatus,
    *,
    action: str,
    actor_telegram_id: int | None,
    payload: dict[str, Any] | None = None,
) -> None:
    current = OrderStatus(order.status)
    validate_transition(current, target)
    order.status = target.value
    if target is OrderStatus.OPEN:
        order.published_at = now_utc()
    if target is OrderStatus.SCHEDULED:
        order.scheduled_at = now_utc()
    if target is OrderStatus.COMPLETED:
        order.completed_at = now_utc()
    session.add(
        OrderEvent(
            order_id=order.id,
            action=action,
            previous_status=current.value,
            new_status=target.value,
            actor_telegram_id=actor_telegram_id,
            payload=payload or {},
        )
    )
    await queue_sync(
        session,
        "order_status",
        {"public_id": order.public_id, "status": target.value, "updated_at": now_utc().isoformat()},
    )
    await session.commit()


async def submit_provider(
    session: AsyncSession, user: User, data: dict[str, Any]
) -> ProviderProfile:
    provider = await session.scalar(
        select(ProviderProfile).where(ProviderProfile.user_id == user.id)
    )
    if provider is None:
        provider = ProviderProfile(user_id=user.id)
        session.add(provider)
    provider.full_name = data["full_name"]
    provider.categories = data.get("categories", [])
    provider.languages = [user.language]
    provider.experience = data.get("experience")
    provider.payment_methods = data.get("payment_methods", [])
    provider.verification_method = data.get("verification_method")
    provider.areas = ["Budva", "Becici"]
    provider.status = ProviderStatus.PENDING.value
    user.phone = data.get("phone") or user.phone
    user.is_provider = True
    await session.flush()
    await queue_sync(
        session,
        "provider",
        {
            "provider_id": provider.id,
            "name": provider.full_name,
            "status": provider.status,
            "categories": provider.categories,
            "created_at": provider.created_at.isoformat(),
        },
    )
    await session.commit()
    return provider


async def set_provider_status(
    session: AsyncSession,
    provider: ProviderProfile,
    status: ProviderStatus,
    admin_telegram_id: int,
) -> None:
    provider.status = status.value
    if status is ProviderStatus.ACTIVE:
        provider.verified_at = now_utc()
        provider.verified_by = admin_telegram_id
    await queue_sync(
        session,
        "provider_status",
        {
            "provider_id": provider.id,
            "status": provider.status,
            "updated_at": now_utc().isoformat(),
        },
    )
    await session.commit()


async def create_offer(
    session: AsyncSession,
    provider: ProviderProfile,
    order: Order,
    data: dict[str, Any],
) -> Offer:
    existing = await session.scalar(
        select(Offer).where(Offer.order_id == order.id, Offer.provider_id == provider.id)
    )
    if existing is not None:
        if existing.status == OfferStatus.SELECTED.value:
            raise ValueError("A selected offer cannot be edited")
        offer = existing
    else:
        offer = Offer(order_id=order.id, provider_id=provider.id)
        session.add(offer)
    offer.price_type = data["price_type"]
    offer.amount_cents = data.get("amount_cents")
    offer.available_time = data["available_time"]
    offer.materials_included = data.get("materials_included", "unknown")
    offer.comment = data.get("comment")
    offer.status = OfferStatus.PENDING.value
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise ValueError("Offer already exists") from None
    await queue_sync(
        session,
        "offer",
        {
            "offer_id": offer.id,
            "order_id": order.public_id,
            "provider_id": provider.id,
            "price_type": offer.price_type,
            "amount_cents": offer.amount_cents,
            "status": offer.status,
        },
    )
    await session.commit()
    return offer


async def presented_offer_count(session: AsyncSession, order_id: int) -> int:
    return int(
        await session.scalar(
            select(func.count(Offer.id)).where(
                Offer.order_id == order_id,
                Offer.status.in_([OfferStatus.PRESENTED.value, OfferStatus.SELECTED.value]),
            )
        )
        or 0
    )


async def present_offer(session: AsyncSession, offer: Offer) -> None:
    offer.status = OfferStatus.PRESENTED.value
    await session.commit()


async def select_offer(
    session: AsyncSession, offer: Offer, admin_telegram_id: int
) -> tuple[Order, ProviderProfile]:
    order = await session.get(Order, offer.order_id)
    provider = await session.get(ProviderProfile, offer.provider_id)
    if order is None or provider is None:
        raise ValueError("Order or provider no longer exists")
    if order.status != OrderStatus.OPEN.value:
        raise ValueError("Order is no longer open")
    order.selected_provider_id = provider.id
    await transition_order(
        session,
        order,
        OrderStatus.MATCHED,
        action="provider_selected",
        actor_telegram_id=admin_telegram_id,
        payload={"offer_id": offer.id, "provider_id": provider.id},
    )
    offer.status = OfferStatus.SELECTED.value
    await session.execute(
        Offer.__table__.update()
        .where(Offer.order_id == order.id, Offer.id != offer.id)
        .values(status=OfferStatus.REJECTED.value)
    )
    await session.commit()
    return order, provider


async def set_exact_address(
    session: AsyncSession, order: Order, address: str, actor_telegram_id: int
) -> None:
    if order.status != OrderStatus.MATCHED.value:
        raise ValueError("Address is expected only after a provider is selected")
    order.exact_address = address
    await transition_order(
        session,
        order,
        OrderStatus.SCHEDULED,
        action="address_and_schedule_confirmed",
        actor_telegram_id=actor_telegram_id,
    )


async def start_order(session: AsyncSession, order: Order, actor_telegram_id: int) -> None:
    await transition_order(
        session,
        order,
        OrderStatus.IN_PROGRESS,
        action="work_started",
        actor_telegram_id=actor_telegram_id,
    )


async def submit_completion_report(
    session: AsyncSession,
    order: Order,
    *,
    labor_cents: int,
    materials_cents: int,
    comment: str | None,
    actor_telegram_id: int,
) -> CompletionReport:
    report = await session.scalar(
        select(CompletionReport).where(CompletionReport.order_id == order.id)
    )
    if report is None:
        report = CompletionReport(
            order_id=order.id,
            labor_cents=labor_cents,
            materials_cents=materials_cents,
            provider_comment=comment,
        )
        session.add(report)
    else:
        report.labor_cents = labor_cents
        report.materials_cents = materials_cents
        report.provider_comment = comment
    order.labor_cents = labor_cents
    order.materials_cents = materials_cents
    if order.status == OrderStatus.SCHEDULED.value:
        await transition_order(
            session,
            order,
            OrderStatus.IN_PROGRESS,
            action="work_started_implicitly",
            actor_telegram_id=actor_telegram_id,
        )
    await transition_order(
        session,
        order,
        OrderStatus.CONFIRMATION,
        action="completion_reported",
        actor_telegram_id=actor_telegram_id,
    )
    await session.commit()
    return report


async def confirm_completion(
    session: AsyncSession,
    order: Order,
    settings: Settings,
    actor_telegram_id: int,
) -> CommissionEntry:
    if order.status == OrderStatus.COMPLETED.value:
        existing = await session.scalar(
            select(CommissionEntry).where(
                CommissionEntry.order_id == order.id,
                CommissionEntry.entry_type == CommissionType.CHARGE.value,
                CommissionEntry.reference == "primary",
            )
        )
        if existing is None:
            raise RuntimeError("Completed order has no commission entry")
        return existing
    if order.status != OrderStatus.CONFIRMATION.value:
        raise ValueError("Order is not waiting for confirmation")
    if order.selected_provider_id is None or order.labor_cents is None:
        raise ValueError("Order has no provider or labor amount")

    existing = await session.scalar(
        select(CommissionEntry).where(
            CommissionEntry.order_id == order.id,
            CommissionEntry.entry_type == CommissionType.CHARGE.value,
            CommissionEntry.reference == "primary",
        )
    )
    if existing is not None:
        return existing

    provider = await session.get(ProviderProfile, order.selected_provider_id)
    if provider is None:
        raise ValueError("Provider does not exist")
    commission_cents = calculate_commission(order.labor_cents, settings.commission_bps)
    entry = CommissionEntry(
        provider_id=provider.id,
        order_id=order.id,
        entry_type=CommissionType.CHARGE.value,
        amount_cents=commission_cents,
        reference="primary",
        created_by=actor_telegram_id,
    )
    session.add(entry)
    provider.debt_cents += commission_cents
    if commission_cents > 0:
        provider.unpaid_orders += 1
    provider.completed_orders += 1
    if provider_is_commission_blocked(
        provider.debt_cents,
        provider.unpaid_orders,
        debt_limit_cents=settings.commission_debt_limit_cents,
        unpaid_order_limit=settings.unpaid_order_limit,
    ):
        provider.status = ProviderStatus.COMMISSION_BLOCKED.value

    report = await session.scalar(
        select(CompletionReport).where(CompletionReport.order_id == order.id)
    )
    if report:
        report.client_decision = "confirmed"
        report.client_confirmed_at = now_utc()
    await transition_order(
        session,
        order,
        OrderStatus.COMPLETED,
        action="client_confirmed_completion",
        actor_telegram_id=actor_telegram_id,
        payload={"commission_cents": commission_cents},
    )
    await queue_sync(
        session,
        "commission",
        {
            "provider_id": provider.id,
            "order_id": order.public_id,
            "charge_cents": commission_cents,
            "debt_cents": provider.debt_cents,
            "created_at": now_utc().isoformat(),
        },
    )
    await session.commit()
    return entry


async def confirm_commission_payment(
    session: AsyncSession,
    payment: CommissionPayment,
    admin_telegram_id: int,
    settings: Settings,
) -> ProviderProfile:
    if payment.status == "confirmed":
        provider = await session.get(ProviderProfile, payment.provider_id)
        if provider is None:
            raise ValueError("Provider does not exist")
        return provider
    provider = await session.get(ProviderProfile, payment.provider_id)
    if provider is None:
        raise ValueError("Provider does not exist")
    remaining = min(payment.amount_cents, provider.debt_cents)
    applied = remaining
    charges = list(
        await session.scalars(
            select(CommissionEntry)
            .where(
                CommissionEntry.provider_id == provider.id,
                CommissionEntry.entry_type == CommissionType.CHARGE.value,
                CommissionEntry.settled_cents < CommissionEntry.amount_cents,
            )
            .order_by(CommissionEntry.created_at, CommissionEntry.id)
        )
    )
    for charge in charges:
        if remaining <= 0:
            break
        available = charge.amount_cents - charge.settled_cents
        allocation = min(available, remaining)
        charge.settled_cents += allocation
        remaining -= allocation
    provider.debt_cents -= applied
    await session.flush()
    provider.unpaid_orders = int(
        await session.scalar(
            select(func.count(CommissionEntry.id)).where(
                CommissionEntry.provider_id == provider.id,
                CommissionEntry.entry_type == CommissionType.CHARGE.value,
                CommissionEntry.settled_cents < CommissionEntry.amount_cents,
            )
        )
        or 0
    )
    still_blocked = provider_is_commission_blocked(
        provider.debt_cents,
        provider.unpaid_orders,
        debt_limit_cents=settings.commission_debt_limit_cents,
        unpaid_order_limit=settings.unpaid_order_limit,
    )
    if provider.status == ProviderStatus.COMMISSION_BLOCKED.value and not still_blocked:
        provider.status = ProviderStatus.ACTIVE.value
    payment.status = "confirmed"
    payment.confirmed_by = admin_telegram_id
    payment.confirmed_at = now_utc()
    session.add(
        CommissionEntry(
            provider_id=provider.id,
            order_id=None,
            entry_type=CommissionType.PAYMENT.value,
            amount_cents=-applied,
            reference=f"payment:{payment.id}",
            created_by=admin_telegram_id,
        )
    )
    await session.commit()
    return provider


async def submit_commission_payment(
    session: AsyncSession,
    provider: ProviderProfile,
    *,
    amount_cents: int,
    method: str,
    proof_file_id: str | None,
) -> CommissionPayment:
    if amount_cents <= 0:
        raise ValueError("Payment amount must be positive")
    payment = CommissionPayment(
        provider_id=provider.id,
        amount_cents=amount_cents,
        method=method,
        proof_file_id=proof_file_id,
        status="pending",
    )
    session.add(payment)
    await session.commit()
    return payment


async def queue_sync(session: AsyncSession, event_type: str, payload: dict[str, Any]) -> None:
    session.add(SyncOutbox(event_type=event_type, payload=payload))

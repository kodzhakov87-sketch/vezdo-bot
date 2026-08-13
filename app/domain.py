from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum


class Language(StrEnum):
    RU = "ru"
    ME = "me"
    EN = "en"


class OrderStatus(StrEnum):
    DRAFT = "draft"
    MODERATION = "moderation"
    CLARIFICATION = "clarification"
    OPEN = "open"
    MATCHED = "matched"
    SCHEDULED = "scheduled"
    IN_PROGRESS = "in_progress"
    CONFIRMATION = "confirmation"
    DISPUTE = "dispute"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ProviderStatus(StrEnum):
    DRAFT = "draft"
    PENDING = "pending"
    NEEDS_INFO = "needs_info"
    ACTIVE = "active"
    PAUSED = "paused"
    COMMISSION_BLOCKED = "commission_blocked"
    BLOCKED = "blocked"
    REJECTED = "rejected"


class OfferStatus(StrEnum):
    PENDING = "pending"
    PRESENTED = "presented"
    SELECTED = "selected"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class CommissionType(StrEnum):
    CHARGE = "charge"
    PAYMENT = "payment"
    REVERSAL = "reversal"
    ADJUSTMENT = "adjustment"


class ParkingStatus(StrEnum):
    AWAITING_QUOTE = "awaiting_quote"
    QUOTED = "quoted"
    PAYMENT_REVIEW = "payment_review"
    PAID = "paid"
    ACTIVE = "active"
    EXPIRED = "expired"
    REFUND_REQUIRED = "refund_required"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"


class TowCheckStatus(StrEnum):
    PENDING = "pending"
    AWAITING_CLIENT = "awaiting_client"
    CONFIRMED_TOWED = "confirmed_towed"
    NOT_CONFIRMED = "not_confirmed"
    CANCELLED = "cancelled"


NO_MATERIAL_CATEGORIES = frozenset(
    {"passenger_transport", "housing_help", "consultation", "inspection"}
)

# The provider quotes labor/service separately. Purchased goods are recorded as
# materials at completion and are never included in the commission base.
SEPARATE_PURCHASE_CATEGORIES = frozenset({"flowers_gifts"})


ALLOWED_ORDER_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.DRAFT: {OrderStatus.MODERATION, OrderStatus.CANCELLED},
    OrderStatus.MODERATION: {
        OrderStatus.CLARIFICATION,
        OrderStatus.OPEN,
        OrderStatus.CANCELLED,
    },
    OrderStatus.CLARIFICATION: {OrderStatus.MODERATION, OrderStatus.CANCELLED},
    OrderStatus.OPEN: {OrderStatus.MATCHED, OrderStatus.CANCELLED},
    OrderStatus.MATCHED: {OrderStatus.SCHEDULED, OrderStatus.CANCELLED},
    OrderStatus.SCHEDULED: {
        OrderStatus.IN_PROGRESS,
        OrderStatus.DISPUTE,
        OrderStatus.CANCELLED,
    },
    OrderStatus.IN_PROGRESS: {
        OrderStatus.CONFIRMATION,
        OrderStatus.DISPUTE,
        OrderStatus.CANCELLED,
    },
    OrderStatus.CONFIRMATION: {
        OrderStatus.COMPLETED,
        OrderStatus.DISPUTE,
    },
    OrderStatus.DISPUTE: {OrderStatus.COMPLETED, OrderStatus.CANCELLED},
    OrderStatus.COMPLETED: set(),
    OrderStatus.CANCELLED: set(),
}


class InvalidTransition(ValueError):
    pass


def validate_transition(current: OrderStatus, target: OrderStatus) -> None:
    if target not in ALLOWED_ORDER_TRANSITIONS[current]:
        raise InvalidTransition(f"Transition {current.value} -> {target.value} is not allowed")


def calculate_commission(labor_cents: int, rate_basis_points: int = 1000) -> int:
    """Calculate a commission in integer cents using commercial half-up rounding."""
    if labor_cents < 0:
        raise ValueError("labor_cents must be non-negative")
    if not 0 <= rate_basis_points <= 10_000:
        raise ValueError("rate_basis_points must be between 0 and 10000")
    value = (Decimal(labor_cents) * Decimal(rate_basis_points)) / Decimal(10_000)
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def provider_is_commission_blocked(
    debt_cents: int,
    unpaid_orders: int,
    *,
    debt_limit_cents: int = 1000,
    unpaid_order_limit: int = 2,
) -> bool:
    return debt_cents >= debt_limit_cents or unpaid_orders >= unpaid_order_limit


def format_eur(cents: int | None) -> str:
    if cents is None:
        return "—"
    return f"{Decimal(cents) / Decimal(100):.2f} €".replace(".00 €", " €")


def calculate_parking_total(official_cost_cents: int, service_fee_cents: int) -> int:
    if official_cost_cents < 0 or service_fee_cents < 0:
        raise ValueError("Parking amounts must be non-negative")
    return official_cost_cents + service_fee_cents

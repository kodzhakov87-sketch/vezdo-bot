import pytest

from app.domain import (
    InvalidTransition,
    OrderStatus,
    calculate_commission,
    provider_is_commission_blocked,
    validate_transition,
)


def test_commission_uses_labor_cents_and_half_up_rounding() -> None:
    assert calculate_commission(10_00) == 100
    assert calculate_commission(10_05) == 101
    assert calculate_commission(0) == 0


def test_provider_blocks_at_either_threshold() -> None:
    assert provider_is_commission_blocked(1000, 1)
    assert provider_is_commission_blocked(999, 2)
    assert not provider_is_commission_blocked(999, 1)


def test_exact_address_requires_match_transition() -> None:
    validate_transition(OrderStatus.MATCHED, OrderStatus.SCHEDULED)
    with pytest.raises(InvalidTransition):
        validate_transition(OrderStatus.OPEN, OrderStatus.SCHEDULED)

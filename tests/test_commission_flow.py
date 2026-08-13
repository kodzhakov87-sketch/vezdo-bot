from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.database import build_engine, build_session_factory, initialize_database
from app.domain import OrderStatus, ProviderStatus
from app.models import CommissionPayment, Order, ProviderProfile, User
from app.services import confirm_commission_payment, confirm_completion


async def _seed_order(
    session: AsyncSession,
    provider: ProviderProfile,
    client: User,
    labor_cents: int,
) -> Order:
    order = Order(
        public_id=f"TEST-{provider.id}-{labor_cents}-{provider.completed_orders}",
        client_id=client.id,
        selected_provider_id=provider.id,
        area="Budva",
        category="minor_repair",
        description="Test repair",
        status=OrderStatus.CONFIRMATION.value,
        labor_cents=labor_cents,
        materials_cents=5000,
    )
    session.add(order)
    await session.commit()
    return order


async def test_two_unpaid_orders_block_and_fifo_payment_unblocks(tmp_path: Path) -> None:
    settings = Settings(
        bot_token="123456:TEST_TOKEN",
        database_path=tmp_path / "test.db",
        commission_debt_limit_cents=1000,
        unpaid_order_limit=2,
    )
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    await initialize_database(engine, factory)
    try:
        async with factory() as session:
            client = User(telegram_id=1, language="ru")
            provider_user = User(telegram_id=2, language="ru", is_provider=True)
            session.add_all([client, provider_user])
            await session.flush()
            provider = ProviderProfile(
                user_id=provider_user.id,
                full_name="Provider",
                status=ProviderStatus.ACTIVE.value,
            )
            session.add(provider)
            await session.commit()

            first = await _seed_order(session, provider, client, 4000)
            await confirm_completion(session, first, settings, actor_telegram_id=1)
            assert provider.debt_cents == 400
            assert provider.unpaid_orders == 1
            assert provider.status == ProviderStatus.ACTIVE.value

            second = await _seed_order(session, provider, client, 4000)
            await confirm_completion(session, second, settings, actor_telegram_id=1)
            assert provider.debt_cents == 800
            assert provider.unpaid_orders == 2
            assert provider.status == ProviderStatus.COMMISSION_BLOCKED.value

            partial = CommissionPayment(
                provider_id=provider.id,
                amount_cents=200,
                method="bank",
                status="pending",
            )
            session.add(partial)
            await session.commit()
            await confirm_commission_payment(session, partial, 99, settings)
            assert provider.debt_cents == 600
            assert provider.unpaid_orders == 2
            assert provider.status == ProviderStatus.COMMISSION_BLOCKED.value

            settles_first = CommissionPayment(
                provider_id=provider.id,
                amount_cents=200,
                method="bank",
                status="pending",
            )
            session.add(settles_first)
            await session.commit()
            await confirm_commission_payment(session, settles_first, 99, settings)
            assert provider.debt_cents == 400
            assert provider.unpaid_orders == 1
            assert provider.status == ProviderStatus.ACTIVE.value
    finally:
        await engine.dispose()


async def test_zero_commission_does_not_create_unpaid_job(tmp_path: Path) -> None:
    settings = Settings(
        bot_token="123456:TEST_TOKEN",
        database_path=tmp_path / "zero.db",
    )
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    await initialize_database(engine, factory)
    try:
        async with factory() as session:
            client = User(telegram_id=10, language="ru")
            provider_user = User(telegram_id=20, language="ru", is_provider=True)
            session.add_all([client, provider_user])
            await session.flush()
            provider = ProviderProfile(
                user_id=provider_user.id,
                full_name="Provider",
                status=ProviderStatus.ACTIVE.value,
            )
            session.add(provider)
            await session.commit()
            order = await _seed_order(session, provider, client, 0)
            entry = await confirm_completion(session, order, settings, actor_telegram_id=10)
            assert entry.amount_cents == 0
            assert provider.debt_cents == 0
            assert provider.unpaid_orders == 0
            assert provider.status == ProviderStatus.ACTIVE.value
    finally:
        await engine.dispose()
